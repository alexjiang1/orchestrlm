import asyncio

from nexus import manager
from nexus.router import ManagerDecision


async def collect_worker(monkeypatch, decisions, replies=None):
    queue = asyncio.Queue()
    broadcasts = []
    replies = replies or {}
    decision_iter = iter(decisions)

    async def fake_invoke(expert_id, prompt, system_prompt, **kwargs):
        if expert_id == "MANAGER":
            return next(decision_iter)
        return replies.get(expert_id, f"reply from {expert_id}")

    async def fake_append(path, record):
        return None

    async def broadcast(message):
        broadcasts.append(message)

    monkeypatch.setattr(manager, "invoke_agent", fake_invoke)
    monkeypatch.setattr(manager, "_append_jsonl", fake_append)
    monkeypatch.setattr(
        manager,
        "load_config",
        lambda: {
            "team_roster": manager.DEFAULT_EXPERTS,
            "record_logs": True,
            "max_steps": 5,
            "max_parallel_experts": 2,
            "agent_timeout_seconds": 5,
        },
    )
    await manager.run_pipeline_worker("task-test", "hello", None, queue, broadcast, asyncio.Event())
    events = []
    while True:
        event = await queue.get()
        if event is None:
            break
        events.append(event)
    return events, broadcasts


async def test_pipeline_finishes(monkeypatch) -> None:
    decision = ManagerDecision(next_agent="FINISH", payload="done", spokesperson_update="working").model_dump_json()
    events, broadcasts = await collect_worker(monkeypatch, [decision])
    assert any("done" in event.get("content", "") for event in events)
    assert any(event["type"] == "final" for event in broadcasts)


async def test_pipeline_calls_single_expert_then_finishes(monkeypatch) -> None:
    decisions = [
        ManagerDecision(next_agent="ARCHITECT", payload="plan").model_dump_json(),
        ManagerDecision(next_agent="FINISH", payload="complete").model_dump_json(),
    ]
    events, _ = await collect_worker(monkeypatch, decisions, {"ARCHITECT": "architecture"})
    assert any("complete" in event.get("content", "") for event in events)


async def test_identity_question_is_deterministic_and_skips_model(monkeypatch) -> None:
    queue = asyncio.Queue()
    broadcasts = []

    async def should_not_invoke(*args, **kwargs):
        raise AssertionError("Identity questions must not invoke a model")

    async def fake_append(path, record):
        return None

    async def broadcast(message):
        broadcasts.append(message)

    roster = {**manager.DEFAULT_EXPERTS}
    roster["GENERAL"] = {**roster["GENERAL"], "model_name": "configured/general-model"}
    monkeypatch.setattr(manager, "invoke_agent", should_not_invoke)
    monkeypatch.setattr(manager, "_append_jsonl", fake_append)
    monkeypatch.setattr(
        manager,
        "load_config",
        lambda: {
            "team_roster": roster,
            "default_single_expert": "GENERAL",
            "reasoning_summary_allowed": True,
        },
    )
    await manager.run_pipeline_worker(
        "identity",
        "[用户]: 你是什么大模型",
        None,
        queue,
        broadcast,
        asyncio.Event(),
        reasoning_visible=True,
    )
    events = []
    while True:
        event = await queue.get()
        if event is None:
            break
        events.append(event)
    answer = "".join(event.get("content", "") for event in events if event["type"] == "answer_delta")
    reasoning = "".join(event.get("content", "") for event in events if event["type"] == "reasoning_delta")
    assert "orchestrlm" in answer
    assert "configured/general-model" in answer
    assert "运行时配置" in reasoning
    assert "The user says" not in reasoning


async def test_direct_mode_streams_answer_and_reasoning_when_visible(monkeypatch) -> None:
    queue = asyncio.Queue()
    broadcasts = []

    async def fake_invoke(expert_id, prompt, system_prompt, **kwargs):
        assert "on_reasoning" not in kwargs
        await kwargs["on_token"]("hello")
        return "hello"

    async def fake_append(path, record):
        return None

    async def broadcast(message):
        broadcasts.append(message)

    monkeypatch.setattr(manager, "invoke_agent", fake_invoke)
    monkeypatch.setattr(manager, "_append_jsonl", fake_append)
    monkeypatch.setattr(
        manager,
        "load_config",
        lambda: {
            "team_roster": manager.DEFAULT_EXPERTS,
            "default_single_expert": "PM",
            "reasoning_summary_allowed": True,
            "agent_timeout_seconds": 5,
        },
    )
    await manager.run_pipeline_worker(
        "direct",
        "hello",
        None,
        queue,
        broadcast,
        asyncio.Event(),
        response_mode="single",
        reasoning_visible=True,
    )
    events = []
    while True:
        event = await queue.get()
        if event is None:
            break
        events.append(event)
    summaries = [event.get("content") for event in events if event["type"] == "reasoning_delta"]
    assert summaries == ["This is a single-model task; PM will answer directly."]
    assert [event.get("content") for event in events if event["type"] == "answer_delta"] == ["hello"]
    assert any(event["type"] == "expert_started" for event in broadcasts)


async def test_pipeline_honors_pre_cancel(monkeypatch) -> None:
    queue = asyncio.Queue()
    broadcasts = []
    cancel = asyncio.Event()
    cancel.set()

    async def fake_append(path, record):
        return None

    async def broadcast(message):
        broadcasts.append(message)

    monkeypatch.setattr(manager, "_append_jsonl", fake_append)
    monkeypatch.setattr(manager, "load_config", lambda: {"team_roster": manager.DEFAULT_EXPERTS, "max_steps": 2})
    await manager.run_pipeline_worker("cancelled", "hello", None, queue, broadcast, cancel)
    assert any(message["type"] == "final" for message in broadcasts)


def test_validate_executor_requires_tools() -> None:
    decision = ManagerDecision(next_agent="EXECUTOR")
    try:
        manager._validate_experts(decision, manager.DEFAULT_EXPERTS, None)
    except ValueError as error:
        assert "client-provided tools" in str(error)
    else:
        raise AssertionError("Expected validation error")
