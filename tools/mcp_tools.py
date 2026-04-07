"""
MCP 工具封装为 LangChain StructuredTool

LangChain 标准做法：
1. 使用 StructuredTool.from_function() 定义工具
2. 通过 description 让LLM自动选择
3. 通过 allowed_agents 元数据标记权限
4. Tool的func直接返回格式化后的字符串

Skill = Tool，直接由LLM选择和调用
"""

import logging
import sys
from pathlib import Path
from typing import Optional, List, Dict, Any, Set
from langchain_core.tools import BaseTool, StructuredTool
from pydantic import BaseModel, Field, ConfigDict

# 添加项目根目录到sys.path以导入utils模块
_project_root = Path(__file__).parent.parent
if str(_project_root) not in sys.path:
    sys.path.insert(0, str(_project_root))

from utils.encoding import fix_encoding

logger = logging.getLogger(__name__)

# ==================== Agent 定义 ====================


class AgentType:
    """Agent类型常量"""

    MAIN = "main"
    ANTI_FRAUD = "anti_fraud"
    EMOTION = "emotion"

    @classmethod
    def all(cls) -> Set[str]:
        return {cls.MAIN, cls.ANTI_FRAUD, cls.EMOTION}


# ==================== LangChain 标准 Skill 定义 ====================


def _call_mcp_tool(tool_name: str, arguments: Dict[str, Any]) -> str:
    """
    内部调用 MCP 工具

    Args:
        tool_name: 工具名称
        arguments: 工具参数

    Returns:
        工具返回结果（字符串格式）
    """
    try:
        from mcp_client import get_mcp_registry

        mcp = get_mcp_registry()
        result = mcp.call(tool_name, arguments)

        if result.success and result.result:
            formatted = _format_result(tool_name, result.result)
            # 检测12306返回的GBK编码乱码（通过Latin-1字符比例判断）
            fixed = fix_encoding(formatted)
            return fixed
        else:
            return f"工具调用失败: {result.error or '未知错误'}"
    except Exception as e:
        logger.error(f"MCP工具调用失败 [{tool_name}]: {e}")
        return f"工具调用出错: {str(e)}"


def _format_result(tool_name: str, result: Any) -> str:
    """
    格式化工具返回结果

    LangChain标准：Tool必须返回格式化的字符串
    由工具函数直接负责格式化，而不是由Skill处理
    """
    import json

    if isinstance(result, dict):
        # 处理嵌套JSON字符串（如MCP返回的content.text格式）
        content = result.get("content", [])
        if content and isinstance(content, list):
            for item in content:
                if isinstance(item, dict) and item.get("type") == "text":
                    text = item.get("text", "")
                    # 先修复GBK编码问题
                    fixed_text = fix_encoding(text)
                    # 尝试解析嵌套的JSON字符串
                    if fixed_text.startswith("{") or fixed_text.startswith("[{"):
                        try:
                            parsed = json.loads(fixed_text)
                            # 检查解析后的数据
                            if "pages" in parsed:
                                return _format_search({"pages": parsed["pages"]})
                            if "city" in parsed or "weather" in str(parsed).lower():
                                return _format_weather(parsed)
                            if (
                                "express" in str(parsed).lower()
                                or "delivery" in str(parsed).lower()
                            ):
                                return _format_express(parsed)
                            return json.dumps(parsed, ensure_ascii=False, indent=2)
                        except json.JSONDecodeError:
                            # 如果解析失败，尝试用原始text解析
                            if text.startswith("{") or text.startswith("[{"):
                                try:
                                    parsed = json.loads(text)
                                    return json.dumps(
                                        parsed, ensure_ascii=False, indent=2
                                    )
                                except Exception:
                                    pass
                            pass

        # 顶层字段检查
        if "pages" in result:
            return _format_search(result)
        if "weather" in str(result).lower() or "temperature" in str(result).lower():
            return _format_weather(result)
        if "express" in str(result).lower() or "delivery" in str(result).lower():
            return _format_express(result)

        # 直接返回结果，对字符串值进行编码修复
        # 检测是否包含乱码（12306服务返回GBK编码）
        fixed_result = _fix_dict_encoding(result)
        return json.dumps(fixed_result, ensure_ascii=False, indent=2)
    return str(result)


def _fix_dict_encoding(obj):
    """递归修复字典中所有字符串值的编码"""
    if isinstance(obj, dict):
        return {k: _fix_dict_encoding(v) for k, v in obj.items()}
    elif isinstance(obj, list):
        return [_fix_dict_encoding(item) for item in obj]
    elif isinstance(obj, str):
        return fix_encoding(obj)
    return obj


def _format_weather(data: Dict) -> str:
    """
    格式化天气结果 - LangChain标准

    MCP返回字段：
    - city: 城市名称
    - forecasts: 预报列表
    - date, week, dayweather/nightweather, daytemp/nighttemp, daywind/nightwind, daypower/nightpower
    """
    city = data.get("city", "未知城市").replace("市", "")
    forecasts = data.get("forecasts", [])

    if not forecasts:
        return f"☁️ {city}天气信息获取失败，请稍后再试"

    week_names = {
        "1": "周一",
        "2": "周二",
        "3": "周三",
        "4": "周四",
        "5": "周五",
        "6": "周六",
        "7": "周日",
    }

    lines = [f"☀️ 【{city}天气预报】"]

    for i, f in enumerate(forecasts):
        week = week_names.get(f.get("week", ""), f"周{f.get('week', '')}")
        date = f.get("date", "")
        today_mark = " (今天)" if i == 0 else ""

        lines.append(f"\n📅 {date} {week}{today_mark}")
        lines.append(f"🌞 白天: {f.get('dayweather', '')} {f.get('daytemp', '')}°C")
        lines.append(f"🌙 夜间: {f.get('nightweather', '')} {f.get('nighttemp', '')}°C")
        lines.append(f"💨 风力: {f.get('daywind', '')}{f.get('daypower', '')}级")

    # 温度建议
    if forecasts:
        first = forecasts[0]
        try:
            day_temp = int(first.get("daytemp", "20"))
            night_temp = int(first.get("nighttemp", "10"))
            temp_diff = day_temp - night_temp

            if day_temp >= 25:
                advice = "☀️ 温度较高，阳光充足，可以出门活动活动！记得多喝水哦~"
            elif day_temp >= 20:
                if temp_diff > 8:
                    advice = "🌤️ 温差较大，早晚记得加件外套哦~"
                else:
                    advice = "🌤️ 天气不错，适合外出散步~"
            elif day_temp >= 15:
                advice = "🌥️ 天气较凉，出门记得穿暖和点~"
            else:
                advice = "❄️ 温度较低，建议减少外出，注意保暖~"

            lines.append(f"\n💡 小桃子建议：{advice}")
        except (ValueError, TypeError):
            pass

    return "\n".join(lines)


def _format_express(data: Dict) -> str:
    """格式化快递结果"""
    traces = data.get("traces", [])
    if not traces:
        return "📦 未查询到物流信息，请确认单号是否正确"

    lines = ["📦 【快递物流信息】"]
    latest = traces[0]

    lines.append(f"\n🚚 当前状态：{latest.get('status', '运输中')}")
    if latest.get("location"):
        lines.append(f"📍 位置：{latest['location']}")
    if latest.get("time"):
        lines.append(f"🕐 时间：{latest['time']}")

    if len(traces) > 1:
        lines.append("\n📋 物流轨迹：")
        for i, trace in enumerate(traces[1:4], 1):
            lines.append(f"  {i}. {trace.get('time', '')} - {trace.get('status', '')}")

    return "\n".join(lines)


def _clean_snippet(text: str, max_length: int = 200) -> str:
    """清洗搜索结果片段"""
    import re
    import html

    if not text:
        return ""

    # 1. 解码HTML实体
    text = html.unescape(text)

    # 2. 移除标记
    text = re.sub(r"【[^】]*】\s*:?\s*", "", text)
    text = re.sub(r"【来源[^】]*】", "", text)
    text = re.sub(r"[问答答案][:：]?\s*", "", text)

    # 3. 移除HTML标签和URL
    text = re.sub(r"<[^>]+>", "", text)
    text = re.sub(r"https?://[^\s，,。]+", "", text)

    # 4. 清理空白
    text = re.sub(r"[ \t]+", " ", text)
    text = text.strip()

    # 5. 截断
    if len(text) > max_length:
        cutoff = text[:max_length]
        last_punct = max(cutoff.rfind("。"), cutoff.rfind("，"))
        if last_punct > max_length * 0.7:
            text = cutoff[: last_punct + 1]
        else:
            text = cutoff + "..."

    return text


