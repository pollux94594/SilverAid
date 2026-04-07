"""
LangChain 工具层
将 MCP 工具封装为 LangChain StructuredTool (Skill)
"""

from .mcp_tools import (
    get_skill_registry,
    get_mcp_tools,
    get_tools_by_agent,
    get_all_tools,
    AgentType,
    # 高德地图MCP工具
    geo_skill,
    regeocode_skill,
    text_search_skill,
    around_search_skill,
    driving_route_skill,
    walking_route_skill,
    transit_route_skill,
    bicycling_route_skill,
    navi_skill,
    take_taxi_skill,
    ip_location_skill,
    search_detail_skill,
    # 快递工具
    express_skill,
    express_company_skill,
    express_identify_skill,
    # 12306火车票
    train_current_date_skill,
    train_station_code_skill,
    train_search_skill,
    train_interline_skill,
    train_route_skill,
    # 政策查询工具
    policy_search_skill,
    policy_fulltext_skill,
    # 其他工具
    weather_skill,
    websearch_skill,
    bazi_skill,
    anti_fraud_skill,
)

__all__ = [
    "get_skill_registry",
    "get_mcp_tools",
    "get_tools_by_agent",
    "get_all_tools",
    "AgentType",
    # 高德地图MCP工具
    "geo_skill",
    "regeocode_skill",
    "text_search_skill",
    "around_search_skill",
    "driving_route_skill",
    "walking_route_skill",
    "transit_route_skill",
    "bicycling_route_skill",
    "navi_skill",
    "take_taxi_skill",
    "ip_location_skill",
    "search_detail_skill",
    # 快递工具
    "express_skill",
    "express_company_skill",
    "express_identify_skill",
    # 12306火车票
    "train_current_date_skill",
    "train_station_code_skill",
    "train_search_skill",
    "train_interline_skill",
    "train_route_skill",
    # 政策查询工具
    "policy_search_skill",
    "policy_fulltext_skill",
    # 其他工具
    "weather_skill",
    "websearch_skill",
    "bazi_skill",
    "anti_fraud_skill",
]
