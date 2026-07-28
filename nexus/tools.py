"""Sandboxed read-only tools available to internal experts."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
MAX_FILE_CHARS = 20_000
MAX_RESULTS = 50
ALLOWED_SUFFIXES = {".py", ".js", ".ts", ".tsx", ".html", ".css", ".md", ".json", ".toml", ".yaml", ".yml"}
DENIED_NAMES = {".env", "nexus_config.json"}
DENIED_PARTS = {".git", ".workbuddy", "__pycache__", "venv", ".venv", "node_modules"}


def _resolve_sandboxed(path_value: str | None) -> Path:
    if not path_value:
        raise ValueError("path is required")
    candidate = Path(path_value).expanduser()
    if not candidate.is_absolute():
        candidate = PROJECT_ROOT / candidate
    resolved = candidate.resolve()
    if resolved != PROJECT_ROOT and PROJECT_ROOT not in resolved.parents:
        raise PermissionError("path is outside the OrchestrLM workspace")
    if resolved.name in DENIED_NAMES or any(part in DENIED_PARTS for part in resolved.parts):
        raise PermissionError("path is protected")
    return resolved


def execute_read_tool(name: str, arguments: dict[str, Any]) -> str:
    try:
        if name == "read_file":
            path = _resolve_sandboxed(arguments.get("path"))
            if not path.is_file():
                return f"Error: File {path} not found."
            if path.suffix.lower() not in ALLOWED_SUFFIXES:
                return "Error: File type is not allowed."
            return path.read_text(encoding="utf-8", errors="replace")[:MAX_FILE_CHARS]

        if name == "list_directory":
            path = _resolve_sandboxed(arguments.get("path", "."))
            if not path.is_dir():
                return f"Error: Directory {path} not found."
            items = [item.name for item in path.iterdir() if item.name not in DENIED_NAMES and item.name not in DENIED_PARTS]
            return "\n".join(sorted(items)[:200])

        if name == "search_code":
            query = str(arguments.get("query", ""))
            if not query or len(query) > 500:
                return "Error: query must contain 1-500 characters."
            path = _resolve_sandboxed(arguments.get("path", "."))
            if not path.is_dir():
                return f"Error: Directory {path} not found."
            results: list[str] = []
            for root, directories, files in os.walk(path):
                directories[:] = [item for item in directories if item not in DENIED_PARTS]
                for filename in files:
                    file_path = Path(root) / filename
                    if filename in DENIED_NAMES or file_path.suffix.lower() not in ALLOWED_SUFFIXES:
                        continue
                    try:
                        for line_number, line in enumerate(file_path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                            if query in line:
                                relative = file_path.relative_to(PROJECT_ROOT)
                                results.append(f"{relative}:{line_number}:{line.strip()[:500]}")
                                if len(results) >= MAX_RESULTS:
                                    return "\n".join(results)
                    except OSError:
                        continue
            return "\n".join(results) if results else "No matches found."

        return f"Error: Unknown tool {name}"
    except (OSError, PermissionError, ValueError) as error:
        return f"Error executing {name}: {error}"


def execute_tool_calls(tool_calls: list[dict[str, Any]]) -> list[dict[str, str]]:
    """Execute validated internal read-only calls and return tool messages."""
    results: list[dict[str, str]] = []
    for tool_call in tool_calls:
        function = tool_call.get("function", {})
        name = function.get("name", "")
        try:
            arguments = json.loads(function.get("arguments") or "{}")
        except json.JSONDecodeError as error:
            output = f"Error: Invalid tool arguments: {error}"
        else:
            output = execute_read_tool(name, arguments)
        results.append({"tool_call_id": tool_call.get("id", ""), "name": name, "content": output})
    return results


READ_ONLY_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "Read a UTF-8 text file inside the OrchestrLM workspace. Secrets and internal metadata are blocked.",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_directory",
            "description": "List one directory inside the OrchestrLM workspace.",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string", "default": "."}},
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_code",
            "description": "Search supported text/code files inside the OrchestrLM workspace.",
            "parameters": {
                "type": "object",
                "properties": {"query": {"type": "string"}, "path": {"type": "string", "default": "."}},
                "required": ["query"],
                "additionalProperties": False,
            },
        },
    },
]
