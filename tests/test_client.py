import json

import httpx

from nexus import client as agent_client


async def test_cloud_request_returns_message(monkeypatch) -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": "ok"}}]})

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport) as client:
        result = await agent_client._cloud_request(client, "https://example.test", {}, {"messages": []}, None)
    assert result["content"] == "ok"


async def test_invoke_cloud_executes_internal_read_tool(monkeypatch) -> None:
    calls = 0

    async def fake_request(client, url, headers, payload, on_token, on_reasoning):
        nonlocal calls
        calls += 1
        if calls == 1:
            return {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": "call-1",
                        "type": "function",
                        "function": {"name": "list_directory", "arguments": json.dumps({"path": "nexus"})},
                    }
                ],
            }
        assert payload["messages"][-1]["role"] == "tool"
        return {"role": "assistant", "content": "tool complete"}

    monkeypatch.setattr(agent_client, "_cloud_request", fake_request)
    result = await agent_client._invoke_cloud(
        "model",
        "https://example.test/v1",
        "",
        [{"role": "user", "content": "list"}],
        False,
        [{"type": "function"}],
        None,
        None,
        True,
        "medium",
        10,
        2,
        True,
    )
    assert result == "tool complete"
    assert calls == 2


async def test_invoke_cloud_delegates_external_tools(monkeypatch) -> None:
    async def fake_request(client, url, headers, payload, on_token, on_reasoning):
        return {
            "role": "assistant",
            "content": None,
            "tool_calls": [{"id": "call-1", "type": "function", "function": {"name": "write", "arguments": "{}"}}],
        }

    monkeypatch.setattr(agent_client, "_cloud_request", fake_request)
    result = await agent_client._invoke_cloud(
        "model",
        "https://example.test/v1",
        "key",
        [{"role": "user", "content": "write"}],
        False,
        [{"type": "function"}],
        None,
        None,
        True,
        "medium",
        10,
        2,
        False,
    )
    assert result["tool_calls_payload"][0]["function"]["name"] == "write"


async def test_invoke_agent_rejects_unknown_expert(monkeypatch) -> None:
    monkeypatch.setattr(agent_client, "load_config", lambda: {"team_roster": {}})
    assert (await agent_client.invoke_agent("MISSING", "p", "s")).startswith("ERROR:")