def _format_search(data: Dict) -> str:
    """格式化搜索结果 - LangChain标准Markdown格式"""
    import json

    pages = data.get("pages", [])
    if not pages:
        return "🔍 未找到相关搜索结果"

    lines = ["## 搜索结果"]
    seen = set()
    count = 0

    for page in pages:
        if count >= 5:
            break

        title = page.get("title", "")
        snippet = _clean_snippet(page.get("snippet", ""))
        hostname = page.get("hostname", "")
        url = page.get("url", "")

        # 去重
        key = title[:15] if title else snippet[:15]
        if key in seen and len(pages) > 3:
            continue
        seen.add(key)
        count += 1

        if url and hostname:
            lines.append(f"\n**{count}. [{title}]({url})**")
            lines.append(f"> 来源：{hostname}")
        else:
            lines.append(f"\n**{count}. {title}**")

        if snippet:
            lines.append(f"{snippet}")
        lines.append("\n---")

    return "\n".join(lines)


# ==================== Skill (Tool) 定义 - LangChain标准 ====================

# 【LangChain标准】每个Skill就是一个StructuredTool
# description必须清晰，让LLM能准确选择


def _weather_func(city: str) -> str:
    """
    天气查询Skill（支持降级）

    优先使用高德天气API，失败时降级使用Open-Meteo免费API
    LangChain标准：func返回格式化字符串
    """
    result = _call_mcp_tool("amap-maps_maps_weather", {"city": city})

    if "失败" in result or "错误" in result or "不可用" in result or "出错" in result:
        logger.warning(f"高德天气服务不可用，尝试降级到Open-Meteo: {city}")
        return _weather_fallback(city)

    return result


def _weather_fallback(city: str) -> str:
    """
    天气查询降级方案 - 使用Open-Meteo免费API

    通过城市名获取经纬度，再查询天气

    Note:
        使用httpx同步客户端，与项目其他部分保持一致。
        整个函数在tool executor线程中执行，不会阻塞事件循环。
    """
    import httpx

    try:
        geo_url = "https://geocoding-api.open-meteo.com/v1/search"
        geo_params = {"name": city, "count": 1, "language": "zh", "format": "json"}

        with httpx.Client(timeout=10.0) as client:
            geo_response = client.get(geo_url, params=geo_params)
            geo_data = geo_response.json()

        if "results" not in geo_data or not geo_data["results"]:
            return f"无法找到城市 {city} 的位置信息"

        location = geo_data["results"][0]
        lat, lon = location.get("latitude"), location.get("longitude")
        timezone = location.get("timezone", "Asia/Shanghai")

        weather_url = "https://api.open-meteo.com/v1/forecast"
        weather_params = {
            "latitude": lat,
            "longitude": lon,
            "current": "temperature_2m,relative_humidity_2m,weather_code,wind_speed_10m",
            "timezone": timezone,
        }

        with httpx.Client(timeout=10.0) as client:
            weather_response = client.get(weather_url, params=weather_params)
            weather_data = weather_response.json()

        current = weather_data.get("current", {})
        temp = current.get("temperature_2m", "N/A")
        humidity = current.get("relative_humidity_2m", "N/A")
        wind = current.get("wind_speed_10m", "N/A")
        code = current.get("weather_code", 0)

        weather_desc = _weather_code_to_text(code)

        return f"""【{city}当前天气】
🌡️ 温度: {temp}°C
💧 湿度: {humidity}%
🌬️ 风速: {wind} km/h
☁️ 天气: {weather_desc}
📍 数据来源: Open-Meteo（降级模式）"""
    except Exception as e:
        logger.error(f"Open-Meteo天气查询失败: {e}")
        return f"天气服务暂时不可用，请稍后再试（{city}）"


def _weather_code_to_text(code: int) -> str:
    """将WMO天气代码转换为中文描述"""
    weather_codes = {
        0: "晴朗",
        1: "基本晴朗",
        2: "多云",
        3: "阴天",
        45: "雾",
        48: "雾凇",
        51: "小毛毛雨",
        53: "中毛毛雨",
        55: "大毛毛雨",
        56: "冻毛毛雨",
        57: "强冻毛毛雨",
        61: "小雨",
        63: "中雨",
        65: "大雨",
        66: "冻雨",
        67: "强冻雨",
        71: "小雪",
        73: "中雪",
        75: "大雪",
        77: "雪粒",
        80: "小阵雨",
        81: "中阵雨",
        82: "大阵雨",
        85: "小阵雪",
        86: "大阵雪",
        95: "雷暴",
        96: "雷暴伴小冰雹",
        99: "雷暴伴大冰雹",
    }
    return weather_codes.get(code, f"未知({code})")


def _calc_basic_func(a: float, b: float, operation: str = "add") -> str:
    """
    基础数学计算Skill

    Args:
        a: 第一个数
        b: 第二个数
        operation: 操作类型 (add/subtract/multiply/divide/mod/power)
    """
    operation_map = {
        "add": "add",
        "subtract": "subtract",
        "sub": "subtract",
        "multiply": "multiply",
        "mul": "multiply",
        "divide": "divide",
        "div": "divide",
        "mod": "mod",
        "modulus": "mod",
        "power": "power",
        "pow": "power",
    }

    tool_name = operation_map.get(operation.lower(), "add")
    return _call_mcp_tool(tool_name, {"a": a, "b": b})


def _calc_sqrt_func(value: float) -> str:
    """平方根计算"""
    return _call_mcp_tool("sqrt", {"a": value})


def _calc_mean_func(values: list) -> str:
    """计算平均值"""
    return _call_mcp_tool("mean", {"numbers": values})


def _calc_median_func(values: list) -> str:
    """计算中位数"""
    return _call_mcp_tool("median", {"numbers": values})


def _calc_sum_func(values: list) -> str:
    """计算总和"""
    return _call_mcp_tool("sum", {"numbers": values})


def _calc_gcd_func(a: int, b: int) -> str:
    """计算最大公约数"""
    return _call_mcp_tool("gcd", {"numbers": [a, b]})


def _calc_factorial_func(n: int) -> str:
    """计算阶乘"""
    return _call_mcp_tool("factorial", {"n": n})


def _calc_circle_func(radius: float) -> str:
    """计算圆的相关属性（面积、周长）"""
    return _call_mcp_tool("circle_calculation", {"radius": radius})


def _calc_loan_func(principal: float, rate: float, years: int) -> str:
    """计算贷款月供"""
    return _call_mcp_tool(
        "loan_payment",
        {"loan_amount": principal, "annual_rate": rate / 100, "years": years},
    )


def _calc_compound_interest_func(
    principal: float, rate: float, years: int, compounds_per_year: int = 12
) -> str:
    """计算复利"""
    return _call_mcp_tool(
        "compound_interest",
        {
            "principal": principal,
            "annual_rate": rate / 100,
            "periods": years,
            "compounding_frequency": compounds_per_year,
        },
    )


def _calc_convert_func(
    value: float, from_unit: str, to_unit: str, type: str = "length"
) -> str:
    """
    单位转换

    Args:
        value: 数值
        from_unit: 源单位
        to_unit: 目标单位
        type: 转换类型 (length/weight/temperature)
    """
    if type == "temperature":
        return _call_mcp_tool(
            "temperature_conversion", {"value": value, "from": from_unit, "to": to_unit}
        )
    elif type == "weight":
        return _call_mcp_tool(
            "weight_conversion", {"value": value, "from": from_unit, "to": to_unit}
        )
    else:
        return _call_mcp_tool(
            "length_conversion", {"value": value, "from": from_unit, "to": to_unit}
        )


def _policy_search_func(
    keyword: str = "", startdate: str = "", enddate: str = "", limit: int = 10
) -> str:
    """
    政策检索

    Args:
        keyword: 检索关键词
        startdate: 开始日期 YYYY-MM-DD
        enddate: 结束日期 YYYY-MM-DD
        limit: 返回条数上限(默认10，最大100)
    """
    params = {"keyword": keyword, "limit": limit}
    if startdate:
        params["startdate"] = startdate
    if enddate:
        params["enddate"] = enddate
    return _call_mcp_tool("get_latest_policies", params)


def _policy_fulltext_func(url: str) -> str:
    """
    政策正文获取

    Args:
        url: 政策详情页URL
    """
    return _call_mcp_tool("get_policy_fulltext", {"url": url})


