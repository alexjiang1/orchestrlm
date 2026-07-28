"""FastAPI gateway for the OrchestrLM orchestrator."""

from __future__ import annotations

import asyncio
import contextlib
import hmac
import json
import os
import time
import uuid
from pathlib import Path
from typing import Any, Literal

import httpx
import uvicorn
from fastapi import Depends, FastAPI, Header, HTTPException, Request, WebSocket, WebSocketDisconnect, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from nexus.client import invoke_agent
from nexus.config import (
    DEFAULT_EXPERTS,
    PROJECT_ROOT,
    RuntimeConfig,
    load_config,
    merge_public_update,
    public_config,
    save_config,
)
from nexus.manager import TELEMETRY_FILE, run_pipeline_worker
from nexus.tasks import registry

APP_MODEL_ID = "orchestrlm"
MAX_CONTEXT_CHARS = int(os.environ.get("NEXUS_MAX_CONTEXT_CHARS", "300000"))
AIPROXY_URL = os.environ.get("NEXUS_AIPROXY_URL", "http://127.0.0.1:8002")
PROVIDER_MODELS_PATH = Path(
    os.environ.get(
        "NEXUS_PROVIDER_MODELS_PATH",
        "~/aiproxy/ai_proxy_package/provider_models.json",
    )
).expanduser()
LOOPBACK_HOSTS = {"127.0.0.1", "::1", "localhost", "testclient"}

app = FastAPI(title="OrchestrLM API Server", version="0.2.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=load_config().get("cors_origins", []),
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Nexus-Token"],
)


class ChatMessage(BaseModel):
    model_config = ConfigDict(extra="allow")

    role: Literal["system", "user", "assistant", "tool"]
    content: str | list[dict[str, Any]] | None = None
    tool_calls: list[dict[str, Any]] | None = None
    tool_call_id: str | None = None


class ReasoningRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    enabled: bool = True
    effort: Literal["low", "medium", "high"] = "medium"
    visible: bool = False


class ChatCompletionRequest(BaseModel):
    model_config = ConfigDict(extra="allow")

    model: str = APP_MODEL_ID
    messages: list[ChatMessage] = Field(min_length=1, max_length=1_000)
    stream: bool = False
    response_mode: Literal["auto", "single", "orchestrated"] = "auto"
    reasoning: ReasoningRequest = Field(default_factory=ReasoningRequest)
    tools: list[dict[str, Any]] | None = None
    tool_choice: Any = None
    temperature: float | None = Field(default=None, ge=0, le=2)
    max_tokens: int | None = Field(default=None, ge=1)


class ArenaRequest(BaseModel):
    expert_ids: list[str] = Field(min_length=1, max_length=8)


class ConfigUpdate(RuntimeConfig):
    pass


def _bearer_token(authorization: str | None, alternate: str | None = None) -> str:
    if authorization and authorization.lower().startswith("bearer "):
        return authorization[7:].strip()
    return (alternate or "").strip()


def _is_loopback(request: Request) -> bool:
    return bool(request.client and request.client.host in LOOPBACK_HOSTS)


async def require_admin(
    request: Request,
    authorization: str | None = Header(default=None),
    x_nexus_token: str | None = Header(default=None),
) -> None:
    configured = os.environ.get("NEXUS_ADMIN_TOKEN", "")
    if configured:
        supplied = _bearer_token(authorization, x_nexus_token)
        if not hmac.compare_digest(supplied, configured):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid admin token")
    elif not _is_loopback(request):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin endpoints are local-only")


async def require_api_key(
    request: Request,
    authorization: str | None = Header(default=None),
    x_nexus_token: str | None = Header(default=None),
) -> None:
    configured = os.environ.get("NEXUS_API_KEY", "")
    if configured:
        supplied = _bearer_token(authorization, x_nexus_token)
        if not hmac.compare_digest(supplied, configured):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid API key")
    elif not _is_loopback(request):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="API is local-only until NEXUS_API_KEY is set")


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; script-src 'self' https://cdn.jsdelivr.net 'unsafe-inline'; "
        "style-src 'self' https://fonts.googleapis.com 'unsafe-inline'; "
        "font-src 'self' https://fonts.gstatic.com; connect-src 'self' ws: wss:; "
        "img-src 'self' data:; frame-ancestors 'none'; base-uri 'self'"
    )
    return response


