"""
主对话 Agent - 小桃子
使用 LangGraph 标准实现
"""

from .base_agent import BaseAgent


class MainAgent(BaseAgent):
    """
    主对话 Agent - 小桃子
    
    面向55岁及以上中老年群体的智能助手
    回答口语化、亲切、有耐心
    
    使用 LangGraph create_react_agent 标准实现
    """
    
    agent_type = "main"
    
    def __init__(self, temperature: float = 0.7, verbose: bool = False):
        super().__init__(temperature=temperature, verbose=verbose)
