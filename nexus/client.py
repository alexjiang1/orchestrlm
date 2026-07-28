"""Provider-neutral expert client with bounded tool execution."""

from __future__ import annotations

import inspect
import json
import uuid
from collections.abc import Awaitable, Callable
from typing import Any

import httpx

from nexus.config import DEFAULT_EXPERTS, load_config, save_config
from nexus.tools import execute_tool_calls

TokenCallback = Callable[[str], Awaitable[None] | None]
ReasoningCallback = Callable[[str], Awaitable[None] | None]


async def _emit(callback: TokenCallback | ReasoningCallback | None, token: str) -> None:
    if not callback or not token:
        return
    result = callback(token)
    if inspect.isawaitable(result):
        await result


def _merge_stream_tool_calls(accumulator: list[dict[str, Any]], deltas: list[dict[str, Any]]) -> None:
    for delta in deltas:
        index = int(delta.get("index", 0))
        while len(accumulator) <= index:
            accumulator.append(
                {
                    "id": f"call_{uuid.uuid4().hex}",
                    "type": "function",
                    "function": {"name": "", "arguments": ""},
                }
            )
        current = accumulator[index]
        if delta.get("id"):
            current["id"] = delta["id"]
        function_delta = delta.get("function") or {}
        current["function"]["name"] += function_delta.get("name", "")
        current["function"]["arguments"] += function_delta.get("arguments", "")


async def _cloud_request(
    client: httpx.AsyncClient,
    url: str,
    headers: dict[str, str],
    payload: dict[str, Any],
    on_token: TokenCallback | None,
    on_reasoning: ReasoningCallback | None = None,
) -> dict[str, Any]:
    if not on_token and not on_reasoning:
        response = await client.post(url, headers=headers, json=payload)
        response.raise_for_status()
        data = response.json()
        choices = data.get("choices") or []
        if not choices or not isinstance(choices[0].get("message"), dict):
            raise ValueError("Provider returned no assistant message")
        return dict(choices[0]["message"])

    payload = {**payload, "stream": True}
    content = ""
    tool_calls: list[dict[str, Any]] = []
    async with client.stream("POST", url, headers=headers, json=payload) as response:
        response.raise_for_status()
        async for line in response.aiter_lines():
            if not line.startswith("data:"):
                continue
            data_text = line[5:].strip()
            if data_text == "[DONE]":
                break
            try:
                chunk = json.loads(data_text)
            except json.JSONDecodeError:
                continue
            choices = chunk.get("choices") or []
            if not choices:
                continue
            delta = choices[0].get("delta") or {}
            reasoning = delta.get("reasoning_content") or delta.get("reasoning") or ""
            if reasoning:
                await _emit(on_reasoning, str(reasoning))
            token = delta.get("content") or ""
            if token:
                content += token
                await _emit(on_token, token)
            _merge_stream_tool_calls(tool_calls, delta.get("tool_calls") or [])
    return {"role": "assistant", "content": content or None, "tool_calls": tool_calls or None}


async def _invoke_cloud(
    model_name: str,
    base_url: str,
    api_key: str,
    messages: list[dict[str, Any]],
    json_format: bool,
    tools: list[dict[str, Any]] | None,
    on_token: TokenCallback | None,
    on_reasoning: ReasoningCallback | None,
    reasoning_enabled: bool,
    reasoning_effort: str,
    timeout: float,
    max_tool_rounds: int,
    execute_tools_locally: bool,
) -> Any:
    if not base_url:
        return "ERROR: Cloud base URL is not configured."
    payload: dict[str, Any] = {"model": model_name, "messages": messages}
    if reasoning_enabled:
        payload["reasoning_effort"] = reasoning_effort
    if json_format:
        payload["response_format"] = {"type": "json_object"}
    if tools:
        payload["tools"] = tools
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    try:
        async with httpx.AsyncClient(timeout=timeout, trust_env=False) as client:
            for round_number in range(max_tool_rounds + 1):
                message = await _cloud_request(
                    client,
                    f"{base_url.rstrip('/')}/chat/completions",
                    headers,
                    payload,
                    on_token,
                    on_reasoning,
                )
                tool_calls = message.get("tool_calls") or []
                if not tool_calls:
                    return message.get("content") or ""
                if not tools or not execute_tools_locally:
                    return {"tool_calls_payload": tool_calls}
                if round_number >= max_tool_rounds:
                    return "ERROR: Internal tool round limit exceeded."
                payload["messages"].append(message)
                for result in execute_tool_calls(tool_calls):
                    payload["messages"].append(
                        {
                            "role": "tool",
                            "tool_call_id": result["tool_call_id"],
                            "name": result["name"],
                            "content": result["content"],
                        }
                    )
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as error:
        return f"ERROR: Cloud API call failed - {error}"