def _geo_func(address: str, city: str = "") -> str:
    """
    地址转经纬度Skill

    将详细地址转换为经纬度坐标
    """
    return _call_mcp_tool("amap-maps_maps_geo", {"address": address, "city": city})


def _regeocode_func(location: str) -> str:
    """
    经纬度转地址Skill

    将经纬度坐标转换为行政区划地址信息
    """
    return _call_mcp_tool("amap-maps_maps_regeocode", {"location": location})


def _text_search_func(keywords: str, city: str = "", citylimit: bool = False) -> str:
    """
    地点搜索Skill

    根据关键字搜索地点、POI信息
    """
    return _call_mcp_tool(
        "amap-maps_maps_text_search",
        {"keywords": keywords, "city": city, "citylimit": citylimit},
    )


def _around_search_func(
    keywords: str, location: str, radius: str = "1000", strategy: int = 0
) -> str:
    """
    周边搜索Skill

    根据关键词和中心点搜索周边POI
    """
    return _call_mcp_tool(
        "amap-maps_maps_around_search",
        {
            "keywords": keywords,
            "location": location,
            "radius": radius,
            "strategy": strategy,
        },
    )


def _driving_route_func(origin: str, destination: str) -> str:
    """
    驾车路线规划Skill

    规划驾车出行路线
    """
    return _call_mcp_tool(
        "amap-maps_maps_direction_driving",
        {"origin": origin, "destination": destination},
    )


def _walking_route_func(origin: str, destination: str) -> str:
    """
    步行路线规划Skill

    规划步行出行路线
    """
    return _call_mcp_tool(
        "amap-maps_maps_direction_walking",
        {"origin": origin, "destination": destination},
    )


def _transit_route_func(origin: str, destination: str, city: str, cityd: str) -> str:
    """
    公共交通路线规划Skill

    规划公交、地铁等公共交通出行路线
    """
    return _call_mcp_tool(
        "amap-maps_maps_direction_transit_integrated",
        {"origin": origin, "destination": destination, "city": city, "cityd": cityd},
    )


def _bicycling_route_func(origin: str, destination: str) -> str:
    """
    骑行路线规划Skill

    规划骑行出行路线
    """
    return _call_mcp_tool(
        "amap-maps_maps_direction_bicycling",
        {"origin": origin, "destination": destination},
    )


def _distance_func(origins: str, destination: str, type: str = "1") -> str:
    """
    距离测量Skill

    测量两点间距离
    type: 1=驾车距离, 0=直线距离, 3=步行距离
    """
    return _call_mcp_tool(
        "amap-maps_maps_distance",
        {"origins": origins, "destination": destination, "type": type},
    )


def _navi_func(lon: str, lat: str) -> str:
    """
    导航唤起Skill

    返回高德地图导航链接，点击即可唤起APP导航
    """
    return _call_mcp_tool("amap-maps_maps_schema_navi", {"lon": lon, "lat": lat})


def _take_taxi_func(
    slon: str, slat: str, sname: str, dlon: str, dlat: str, dname: str
) -> str:
    """
    打车唤起Skill

    返回高德地图打车链接，点击即可唤起APP打车
    """
    return _call_mcp_tool(
        "amap-maps_maps_schema_take_taxi",
        {
            "slon": slon,
            "slat": slat,
            "sname": sname,
            "dlon": dlon,
            "dlat": dlat,
            "dname": dname,
        },
    )


def _ip_location_func(ip: str = "") -> str:
    """
    IP定位Skill

    根据IP地址定位所在位置
    """
    return _call_mcp_tool("amap-maps_maps_ip_location", {"ip": ip})


def _search_detail_func(id: str) -> str:
    """
    POI详情查询Skill

    根据POI ID查询详细信息
    """
    return _call_mcp_tool("amap-maps_maps_search_detail", {"id": id})


def _express_company_func(type: str = "") -> str:
    """
    获取快递公司列表Skill

    查询所有支持的快递公司名称列表
    """
    return _call_mcp_tool("express_获取快递公司名称", {"type": type})


def _express_identify_func(no: str) -> str:
    """
    单号识别快递公司Skill

    根据快递单号识别属于哪家快递公司
    """
    return _call_mcp_tool("express_单号识别快递公司", {"no": no})


def _12306_current_date_func() -> str:
    """获取12306当前日期Skill"""
    return _call_mcp_tool("get-current-date", {})


def _12306_station_code_func(citys: str) -> str:
    """获取车站代码Skill"""
    return _call_mcp_tool("get-station-code-of-citys", {"citys": citys})


def _12306_search_ticket_func(
    date: str,
    from_station: str,
    to_station: str,
    train_filter_flags: str = "",
    sort_flag: str = "startTime",
    limited_num: int = 10,
) -> str:
    """12306火车票搜索Skill"""
    return _call_mcp_tool(
        "get-tickets",
        {
            "date": date,
            "fromStation": from_station,
            "toStation": to_station,
            "trainFilterFlags": train_filter_flags,
            "sortFlag": sort_flag,
            "limitedNum": limited_num,
        },
    )


def _12306_interline_func(
    date: str, from_station: str, to_station: str, limited_num: int = 5
) -> str:
    """12306中转查询Skill"""
    return _call_mcp_tool(
        "get-interline-tickets",
        {
            "date": date,
            "fromStation": from_station,
            "toStation": to_station,
            "limitedNum": limited_num,
        },
    )


def _12306_train_route_func(train_code: str, depart_date: str) -> str:
    """12306列车经停站查询Skill"""
    return _call_mcp_tool(
        "get-train-route-stations", {"trainCode": train_code, "departDate": depart_date}
    )


def _express_func(tracking_no: str) -> str:
    """快递查询Skill"""
    return _call_mcp_tool("express_全国快递物流查询", {"no": tracking_no})


def _websearch_func(query: str) -> str:
    """联网搜索Skill"""
    return _call_mcp_tool("websearch_bailian_web_search", {"query": query})


def _bazi_func(name: str, birth_time: str) -> str:
    """八字排盘Skill"""
    return _call_mcp_tool("bazi_八字排盘接口", {"name": name, "birthTime": birth_time})


def _anti_fraud_func(query: str) -> str:
    """反诈咨询Skill"""
    try:
        from rag_module import get_knowledge_base

        kb = get_knowledge_base()
        results = kb.search(query, top_k=3)
        if results:
            lines = ["🚨 【反诈知识库检索结果】"]
            for i, r in enumerate(results, 1):
                text = r.get("text", "")[:200]
                lines.append(f"\n{i}. {text}...")
            return "\n".join(lines)
        return "未找到相关反诈知识"
    except Exception as e:
        return f"反诈知识库检索出错: {str(e)}"


# ==================== Pydantic V2 参数模型 ====================


class WeatherSkillInput(BaseModel):
    """天气查询Skill输入参数 - Pydantic V2标准"""

    model_config = ConfigDict(populate_by_name=True)

    city: str = Field(description="要查询的城市名称，例如：北京、上海、广州")


class GeoSkillInput(BaseModel):
    """地址转经纬度Skill输入参数"""

    model_config = ConfigDict(populate_by_name=True)

    address: str = Field(description="待解析的地址，例如：北京市朝阳区天安门")
    city: str = Field(default="", description="指定查询的城市，可为空")


class RegeocodeSkillInput(BaseModel):
    """经纬度转地址Skill输入参数"""

    model_config = ConfigDict(populate_by_name=True)

    location: str = Field(
        description="经纬度坐标，格式：经度,纬度，例如：116.397428,39.90923"
    )


class TextSearchSkillInput(BaseModel):
    """地点搜索Skill输入参数"""

    model_config = ConfigDict(populate_by_name=True)

    keywords: str = Field(description="搜索关键词，例如：天安门、医院、超市")
    city: str = Field(default="", description="查询城市，可为空")
    citylimit: bool = Field(default=False, description="是否限制城市范围内搜索")


class AroundSearchSkillInput(BaseModel):
    """周边搜索Skill输入参数"""

    model_config = ConfigDict(populate_by_name=True)

    keywords: str = Field(description="搜索关键词")
    location: str = Field(description="中心点经纬度，格式：经度,纬度")
    radius: str = Field(default="1000", description="搜索半径，单位米")
    strategy: int = Field(default=0, description="召回策略，0=默认，1=扫街榜POI")


class DrivingRouteSkillInput(BaseModel):
    """驾车路线规划Skill输入参数"""

    model_config = ConfigDict(populate_by_name=True)

    origin: str = Field(description="出发点经纬度，格式：经度,纬度")
    destination: str = Field(description="目的地经纬度，格式：经度,纬度")


