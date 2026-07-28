from copy import deepcopy

from nexus.config import DEFAULT_EXPERTS, SECRET_MASK, merge_public_update, public_config


def sample_config() -> dict:
    return {
        "cloud_base_url": "https://example.test/v1",
        "cloud_api_key": "secret-global",
        "local_base_url": "http://127.0.0.1:11434",
        "record_logs": True,
        "cors_origins": ["http://127.0.0.1:8003"],
        "max_steps": 20,
        "task_timeout_seconds": 900,
        "agent_timeout_seconds": 300,
        "max_parallel_experts": 3,
        "max_tool_rounds": 3,
        "team_roster": {
            "MANAGER": {
                "name": "Manager",
                "system_prompt": "route",
                "provider": "cloud",
                "model_name": "manager",
                "custom_base_url": "",
                "custom_api_key": "secret-agent",
            }
        },
    }


def test_public_config_redacts_all_keys() -> None:
    public = public_config(sample_config())
    assert public["cloud_api_key"] == SECRET_MASK
    assert public["team_roster"]["MANAGER"]["custom_api_key"] == SECRET_MASK


def test_default_roster_has_general_expert() -> None:
    assert DEFAULT_EXPERTS["GENERAL"]["name"] == "通用问答助手"
    assert "不虚构" in DEFAULT_EXPERTS["GENERAL"]["system_prompt"]


def test_redacted_update_preserves_existing_keys() -> None:
    current = sample_config()
    update = deepcopy(public_config(current))
    merged = merge_public_update(update, current)
    assert merged["cloud_api_key"] == "secret-global"
    assert merged["team_roster"]["MANAGER"]["custom_api_key"] == "secret-agent"