async def _invoke_ollama(
    model_name: str,
    base_url: str,
    messages: list[dict[str, Any]],
    json_format: bool,
    tools: list[dict[str, Any]] | None,
    on_token: TokenCallback | None,
    on_reasoning: ReasoningCallback | None,
    reasoning_enabled: bool,
    reasoning_effort: str,
    timeout: float,
    max_tool_rounds: int,
    execute_tools_locally: bool,
) -> Any:
    payload: dict[str, Any] = {
        "model": model_name,
        "messages": messages,
        "stream": bool((on_token or on_reasoning) and not tools),
        "think": reasoning_enabled,
    }
    if json_format:
        payload["format"] = "json"
    if tools:
        payload["tools"] = tools
    try:
        async with httpx.AsyncClient(timeout=timeout, trust_env=False) as client:
            url = f"{base_url.rstrip('/')}/api/chat"
            if (on_token or on_reasoning) and not tools:
                accumulated = ""
                async with client.stream("POST", url, json=payload) as response:
                    response.raise_for_status()
                    async for line in response.aiter_lines():
                        if not line:
                            continue
                        try:
                            chunk = json.loads(line)
                        except json.JSONDecodeError:
                            continue
                        message = chunk.get("message") or {}
                        reasoning = message.get("thinking") or message.get("reasoning_content") or ""
                        await _emit(on_reasoning, str(reasoning))
                        token = message.get("content", "")
                        accumulated += token
                        await _emit(on_token, token)
                return accumulated

            for round_number in range(max_tool_rounds + 1):
                response = await client.post(url, json=payload)
                response.raise_for_status()
                message = response.json().get("message") or {}
                tool_calls = message.get("tool_calls") or []
                if not tool_calls:
                    return str(message.get("content", ""))
                normalized_calls = []
                for call in tool_calls:
                    function = call.get("function") or {}
                    arguments = function.get("arguments", {})
                    normalized_calls.append(
                        {
                            "id": call.get("id") or f"call_{uuid.uuid4().hex}",
                            "type": "function",
                            "function": {
                                "name": function.get("name", ""),
                                "arguments": arguments if isinstance(arguments, str) else json.dumps(arguments),
                            },
                        }
                    )
                if not execute_tools_locally:
                    return {"tool_calls_payload": normalized_calls}
                if not tools or round_number >= max_tool_rounds:
                    return "ERROR: Internal tool round limit exceeded."
                payload["messages"].append({**message, "role": "assistant", "tool_calls": normalized_calls})
                for result in execute_tool_calls(normalized_calls):
                    payload["messages"].append(
                        {
                            "role": "tool",
                            "tool_call_id": result["tool_call_id"],
                            "name": result["name"],
                            "content": result["content"],
                        }
                    )
            return "ERROR: Internal tool round limit exceeded."
    except (httpx.HTTPError, ValueError, TypeError) as error:
        return f"ERROR: Local Ollama call failed - {error}"


async def invoke_agent(
    expert_id: str,
    prompt: str,
    sys_prompt: str,
    json_format: bool = False,
    ws: Any = None,
    tools: list[dict[str, Any]] | None = None,
    on_token: TokenCallback | None = None,
    on_reasoning: ReasoningCallback | None = None,
    reasoning_enabled: bool | None = None,
    reasoning_effort: str | None = None,
) -> Any:
    del ws  # Kept for backward-compatible callers.
    config = load_config()
    agent = config.get("team_roster", {}).get(expert_id)
    if not agent:
        return f"ERROR: Expert [{expert_id}] not found in registry."

    messages: list[dict[str, Any]] = [
        {"role": "system", "content": sys_prompt},
        {"role": "user", "content": prompt},
    ]
    timeout = float(config.get("agent_timeout_seconds", 300))
    effective_reasoning = agent.get("reasoning_enabled", True) if reasoning_enabled is None else reasoning_enabled
    effective_effort = reasoning_effort or agent.get("reasoning_effort", "medium")
    if agent.get("provider") == "cloud":
        return await _invoke_cloud(
            model_name=agent.get("model_name", ""),
            base_url=agent.get("custom_base_url") or config.get("cloud_base_url", ""),
            api_key=agent.get("custom_api_key") or config.get("cloud_api_key", ""),
            messages=messages,
            json_format=json_format,
            tools=tools,
            on_token=on_token,
            on_reasoning=on_reasoning,
            reasoning_enabled=effective_reasoning,
            reasoning_effort=effective_effort,
            timeout=timeout,
            max_tool_rounds=int(config.get("max_tool_rounds", 3)),
            execute_tools_locally=expert_id != "EXECUTOR",
        )
    return await _invoke_ollama(
        model_name=agent.get("model_name", ""),
        base_url=config.get("local_base_url", "http://127.0.0.1:11434"),
        messages=messages,
        json_format=json_format,
        tools=tools,
        on_token=on_token,
        on_reasoning=on_reasoning,
        reasoning_enabled=effective_reasoning,
        reasoning_effort=effective_effort,
        timeout=timeout,
        max_tool_rounds=int(config.get("max_tool_rounds", 3)),
        execute_tools_locally=expert_id != "EXECUTOR",
    )


__all__ = ["DEFAULT_EXPERTS", "invoke_agent", "load_config", "save_config"]
