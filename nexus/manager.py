"""Bounded multi-agent orchestration state machine."""

from __future__ import annotations

import asyncio
import contextlib
import json
import re
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from nexus.client import invoke_agent
from nexus.config import DEFAULT_EXPERTS, PROJECT_ROOT, load_config
from nexus.router import ManagerDecision, build_manager_system_prompt, parse_manager_decision
from nexus.tools import READ_ONLY_TOOLS

LOG_FILE = PROJECT_ROOT / "nexus_routing_logs.jsonl"
TELEMETRY_FILE = PROJECT_ROOT / "nexus_telemetry.jsonl"
_LOG_LOCK = asyncio.Lock()

Broadcast = Callable[[dict[str, Any]], Awaitable[None]]


def prune_context_history(context_history: list[str], max_history_turns: int = 6) -> list[str]:
    if len(context_history) <= max_history_turns + 1:
        return context_history
    initial_task = context_history[0]
    recent_history = context_history[-max_history_turns:]
    omitted_count = len(context_history) - 1 - max_history_turns
    marker = f"[... 已省略中间 {omitted_count} 轮专家记录 ...]"
    return [initial_task, marker, *recent_history]


async def _append_jsonl(path: Path, record: dict[str, Any]) -> None:
    line = json.dumps(record, ensure_ascii=False) + "\n"
    async with _LOG_LOCK:
        await asyncio.to_thread(_append_text, path, line)


def _append_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(text)
    with contextlib.suppress(OSError):
        path.chmod(0o600)


def _clean_final(text: str) -> str:
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL)
    return re.sub(r"【[A-Z_]+ 的输出】[：:]", "", text).strip()


def _is_identity_question(text: str) -> bool:
    normalized = re.sub(r"\s+", "", text).lower()
    patterns = (
        "你是什么大模型",
        "你是什么模型",
        "你是哪个模型",
        "你的模型是什么",
        "你的底层模型",
        "whoareyou",
        "whatmodelareyou",
        "whichmodelareyou",
    )
    return any(pattern in normalized for pattern in patterns)


def _identity_answer(config: dict[str, Any], expert_id: str, has_chinese: bool) -> str:
    expert = (config.get("team_roster") or {}).get(expert_id, {})
    model_name = str(expert.get("model_name", "未配置" if has_chinese else "not configured"))
    if has_chinese:
        return (
            "我是 OrchestrLM 多模型编排助手，对外模型标识是 "
            f"`orchestrlm`。当前通用回答模型的配置标识是 `{model_name}`。"
            "具体模型服务来源取决于本机连接的上游接口；我不会仅凭模型标识推断或虚构供应商身份。"
        )
    return (
        "I am the OrchestrLM multi-model orchestration assistant. My public model ID is "
        f"`orchestrlm`, and the configured general-response model ID is `{model_name}`. "
        "The actual service source depends on the configured upstream endpoint."
    )


def _reasoning_summary(stage: str, expert_id: str, has_chinese: bool) -> str:
    if has_chinese:
        summaries = {
            "direct": f"识别为单模型任务，由 {expert_id} 直接回答。",
            "dispatch": f"任务已分派给 {expert_id}，正在形成专业结论。",
            "review": f"{expert_id} 正在核对候选结果的正确性与风险。",
        }
    else:
        summaries = {
            "direct": f"This is a single-model task; {expert_id} will answer directly.",
            "dispatch": f"The task was assigned to {expert_id} for a domain response.",
            "review": f"{expert_id} is checking candidate results for correctness and risk.",
        }
    return summaries.get(stage, summaries["dispatch"])


