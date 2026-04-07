"""
情感陪伴 Agent - 小贴心
使用 LangGraph 标准实现
"""

from .base_agent import BaseAgent


class EmotionAgent(BaseAgent):
    """
    情感陪伴 Agent - 小贴心
    
    面向55岁及以上中老年群体的情感陪伴助手
    温柔、善解人意、有同理心
    倾听为主，共情陪伴，不评判
    
    使用 LangGraph create_react_agent 标准实现
    """
    
    agent_type = "emotion"
    
    def __init__(self, temperature: float = 0.8, verbose: bool = False):
        """
        情感Agent使用较高温度，保持温暖、共情的风格
        不需要工具调用
        """
        super().__init__(temperature=temperature, verbose=verbose)
        # 情感Agent不需要工具，清空工具列表
        # 注：当前实现中，LangGraph create_react_agent 在 tools=[] 时会直接回答
        # 但为了让 Agent 仍能联网搜索，我们保留 websearch_tool
        pass
