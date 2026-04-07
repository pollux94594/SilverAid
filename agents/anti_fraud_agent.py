"""
反诈 Agent - 小灵通
使用 LangGraph 标准实现
"""

from .base_agent import BaseAgent


class AntiFraudAgent(BaseAgent):
    """
    反诈 Agent - 小灵通
    
    面向55岁及以上中老年群体的反诈专家助手
    专业、警惕、敏锐，快速识别诈骗套路
    
    使用 LangGraph create_react_agent 标准实现
    """
    
    agent_type = "anti_fraud"
    
    def __init__(self, temperature: float = 0.5, verbose: bool = False):
        """
        反诈Agent使用较低温度，保持专业判断
        """
        super().__init__(temperature=temperature, verbose=verbose)
