import pytest
from pydantic import ValidationError

from nexus.router import ManagerDecision, parse_fuzzy_json, parse_manager_decision


def test_parse_fuzzy_json_uses_first_valid_object() -> None:
    assert parse_fuzzy_json('prefix {"a": 1} suffix {"b": 2}') == {"a": 1}


def test_parse_fuzzy_json_handles_markdown() -> None:
    assert parse_fuzzy_json('```json\n{"action_type":"SINGLE"}\n```')["action_type"] == "SINGLE"


def test_parse_manager_decision_rejects_incomplete_swarm() -> None:
    with pytest.raises(ValidationError):
        parse_manager_decision('{"action_type":"SWARM","swarm_generators":[]}')


def test_decision_defaults_are_safe() -> None:
    decision = ManagerDecision()
    assert decision.action_type == "SINGLE"
    assert decision.next_agent == "FINISH"


def test_direct_requires_one_real_expert() -> None:
    with pytest.raises(ValidationError):
        ManagerDecision(action_type="DIRECT", next_agent="FINISH")
    decision = ManagerDecision(action_type="DIRECT", next_agent="PM", payload="answer")
    assert decision.next_agent == "PM"