async def run_pipeline_worker(
    task_id: str,
    user_task: str,
    client_tools: Any,
    queue: asyncio.Queue[dict[str, Any] | None],
    broadcast_ws: Broadcast,
    cancel_event: asyncio.Event,
    response_mode: str = "auto",
    reasoning_enabled: bool = True,
    reasoning_effort: str = "medium",
    reasoning_visible: bool = False,
) -> None:
    config = load_config()
    roster = config.get("team_roster") or DEFAULT_EXPERTS
    start_time = time.monotonic()
    telemetry: dict[str, Any] = {
        "task_id": task_id,
        "task_preview": user_task[:100],
        "sequence": [],
        "status": "in_progress",
    }
    finalized = False

    async def finalize(status: str, error: str | None = None) -> None:
        nonlocal finalized
        if finalized:
            return
        finalized = True
        telemetry["status"] = status
        telemetry["total_duration"] = round(time.monotonic() - start_time, 2)
        if error:
            telemetry["error"] = error[:500]
        await _append_jsonl(TELEMETRY_FILE, telemetry)

    async def fail(message: str, status: str = "error") -> None:
        await broadcast_ws({"type": "log_error", "content": message, "detail": ""})
        await broadcast_ws({"type": "final", "content": message})
        await queue.put({"type": "content", "content": f"\n\n{message}\n"})
        await finalize(status, message if status == "error" else None)

    try:
        has_chinese = bool(re.search(r"[\u4e00-\u9fff]", user_task))
        manager_language = "全程使用简体中文" if has_chinese else "Use English throughout"
        agent_language = "请全程使用简体中文。" if has_chinese else "Use English throughout."
        manager_prompt_system = build_manager_system_prompt(manager_language, [*roster.keys(), "FINISH"])
        context_history = [f"原始需求：{user_task}"]
        fail_counts: dict[str, int] = {}
        manager_fail_count = 0
        max_steps = int(config.get("max_steps", 20))
        max_parallel = int(config.get("max_parallel_experts", 3))
        agent_timeout = float(config.get("agent_timeout_seconds", 300))
        client_tools = client_tools if isinstance(client_tools, list) else None
        reasoning_visible = bool(reasoning_visible and config.get("reasoning_summary_allowed", True))

        async def emit_event(event: dict[str, Any]) -> None:
            await queue.put(event)
            await broadcast_ws(event)

        async def emit_reasoning_summary(stage: str, expert_id: str) -> None:
            if reasoning_visible:
                await emit_event(
                    {
                        "type": "reasoning_delta",
                        "expert_id": expert_id,
                        "content": _reasoning_summary(stage, expert_id, has_chinese),
                    }
                )

        await broadcast_ws({"type": "log_manager", "content": "任务已接收", "detail": ""})

        if _is_identity_question(user_task):
            identity_expert = str(config.get("default_single_expert", "GENERAL"))
            if identity_expert not in roster:
                identity_expert = "GENERAL" if "GENERAL" in roster else next(iter(roster), "")
            answer = _identity_answer(config, identity_expert, has_chinese)
            await emit_event(
                {"type": "expert_started", "expert_id": "SYSTEM", "name": "OrchestrLM identity resolver"}
            )
            if reasoning_visible:
                summary = "识别到模型身份询问，使用运行时配置生成确定性答复。" if has_chinese else (
                    "Detected a model identity question and used runtime configuration for a deterministic answer."
                )
                await emit_event({"type": "reasoning_delta", "expert_id": "SYSTEM", "content": summary})
            await emit_event({"type": "answer_delta", "expert_id": "SYSTEM", "content": answer})
            await emit_event(
                {"type": "expert_completed", "expert_id": "SYSTEM", "name": "OrchestrLM identity resolver"}
            )
            await broadcast_ws({"type": "final", "content": "", "streamed": True})
            telemetry["sequence"].append({"expert": "SYSTEM", "action": "identity"})
            await finalize("completed")
            return

        if response_mode == "single":
            direct_expert = str(config.get("default_single_expert", "GENERAL"))
            if direct_expert not in roster:
                direct_expert = next(iter(roster), "")
            if not direct_expert:
                await fail("没有可用的默认响应模型。" if has_chinese else "No default response model is available.")
                return
            expert = roster[direct_expert]
            await emit_event(
                {"type": "expert_started", "expert_id": direct_expert, "name": expert.get("name", direct_expert)}
            )
            answer_started = False

            async def on_answer(token: str) -> None:
                nonlocal answer_started
                answer_started = True
                await emit_event({"type": "answer_delta", "expert_id": direct_expert, "content": token})

            await emit_reasoning_summary("direct", direct_expert)

            started = time.monotonic()
            reply = await asyncio.wait_for(
                invoke_agent(
                    direct_expert,
                    user_task,
                    expert.get("system_prompt", "") + "\n" + agent_language,
                    on_token=on_answer,
                    reasoning_enabled=reasoning_enabled,
                    reasoning_effort=reasoning_effort,
                ),
                timeout=agent_timeout,
            )
            telemetry["sequence"].append(
                {"expert": direct_expert, "action": "direct", "duration": round(time.monotonic() - started, 2)}
            )
            if isinstance(reply, str) and reply.startswith("ERROR:"):
                await fail(reply)
                return
            final = _clean_final(str(reply))
            if not answer_started and final:
                await emit_event({"type": "answer_delta", "expert_id": direct_expert, "content": final})
            await emit_event({"type": "expert_completed", "expert_id": direct_expert, "name": expert.get("name", direct_expert)})
            await broadcast_ws({"type": "final", "content": "", "streamed": True})
            await finalize("completed")
            return

        for step in range(1, max_steps + 1):
            if cancel_event.is_set():
                await fail("任务已取消。" if has_chinese else "Task cancelled.", "cancelled")
                return

            history = prune_context_history(context_history)
            manager_prompt = "当前任务上下文：\n" + "\n".join(history) + "\n\n输出下一步路由 JSON。"
            manager_started = time.monotonic()
            manager_reply = await asyncio.wait_for(
                invoke_agent("MANAGER", manager_prompt, manager_prompt_system, json_format=True),
                timeout=agent_timeout,
            )
            telemetry["sequence"].append(
                {
                    "expert": "MANAGER",
                    "action": "routing",
                    "step": step,
                    "duration": round(time.monotonic() - manager_started, 2),
                }
            )
            if isinstance(manager_reply, str) and manager_reply.startswith("ERROR:"):
                manager_fail_count += 1
                if manager_fail_count >= 3:
                    await fail("Manager 连续调用失败，任务终止。" if has_chinese else "Manager failed repeatedly.")
                    return
                context_history.append(f"【系统错误】{manager_reply}")
                continue

            try:
                decision = parse_manager_decision(str(manager_reply))
                _validate_experts(decision, roster, client_tools)
            except (ValueError, ValidationError) as error:
                manager_fail_count += 1
                await broadcast_ws({"type": "log_error", "content": "无效路由决策", "detail": str(error)[:500]})
                if manager_fail_count >= 3:
                    await fail("Manager 连续生成无效路由决策，任务终止。" if has_chinese else "Manager produced invalid decisions repeatedly.")
                    return
                context_history.append(f"【路由校验失败】{error}")
                continue
            manager_fail_count = 0

            if decision.action_type == "DIRECT":
                direct_expert = decision.next_agent
                expert = roster[direct_expert]
                await emit_event(
                    {
                        "type": "dispatch",
                        "mode": "single",
                        "experts": [direct_expert],
                        "summary": decision.spokesperson_update,
                    }
                )
                await emit_event(
                    {"type": "expert_started", "expert_id": direct_expert, "name": expert.get("name", direct_expert)}
                )
                answer_started = False

                async def on_direct_answer(token: str, current_expert: str = direct_expert) -> None:
                    nonlocal answer_started
                    answer_started = True
                    await emit_event({"type": "answer_delta", "expert_id": current_expert, "content": token})

                await emit_reasoning_summary("direct", direct_expert)

                direct_started = time.monotonic()
                direct_reply = await asyncio.wait_for(
                    invoke_agent(
                        direct_expert,
                        decision.payload or user_task,
                        expert.get("system_prompt", "") + "\n" + agent_language,
                        on_token=on_direct_answer,
                        reasoning_enabled=reasoning_enabled,
                        reasoning_effort=reasoning_effort,
                    ),
                    timeout=agent_timeout,
                )
                telemetry["sequence"].append(
                    {
                        "expert": direct_expert,
                        "action": "direct",
                        "duration": round(time.monotonic() - direct_started, 2),
                    }
                )
                if isinstance(direct_reply, str) and direct_reply.startswith("ERROR:"):
                    await fail(direct_reply)
                    return
                final = _clean_final(str(direct_reply))
                if not answer_started and final:
                    await emit_event({"type": "answer_delta", "expert_id": direct_expert, "content": final})
                await emit_event(
                    {"type": "expert_completed", "expert_id": direct_expert, "name": expert.get("name", direct_expert)}
                )
                await broadcast_ws({"type": "final", "content": "", "streamed": True})
                await finalize("completed")
                return

            public_decision = decision.model_dump(exclude={"thought"})
            await broadcast_ws({"type": "log_manager", "content": "路由决策", "detail": json.dumps(public_decision, ensure_ascii=False)})
            if config.get("record_logs", True):
                await _append_jsonl(
                    LOG_FILE,
                    {"task_id": task_id, "context": history, "expected_json": decision.model_dump()},
                )
            if decision.spokesperson_update:
                await emit_event(
                    {
                        "type": "dispatch",
                        "mode": "orchestrated",
                        "experts": decision.swarm_generators if decision.action_type == "SWARM" else [decision.next_agent],
                        "summary": decision.spokesperson_update,
                    }
                )

            if decision.action_type == "SWARM":
                generators = list(dict.fromkeys(decision.swarm_generators))[:max_parallel]
                drafts = await _run_swarm_generators(
                    generators,
                    decision.payload,
                    roster,
                    agent_language,
                    agent_timeout,
                    telemetry,
                    emit_event,
                    reasoning_enabled,
                    reasoning_effort,
                    reasoning_visible,
                )
                reviewer = decision.swarm_reviewer
                reviewer_cfg = roster[reviewer]
                review_prompt = _build_review_prompt(decision.payload, generators, drafts)
                review_started = time.monotonic()
                await emit_event(
                    {"type": "expert_started", "expert_id": reviewer, "name": reviewer_cfg.get("name", reviewer)}
                )

                if reasoning_visible:
                    await emit_event(
                        {
                            "type": "reasoning_delta",
                            "expert_id": reviewer,
                            "content": _reasoning_summary("review", reviewer, has_chinese),
                        }
                    )

                review = await asyncio.wait_for(
                    invoke_agent(
                        reviewer,
                        review_prompt,
                        reviewer_cfg.get("system_prompt", "") + "\n" + agent_language,
                        tools=READ_ONLY_TOOLS,
                        reasoning_enabled=reasoning_enabled,
                        reasoning_effort=reasoning_effort,
                    ),
                    timeout=agent_timeout,
                )
                telemetry["sequence"].append(
                    {"expert": reviewer, "duration": round(time.monotonic() - review_started, 2)}
                )
                await emit_event(
                    {"type": "expert_completed", "expert_id": reviewer, "name": reviewer_cfg.get("name", reviewer)}
                )
                if isinstance(review, str) and review.startswith("ERROR:"):
                    fail_counts[reviewer] = fail_counts.get(reviewer, 0) + 1
                    context_history.append(f"【审查失败】{review}")
                    if fail_counts[reviewer] >= 3:
                        await fail(f"审查专家 {reviewer} 连续失败。")
                        return
                    continue
                context_history.append(f"【SWARM 审查产出 ({reviewer})】:\n{review}")
                continue

            if decision.next_agent == "FINISH":
                final = _clean_final(decision.payload or ("任务完成。" if has_chinese else "Task completed."))
                await broadcast_ws({"type": "final", "content": final})
                await queue.put({"type": "content", "content": f"\n---\n\n{final}"})
                await finalize("completed")
                return

            expert_id = decision.next_agent
            expert = roster[expert_id]
            await broadcast_ws({"type": "log_expert", "content": f"调用专家 {expert_id}", "detail": expert.get("name", "")})
            await emit_event({"type": "expert_started", "expert_id": expert_id, "name": expert.get("name", expert_id)})
            expert_payload = decision.payload
            tools = READ_ONLY_TOOLS
            if expert_id == "EXECUTOR":
                tools = client_tools
                expert_payload = "【近期上下文】\n" + "\n\n".join(context_history[-3:]) + "\n\n【执行指令】\n" + decision.payload
            expert_started = time.monotonic()

            await emit_reasoning_summary("dispatch", expert_id)

            reply = await asyncio.wait_for(
                invoke_agent(
                    expert_id,
                    expert_payload,
                    expert.get("system_prompt", "") + "\n" + agent_language,
                    tools=tools,
                    reasoning_enabled=reasoning_enabled,
                    reasoning_effort=reasoning_effort,
                ),
                timeout=agent_timeout,
            )
            telemetry["sequence"].append(
                {"expert": expert_id, "duration": round(time.monotonic() - expert_started, 2)}
            )
            await emit_event({"type": "expert_completed", "expert_id": expert_id, "name": expert.get("name", expert_id)})
            if isinstance(reply, dict) and reply.get("tool_calls_payload"):
                await queue.put({"type": "tool_calls", "tool_calls": reply["tool_calls_payload"]})
                await finalize("delegated_to_client")
                return
            if isinstance(reply, str) and reply.startswith("ERROR:"):
                fail_counts[expert_id] = fail_counts.get(expert_id, 0) + 1
                context_history.append(f"【{expert_id} 调用失败】{reply}")
                if fail_counts[expert_id] >= 3:
                    await fail(f"专家 {expert_id} 连续调用失败。")
                    return
                continue
            fail_counts[expert_id] = 0
            context_history.append(f"【{expert_id} 的输出】:\n{reply}")

        await fail("任务超过最大编排步数，已安全终止。" if has_chinese else "Maximum orchestration steps exceeded.")
    except asyncio.CancelledError:
        await finalize("cancelled")
        raise
    except asyncio.TimeoutError:
        await fail("模型调用超时，任务已终止。" if "has_chinese" in locals() and has_chinese else "Model call timed out.")
    except Exception as error:
        await fail(f"Pipeline Worker crashed: {error}")
    finally:
        if not finalized:
            await finalize("error", "worker exited without final state")
        await queue.put(None)


