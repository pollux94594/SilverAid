"""
Agent 基类 - 流式输出版本

直接调用 OpenAI 流式 API，实现真正的 token 级流式输出

架构说明：
- BaseAgent: 所有Agent的基类，提供流式输出能力
- stream(): 核心方法，生成器函数，逐token yield到SSE响应
- _execute_tool(): 在线程池中执行工具，避免阻塞事件循环
- _chat_completion_stream(): 调用LLM API的包装器，处理流式响应

设计考量：
1. 使用 async generator 实现真正的流式输出
2. 工具执行使用 run_in_executor 避免阻塞事件循环
3. 每个工具执行有 30 秒超时，防止永久阻塞
4. 历史消息最多保留 10 条，避免上下文过长
"""

import os
import json
import logging
import asyncio
import httpx
from typing import List, Optional
from datetime import datetime

from tools import get_tools_by_agent
from prompts import get_prompt_template
from users.user_store import UserStore

logger = logging.getLogger(__name__)


# ==================== 全局配置 ====================

# 打字机效果配置：每字符延迟（毫秒）
# 设置为 0 表示即时流式输出，Token到达立即发送到前端
TYPING_DELAY_MS = 0

# 工具调用循环最大轮数
# 防止LLM陷入无限循环调用工具
MAX_TOOL_CALL_TURNS = 15

# 历史消息保留条数
# 只传递最近的消息给LLM，避免上下文过长
MAX_HISTORY_MESSAGES = 10

# 工具执行结果最大长度（字符）
# 避免返回过长结果影响后续处理
MAX_TOOL_RESULT_LENGTH = 2000


# ==================== 时间上下文 ====================


def get_time_context() -> str:
    """获取当前时间上下文"""
    now = datetime.now()
    hour = now.hour

    if 5 <= hour < 12:
        period = "早上"
    elif 12 <= hour < 14:
        period = "中午"
    elif 14 <= hour < 18:
        period = "下午"
    elif 18 <= hour < 22:
        period = "晚上"
    else:
        period = "深夜"

    return f"\n\n【系统时间】{now.strftime('%Y年%m月%d日')} {period} {now.strftime('%H:%M:%S')}（北京时间）"


# ==================== Base Agent ====================


