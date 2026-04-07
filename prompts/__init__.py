"""
Prompt 模板层
"""

from typing import Dict

from .main_prompt import MAIN_PROMPT
from .anti_fraud_prompt import ANTI_FRAUD_PROMPT
from .emotion_prompt import EMOTION_PROMPT

AGENT_PROMPTS: Dict[str, str] = {
    "main": MAIN_PROMPT,
    "anti_fraud": ANTI_FRAUD_PROMPT,
    "emotion": EMOTION_PROMPT,
}


def get_prompt_template(agent_type: str) -> str:
    """获取指定 Agent 类型的 Prompt 模板"""
    return AGENT_PROMPTS.get(agent_type, MAIN_PROMPT)


__all__ = [
    "MAIN_PROMPT",
    "ANTI_FRAUD_PROMPT",
    "EMOTION_PROMPT",
    "AGENT_PROMPTS",
    "get_prompt_template",
]
