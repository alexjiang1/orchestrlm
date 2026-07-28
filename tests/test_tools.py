from nexus.tools import PROJECT_ROOT, execute_read_tool, execute_tool_calls


def test_read_tool_blocks_paths_outside_workspace() -> None:
    result = execute_read_tool("read_file", {"path": "/etc/passwd"})
    assert "outside" in result


def test_read_tool_blocks_config_secret() -> None:
    result = execute_read_tool("read_file", {"path": str(PROJECT_ROOT / "nexus_config.json")})
    assert "protected" in result


def test_search_code_returns_bounded_results() -> None:
    result = execute_read_tool("search_code", {"path": "nexus", "query": "def "})
    assert "router.py" in result or "server.py" in result
    assert len(result.splitlines()) <= 50


def test_execute_tool_calls_reports_invalid_json() -> None:
    calls = [{"id": "1", "function": {"name": "read_file", "arguments": "{"}}]
    result = execute_tool_calls(calls)
    assert "Invalid tool arguments" in result[0]["content"]