async def run_nexus_pipeline_generator(
    task_id: str,
    user_task: str,
    client_tools: list[dict[str, Any]] | None = None,
    response_mode: str = "auto",
    reasoning_enabled: bool = True,
    reasoning_effort: str = "medium",
    reasoning_visible: bool = False,
):
    queue: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()
    state = await registry.get(task_id)
    if not state:
        raise RuntimeError(f"Unknown task: {task_id}")

    async def broadcast(message: dict[str, Any]) -> None:
        await registry.broadcast(task_id, message)

    worker = asyncio.create_task(
        run_pipeline_worker(
            task_id=task_id,
            user_task=user_task,
            client_tools=client_tools,
            queue=queue,
            broadcast_ws=broadcast,
            cancel_event=state.cancel_event,
            response_mode=response_mode,
            reasoning_enabled=reasoning_enabled,
            reasoning_effort=reasoning_effort,
            reasoning_visible=reasoning_visible,
        ),
        name=task_id,
    )
    await registry.set_worker(task_id, worker)
    try:
        timeout = float(load_config().get("task_timeout_seconds", 900))
        deadline = asyncio.get_running_loop().time() + timeout
        while True:
            remaining = deadline - asyncio.get_running_loop().time()
            if remaining <= 0:
                raise TimeoutError
            event = await asyncio.wait_for(queue.get(), timeout=remaining)
            if event is None:
                break
            yield event
        await worker
    except TimeoutError:
        state.cancel_event.set()
        worker.cancel()
        yield {"type": "content", "content": "\n\nTask timed out.\n"}
    finally:
        if not worker.done():
            worker.cancel()
        await registry.finish(task_id)


async def run_nexus_pipeline_async(
    task_id: str,
    user_task: str,
    client_tools: list[dict[str, Any]] | None = None,
    response_mode: str = "auto",
    reasoning_enabled: bool = True,
    reasoning_effort: str = "medium",
    reasoning_visible: bool = False,
) -> str | dict[str, Any]:
    content = ""
    tool_calls: list[dict[str, Any]] | None = None
    async for event in run_nexus_pipeline_generator(
        task_id,
        user_task,
        client_tools,
        response_mode,
        reasoning_enabled,
        reasoning_effort,
        reasoning_visible,
    ):
        if event["type"] in {"content", "answer_delta"}:
            content += event["content"]
        elif event["type"] == "tool_calls":
            tool_calls = event["tool_calls"]
    return {"tool_calls_payload": tool_calls} if tool_calls else content


@app.get("/", response_class=HTMLResponse)
async def serve_ui() -> HTMLResponse:
    page = PROJECT_ROOT / "web" / "index.html"
    if page.exists():
        return HTMLResponse(page.read_text(encoding="utf-8"))
    return HTMLResponse("<h1>OrchestrLM</h1><p>Web UI not found.</p>", status_code=404)


@app.get("/healthz")
async def health() -> dict[str, Any]:
    return {"status": "ok", "version": app.version, "active_tasks": len(await registry.active_ids())}


@app.get("/api/config", dependencies=[Depends(require_admin)])
async def get_config_api() -> dict[str, Any]:
    return public_config()


@app.post("/api/config", dependencies=[Depends(require_admin)])
async def save_config_api(update: ConfigUpdate) -> dict[str, str]:
    merged = merge_public_update(update.model_dump(), load_config())
    save_config(merged)
    return {"status": "success"}


@app.post("/api/tasks/{task_id}/cancel", dependencies=[Depends(require_admin)])
async def cancel_task_api(task_id: str) -> dict[str, str]:
    if not await registry.cancel(task_id):
        raise HTTPException(status_code=404, detail="Task not found")
    return {"status": "success", "task_id": task_id}