class BaseAgent:
    """
    Agent 基类 - 流式输出版本

    直接调用 OpenAI 流式 API，实现真正的 token 级流式输出
    """

    agent_type: str = "base"

    def __init__(
        self,
        temperature: float = 0.7,
        verbose: bool = False,
    ):
        self.temperature = temperature
        self.verbose = verbose

        # 获取配置
        self.tools = get_tools_by_agent(self.agent_type)
        self.prompt = get_prompt_template(self.agent_type)

        logger.info(
            f"[Agent] {self.__class__.__name__} 初始化完成，工具: {[t.name for t in self.tools]}"
        )

    def _build_system_message(self, user_location: str = "北京") -> str:
        """构建系统消息"""
        time_context = get_time_context()

        # 获取用户位置上下文
        location_context = f"\n\n【用户当前位置】{user_location}"

        # 获取工具描述
        tools_desc = ""
        if self.tools:
            tools_desc = "\n\n【可用工具】\n"
            for t in self.tools:
                tools_desc += f"- {t.name}: {t.description}\n"

        return self.prompt + location_context + time_context + tools_desc

    def _tools_to_api_format(self) -> List[dict]:
        """将工具转换为API格式"""
        if not self.tools:
            return []

        tools = []
        for tool in self.tools:
            # 解析Pydantic模型的schema
            schema = (
                tool.args_schema.schema()
                if hasattr(tool, "args_schema") and tool.args_schema
                else {}
            )

            properties = schema.get("properties", {})
            required = schema.get("required", [])

            # 构建参数描述
            params_desc = {}
            for param_name, param_info in properties.items():
                params_desc[param_name] = {
                    "type": param_info.get("type", "string"),
                    "description": param_info.get("description", ""),
                }

            tools.append(
                {
                    "type": "function",
                    "function": {
                        "name": tool.name,
                        "description": tool.description[:500],  # 限制描述长度
                        "parameters": {
                            "type": "object",
                            "properties": params_desc,
                            "required": required,
                        },
                    },
                }
            )

        return tools

    async def _execute_tool(self, tool_name: str, arguments: dict) -> str:
        """
        执行工具（在线程池中执行，避免阻塞事件循环）

        Args:
            tool_name: 工具名称
            arguments: 工具参数字典

        Returns:
            工具执行结果的字符串形式，最多2000字符

        Note:
            使用 asyncio.get_event_loop().run_in_executor() 在线程池中执行
            同步的 tool.invoke()，避免阻塞主事件循环。
            工具执行有 30 秒超时，防止永久阻塞。
        """
        # 工具执行超时时间（秒）
        TOOL_EXECUTION_TIMEOUT = 60.0

        try:
            for tool in self.tools:
                if tool.name == tool_name:
                    # 在线程池中执行同步工具，避免阻塞事件循环
                    loop = asyncio.get_event_loop()
                    try:
                        # 使用 wait_for 添加超时保护
                        result = await asyncio.wait_for(
                            loop.run_in_executor(None, tool.invoke, arguments),
                            timeout=TOOL_EXECUTION_TIMEOUT,
                        )
                    except asyncio.TimeoutError:
                        logger.error(
                            f"[Tool] 执行超时: {tool_name} (>{TOOL_EXECUTION_TIMEOUT}秒)"
                        )
                        return f"工具执行超时（超过{TOOL_EXECUTION_TIMEOUT}秒），请重试或简化请求"

                    logger.info(f"[Tool] 执行成功: {tool_name}")
                    return str(result)[:MAX_TOOL_RESULT_LENGTH]  # 限制结果长度
            return f"未找到工具: {tool_name}"
        except Exception as e:
            logger.error(f"[Tool] 执行失败: {tool_name}, 错误: {e}")
            return f"工具执行失败: {str(e)}"

    async def _chat_completion_stream(self, messages: list, tools: list = None):
        """调用API - 真正的流式输出"""
        model_name = os.getenv("LLM_MODEL", "Qwen/Qwen3-Omni-30B-A3B-Instruct")
        api_key = os.getenv("LLM_API_KEY", "")
        base_url = os.getenv("LLM_BASE_URL", "https://api.siliconflow.cn/v1")

        request_json = {
            "model": model_name,
            "messages": messages,
            "stream": True,
            "temperature": self.temperature,
        }

        if tools:
            request_json["tools"] = tools

        content = ""
        tool_calls_accumulated = []

        async with httpx.AsyncClient(timeout=120.0) as http_client:
            headers = {"Content-Type": "application/json"}
            if api_key:
                headers["Authorization"] = f"Bearer {api_key}"

            async with http_client.stream(
                "POST",
                f"{base_url}/chat/completions",
                headers=headers,
                json=request_json,
            ) as response:
                logger.info(f"[Stream] API响应状态: {response.status_code}")

                async for line in response.aiter_lines():
                    if line.startswith("data: "):
                        data_str = line[6:]
                        if data_str == "[DONE]":
                            break
                        try:
                            data = json.loads(data_str)
                            delta = data.get("choices", [{}])[0].get("delta", {})

                            # 获取文本内容 - 实时yield
                            if delta.get("content"):
                                chunk = delta["content"]
                                content += chunk
                                yield {"type": "content", "content": chunk}
                            if delta.get("reasoning_content"):
                                chunk = delta["reasoning_content"]
                                content += chunk
                                yield {"type": "reasoning", "content": chunk}

                            # 获取工具调用 - 累积处理
                            if delta.get("tool_calls"):
                                for tc in delta["tool_calls"]:
                                    index = tc.get("index", 0)
                                    while len(tool_calls_accumulated) <= index:
                                        tool_calls_accumulated.append({})

                                    func = tc.get("function", {})

                                    if func.get("name"):
                                        if (
                                            "function"
                                            not in tool_calls_accumulated[index]
                                        ):
                                            tool_calls_accumulated[index] = {
                                                "function": {}
                                            }
                                        tool_calls_accumulated[index]["function"][
                                            "name"
                                        ] = func["name"]

                                    if func.get("arguments"):
                                        if (
                                            "function"
                                            not in tool_calls_accumulated[index]
                                        ):
                                            tool_calls_accumulated[index] = {
                                                "function": {}
                                            }
                                        if (
                                            "arguments"
                                            not in tool_calls_accumulated[index][
                                                "function"
                                            ]
                                        ):
                                            tool_calls_accumulated[index]["function"][
                                                "arguments"
                                            ] = ""
                                        tool_calls_accumulated[index]["function"][
                                            "arguments"
                                        ] += func["arguments"]

                                    if tc.get("id"):
                                        tool_calls_accumulated[index]["id"] = tc["id"]
                                    if tc.get("type"):
                                        tool_calls_accumulated[index]["type"] = tc[
                                            "type"
                                        ]
                                    tool_calls_accumulated[index]["index"] = index
                        except json.JSONDecodeError as e:
                            logger.warning(f"[Stream] JSON解析失败: {e}")
                        except Exception as e:
                            logger.warning(f"[Stream] 工具调用解析失败: {e}")

                # 返回完整的工具调用信息（如果有）
                if tool_calls_accumulated:
                    yield {
                        "type": "tool_calls",
                        "tool_calls": tool_calls_accumulated,
                        "content": content,
                    }

                logger.info(
                    f"[Stream] API响应解析完成: content_len={len(content)}, tool_calls_count={len(tool_calls_accumulated) if tool_calls_accumulated else 0}"
                )

    async def _chat_completion(
        self, messages: list, tools: list = None, stream: bool = True
    ):
        """调用API（保留兼容性）"""
        model_name = os.getenv("LLM_MODEL", "Qwen/Qwen3-Omni-30B-A3B-Instruct")
        api_key = os.getenv("LLM_API_KEY", "")
        base_url = os.getenv("LLM_BASE_URL", "https://api.siliconflow.cn/v1")

        request_json = {
            "model": model_name,
            "messages": messages,
            "stream": stream,
            "temperature": self.temperature,
        }

        if tools:
            request_json["tools"] = tools

        async with httpx.AsyncClient(timeout=120.0) as http_client:
            headers = {"Content-Type": "application/json"}
            if api_key:
                headers["Authorization"] = f"Bearer {api_key}"

            async with http_client.stream(
                "POST",
                f"{base_url}/chat/completions",
                headers=headers,
                json=request_json,
            ) as response:
                logger.info(f"[Stream] API响应状态: {response.status_code}")

                content = ""
                tool_calls_accumulated = []

                async for line in response.aiter_lines():
                    if line.startswith("data: "):
                        data_str = line[6:]
                        if data_str == "[DONE]":
                            break
                        try:
                            data = json.loads(data_str)
                            delta = data.get("choices", [{}])[0].get("delta", {})

                            if delta.get("content"):
                                content += delta["content"]
                            if delta.get("reasoning_content"):
                                content += delta["reasoning_content"]

                            if delta.get("tool_calls"):
                                for tc in delta["tool_calls"]:
                                    index = tc.get("index", 0)
                                    while len(tool_calls_accumulated) <= index:
                                        tool_calls_accumulated.append({})

                                    func = tc.get("function", {})

                                    if func.get("name"):
                                        if (
                                            "function"
                                            not in tool_calls_accumulated[index]
                                        ):
                                            tool_calls_accumulated[index] = {
                                                "function": {}
                                            }
                                        tool_calls_accumulated[index]["function"][
                                            "name"
                                        ] = func["name"]

                                    if func.get("arguments"):
                                        if (
                                            "function"
                                            not in tool_calls_accumulated[index]
                                        ):
                                            tool_calls_accumulated[index] = {
                                                "function": {}
                                            }
                                        if (
                                            "arguments"
                                            not in tool_calls_accumulated[index][
                                                "function"
                                            ]
                                        ):
                                            tool_calls_accumulated[index]["function"][
                                                "arguments"
                                            ] = ""
                                        tool_calls_accumulated[index]["function"][
                                            "arguments"
                                        ] += func["arguments"]

                                    if tc.get("id"):
                                        tool_calls_accumulated[index]["id"] = tc["id"]
                                    if tc.get("type"):
                                        tool_calls_accumulated[index]["type"] = tc[
                                            "type"
                                        ]
                                    tool_calls_accumulated[index]["index"] = index
                        except json.JSONDecodeError as e:
                            logger.warning(f"[Stream] JSON解析失败: {e}")
                        except Exception as e:
                            logger.warning(f"[Stream] 工具调用解析失败: {e}")

                logger.info(
                    f"[Stream] API响应解析完成: content_len={len(content)}, tool_calls_count={len(tool_calls_accumulated) if tool_calls_accumulated else 0}"
                )
                return {
                    "content": content,
                    "tool_calls": tool_calls_accumulated
                    if tool_calls_accumulated
                    else None,
                }

    async def stream(
        self,
        message: str,
        history: Optional[List[dict]] = None,
        thread_id: str = "default",
        image: Optional[str] = None,
        user_id: str = None,
    ):
        """
        流式输出 - 支持 Function Calling

        实现 ReAct 模式：LLM决定是否调用工具，工具结果反馈给LLM继续处理
        """
        try:
            # 获取用户位置信息
            user_location = "北京"
            if user_id:
                try:
                    user_store = UserStore()
                    user_info = user_store.get_user(user_id)
                    if user_info and hasattr(user_info, "basic"):
                        user_location = user_info.basic.get("location", "北京")
                except Exception as e:
                    logger.warning(f"获取用户位置失败: {e}")

            # 构建消息
            messages = []

            # 添加系统消息
            system_msg = self._build_system_message(user_location)
            messages.append({"role": "system", "content": system_msg})

            # 添加历史记录
            if history:
                for msg in history[-MAX_HISTORY_MESSAGES:]:
                    role = msg.get("role", "user")
                    content = msg.get("content", "")
                    messages.append({"role": role, "content": content})

            # 添加当前消息
            if image:
                messages.append(
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "image_url",
                                "image_url": {"url": f"data:image/jpeg;base64,{image}"},
                            },
                            {"type": "text", "text": message},
                        ],
                    }
                )
            else:
                messages.append({"role": "user", "content": message})

            # 转换为API格式的工具
            tools_api = self._tools_to_api_format()
            logger.info(f"[Stream] 模型调用，工具数量: {len(tools_api)}")

            # Function Calling 循环（最多15轮）
            max_turns = MAX_TOOL_CALL_TURNS
            for turn in range(max_turns):
                assistant_content = ""
                tool_calls = None

                # 调用流式API
                async for chunk in self._chat_completion_stream(
                    messages, tools=tools_api if tools_api else None
                ):
                    if chunk["type"] == "content":
                        # 实时输出文本内容
                        assistant_content += chunk["content"]
                        content_json = json.dumps(chunk["content"], ensure_ascii=False)
                        yield f'data: {{"content": {content_json}, "done": false}}\n\n'
                    elif chunk["type"] == "tool_calls":
                        # 收集工具调用信息
                        tool_calls = chunk["tool_calls"]
                        assistant_content = chunk["content"]

                logger.info(
                    f"[Stream] 第{turn + 1}轮调用完成: tool_calls={tool_calls is not None}, content_len={len(assistant_content)}"
                )

                # 检查是否有工具调用
                if tool_calls:
                    logger.info(f"[Tool] 检测到 {len(tool_calls)} 个工具调用")

                    # 解析工具调用
                    for tool_call in tool_calls:
                        func_name = tool_call.get("function", {}).get("name")
                        func_args = tool_call.get("function", {}).get("arguments", {})

                        # 解析参数（可能是字符串或字典）
                        if isinstance(func_args, str):
                            try:
                                func_args = json.loads(func_args)
                            except json.JSONDecodeError as e:
                                logger.error(
                                    f"[Tool] 参数JSON解析失败: {e}, 原始字符串: {func_args[:100]}"
                                )
                                func_args = {}
                            except Exception as e:
                                logger.error(f"[Tool] 参数解析异常: {e}")
                                func_args = {}

                        # 添加助手消息
                        messages.append(
                            {
                                "role": "assistant",
                                "content": assistant_content,
                                "tool_calls": [tool_call],
                            }
                        )

                        # 发送工具开始调用提示（符合前端格式）
                        tool_json = json.dumps(func_name, ensure_ascii=False)
                        yield f'data: {{"type": "tool_start", "tool": {tool_json}, "done": false}}\n\n'

                        # 执行工具
                        tool_result = await self._execute_tool(func_name, func_args)

                        # 发送工具结果（符合前端格式）
                        tool_json2 = json.dumps(func_name, ensure_ascii=False)
                        result_json = json.dumps(tool_result, ensure_ascii=False)
                        yield f'data: {{"type": "tool_result", "tool": {tool_json2}, "content": {result_json}, "done": false}}\n\n'

                        # 添加工具结果消息
                        messages.append(
                            {
                                "role": "tool",
                                "tool_call_id": tool_call.get("id", ""),
                                "name": func_name,
                                "content": tool_result,
                            }
                        )

                        logger.info(f"[Tool] {func_name} 执行完成，继续下一轮")

                    # 继续下一轮
                    continue

                # 没有工具调用，结束
                break

            # 流式结束
            yield f'data: {{"content": "", "done": true}}\n\n'
            logger.info(f"[Agent] Stream 完成")

        except Exception as e:
            logger.error(f"Agent流式输出失败: {e}")
            import traceback

            logger.error(traceback.format_exc())
            error_json = json.dumps(str(e), ensure_ascii=False)
            yield f'data: {{"error": {error_json}, "done": true}}\n\n'


# ==================== 导出 ====================

__all__ = ["BaseAgent", "get_time_context"]
