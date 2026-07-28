"""Manager decision parsing and validation."""

from __future__ import annotations

import json
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class ManagerDecision(BaseModel):
    model_config = ConfigDict(extra="ignore")

    action_type: Literal["DIRECT", "SINGLE", "SWARM"] = "SINGLE"
    next_agent: str = "FINISH"
    swarm_generators: list[str] = Field(default_factory=list, max_length=8)
    swarm_reviewer: str = ""
    thought: str = Field(default="", max_length=20_000)
    payload: str = Field(default="", max_length=200_000)
    spokesperson_update: str = Field(default="", max_length=20_000)

    @model_validator(mode="after")
    def validate_mode_fields(self) -> ManagerDecision:
        if self.action_type == "DIRECT" and self.next_agent in {"", "FINISH", "MANAGER"}:
            raise ValueError("DIRECT requires one non-Manager expert")
        if self.action_type == "SWARM":
            if not self.swarm_generators or not self.swarm_reviewer:
                raise ValueError("SWARM requires generators and a reviewer")
            if self.swarm_reviewer in self.swarm_generators:
                raise ValueError("SWARM reviewer must not also be a generator")
        return self


def parse_fuzzy_json(text: str) -> dict:
    """Extract the first valid JSON object without greedy brace matching."""
    if not isinstance(text, str) or not text.strip():
        raise ValueError("Empty or non-string input provided for JSON parsing")

    cleaned = re.sub(r"```(?:json)?\s*", "", text, flags=re.IGNORECASE).strip()
    decoder = json.JSONDecoder()
    try:
        value = decoder.decode(cleaned)
        if not isinstance(value, dict):
            raise ValueError("Manager response must be a JSON object")
        return value
    except json.JSONDecodeError:
        pass

    for index, character in enumerate(cleaned):
        if character != "{":
            continue
        try:
            value, _ = decoder.raw_decode(cleaned[index:])
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            return value
    raise ValueError(f"Could not locate valid JSON in response: {text[:150]}...")


def parse_manager_decision(text: str) -> ManagerDecision:
    return ManagerDecision.model_validate(parse_fuzzy_json(text))


def build_manager_system_prompt(lang_instruction: str, expert_ids: list[str] | None = None) -> str:
    available = ", ".join(expert_ids or [])
    return f"""你是 OrchestrLM 的全局门控中枢，只负责判断任务状态和选择下一步。

规则：
1. 语言：{lang_instruction}。
2. 可用专家：{available}。不得输出不存在的专家标识。
3. 普通问答、身份之外的闲聊、解释和通用写作优先使用 DIRECT 并选择 GENERAL；不要把普通问答交给 CODER、EXECUTOR 或专业审查角色。
4. 只有用户明确要求编写、修改或分析代码时，才可选择 CODER；只有客户端提供写入工具时才能调度 EXECUTOR。
5. 一个专家即可直接回答时使用 DIRECT；需要串行专家协作时使用 SINGLE；需要独立候选方案和审查时才使用 SWARM。
6. DIRECT 必须指定一个非 MANAGER、非 FINISH 专家；payload 是该专家收到的完整任务。
7. 已能回答用户时，使用 next_agent="FINISH"，并把最终答案放入 payload。
8. 不得在 thought 或 spokesperson_update 中暴露秘密、密钥或隐私数据。

只输出一个 JSON 对象：
{{
  "action_type": "DIRECT"、"SINGLE" 或 "SWARM",
  "next_agent": "专家标识或 FINISH",
  "swarm_generators": ["ARCHITECT", "CODER"],
  "swarm_reviewer": "REVIEWER",
  "thought": "简短路由依据",
  "payload": "下一位专家的具体任务，或最终回复",
  "spokesperson_update": "面向用户的简短进度"
}}
"""