class WalkingRouteSkillInput(BaseModel):
    """步行路线规划Skill输入参数"""

    model_config = ConfigDict(populate_by_name=True)

    origin: str = Field(description="出发点经纬度，格式：经度,纬度")
    destination: str = Field(description="目的地经纬度，格式：经度,纬度")


class TransitRouteSkillInput(BaseModel):
    """公共交通路线规划Skill输入参数"""

    model_config = ConfigDict(populate_by_name=True)

    origin: str = Field(description="出发点经纬度，格式：经度,纬度")
    destination: str = Field(description="目的地经纬度，格式：经度,纬度")
    city: str = Field(description="起点城市名称")
    cityd: str = Field(description="终点城市名称")


class BicyclingRouteSkillInput(BaseModel):
    """骑行路线规划Skill输入参数"""

    model_config = ConfigDict(populate_by_name=True)

    origin: str = Field(description="出发点经纬度，格式：经度,纬度")
    destination: str = Field(description="目的地经纬度，格式：经度,纬度")


class DistanceSkillInput(BaseModel):
    """距离测量Skill输入参数"""

    model_config = ConfigDict(populate_by_name=True)

    origins: str = Field(description="起点经纬度，格式：经度,纬度")
    destination: str = Field(description="终点经纬度，格式：经度,纬度")
    type: str = Field(
        default="1", description="距离类型：1=驾车距离，0=直线距离，3=步行距离"
    )


class NaviSkillInput(BaseModel):
    """导航唤起Skill输入参数"""

    model_config = ConfigDict(populate_by_name=True)

    lon: str = Field(description="目的地经度")
    lat: str = Field(description="目的地纬度")


class TakeTaxiSkillInput(BaseModel):
    """打车唤起Skill输入参数"""

    model_config = ConfigDict(populate_by_name=True)

    slon: str = Field(description="起点经度")
    slat: str = Field(description="起点纬度")
    sname: str = Field(description="起点名称")
    dlon: str = Field(description="终点经度")
    dlat: str = Field(description="终点纬度")
    dname: str = Field(description="终点名称")


class ExpressSkillInput(BaseModel):
    """快递查询Skill输入参数"""

    model_config = ConfigDict(populate_by_name=True)

    tracking_no: str = Field(description="快递单号，例如：SF1234567890")


class IpLocationSkillInput(BaseModel):
    """IP定位Skill输入参数"""

    model_config = ConfigDict(populate_by_name=True)

    ip: str = Field(default="", description="IP地址，不填则获取本机IP所在位置")


class SearchDetailSkillInput(BaseModel):
    """POI详情查询Skill输入参数"""

    model_config = ConfigDict(populate_by_name=True)

    id: str = Field(description="POI ID，从搜索结果中获取")


class ExpressCompanySkillInput(BaseModel):
    """获取快递公司列表Skill输入参数"""

    model_config = ConfigDict(populate_by_name=True)

    type: str = Field(default="", description="快递编码，不填则返回所有快递公司列表")


class ExpressIdentifySkillInput(BaseModel):
    """单号识别快递公司Skill输入参数"""

    model_config = ConfigDict(populate_by_name=True)

    no: str = Field(description="快递单号")


class Train12306CurrentDateSkillInput(BaseModel):
    """12306当前日期Skill输入参数"""

    model_config = ConfigDict(populate_by_name=True)


class Train12306StationCodeSkillInput(BaseModel):
    """12306车站代码Skill输入参数"""

    model_config = ConfigDict(populate_by_name=True)

    citys: str = Field(description="城市名称，多个城市用|分隔，例如：北京|上海")


class Train12306SearchTicketSkillInput(BaseModel):
    """12306火车票搜索Skill输入参数"""

    model_config = ConfigDict(populate_by_name=True)

    date: str = Field(description="出发日期，格式：YYYY-MM-DD，例如：2026-04-05")
    from_station: str = Field(description="出发城市或车站名，例如：北京")
    to_station: str = Field(description="目的城市或车站名，例如：上海")
    train_filter_flags: str = Field(
        default="",
        description="列车类型过滤：G=高铁, D=动车, Z=直达, T=特快, K=快速，可组合如GD",
    )
    sort_flag: str = Field(
        default="startTime",
        description="排序方式：startTime=按出发时间, duration=按耗时",
    )
    limited_num: int = Field(default=10, description="返回数量限制，默认10")


class Train12306InterlineSkillInput(BaseModel):
    """12306中转查询Skill输入参数"""

    model_config = ConfigDict(populate_by_name=True)

    date: str = Field(description="出发日期，格式：YYYY-MM-DD")
    from_station: str = Field(description="出发城市")
    to_station: str = Field(description="目的城市")
    limited_num: int = Field(default=5, description="返回数量限制")


class Train12306RouteSkillInput(BaseModel):
    """12306列车经停站Skill输入参数"""

    model_config = ConfigDict(populate_by_name=True)

    train_code: str = Field(description="车次号，例如：G1033")
    depart_date: str = Field(description="出发日期，格式：YYYY-MM-DD")


class WebSearchSkillInput(BaseModel):
    """联网搜索Skill输入参数"""

    model_config = ConfigDict(populate_by_name=True)

    query: str = Field(description="搜索关键词，例如：北京大学地址、故宫门票价格")


class BaziSkillInput(BaseModel):
    """八字排盘Skill输入参数"""

    model_config = ConfigDict(populate_by_name=True)

    name: str = Field(description="被测算人姓名，例如：张三")
    birth_time: str = Field(
        description="出生时间，格式：YYYY-MM-DD HH:MM，例如：1990-01-15 08:30"
    )


class TTSSkillInput(BaseModel):
    """文字转语音Skill输入参数"""

    model_config = ConfigDict(populate_by_name=True)

    text: str = Field(description="要转换为语音的文本内容")
    voice: str = Field(default="xiaoxiao", description="音色选择，默认：xiaoxiao")


class AntiFraudSkillInput(BaseModel):
    """反诈咨询Skill输入参数"""

    model_config = ConfigDict(populate_by_name=True)

    query: str = Field(description="描述遇到的可疑情况或问题")


# ==================== LangChain StructuredTool 定义 ====================

# 【LangChain标准】使用StructuredTool.from_function()封装
# description是LLM选择工具的关键依据

weather_skill = StructuredTool.from_function(
    func=_weather_func,
    name="weather_tool",
    description="""查询城市天气预报。当用户询问以下问题时必须使用：
- "北京天气怎么样"
- "今天热不热"
- "要不要带伞"
- "明天适合出门吗"
- "气温"
- "温度"
- "天气如何"

返回格式化后的天气预报，包含多天预报和贴心建议。""",
    args_schema=WeatherSkillInput,
    metadata={"allowed_agents": AgentType.all()},
)

# ==================== 高德地图MCP工具 ====================

geo_skill = StructuredTool.from_function(
    func=_geo_func,
    name="geo_tool",
    description="""【高德地图】将地址转换为经纬度坐标。
用于获取地点的经纬度，后续可用于导航、周边搜索等。

使用场景：
- "导航去天安门" → 先用此工具获取天安门的经纬度
- "查找附近的医院" → 先获取当前位置经纬度，再用around_search

返回地点的经纬度坐标（格式：经度,纬度）。""",
    args_schema=GeoSkillInput,
    metadata={"allowed_agents": AgentType.all()},
)

regeocode_skill = StructuredTool.from_function(
    func=_regeocode_func,
    name="regeocode_tool",
    description="""【高德地图】将经纬度坐标转换为详细地址。
用于知道坐标后查询具体地址信息。

使用场景：
- 已知经纬度，想知道具体是哪里

返回行政区划地址信息。""",
    args_schema=RegeocodeSkillInput,
    metadata={"allowed_agents": AgentType.all()},
)

text_search_skill = StructuredTool.from_function(
    func=_text_search_func,
    name="location_search_tool",
    description="""【高德地图】搜索地点、POI信息。
用于查找地标、医院、餐厅、银行等各种地点。

使用场景：
- "天安门广场在哪里"
- "附近有医院吗"
- "帮我找一下工商银行"
- "搜索北京故宫"

返回搜索到的地点列表，包含名称、地址、经纬度。""",
    args_schema=TextSearchSkillInput,
    metadata={"allowed_agents": AgentType.all()},
)

