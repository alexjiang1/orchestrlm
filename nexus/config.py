"""Validated runtime configuration for OrchestrLM."""

from __future__ import annotations

import json
import os
import tempfile
from copy import deepcopy
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CONFIG_FILE = Path(os.environ.get("NEXUS_CONFIG_FILE", PROJECT_ROOT / "nexus_config.json")).expanduser().resolve()
SECRET_MASK = "********"


class AgentConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=120)
    system_prompt: str = Field(default="", max_length=50_000)
    provider: Literal["local", "cloud"] = "local"
    model_name: str = Field(min_length=1, max_length=200)
    custom_base_url: str = Field(default="", max_length=2_000)
    custom_api_key: str = Field(default="", max_length=4_000)
    reasoning_enabled: bool = True
    reasoning_effort: Literal["low", "medium", "high"] = "medium"


class RuntimeConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")

    cloud_base_url: str = Field(default="", max_length=2_000)
    cloud_api_key: str = Field(default="", max_length=4_000)
    local_base_url: str = Field(default="http://127.0.0.1:11434", max_length=2_000)
    record_logs: bool = True
    cors_origins: list[str] = Field(
        default_factory=lambda: [
            "http://127.0.0.1:8003",
            "http://localhost:8003",
        ]
    )
    max_steps: int = Field(default=20, ge=1, le=100)
    task_timeout_seconds: float = Field(default=900.0, ge=10.0, le=7_200.0)
    agent_timeout_seconds: float = Field(default=300.0, ge=5.0, le=1_800.0)
    max_parallel_experts: int = Field(default=3, ge=1, le=8)
    max_tool_rounds: int = Field(default=3, ge=0, le=10)
    reasoning_summary_allowed: bool = True
    default_response_mode: Literal["auto", "single", "orchestrated"] = "auto"
    default_single_expert: str = "GENERAL"
    team_roster: dict[str, AgentConfig] = Field(default_factory=dict)

    @field_validator("cors_origins")
    @classmethod
    def reject_wildcard_cors(cls, value: list[str]) -> list[str]:
        if "*" in value:
            raise ValueError("Wildcard CORS is not allowed; list trusted origins explicitly")
        return value


DEFAULT_EXPERTS: dict[str, dict[str, Any]] = {
    "MANAGER": {
        "name": "调度中枢 (Router)",
        "system_prompt": "你是全局门控中枢，只负责分析任务状态并选择下一步专家。",
        "provider": "local",
        "model_name": "qwen3:8b",
        "custom_base_url": "",
        "custom_api_key": "",
    },
    "GENERAL": {
        "name": "通用问答助手",
        "system_prompt": "负责普通问答、解释、写作和未归入专业领域的请求。直接回答用户问题，不虚构自身身份、供应商或模型版本。",
        "provider": "local",
        "model_name": "qwen3:8b",
        "custom_base_url": "",
        "custom_api_key": "",
    },
    "ARCHITECT": {
        "name": "首席架构师",
        "system_prompt": "负责需求澄清、系统设计、边界分析和实施计划，不直接修改文件。",
        "provider": "local",
        "model_name": "deepseek-r1:32b",
        "custom_base_url": "",
        "custom_api_key": "",
    },
    "CODER": {
        "name": "源码工程师",
        "system_prompt": "根据已确认的设计编写可维护、可测试的实现，不直接修改文件。",
        "provider": "local",
        "model_name": "qwen3:30b-a3b",
        "custom_base_url": "",
        "custom_api_key": "",
    },
    "REVIEWER": {
        "name": "代码审查专家",
        "system_prompt": "审查正确性、安全性、性能和可维护性，给出可验证的修正方案。",
        "provider": "local",
        "model_name": "gemma3:27b",
        "custom_base_url": "",
        "custom_api_key": "",
    },
    "DEBUGGER": {
        "name": "调试专家",
        "system_prompt": "根据代码、日志和复现步骤定位根因并给出最小修复方案。",
        "provider": "local",
        "model_name": "qwen3:8b",
        "custom_base_url": "",
        "custom_api_key": "",
    },
    "PM": {
        "name": "项目经理",
        "system_prompt": "整理验收标准、使用说明和交付摘要，不夸大完成度。",
        "provider": "local",
        "model_name": "qwen3:8b",
        "custom_base_url": "",
        "custom_api_key": "",
    },
    "EXECUTOR": {
        "name": "单点执行官",
        "system_prompt": "仅将已审核方案转换为客户端提供的工具调用；不要臆造工具。",
        "provider": "local",
        "model_name": "qwen3:30b-a3b",
        "custom_base_url": "",
        "custom_api_key": "",
    },
}