@app.post("/api/cancel", dependencies=[Depends(require_admin)], deprecated=True)
async def cancel_legacy_api() -> dict[str, Any]:
    active = await registry.active_ids()
    if len(active) != 1:
        raise HTTPException(status_code=409, detail="Specify a task ID when zero or multiple tasks are active")
    await registry.cancel(active[0])
    return {"status": "success", "task_id": active[0]}


@app.get("/api/telemetry", dependencies=[Depends(require_admin)])
async def get_telemetry_api() -> dict[str, Any]:
    records: list[dict[str, Any]] = []
    if TELEMETRY_FILE.exists():
        try:
            lines = await asyncio.to_thread(TELEMETRY_FILE.read_text, encoding="utf-8")
            for line in reversed(lines.splitlines()[-50:]):
                if line.strip():
                    records.append(json.loads(line))
        except (OSError, json.JSONDecodeError) as error:
            raise HTTPException(status_code=500, detail=f"Telemetry read failed: {error}") from error
    return {"status": "success", "data": records}


@app.post("/api/telemetry/clear", dependencies=[Depends(require_admin)])
async def clear_telemetry_api() -> dict[str, str]:
    await asyncio.to_thread(TELEMETRY_FILE.write_text, "", encoding="utf-8")
    with contextlib.suppress(OSError):
        TELEMETRY_FILE.chmod(0o600)
    return {"status": "success"}