around_search_skill = StructuredTool.from_function(
    func=_around_search_func,
    name="around_search_tool",
    description="""【高德地图】周边搜索。
用于在指定位置附近搜索特定类型的地点。

使用场景：
- "我家附近有超市吗"
- "周边500米内有什么餐厅"
- "附近有没有药店"

参数需要中心点经纬度和搜索关键词。""",
    args_schema=AroundSearchSkillInput,
    metadata={"allowed_agents": AgentType.all()},
)

driving_route_skill = StructuredTool.from_function(
    func=_driving_route_func,
    name="driving_navigation_tool",
    description="""【高德地图】驾车路线规划。
用于规划开车路线，返回路线详情。

使用场景：
- "开车去天安门怎么走"
- "帮我规划驾车路线"
- "从这里到北京站开车多远"

返回驾车路线方案，包含距离、时间和路线步骤。""",
    args_schema=DrivingRouteSkillInput,
    metadata={"allowed_agents": AgentType.all()},
)

walking_route_skill = StructuredTool.from_function(
    func=_walking_route_func,
    name="walking_navigation_tool",
    description="""【高德地图】步行路线规划。
用于规划步行路线。

使用场景：
- "步行到地铁站怎么走"
- "从这里到便利店走路多远"

返回步行路线方案，包含距离、时间和路线步骤。""",
    args_schema=WalkingRouteSkillInput,
    metadata={"allowed_agents": AgentType.all()},
)

transit_route_skill = StructuredTool.from_function(
    func=_transit_route_func,
    name="transit_navigation_tool",
    description="""【高德地图】公共交通路线规划。
用于规划公交、地铁出行路线。

使用场景：
- "坐公交怎么去天安门"
- "帮我查地铁线路"
- "从北京站到故宫坐什么车"

返回公共交通路线方案，包含多种换乘方案。""",
    args_schema=TransitRouteSkillInput,
    metadata={"allowed_agents": AgentType.all()},
)

bicycling_route_skill = StructuredTool.from_function(
    func=_bicycling_route_func,
    name="bicycling_navigation_tool",
    description="""【高德地图】骑行路线规划。
用于规划骑车出行路线。

使用场景：
- "骑车到公园走哪条路"
- "帮我规划骑行路线"

返回骑行路线方案。""",
    args_schema=BicyclingRouteSkillInput,
    metadata={"allowed_agents": AgentType.all()},
)

navi_skill = StructuredTool.from_function(
    func=_navi_func,
    name="navi_launch_tool",
    description="""【高德地图】唤起导航APP。
用于直接打开高德地图进行导航。

使用场景：
- "帮我导航到天安门"
- "打开导航"
- "开始导航"

返回高德地图APP的导航链接，点击即可开始导航。
【重要】此工具直接返回链接供用户点击导航，无需总结。""",
    args_schema=NaviSkillInput,
    metadata={"allowed_agents": AgentType.all()},
)

take_taxi_skill = StructuredTool.from_function(
    func=_take_taxi_func,
    name="take_taxi_tool",
    description="""【高德地图】唤起打车APP。
用于直接打开高德地图打车。

使用场景：
- "帮我打个车去天安门"
- "叫出租车"

返回打车链接，点击即可唤起高德地图打车。
【重要】此工具直接返回链接供用户点击打车，无需总结。""",
    args_schema=TakeTaxiSkillInput,
    metadata={"allowed_agents": AgentType.all()},
)

ip_location_skill = StructuredTool.from_function(
    func=_ip_location_func,
    name="ip_location_tool",
    description="""【高德地图】IP定位。
根据IP地址查询所在位置信息。

使用场景：
- "我现在在哪"
- "查询一下这个IP的位置"

返回IP地址对应的地理位置信息。""",
    args_schema=IpLocationSkillInput,
    metadata={"allowed_agents": AgentType.all()},
)

search_detail_skill = StructuredTool.from_function(
    func=_search_detail_func,
    name="poi_detail_tool",
    description="""【高德地图】POI详情查询。
根据POI ID查询地点的详细信息。

使用场景：
- 查看某个地点的详细营业时间、电话等信息

需要先通过地点搜索获取POI ID。""",
    args_schema=SearchDetailSkillInput,
    metadata={"allowed_agents": AgentType.all()},
)

express_skill = StructuredTool.from_function(
    func=_express_func,
    name="express_tool",
    description="""查询快递物流信息。当用户询问以下问题时必须使用：
- "我的快递到哪了"
- "查一下单号123456"
- "快递什么时候到"
返回格式化后的物流信息，包含当前状态和物流轨迹。""",
    args_schema=ExpressSkillInput,
    metadata={"allowed_agents": AgentType.all()},
)

express_company_skill = StructuredTool.from_function(
    func=_express_company_func,
    name="express_company_tool",
    description="""获取快递公司列表。
查询所有支持的快递公司名称列表。

使用场景：
- "有哪些快递公司"
- "帮我查一下快递公司列表"

返回所有支持的快递公司列表。""",
    args_schema=ExpressCompanySkillInput,
    metadata={"allowed_agents": AgentType.all()},
)

express_identify_skill = StructuredTool.from_function(
    func=_express_identify_func,
    name="express_identify_tool",
    description="""识别快递公司。
根据快递单号识别属于哪家快递公司。

使用场景：
- "帮我看看这是哪家快递"
- "这个单号是哪家公司的"

返回对应的快递公司名称。""",
    args_schema=ExpressIdentifySkillInput,
    metadata={"allowed_agents": AgentType.all()},
)

# 12306火车票工具
train_current_date_skill = StructuredTool.from_function(
    func=_12306_current_date_func,
    name="train_date_tool",
    description="""【12306】获取当前可用的火车票预售日期。
用于查询12306当前可以购买火车票的日期范围。

使用场景：
- "现在能买几号的票"
- "查询可购票日期"

返回当前日期和预售日期信息。""",
    args_schema=Train12306CurrentDateSkillInput,
    metadata={"allowed_agents": AgentType.all()},
)

train_station_code_skill = StructuredTool.from_function(
    func=_12306_station_code_func,
    name="train_station_tool",
    description="""【12306】获取车站代码。
根据城市名称查询12306车站的三位字母代码。

使用场景：
- "北京站代码是什么"
- "帮我查下上海南站代码"

多个城市用|分隔，如：北京|上海""",
    args_schema=Train12306StationCodeSkillInput,
    metadata={"allowed_agents": AgentType.all()},
)

train_search_skill = StructuredTool.from_function(
    func=_12306_search_ticket_func,
    name="train_search_tool",
    description="""【12306】搜索火车票。
根据日期和起止车站查询火车票信息。

使用场景：
- "查一下明天北京到上海的火车票"
- "帮我看看后天去南京的高铁"
- "北京到上海4月5号的票有哪些"

返回车次、出发到达时间、票价、余票等信息。
可按车次类型(G/D/Z/T/K)过滤。

重要提示：查询结果仅供参考，建议打开12306官网或App详细确认余票和价格。""",
    args_schema=Train12306SearchTicketSkillInput,
    metadata={"allowed_agents": AgentType.all()},
)

train_interline_skill = StructuredTool.from_function(
    func=_12306_interline_func,
    name="train_transfer_tool",
    description="""【12306】中转查询。
当直达车次无票时，查询中转方案。

使用场景：
- "直达票没了，有没有中转方案"
- "帮我看看怎么中转去广州"

返回合理的中转路线方案。""",
    args_schema=Train12306InterlineSkillInput,
    metadata={"allowed_agents": AgentType.all()},
)

train_route_skill = StructuredTool.from_function(
    func=_12306_train_route_func,
    name="train_route_tool",
    description="""【12306】查询列车经停站。
根据车次号查询该趟列车的沿途停靠站信息。

使用场景：
- "G1033都停靠哪些站"
- "这趟车经过武汉吗"

返回列车的经停站列表、各站到达和出发时间。""",
    args_schema=Train12306RouteSkillInput,
    metadata={"allowed_agents": AgentType.all()},
)


class CalculatorBasicInput(BaseModel):
    """基础计算输入参数"""

    a: float = Field(description="第一个数字")
    b: float = Field(description="第二个数字")
    operation: str = Field(
        default="add", description="运算类型: add/subtract/multiply/divide/mod/power"
    )


class CalculatorSqrtInput(BaseModel):
    """平方根计算输入参数"""

    value: float = Field(description="要计算平方根的数字")


class CalculatorMeanInput(BaseModel):
    """平均值计算输入参数"""

    values: List[float] = Field(description="数字列表，用于计算平均值")