def _validate_experts(decision: ManagerDecision, roster: dict[str, Any], client_tools: Any) -> None:
    if decision.action_type == "SWARM":
        missing = [item for item in [*decision.swarm_generators, decision.swarm_reviewer] if item not in roster]
        if missing:
            raise ValueError(f"Unknown experts: {', '.join(missing)}")
    elif decision.next_agent != "FINISH" and decision.next_agent not in roster:
        raise ValueError(f"Unknown expert: {decision.next_agent}")
    if decision.action_type == "DIRECT" and decision.next_agent == "MANAGER":
        raise ValueError("DIRECT cannot invoke MANAGER as the response expert")
    if decision.next_agent == "EXECUTOR" and not client_tools:
        raise ValueError("EXECUTOR requires client-provided tools")


async def _run_swarm_generators(
    generators: list[str],
    payload: str,
    roster: dict[str, Any],
    language: str,
    timeout: float,
    telemetry: dict[str, Any],
    emit_event: Callable[[dict[str, Any]], Awaitable[None]],
    reasoning_enabled: bool,
    reasoning_effort: str,
    reasoning_visible: bool,
) -> list[str]:
    async def run(expert_id: str) -> str:
        expert = roster[expert_id]
        await emit_event({"type": "expert_started", "expert_id": expert_id, "name": expert.get("name", expert_id)})

        if reasoning_visible:
            await emit_event(
                {
                    "type": "reasoning_delta",
                    "expert_id": expert_id,
                    "content": _reasoning_summary("dispatch", expert_id, bool(re.search(r"[\u4e00-\u9fff]", payload))),
                }
            )

        try:
            result = await asyncio.wait_for(
                invoke_agent(
                    expert_id,
                    payload,
                    expert.get("system_prompt", "") + "\n" + language,
                    tools=READ_ONLY_TOOLS,
                    reasoning_enabled=reasoning_enabled,
                    reasoning_effort=reasoning_effort,
                ),
                timeout=timeout,
            )
            return str(result)
        except asyncio.TimeoutError:
            return f"ERROR: Expert {expert_id} timed out."
        finally:
            await emit_event(
                {"type": "expert_completed", "expert_id": expert_id, "name": expert.get("name", expert_id)}
            )

    started = time.monotonic()
    drafts = await asyncio.gather(*(run(expert_id) for expert_id in generators))
    telemetry["sequence"].append(
        {"expert": "SWARM_GENERATORS", "agents": generators, "duration": round(time.monotonic() - started, 2)}
    )
    return drafts


def _build_review_prompt(payload: str, generators: list[str], drafts: list[str]) -> str:
    sections = [f"【任务】\n{payload}"]
    for expert_id, draft in zip(generators, drafts, strict=True):
        sections.append(f"--- {expert_id} 草稿 ---\n{draft}")
    sections.append("审查正确性、安全性和可执行性，融合有效内容并明确剩余风险。")
    return "\n\n".join(sections)