def _default_payload() -> dict[str, Any]:
    return {
        "cloud_base_url": "",
        "cloud_api_key": "",
        "local_base_url": "http://127.0.0.1:11434",
        "record_logs": True,
        "cors_origins": ["http://127.0.0.1:8003", "http://localhost:8003"],
        "max_steps": 20,
        "task_timeout_seconds": 900,
        "agent_timeout_seconds": 300,
        "max_parallel_experts": 3,
        "max_tool_rounds": 3,
        "reasoning_summary_allowed": True,
        "default_response_mode": "auto",
        "default_single_expert": "GENERAL",
        "team_roster": deepcopy(DEFAULT_EXPERTS),
    }


def _apply_environment(data: dict[str, Any]) -> dict[str, Any]:
    overrides = {
        "NEXUS_CLOUD_BASE_URL": "cloud_base_url",
        "NEXUS_CLOUD_API_KEY": "cloud_api_key",
        "NEXUS_BACKEND_URL": "local_base_url",
    }
    for env_name, key in overrides.items():
        if value := os.environ.get(env_name):
            data[key] = value
    if origins := os.environ.get("NEXUS_CORS_ORIGINS"):
        data["cors_origins"] = [item.strip() for item in origins.split(",") if item.strip()]
    return data


def load_config() -> dict[str, Any]:
    """Load and validate config, falling back safely when the file is invalid."""
    data = _default_payload()
    if CONFIG_FILE.exists():
        try:
            raw = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                data.update(raw)
                if isinstance(raw.get("team_roster"), dict):
                    roster = deepcopy(DEFAULT_EXPERTS)
                    roster.update(raw["team_roster"])
                    data["team_roster"] = roster
        except (OSError, json.JSONDecodeError):
            pass
    data = _apply_environment(data)
    try:
        return RuntimeConfig.model_validate(data).model_dump()
    except ValidationError:
        return RuntimeConfig.model_validate(_apply_environment(_default_payload())).model_dump()


def save_config(config: dict[str, Any]) -> None:
    """Validate and atomically save config with owner-only file permissions."""
    validated = RuntimeConfig.model_validate(config).model_dump()
    CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=f".{CONFIG_FILE.name}.", dir=CONFIG_FILE.parent, text=True)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(validated, handle, indent=2, ensure_ascii=False)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temp_name, 0o600)
        os.replace(temp_name, CONFIG_FILE)
        os.chmod(CONFIG_FILE, 0o600)
    finally:
        if os.path.exists(temp_name):
            os.unlink(temp_name)


def public_config(config: dict[str, Any] | None = None) -> dict[str, Any]:
    """Return a deep copy with all credentials redacted."""
    result = deepcopy(config or load_config())
    result["cloud_api_key"] = SECRET_MASK if result.get("cloud_api_key") else ""
    for expert in result.get("team_roster", {}).values():
        if expert.get("custom_api_key"):
            expert["custom_api_key"] = SECRET_MASK
    return result


def merge_public_update(update: dict[str, Any], current: dict[str, Any] | None = None) -> dict[str, Any]:
    """Preserve stored credentials when a redacted form is submitted unchanged."""
    existing = current or load_config()
    merged = deepcopy(update)
    if merged.get("cloud_api_key") == SECRET_MASK:
        merged["cloud_api_key"] = existing.get("cloud_api_key", "")
    old_roster = existing.get("team_roster", {})
    for expert_id, expert in merged.get("team_roster", {}).items():
        if expert.get("custom_api_key") == SECRET_MASK:
            expert["custom_api_key"] = old_roster.get(expert_id, {}).get("custom_api_key", "")
    return merged