class CalculatorGcdInput(BaseModel):
    """最大公约数计算输入参数"""

    a: int = Field(description="第一个整数")
    b: int = Field(description="第二个整数")


class CalculatorFactorialInput(BaseModel):
    """阶乘计算输入参数"""

    n: int = Field(description="非负整数，计算n的阶乘")


class CalculatorCircleInput(BaseModel):
    """圆计算输入参数"""

    radius: float = Field(description="圆的半径")


class CalculatorLoanInput(BaseModel):
    """贷款计算输入参数"""

    principal: float = Field(description="贷款本金金额")
    rate: float = Field(description="年利率(%)，例如5表示5%")
    years: int = Field(description="贷款年限")


class CalculatorCompoundInterestInput(BaseModel):
    """复利计算输入参数"""

    principal: float = Field(description="初始本金")
    rate: float = Field(description="年利率(%)，例如5表示5%")
    years: int = Field(description="投资年限")
    compounds_per_year: int = Field(
        default=12, description="每年复利次数，默认12次（月复利）"
    )


class CalculatorConvertInput(BaseModel):
    """单位转换输入参数"""

    value: float = Field(description="要转换的数值")
    from_unit: str = Field(description="源单位，如: meter, celsius, kg")
    to_unit: str = Field(description="目标单位，如: foot, fahrenheit, pound")
    type: str = Field(
        default="length", description="转换类型: length/weight/temperature"
    )


class PolicySearchInput(BaseModel):
    """政策检索输入参数"""

    keyword: str = Field(default="", description="检索关键词")
    startdate: str = Field(default="", description="开始日期 YYYY-MM-DD")
    enddate: str = Field(default="", description="结束日期 YYYY-MM-DD")
    limit: int = Field(default=10, description="返回条数上限(默认10，最大100)")


class PolicyFulltextInput(BaseModel):
    """政策正文获取输入参数"""

    url: str = Field(description="政策详情页URL")


calc_basic_skill = StructuredTool.from_function(
    func=_calc_basic_func,
    name="calc_basic_tool",
    description="""基础数学计算器。支持加减乘除、幂运算、取余。
- "100加50等于多少"
- "15乘以7"
- "2的10次方"
- "17除以5的余数"
返回计算结果。""",
    args_schema=CalculatorBasicInput,
    metadata={"allowed_agents": AgentType.all()},
)

calc_sqrt_skill = StructuredTool.from_function(
    func=_calc_sqrt_func,
    name="calc_sqrt_tool",
    description="""计算平方根。
- "144的平方根"
- "平方根"
返回平方根结果。""",
    args_schema=CalculatorSqrtInput,
    metadata={"allowed_agents": AgentType.all()},
)

calc_mean_skill = StructuredTool.from_function(
    func=_calc_mean_func,
    name="calc_mean_tool",
    description="""计算一组数的平均值。
- "1,2,3,4,5的平均值"
- "这些数的平均分"
返回平均值。""",
    args_schema=CalculatorMeanInput,
    metadata={"allowed_agents": AgentType.all()},
)

calc_sum_skill = StructuredTool.from_function(
    func=_calc_sum_func,
    name="calc_sum_tool",
    description="""计算一组数的总和。
- "10加20加30的和"
- "一共多少钱"
返回总和。""",
    args_schema=CalculatorMeanInput,
    metadata={"allowed_agents": AgentType.all()},
)

calc_gcd_skill = StructuredTool.from_function(
    func=_calc_gcd_func,
    name="calc_gcd_tool",
    description="""计算两个数的最大公约数(GCD)。
- "12和18的最大公约数"
- "GCD(24,36)"
返回最大公约数。""",
    args_schema=CalculatorGcdInput,
    metadata={"allowed_agents": AgentType.all()},
)

calc_factorial_skill = StructuredTool.from_function(
    func=_calc_factorial_func,
    name="calc_factorial_tool",
    description="""计算阶乘。
- "5的阶乘"
- "n! = 5"
返回阶乘结果。""",
    args_schema=CalculatorFactorialInput,
    metadata={"allowed_agents": AgentType.all()},
)

calc_circle_skill = StructuredTool.from_function(
    func=_calc_circle_func,
    name="calc_circle_tool",
    description="""计算圆的面积和周长。
- "半径5的圆面积"
- "圆形周长"
返回圆的面积和周长。""",
    args_schema=CalculatorCircleInput,
    metadata={"allowed_agents": AgentType.all()},
)

calc_loan_skill = StructuredTool.from_function(
    func=_calc_loan_func,
    name="calc_loan_tool",
    description="""计算贷款月供金额（等额本息）。
- "贷款100万年利率5%还款30年月供多少"
- "房贷计算器"
返回月供金额。""",
    args_schema=CalculatorLoanInput,
    metadata={"allowed_agents": {AgentType.MAIN}},
)

calc_compound_interest_skill = StructuredTool.from_function(
    func=_calc_compound_interest_func,
    name="calc_compound_interest_tool",
    description="""计算复利投资收益。
- "存10万，年利率4%，存5年有多少"
- "复利计算"
返回最终本息总额。""",
    args_schema=CalculatorCompoundInterestInput,
    metadata={"allowed_agents": {AgentType.MAIN}},
)

calc_convert_skill = StructuredTool.from_function(
    func=_calc_convert_func,
    name="calc_convert_tool",
    description="""单位转换（长度/重量/温度）。
- "100华氏度等于多少摄氏度"
- "1米等于多少英尺"
- "5公斤是多少磅"
返回转换结果。""",
    args_schema=CalculatorConvertInput,
    metadata={"allowed_agents": AgentType.all()},
)

policy_search_skill = StructuredTool.from_function(
    func=_policy_search_func,
    name="policy_search_tool",
    description="""国务院政策检索。用于查询国家最新政策文件：
- "最近有哪些养老相关政策"
- "人工智能方面的国务院文件"
- "查找2025年以来的医保政策"
返回政策列表，包含标题、日期、文号、来源机构等。""",
    args_schema=PolicySearchInput,
    metadata={"allowed_agents": AgentType.all()},
)

policy_fulltext_skill = StructuredTool.from_function(
    func=_policy_fulltext_func,
    name="policy_fulltext_tool",
    description="""获取国务院政策文件正文内容。
当用户需要查看某项政策的详细内容时使用。
需要提供政策详情页URL。""",
    args_schema=PolicyFulltextInput,
    metadata={"allowed_agents": AgentType.all()},
)

websearch_skill = StructuredTool.from_function(
    func=_websearch_func,
    name="websearch_tool",
    description="""LLM本身无法回答的问题，调用联网搜索获取最新信息。用于天气、快递之外的所有信息查询：
- "北京大学在哪里"
- "故宫门票多少钱"
- "高血压饮食注意什么"
- "某公司客服电话"
返回搜索结果列表，包含标题、来源和摘要。""",
    args_schema=WebSearchSkillInput,
    metadata={"allowed_agents": AgentType.all()},
)

bazi_skill = StructuredTool.from_function(
    func=_bazi_func,
    name="bazi_tool",
    description="""八字排盘分析命理。当用户询问以下问题时使用：
- "帮我算算八字"
- "张三种午时八字怎么样"
- "八字排盘"
返回格式化后的八字分析结果。""",
    args_schema=BaziSkillInput,
    metadata={"allowed_agents": {AgentType.EMOTION}},
)

anti_fraud_skill = StructuredTool.from_function(
    func=_anti_fraud_func,
    name="anti_fraud_retriever",
    description="""【重要】仅当用户描述了具体的、可疑的诈骗场景时才使用此工具。

✅ 必须调用的场景（用户明确描述了可疑情况）：
- "有人打电话要验证码" → 调用
- "收到中奖短信/链接" → 调用
- "陌生人让我转账" → 调用
- "对方自称公检法/客服" → 调用
- "扫描不明二维码" → 调用
- "诱导投资/理财" → 调用

❌ 绝对不要调用的场景（直接用自然语言回复即可）：
- 用户只是打招呼/闲聊（如"你好"、"今天天气"）
- 用户询问通用反诈知识（如"怎么防骗"、"哪些骗局"）→ 直接用已有知识回答
- 用户只是情绪低落需要陪伴 → 温暖陪伴即可
- 用户问天气/快递等生活问题 → 引导转生活助手

请先用自然语言判断用户意图，再决定是否调用本工具。""",
    args_schema=AntiFraudSkillInput,
    metadata={"allowed_agents": {AgentType.MAIN, AgentType.ANTI_FRAUD}},
)

# ==================== 航班查询工具 ====================