@app.get("/api/nvidia-models", dependencies=[Depends(require_admin)])
async def get_nvidia_models() -> dict[str, Any]:
    if not PROVIDER_MODELS_PATH.is_file():
        return {"status": "error", "models": [], "detail": "provider_models.json not found"}
    try:
        data = json.loads(await asyncio.to_thread(PROVIDER_MODELS_PATH.read_text, encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise HTTPException(status_code=500, detail=f"Provider model file is invalid: {error}") from error
    models = data.get("nvidia", [])
    return {"status": "success", "models": models, "count": len(models), "source": "local_file"}


@app.post("/api/nvidia-models/refresh", dependencies=[Depends(require_admin)])
async def refresh_nvidia_models_api() -> dict[str, Any]:
    api_key = load_config().get("cloud_api_key", "")
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    try:
        async with httpx.AsyncClient(timeout=30, trust_env=False) as client:
            response = await client.post(f"{AIPROXY_URL}/api/provider-models/nvidia/refresh", headers=headers)
            response.raise_for_status()
    except httpx.HTTPError as error:
        raise HTTPException(status_code=502, detail=f"AI Proxy refresh failed: {error}") from error
    return await get_nvidia_models()


def _websocket_authorized(websocket: WebSocket) -> bool:
    configured = os.environ.get("NEXUS_ADMIN_TOKEN", "")
    if configured:
        supplied = websocket.query_params.get("token", "")
        return hmac.compare_digest(supplied, configured)
    return bool(websocket.client and websocket.client.host in LOOPBACK_HOSTS)


@app.websocket("/ws/chat")
async def websocket_endpoint(websocket: WebSocket) -> None:
    if not _websocket_authorized(websocket):
        await websocket.close(code=1008, reason="Unauthorized")
        return
    await websocket.accept()
    task_id: str | None = None
    try:
        while True:
            data = await websocket.receive_json()
            user_task = str(data.get("task", "")).strip()
            response_mode = str(data.get("response_mode", "auto"))
            if response_mode not in {"auto", "single", "orchestrated"}:
                response_mode = "auto"
            reasoning_data = data.get("reasoning") if isinstance(data.get("reasoning"), dict) else {}
            reasoning_enabled = bool(reasoning_data.get("enabled", True))
            reasoning_effort = str(reasoning_data.get("effort", "medium"))
            if reasoning_effort not in {"low", "medium", "high"}:
                reasoning_effort = "medium"
            reasoning_visible = bool(reasoning_data.get("visible", False))
            if not user_task:
                await websocket.send_json({"type": "error", "content": "Task is required"})
                continue
            state = await registry.create()
            task_id = state.task_id
            await registry.subscribe(task_id, websocket)
            await websocket.send_json({"type": "task_started", "task_id": task_id})
            await run_nexus_pipeline_async(
                task_id,
                user_task,
                response_mode=response_mode,
                reasoning_enabled=reasoning_enabled,
                reasoning_effort=reasoning_effort,
                reasoning_visible=reasoning_visible,
            )
            task_id = None
    except WebSocketDisconnect:
        if task_id:
            await registry.cancel(task_id)
            await registry.unsubscribe(task_id, websocket)


def _content_to_text(content: str | list[dict[str, Any]] | None) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(str(part.get("text", "")) for part in content if part.get("type") == "text")
    return ""


def _build_user_task(messages: list[ChatMessage]) -> str:
    parts = ["【当前会话上下文】："] if len(messages) > 1 else []
    for message in messages:
        content = _content_to_text(message.content)
        if message.role == "user":
            parts.append(f"[用户]: {content}")
        elif message.role == "assistant" and content:
            parts.append(f"[AI]: {content}")
        elif message.role == "assistant" and message.tool_calls:
            names = [str((call.get("function") or {}).get("name", "")) for call in message.tool_calls]
            parts.append(f"[AI 请求工具]: {', '.join(names)}")
        elif message.role == "tool":
            parts.append(f"[工具结果]: {content}")
    task = "\n\n".join(parts)
    if len(task) > MAX_CONTEXT_CHARS:
        task = "【较早上下文已截断】\n\n" + task[-MAX_CONTEXT_CHARS:]
    return task


def _completion_id() -> str:
    return f"chatcmpl-nexus-{uuid.uuid4().hex}"


def _chunk(completion_id: str, created: int, delta: dict[str, Any], finish_reason: str | None) -> str:
    payload = {
        "id": completion_id,
        "object": "chat.completion.chunk",
        "created": created,
        "model": APP_MODEL_ID,
        "choices": [{"index": 0, "delta": delta, "finish_reason": finish_reason}],
    }
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"


@app.get("/v1/models", dependencies=[Depends(require_api_key)])
async def list_models() -> dict[str, Any]:
    return {
        "object": "list",
        "data": [{"id": APP_MODEL_ID, "object": "model", "created": int(time.time()), "owned_by": "nexus"}],
    }


@app.post("/v1/chat/completions", dependencies=[Depends(require_api_key)])
async def chat_completions(body: ChatCompletionRequest):
    if body.model != APP_MODEL_ID:
        raise HTTPException(status_code=404, detail=f"Unknown model: {body.model}")
    user_task = _build_user_task(body.messages)
    state = await registry.create()
    task_id = state.task_id
    completion_id = _completion_id()
    created = int(time.time())
    config = load_config()
    response_mode = body.response_mode if body.response_mode != "auto" else config.get("default_response_mode", "auto")
    reasoning_visible = bool(
        body.reasoning.enabled
        and body.reasoning.visible
        and config.get("reasoning_summary_allowed", True)
    )

    if body.stream:
        async def stream_generator():
            yield _chunk(completion_id, created, {"role": "assistant"}, None)
            finish_reason = "stop"
            async for event in run_nexus_pipeline_generator(
                task_id,
                user_task,
                body.tools,
                response_mode,
                body.reasoning.enabled,
                body.reasoning.effort,
                reasoning_visible,
            ):
                if event["type"] in {"content", "answer_delta"}:
                    yield _chunk(completion_id, created, {"content": event["content"]}, None)
                elif event["type"] == "reasoning_delta" and reasoning_visible:
                    yield _chunk(
                        completion_id,
                        created,
                        {
                            "reasoning_content": event["content"],
                            "expert_id": event.get("expert_id"),
                        },
                        None,
                    )
                elif event["type"] in {"dispatch", "expert_started", "expert_completed"}:
                    yield _chunk(completion_id, created, {"nexus_event": event}, None)
                elif event["type"] == "tool_calls":
                    finish_reason = "tool_calls"
                    yield _chunk(completion_id, created, {"tool_calls": event["tool_calls"]}, None)
            yield _chunk(completion_id, created, {}, finish_reason)
            yield "data: [DONE]\n\n"

        return StreamingResponse(
            stream_generator(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no", "X-Nexus-Task-ID": task_id},
        )

    result = await run_nexus_pipeline_async(
        task_id,
        user_task,
        body.tools,
        response_mode,
        body.reasoning.enabled,
        body.reasoning.effort,
        reasoning_visible,
    )
    if isinstance(result, dict):
        message = {"role": "assistant", "content": None, "tool_calls": result["tool_calls_payload"]}
        finish_reason = "tool_calls"
    else:
        message = {"role": "assistant", "content": result}
        finish_reason = "stop"
    return JSONResponse(
        {
            "id": completion_id,
            "object": "chat.completion",
            "created": created,
            "model": APP_MODEL_ID,
            "choices": [{"index": 0, "message": message, "finish_reason": finish_reason}],
            "usage": None,
        },
        headers={"X-Nexus-Task-ID": task_id},
    )


@app.post("/api/arena/introduce", dependencies=[Depends(require_admin)])
async def arena_introduce(request: ArenaRequest) -> dict[str, Any]:
    roster = load_config().get("team_roster", DEFAULT_EXPERTS)
    selected = [expert_id for expert_id in dict.fromkeys(request.expert_ids) if expert_id != "MANAGER"]
    missing = [expert_id for expert_id in selected if expert_id not in roster]
    if missing:
        raise HTTPException(status_code=400, detail=f"Unknown experts: {', '.join(missing)}")

    async def fetch(expert_id: str) -> tuple[str, Any]:
        expert = roster[expert_id]
        reply = await invoke_agent(
            expert_id,
            "请用 100 字以内介绍核心优势和擅长领域。",
            expert.get("system_prompt", "") + "\n这是能力介绍，请准确、精炼，不得虚构。",
        )
        return expert_id, reply

    return dict(await asyncio.gather(*(fetch(expert_id) for expert_id in selected)))


@app.post("/api/arena/battle", dependencies=[Depends(require_admin)])
async def arena_battle(request: ArenaRequest) -> dict[str, Any]:
    roster = load_config().get("team_roster", DEFAULT_EXPERTS)
    selected = [expert_id for expert_id in dict.fromkeys(request.expert_ids) if expert_id != "MANAGER"]
    if len(selected) < 2:
        raise HTTPException(status_code=400, detail="Select at least two experts")
    if any(expert_id not in roster for expert_id in selected):
        raise HTTPException(status_code=400, detail="Unknown expert selected")
    manager_system = roster["MANAGER"].get("system_prompt", "")
    candidate_info = "\n".join(f"{expert_id}: {roster[expert_id].get('system_prompt', '')[:200]}" for expert_id in selected)
    question = await invoke_agent(
        "MANAGER",
        f"根据以下候选专家生成一道可客观评判的专业题，不得包含候选身份暗示：\n{candidate_info}",
        manager_system,
    )

    async def answer(expert_id: str) -> tuple[str, Any]:
        expert = roster[expert_id]
        return expert_id, await invoke_agent(expert_id, str(question), expert.get("system_prompt", ""))

    answers = dict(await asyncio.gather(*(answer(expert_id) for expert_id in selected)))
    anonymous = "\n\n".join(f"答卷 {index + 1}:\n{answers[expert_id]}" for index, expert_id in enumerate(selected))
    report = await invoke_agent(
        "MANAGER",
        f"题目：{question}\n\n{anonymous}\n\n按准确性、深度、可验证性评分，说明胜出答卷及理由。",
        manager_system,
    )
    return {"test_question": question, "answers": answers, "judge_report": report}


if __name__ == "__main__":
    host = os.environ.get("NEXUS_HOST", "127.0.0.1")
    port = int(os.environ.get("NEXUS_PORT", "8003"))
    log_level = os.environ.get("NEXUS_LOG_LEVEL", "info")
    uvicorn.run("nexus.server:app", host=host, port=port, log_level=log_level, reload=False)
