"""
Flight Info Tools - 航班信息查询工具

提供根据航班号查询具体航班信息的功能
注意：此工具需要连接真实API数据源，目前暂无实现
"""

from typing import Dict, Any
import logging
import re

logger = logging.getLogger(__name__)


def getFlightInfo(flight_number: str) -> Dict[str, Any]:
    """
    根据航班号查询航班详细信息

    Args:
        flight_number: 航班号 (如: CA1234, MU5678)

    Returns:
        包含航班详细信息的字典
    """
    logger.info(f"开始查询航班信息: {flight_number}")

    try:
        if not flight_number:
            logger.warning("航班号为空")
            return {
                "status": "error",
                "message": "航班号不能为空",
                "error_code": "EMPTY_FLIGHT_NUMBER",
            }

        flight_number = flight_number.strip().upper()

        if not re.match(r"^[A-Z0-9]{2,3}\d{3,4}$", flight_number):
            logger.warning(f"航班号格式不正确: {flight_number}")
            return {
                "status": "error",
                "message": f"航班号格式不正确: {flight_number}。正确格式示例: CA1234, MU5678",
                "error_code": "INVALID_FLIGHT_NUMBER_FORMAT",
            }

        logger.warning(f"航班详情查询功能暂未实现真实数据源: {flight_number}")
        return {
            "status": "error",
            "message": f"航班号 {flight_number} 的详细信息查询暂未开放",
            "error_code": "NOT_IMPLEMENTED",
            "suggestion": "请使用 flight_search_tool 搜索航班，或使用 flight_status_tool 查询实时状态",
        }

    except Exception as e:
        logger.error(f"查询航班信息失败: {str(e)}", exc_info=True)
        return {
            "status": "error",
            "message": f"查询航班信息失败: {str(e)}",
            "error_code": "QUERY_FAILED",
        }