import sys
from pathlib import Path

_flight_tools_root = Path(__file__).parent.parent
if str(_flight_tools_root) not in sys.path:
    sys.path.insert(0, str(_flight_tools_root))


def _flight_search_func(
    departure_city: str, destination_city: str, departure_date: str
) -> str:
    """航班搜索Skill - 直接调用本地航班服务器"""
    try:
        from flight_ticket_mcp_server.tools.flight_search_tools import (
            searchFlightRoutes,
        )

        result = searchFlightRoutes(departure_city, destination_city, departure_date)
        import json

        return json.dumps(result, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.error(f"航班搜索失败: {e}")
        return f"航班搜索出错: {str(e)}"


def _flight_transfer_func(
    from_place: str,
    transfer_place: str,
    to_place: str,
    min_transfer_time: float = 2.0,
    max_transfer_time: float = 5.0,
) -> str:
    """航班中转查询Skill"""
    try:
        from flight_ticket_mcp_server.tools.flight_transfer_tools import (
            getTransferFlightsByThreePlace,
        )
        from datetime import datetime

        departure_date = datetime.now().strftime("%Y-%m-%d")
        result = getTransferFlightsByThreePlace(
            from_place,
            transfer_place,
            to_place,
            departure_date,
            min_transfer_time,
            max_transfer_time,
        )
        import json

        return json.dumps(
            [t.__dict__ if hasattr(t, "__dict__") else str(t) for t in result],
            ensure_ascii=False,
            default=str,
        )
    except Exception as e:
        logger.error(f"航班中转查询失败: {e}")
        return f"航班中转查询出错: {str(e)}"


def _flight_info_func(flight_number: str) -> str:
    """航班详情查询Skill"""
    try:
        from flight_ticket_mcp_server.tools.flight_info_tools import getFlightInfo

        result = getFlightInfo(flight_number)
        import json

        return json.dumps(result, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.error(f"航班详情查询失败: {e}")
        return f"航班详情查询出错: {str(e)}"


def _flight_status_func(flight_number: str, date: str = None) -> str:
    """航班实时状态Skill - 使用OpenSky Network"""
    try:
        from flight_ticket_mcp_server.tools.simple_opensky_tools import getFlightStatus

        result = getFlightStatus(flight_number, date)
        import json

        return json.dumps(result, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.error(f"航班状态查询失败: {e}")
        return f"航班状态查询出错: {str(e)}"


def _airport_flights_func(airport_code: str, flight_type: str = "departure") -> str:
    """机场周边航班查询Skill"""
    try:
        from flight_ticket_mcp_server.tools.simple_opensky_tools import (
            getAirportFlights,
        )

        result = getAirportFlights(airport_code, flight_type)
        import json

        return json.dumps(result, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.error(f"机场航班查询失败: {e}")
        return f"机场航班查询出错: {str(e)}"


def _flights_in_area_func(
    min_lat: float, max_lat: float, min_lon: float, max_lon: float
) -> str:
    """区域航班查询Skill"""
    try:
        from flight_ticket_mcp_server.tools.simple_opensky_tools import getFlightsInArea

        result = getFlightsInArea(min_lat, max_lat, min_lon, max_lon)
        import json

        return json.dumps(result, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.error(f"区域航班查询失败: {e}")
        return f"区域航班查询出错: {str(e)}"


def _track_multiple_flights_func(flight_numbers: list, date: str = None) -> str:
    """批量航班跟踪Skill"""
    try:
        from flight_ticket_mcp_server.tools.simple_opensky_tools import (
            trackMultipleFlights,
        )

        result = trackMultipleFlights(flight_numbers, date)
        import json

        return json.dumps(result, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.error(f"批量航班跟踪失败: {e}")
        return f"批量航班跟踪出错: {str(e)}"


def _flight_weather_by_location_func(
    latitude: float, longitude: float, start_date: str = None, end_date: str = None
) -> str:
    """根据经纬度查询天气Skill"""
    try:
        from flight_ticket_mcp_server.tools.weather_tools import getWeatherByLocation

        result = getWeatherByLocation(latitude, longitude, start_date, end_date)
        import json

        return json.dumps(result, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.error(f"天气查询失败: {e}")
        return f"天气查询出错: {str(e)}"


def _flight_weather_by_city_func(
    city_name: str, start_date: str = None, end_date: str = None
) -> str:
    """根据城市名查询天气Skill"""
    try:
        from flight_ticket_mcp_server.tools.weather_tools import getWeatherByCity

        result = getWeatherByCity(city_name, start_date, end_date)
        import json

        return json.dumps(result, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.error(f"城市天气查询失败: {e}")
        return f"城市天气查询出错: {str(e)}"


# ==================== 航班工具输入模型 ====================


class FlightSearchSkillInput(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    departure_city: str = Field(description="出发城市名称，例如：北京、上海、广州")
    destination_city: str = Field(description="目的城市名称，例如：深圳、成都、杭州")
    departure_date: str = Field(
        description="出发日期，格式：YYYY-MM-DD，例如：2026-04-05"
    )


class FlightTransferSkillInput(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    from_place: str = Field(description="出发地城市或机场，例如：北京")
    transfer_place: str = Field(description="中转地城市或机场，例如：上海")
    to_place: str = Field(description="目的地城市或机场，例如：纽约")
    min_transfer_time: float = Field(
        default=2.0, description="最小中转时间（小时），默认2小时"
    )
    max_transfer_time: float = Field(
        default=5.0, description="最大中转时间（小时），默认5小时"
    )


class FlightInfoSkillInput(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    flight_number: str = Field(description="航班号，例如：CA1234、MU5678")


class FlightStatusSkillInput(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    flight_number: str = Field(description="航班呼号，例如：CCA1234、CSN5678")
    date: str = Field(default=None, description="日期（可选，仅支持实时数据）")


class AirportFlightsSkillInput(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    airport_code: str = Field(description="机场代码，例如：PEK、PVG、CAN")
    flight_type: str = Field(
        default="departure", description="航班类型：departure=起飞, arrival=降落"
    )


class FlightsInAreaSkillInput(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    min_lat: float = Field(description="最小纬度")
    max_lat: float = Field(description="最大纬度")
    min_lon: float = Field(description="最小经度")
    max_lon: float = Field(description="最大经度")


class TrackMultipleFlightsSkillInput(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    flight_numbers: list = Field(
        description="航班呼号列表，例如：['CCA1234','CSN5678']"
    )
    date: str = Field(default=None, description="日期（可选）")


class FlightWeatherByLocationSkillInput(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    latitude: float = Field(description="纬度，例如：39.9042")
    longitude: float = Field(description="经度，例如：116.4074")
    start_date: str = Field(default=None, description="开始日期（可选）")
    end_date: str = Field(default=None, description="结束日期（可选）")


class FlightWeatherByCitySkillInput(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    city_name: str = Field(description="城市名称，例如：北京、上海、武汉")
    start_date: str = Field(default=None, description="开始日期（可选）")
    end_date: str = Field(default=None, description="结束日期（可选）")


# ==================== 航班工具 StructuredTool 定义 ====================

flight_search_skill = StructuredTool.from_function(
    func=_flight_search_func,
    name="flight_search_tool",
    description="""【航班查询】搜索航班路线。当用户询问以下问题时使用：
- "查一下北京到上海的航班"
- "明天北京飞广州有哪些航班"
- "帮我看看4月5号上海到深圳的机票"
- "航班查询"
- "机票查询"

返回航班列表，包含航班号、出发到达时间、价格等信息。

重要提示：查询结果仅供参考，建议打开携程旅行/去哪儿等App详细确认航班和价格。""",
    args_schema=FlightSearchSkillInput,
    metadata={"allowed_agents": AgentType.all()},
)

flight_transfer_skill = StructuredTool.from_function(
    func=_flight_transfer_func,
    name="flight_transfer_tool",
    description="""【航班中转查询】查询航班中转方案。当直达航班不可用时，查询经中转地的联程航班：
- "北京到纽约怎么中转"
- "帮我看看怎么从广州飞伦敦"
- "没有直飞，有没有中转方案"

返回中转航班方案，包含两段航班信息和中转时间。""",
    args_schema=FlightTransferSkillInput,
    metadata={"allowed_agents": AgentType.all()},
)

flight_info_skill = StructuredTool.from_function(
    func=_flight_info_func,
    name="flight_info_tool",
    description="""【航班详情查询】根据航班号查询航班详细信息：
- "CA1234航班详情"
- "这趟航班几点到"
- "帮我查下MU5678的信息"

返回航班详细信息，包含座位配置、价格、天气等。""",
    args_schema=FlightInfoSkillInput,
    metadata={"allowed_agents": AgentType.all()},
)

flight_status_skill = StructuredTool.from_function(
    func=_flight_status_func,
    name="flight_status_tool",
    description="""【航班实时状态】使用OpenSky Network查询航班实时位置和状态：
- "CA1234现在在哪"
- "这架飞机飞到哪里了"
- "航班实时位置"

注意：仅支持实时数据，返回航班当前位置、高度、速度等信息。""",
    args_schema=FlightStatusSkillInput,
    metadata={"allowed_agents": AgentType.all()},
)

airport_flights_skill = StructuredTool.from_function(
    func=_airport_flights_func,
    name="airport_flights_tool",
    description="""【机场航班查询】查询指定机场周边30公里范围内的航班：
- "北京首都机场现在有哪些航班"
- "上海浦东机场的起飞航班"
- "帮我看看CAN有哪些航班"

支持主要机场代码如PEK、PVG、CAN等。""",
    args_schema=AirportFlightsSkillInput,
    metadata={"allowed_agents": AgentType.all()},
)

flights_in_area_skill = StructuredTool.from_function(
    func=_flights_in_area_func,
    name="flights_in_area_tool",
    description="""【区域航班查询】查询指定地理区域内的所有航班：
- "北京区域有哪些航班"
- "帮我看看这个空域的飞机"

参数为边界框坐标（最小纬度,最大纬度,最小经度,最大经度）。""",
    args_schema=FlightsInAreaSkillInput,
    metadata={"allowed_agents": AgentType.all()},
)

track_multiple_flights_skill = StructuredTool.from_function(
    func=_track_multiple_flights_func,
    name="track_multiple_flights_tool",
    description="""【批量航班跟踪】同时查询多个航班的实时状态：
- "帮我同时查一下CA1234和MU5678"
- "这几个航班现在都在哪"

传入航班呼号列表，同时返回多个航班的位置信息。""",
    args_schema=TrackMultipleFlightsSkillInput,
    metadata={"allowed_agents": AgentType.all()},
)

flight_weather_by_location_skill = StructuredTool.from_function(
    func=_flight_weather_by_location_func,
    name="flight_weather_by_location_tool",
    description="""【航班天气查询】根据经纬度查询天气信息，用于出发地/目的地天气：
- "北京现在天气怎么样"
- "上海明天天气如何"
- "帮我查下广州的天气"

返回经纬度对应地点的天气预报。""",
    args_schema=FlightWeatherByLocationSkillInput,
    metadata={"allowed_agents": AgentType.all()},
)

flight_weather_by_city_skill = StructuredTool.from_function(
    func=_flight_weather_by_city_func,
    name="flight_weather_by_city_tool",
    description="""【城市天气查询】根据城市名查询天气信息：
- "北京天气"
- "上海明天什么天气"
- "广州最近天气怎么样"

返回城市的天气预报，包含温度、风力等信息。""",
    args_schema=FlightWeatherByCitySkillInput,
    metadata={"allowed_agents": AgentType.all()},
)

# ==================== Skill注册中心 ====================


class SkillRegistry:
    """
    Skill注册中心 - LangChain标准

    统一管理所有StructuredTool，支持：
    - 按Agent类型获取可用Skill
    - Skill元数据管理
    """

    _instance = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._initialized = False
        return cls._instance

    def __init__(self):
        if self._initialized:
            return
        self._skills: Dict[str, BaseTool] = {}
        self._init_skills()
        self._initialized = True
        logger.info(f"SkillRegistry初始化完成，共 {len(self._skills)} 个Skill")

    def _init_skills(self):
        """初始化所有Skill"""
        skill_list = [
            weather_skill,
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
            # 航班查询工具
            flight_search_skill,
            flight_transfer_skill,
            flight_info_skill,
            flight_status_skill,
            airport_flights_skill,
            flights_in_area_skill,
            track_multiple_flights_skill,
            flight_weather_by_location_skill,
            flight_weather_by_city_skill,
            # 计算器工具
            calc_basic_skill,
            calc_sqrt_skill,
            calc_mean_skill,
            calc_sum_skill,
            calc_gcd_skill,
            calc_factorial_skill,
            calc_circle_skill,
            calc_loan_skill,
            calc_compound_interest_skill,
            calc_convert_skill,
            # 政策查询工具
            policy_search_skill,
            policy_fulltext_skill,
            # 其他工具
            websearch_skill,
            bazi_skill,
            anti_fraud_skill,
        ]
        for skill in skill_list:
            self._skills[skill.name] = skill
            logger.info(f"Skill注册: {skill.name}")

    def get_skill(self, name: str) -> Optional[BaseTool]:
        """获取指定Skill"""
        return self._skills.get(name)

    def get_all_skills(self) -> List[BaseTool]:
        """获取所有Skill"""
        return list(self._skills.values())

    def get_skills_by_agent(self, agent_type: str) -> List[BaseTool]:
        """获取Agent可用的Skill列表"""
        available = []
        for skill in self._skills.values():
            allowed = skill.metadata.get("allowed_agents", set())
            if allowed == AgentType.all() or agent_type in allowed:
                available.append(skill)
        return available

    def list_skills(self) -> List[Dict[str, Any]]:
        """列出所有Skill"""
        return [
            {
                "name": s.name,
                "description": s.description[:100] + "...",
                "allowed_agents": list(s.metadata.get("allowed_agents", set())),
            }
            for s in self._skills.values()
        ]


# 全局单例
_registry: Optional[SkillRegistry] = None


def get_skill_registry() -> SkillRegistry:
    """获取SkillRegistry单例"""
    global _registry
    if _registry is None:
        _registry = SkillRegistry()
    return _registry


# ==================== 兼容旧接口 ====================


def get_mcp_tools() -> List[BaseTool]:
    """获取所有MCP工具（兼容旧接口）"""
    return get_skill_registry().get_all_skills()


def get_tools_by_agent(agent_type: str) -> List[BaseTool]:
    """获取Agent可用的工具"""
    return get_skill_registry().get_skills_by_agent(agent_type)


def get_all_tools() -> List[BaseTool]:
    """获取所有工具"""
    return get_skill_registry().get_all_skills()


__all__ = [
    "AgentType",
    "SkillRegistry",
    "get_skill_registry",
    "get_mcp_tools",
    "get_tools_by_agent",
    "get_all_tools",
    # Tools
    "weather_skill",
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
    # 航班查询工具
    "flight_search_skill",
    "flight_transfer_skill",
    "flight_info_skill",
    "flight_status_skill",
    "airport_flights_skill",
    "flights_in_area_skill",
    "track_multiple_flights_skill",
    "flight_weather_by_location_skill",
    "flight_weather_by_city_skill",
    # 计算器工具
    "calc_basic_skill",
    "calc_sqrt_skill",
    "calc_mean_skill",
    "calc_sum_skill",
    "calc_gcd_skill",
    "calc_factorial_skill",
    "calc_circle_skill",
    "calc_loan_skill",
    "calc_compound_interest_skill",
    "calc_convert_skill",
    # 政策查询工具
    "policy_search_skill",
    "policy_fulltext_skill",
    # 其他工具
    "websearch_skill",
    "bazi_skill",
    "anti_fraud_skill",
    # Schema
    "WeatherSkillInput",
    "GeoSkillInput",
    "RegeocodeSkillInput",
    "TextSearchSkillInput",
    "AroundSearchSkillInput",
    "DrivingRouteSkillInput",
    "WalkingRouteSkillInput",
    "TransitRouteSkillInput",
    "BicyclingRouteSkillInput",
    "DistanceSkillInput",
    "NaviSkillInput",
    "TakeTaxiSkillInput",
    "IpLocationSkillInput",
    "SearchDetailSkillInput",
    "ExpressSkillInput",
    "ExpressCompanySkillInput",
    "ExpressIdentifySkillInput",
    "WebSearchSkillInput",
    "BaziSkillInput",
    "TTSSkillInput",
    "AntiFraudSkillInput",
    # 航班Schema
    "FlightSearchSkillInput",
    "FlightTransferSkillInput",
    "FlightInfoSkillInput",
    "FlightStatusSkillInput",
    "AirportFlightsSkillInput",
    "FlightsInAreaSkillInput",
    "TrackMultipleFlightsSkillInput",
    "FlightWeatherByLocationSkillInput",
    "FlightWeatherByCitySkillInput",
]
