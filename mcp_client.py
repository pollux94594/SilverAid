"""
MCP客户端模块 - 阿里云百炼MCP服务集成
基于JSON-RPC 2.0协议，实现标准化工具调用

架构说明：
- MCPToolRegistry: MCP服务注册中心，管理所有MCP客户端连接
- MCPClient: 封装与单个MCP服务的通信，支持HTTP和Subprocess两种传输方式
- MCPServiceUnavailableError/TimeoutError: 异常类，用于处理服务不可用和超时情况

MCP服务发现机制：
1. 优先从工具缓存加载已发现的服务和工具列表
2. 运行时通过服务名称解析对应的MCP服务端点
3. 支持延迟初始化，按需创建MCP客户端连接
"""

import json
import logging
import os
import time
import sys
import threading
from pathlib import Path
from typing import Dict, List, Optional, Any, Callable
from dataclasses import dataclass, field, asdict
from enum import Enum
from dotenv import load_dotenv
import requests
from datetime import datetime

# 添加项目根目录到sys.path以导入utils模块（避免循环依赖）
_project_root = Path(__file__).parent
if str(_project_root) not in sys.path:
    sys.path.insert(0, str(_project_root))

from utils.encoding import fix_encoding

load_dotenv()

# ==================== 日志配置 ====================

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)

# ==================== 配置 ====================

BAIDLIAN_API_KEY = os.getenv("BAIDLIAN_API_KEY", "")
BAIDLIAN_BASE_URL = "https://dashscope.aliyuncs.com/api/v1/mcps"

# MCP服务配置
MCP_SERVICES: Dict[str, Dict[str, Any]] = {
    "amap-maps": {
        "url": f"{BAIDLIAN_BASE_URL}/amap-maps/mcp",
        "name": "高德地图",
        "timeout": 3,
        "retry": 2,
        "description": "查询天气、地点、导航路线",
    },
    "bazi": {
        "url": f"{BAIDLIAN_BASE_URL}/market-cmapi011212/mcp",
        "name": "八字排盘",
        "timeout": 10,
        "retry": 2,
        "description": "八字算命、排盘分析",
    },
    "express": {
        "url": f"{BAIDLIAN_BASE_URL}/market-cmapi021863/mcp",
        "name": "快递查询",
        "timeout": 5,
        "retry": 2,
        "description": "快递物流查询",
    },
    "tts": {
        "url": f"{BAIDLIAN_BASE_URL}/QwenTextToSpeech/mcp",
        "name": "语音合成",
        "timeout": 10,
        "retry": 2,
        "description": "文字转语音",
    },
    "websearch": {
        "url": f"{BAIDLIAN_BASE_URL}/WebSearch/mcp",
        "name": "联网搜索",
        "timeout": 8,
        "retry": 2,
        "description": "网络信息搜索",
    },
    "stt": {
        "url": f"{BAIDLIAN_BASE_URL}/SpeechToText/mcp",
        "name": "语音识别",
        "timeout": 10,
        "retry": 2,
        "description": "语音转文字",
    },
    "12306": {
        "url": "http://localhost:8080/mcp",
        "name": "12306火车票",
        "timeout": 60,
        "retry": 2,
        "description": "12306火车票查询",
    },
    "calculator": {
        "type": "subprocess",
        "command": "mcp-calculator",
        "name": "计算器",
        "timeout": 10,
        "description": "数学计算器（基础/三角/统计/金融/几何等）",
    },
    "china-policy": {
        "type": "subprocess",
        "command": "node",
        "args": ["build/index.js"],
        "cwd": os.path.join(os.getcwd(), "china-policy-mcp"),
        "name": "中央政策查询",
        "timeout": 15,
        "description": "国务院政策检索与解析（政策列表/正文抓取）",
    },
}


class MCPError(Exception):
    """MCP异常基类"""

    def __init__(self, code: int, message: str, service: str = ""):
        self.code = code
        self.message = message
        self.service = service
        super().__init__(f"[{service}] MCP错误 {code}: {message}")


class MCPTimeoutError(MCPError):
    """MCP超时"""

    def __init__(self, service: str, timeout: int):
        super().__init__(2001, f"调用超时({timeout}s)", service)


class MCPServiceUnavailableError(MCPError):
    """MCP服务不可用"""

    def __init__(self, service: str):
        super().__init__(2002, "服务不可用", service)


class MCPFallbackError(MCPError):
    """MCP降级触发"""

    def __init__(self, service: str, original_error: str):
        super().__init__(2003, f"降级触发: {original_error}", service)


@dataclass
class MCPTool:
    """MCP工具定义"""

    name: str
    description: str
    input_schema: Dict[str, Any]
    service: str


@dataclass
class MCPToolResult:
    """MCP工具执行结果"""

    success: bool
    result: Optional[Any] = None
    error: Optional[str] = None
    service: str = ""
    duration_ms: int = 0


@dataclass
class MCPToolCall:
    """MCP工具调用请求"""

    tool: str
    params: Dict[str, Any] = field(default_factory=dict)


# ==================== 工具缓存管理器 ====================


class MCPToolCache:
    """
    MCP工具列表缓存管理器

    功能:
    - 从MCP服务发现并缓存工具列表
    - 保存到本地JSON文件
    - 快速加载缓存，无需网络请求
    - 支持缓存失效和刷新
    """

    CACHE_FILE = "data/mcp_tools_cache.json"
    CACHE_VERSION = "1.0"

    def __init__(self):
        self._cache_dir = Path("data")
        self._cache_file = self._cache_dir / "mcp_tools_cache.json"
        self._tools_cache: Dict[str, Dict[str, Any]] = {}
        self._services_cache: Dict[str, Dict[str, Any]] = {}
        self._load_from_disk()

    def _load_from_disk(self) -> bool:
        """从磁盘加载缓存"""
        if not self._cache_file.exists():
            logger.info("MCP工具缓存文件不存在，将创建新缓存")
            return False

        try:
            with open(self._cache_file, "r", encoding="utf-8") as f:
                data = json.load(f)

            # 验证缓存版本
            if data.get("version") != self.CACHE_VERSION:
                logger.warning(
                    f"缓存版本不匹配({data.get('version')} != {self.CACHE_VERSION})，将刷新缓存"
                )
                return False

            self._tools_cache = data.get("tools", {})
            self._services_cache = data.get("services", {})
            logger.info(f"MCP工具缓存加载成功: {len(self._tools_cache)}个工具")
            return True

        except (json.JSONDecodeError, IOError) as e:
            logger.error(f"MCP工具缓存加载失败: {e}")
            return False

    def _save_to_disk(self) -> bool:
        """保存缓存到磁盘"""
        try:
            self._cache_dir.mkdir(parents=True, exist_ok=True)

            data = {
                "version": self.CACHE_VERSION,
                "updated_at": datetime.now().isoformat(),
                "tools": self._tools_cache,
                "services": self._services_cache,
            }

            with open(self._cache_file, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)

            logger.info(f"MCP工具缓存已保存: {len(self._tools_cache)}个工具")
            return True

        except IOError as e:
            logger.error(f"MCP工具缓存保存失败: {e}")
            return False

    def update_tools(self, service_name: str, tools: List[MCPTool]) -> None:
        """
        更新指定服务的工具缓存

        Args:
            service_name: 服务名称
            tools: 工具列表
        """
        self._tools_cache[service_name] = {
            "tools": [
                {
                    "name": t.name,
                    "description": t.description,
                    "input_schema": t.input_schema,
                    "service": t.service,
                }
                for t in tools
            ],
            "updated_at": datetime.now().isoformat(),
        }

    def update_service_info(self, service_name: str, info: Dict[str, Any]) -> None:
        """
        更新服务信息缓存

        Args:
            service_name: 服务名称
            info: 服务配置信息
        """
        self._services_cache[service_name] = {
            **info,
            "cached_at": datetime.now().isoformat(),
        }

    def get_tools(self, service_name: str = None) -> Dict[str, Any]:
        """
        获取工具缓存

        Args:
            service_name: 服务名称，None则返回所有

        Returns:
            工具字典
        """
        if service_name:
            return self._tools_cache.get(service_name, {}).get("tools", [])
        return self._tools_cache

    def get_services(self) -> Dict[str, Any]:
        """获取服务缓存"""
        return self._services_cache.copy()

    def get_all_tools_flat(self) -> List[Dict[str, Any]]:
        """
        获取扁平化的所有工具列表

        Returns:
            工具列表
        """
        result = []
        for service, data in self._tools_cache.items():
            for tool in data.get("tools", []):
                result.append({**tool, "service_name": service})
        return result

    def get_tool_by_name(self, tool_name: str) -> Optional[Dict[str, Any]]:
        """
        根据工具名查找工具信息

        Args:
            tool_name: 工具名称

        Returns:
            工具信息，未找到返回None
        """
        for service, data in self._tools_cache.items():
            for tool in data.get("tools", []):
                if tool.get("name") == tool_name:
                    return {**tool, "service_name": service}
        return None

    def save(self) -> bool:
        """保存缓存到磁盘"""
        return self._save_to_disk()

    def clear(self) -> None:
        """清空缓存"""
        self._tools_cache.clear()
        self._services_cache.clear()
        if self._cache_file.exists():
            self._cache_file.unlink()
        logger.info("MCP工具缓存已清空")

    def refresh(self) -> bool:
        """刷新缓存（先清空再保存空缓存）"""
        self.clear()
        return self._save_to_disk()

    def is_empty(self) -> bool:
        """检查缓存是否为空"""
        return len(self._tools_cache) == 0

    def get_cache_info(self) -> Dict[str, Any]:
        """
        获取缓存信息

        Returns:
            缓存统计信息
        """
        total_tools = sum(
            len(data.get("tools", [])) for data in self._tools_cache.values()
        )
        return {
            "version": self.CACHE_VERSION,
            "cache_file": str(self._cache_file),
            "services_count": len(self._tools_cache),
            "tools_count": total_tools,
            "is_empty": self.is_empty(),
        }


# ==================== MCP客户端 ====================


class MCPClient:
    """
    MCP标准客户端

    实现JSON-RPC 2.0协议，支持:
    - initialize: 握手初始化
    - listTools: 能力发现
    - tools/call: 工具调用
    """

    def __init__(self, service_name: str):
        self.service_name = service_name
        self.service_config = MCP_SERVICES.get(service_name)
        if not self.service_config:
            raise ValueError(f"未知MCP服务: {service_name}")

        self.url = self.service_config["url"]
        self.timeout = self.service_config.get("timeout", 5)
        self.retry = self.service_config.get("retry", 2)
        self._headers = {
            "Authorization": f"Bearer {BAIDLIAN_API_KEY}",
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        }
        self._initialized = False
        self._tools: List[MCPTool] = []
        self._session_id = None

    def _rpc_request(
        self, method: str, params: Dict[str, Any] = None, req_id: int = 1
    ) -> Dict[str, Any]:
        """
        发送JSON-RPC 2.0请求

        Args:
            method: RPC方法名
            params: 参数字典
            req_id: 请求ID

        Returns:
            响应字典
        """
        payload = {"jsonrpc": "2.0", "id": req_id, "method": method}
        if params:
            payload["params"] = params

        logger.debug(f"MCP请求 [{self.service_name}]: {method}")

        for attempt in range(self.retry + 1):
            try:
                start_time = time.time()
                response = requests.post(
                    self.url, json=payload, headers=self._headers, timeout=self.timeout
                )
                duration_ms = int((time.time() - start_time) * 1000)

                if response.status_code == 200:
                    # 解析SSE或JSON响应
                    content_type = response.headers.get("Content-Type", "")
                    if "text/event-stream" in content_type:
                        # SSE格式响应 - 使用原始字节并尝试多种编码
                        import re

                        raw_text = response.text  # 先用默认编码获取文本
                        data_matches = re.findall(r"data:\s*(.+)", raw_text)
                        if data_matches:
                            json_str = data_matches[0]
                            # 尝试用不同编码解析
                            parsed = None
                            for encoding in ["utf-8", "gbk", "gb2312", "latin-1"]:
                                try:
                                    # 重新用指定编码解码原始字节
                                    decoded = response.content.decode(encoding)
                                    matches = re.findall(r"data:\s*(.+)", decoded)
                                    if matches:
                                        parsed = json.loads(matches[0])
                                        if parsed:
                                            result = parsed
                                            logger.debug(
                                                f"MCP响应 [{self.service_name}] ({duration_ms}ms): 使用{encoding}编码解析成功"
                                            )
                                            break
                                except Exception:
                                    continue

                            if parsed is None:
                                result = {"error": "无法解析响应"}

                            def fix_tool_description(tool):
                                """递归修复工具中的所有description字段"""
                                if isinstance(tool, dict):
                                    for key, value in tool.items():
                                        if key == "description" and isinstance(
                                            value, str
                                        ):
                                            tool[key] = fix_encoding(value)
                                        elif isinstance(value, (dict, list)):
                                            fix_tool_description(value)
                                elif isinstance(tool, list):
                                    for item in tool:
                                        fix_tool_description(item)
                                return tool

                            # 修复工具调用返回的内容
                            if result.get("result", {}).get("content"):
                                for item in result["result"]["content"]:
                                    if item.get("type") == "text":
                                        item["text"] = fix_encoding(item["text"])

                            # 修复工具列表中的description字段（12306 MCP问题）
                            if result.get("result", {}).get("tools"):
                                for tool in result["result"]["tools"]:
                                    fix_tool_description(tool)

                            logger.debug(
                                f"MCP响应 [{self.service_name}] ({duration_ms}ms): SSE已解析"
                            )
                            return result
                        raise MCPServiceUnavailableError(self.service_name)
                    else:
                        # JSON格式响应
                        result = response.json()
                        logger.debug(
                            f"MCP响应 [{self.service_name}] ({duration_ms}ms): {result}"
                        )
                        return result
                elif response.status_code == 429:
                    # 限流，等待后重试
                    wait_time = 2**attempt
                    logger.warning(f"MCP限流，等待{wait_time}s后重试")
                    time.sleep(wait_time)
                    continue
                else:
                    raise MCPServiceUnavailableError(self.service_name)
            except requests.exceptions.Timeout:
                logger.warning(
                    f"MCP超时 [{self.service_name}]，尝试 {attempt + 1}/{self.retry + 1}"
                )
                if attempt == self.retry:
                    raise MCPTimeoutError(self.service_name, self.timeout)
            except requests.exceptions.RequestException as e:
                logger.error(f"MCP请求异常 [{self.service_name}]: {e}")
                if attempt == self.retry:
                    raise MCPServiceUnavailableError(self.service_name)

        raise MCPServiceUnavailableError(self.service_name)

    def initialize(self) -> Dict[str, Any]:
        """
        MCP握手初始化

        Returns:
            服务配置信息
        """
        try:
            result = self._rpc_request(
                "initialize",
                {
                    "protocolVersion": "1.0",
                    "capabilities": {"tools": {}},
                    "clientInfo": {"name": "silver-hair-agent", "version": "1.0.0"},
                },
            )

            if "result" in result:
                self._initialized = True
                self._session_id = result.get("result", {}).get("sessionId")
                logger.info(
                    f"MCP初始化成功 [{self.service_name}]: {result.get('result', {}).get('serverInfo', {})}"
                )
                return result["result"]

            if "error" in result:
                raise MCPError(
                    result["error"].get("code", -1),
                    result["error"].get("message", "初始化失败"),
                    self.service_name,
                )

            return {}

        except MCPError:
            raise
        except Exception as e:
            raise MCPError(-32603, f"初始化异常: {str(e)}", self.service_name)

    def list_tools(self) -> List[MCPTool]:
        """
        查询可用工具列表

        Returns:
            工具列表
        """
        if not self._initialized:
            self.initialize()

        try:
            result = self._rpc_request("tools/list")

            if "result" in result and "tools" in result["result"]:
                self._tools = [
                    MCPTool(
                        name=t.get("name", ""),
                        description=t.get("description", ""),
                        input_schema=t.get("inputSchema", {}),
                        service=self.service_name,
                    )
                    for t in result["result"]["tools"]
                ]
                logger.info(f"MCP工具列表 [{self.service_name}]: {len(self._tools)}个")
                return self._tools

            return []

        except Exception as e:
            logger.error(f"获取工具列表失败 [{self.service_name}]: {e}")
            return []

    def call_tool(
        self, tool_name: str, arguments: Dict[str, Any] = None
    ) -> MCPToolResult:
        """
        调用指定工具

        Args:
            tool_name: 工具名称
            arguments: 工具参数

        Returns:
            工具执行结果
        """
        start_time = time.time()

        if not self._initialized:
            try:
                self.initialize()
            except Exception as e:
                return MCPToolResult(
                    success=False, error=str(e), service=self.service_name
                )

        arguments = arguments or {}

        try:
            result = self._rpc_request(
                "tools/call", {"name": tool_name, "arguments": arguments}
            )

            duration_ms = int((time.time() - start_time) * 1000)

            if "result" in result:
                return MCPToolResult(
                    success=True,
                    result=result["result"],
                    service=self.service_name,
                    duration_ms=duration_ms,
                )

            if "error" in result:
                return MCPToolResult(
                    success=False,
                    error=result["error"].get("message", "未知错误"),
                    service=self.service_name,
                    duration_ms=duration_ms,
                )

            return MCPToolResult(
                success=False,
                error="响应格式异常",
                service=self.service_name,
                duration_ms=duration_ms,
            )

        except MCPTimeoutError as e:
            return MCPToolResult(
                success=False,
                error=f"调用超时({self.timeout}s)",
                service=self.service_name,
                duration_ms=int((time.time() - start_time) * 1000),
            )
        except MCPServiceUnavailableError as e:
            return MCPToolResult(
                success=False, error="服务不可用", service=self.service_name
            )
        except Exception as e:
            return MCPToolResult(
                success=False,
                error=str(e),
                service=self.service_name,
                duration_ms=int((time.time() - start_time) * 1000),
            )


class SubprocessMCPClient:
    """
    子进程MCP客户端（用于本地subprocess-based MCP服务）

    支持通过stdin/stdout进行JSON-RPC通信的服务
    """

    NPM_GLOBAL_BIN = os.path.join(os.path.expanduser("~"), "AppData", "Roaming", "npm")

    def __init__(self, service_name: str, command: str = None):
        self.service_name = service_name
        self.process: Optional[Any] = None
        self.request_id = 0
        self._initialized = False
        self._tools: List[MCPTool] = []

        config = MCP_SERVICES.get(service_name, {})
        self.command = (
            command or config.get("command") or self._get_default_command(service_name)
        )
        self.args = config.get("args", [])
        self.cwd = config.get("cwd", "")
        self.env_config = config.get("env", {})

    def _get_default_command(self, service_name: str) -> str:
        """获取默认命令"""
        commands = {
            "calculator": "mcp-calculator",
        }
        return commands.get(service_name, service_name)

    def _get_node_path(self) -> str:
        """获取node路径"""
        return os.path.join(
            self.NPM_GLOBAL_BIN, "node_modules", self.command, "build", "index.js"
        )

    def _get_script_path(self) -> str:
        """获取脚本路径"""
        if self.cwd:
            script_path = os.path.join(
                self.cwd, self.args[0] if self.args else "dist/bin.js"
            )
            if os.path.exists(script_path):
                return script_path
        script_path = self._get_node_path()
        if not os.path.exists(script_path):
            script_path = os.path.join(
                self.NPM_GLOBAL_BIN, "node_modules", self.command, "dist", "index.js"
            )
        return script_path

    def start(self) -> bool:
        """启动子进程"""
        if self.process:
            return True

        try:
            script_path = self._get_script_path()
            working_dir = self.cwd if self.cwd and os.path.exists(self.cwd) else None

            env = os.environ.copy()
            env["PATH"] = self.NPM_GLOBAL_BIN + os.pathsep + env.get("PATH", "")
            if self.env_config:
                env.update(self.env_config)

            if self.args and len(self.args) > 1:
                cmd = [self.command] + self.args[1:]
            else:
                cmd = ["node", script_path]

            self.process = __import__("subprocess").Popen(
                cmd,
                stdin=__import__("subprocess").PIPE,
                stdout=__import__("subprocess").PIPE,
                stderr=__import__("subprocess").PIPE,
                text=True,
                bufsize=1,
                cwd=working_dir,
                env=env,
                encoding="utf-8",
            )
            return True
        except Exception as e:
            logger.error(f"启动子进程失败 [{self.service_name}]: {e}")
            return False

    def stop(self):
        """停止子进程"""
        if self.process:
            self.process.terminate()
            try:
                self.process.wait(timeout=5)
            except TimeoutError:
                self.process.kill()
            self.process = None

    def _send_request(
        self, method: str, params: Dict[str, Any] = None
    ) -> Dict[str, Any]:
        """发送JSON-RPC请求"""
        if not self.process or self.process.poll() is not None:
            if not self.start():
                return {"error": "服务未运行"}

        self.request_id += 1
        request = {
            "jsonrpc": "2.0",
            "id": self.request_id,
            "method": method,
            "params": params or {},
        }

        try:
            self.process.stdin.write(json.dumps(request) + "\n")
            self.process.stdin.flush()

            response_line = self.process.stdout.readline()
            if response_line:
                return json.loads(response_line)
            return {"error": "无响应"}
        except Exception as e:
            return {"error": str(e)}

    def initialize(self) -> Dict[str, Any]:
        """MCP握手初始化"""
        try:
            result = self._send_request(
                "initialize",
                {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {"tools": {}},
                    "clientInfo": {"name": "silver-hair-agent", "version": "1.0.0"},
                },
            )

            if "result" in result:
                self._initialized = True
                logger.info(f"Subprocess MCP初始化成功 [{self.service_name}]")
                return result["result"]

            if "error" in result:
                error = result["error"]
                if isinstance(error, dict):
                    raise MCPError(
                        error.get("code", -1),
                        error.get("message", "初始化失败"),
                        self.service_name,
                    )
                else:
                    raise MCPError(-32603, str(error), self.service_name)

            return {}
        except MCPError:
            raise
        except Exception as e:
            raise MCPError(-32603, f"初始化异常: {str(e)}", self.service_name)

    def list_tools(self) -> List[MCPTool]:
        """获取工具列表"""
        if not self._initialized:
            self.initialize()

        try:
            result = self._send_request("tools/list")

            if "result" in result and "tools" in result["result"]:
                self._tools = [
                    MCPTool(
                        name=t.get("name", ""),
                        description=t.get("description", ""),
                        input_schema=t.get("inputSchema", t.get("input_schema", {})),
                        service=self.service_name,
                    )
                    for t in result["result"]["tools"]
                ]
                logger.info(
                    f"Subprocess MCP工具列表 [{self.service_name}]: {len(self._tools)}个"
                )
                return self._tools

            return []
        except Exception as e:
            logger.error(f"获取工具列表失败 [{self.service_name}]: {e}")
            return []

    def call_tool(
        self, tool_name: str, arguments: Dict[str, Any] = None
    ) -> MCPToolResult:
        """调用工具"""
        start_time = time.time()

        if not self._initialized:
            try:
                self.initialize()
            except Exception as e:
                return MCPToolResult(
                    success=False, error=str(e), service=self.service_name
                )

        arguments = arguments or {}

        try:
            result = self._send_request(
                "tools/call", {"name": tool_name, "arguments": arguments}
            )

            duration_ms = int((time.time() - start_time) * 1000)

            if "result" in result:
                return MCPToolResult(
                    success=True,
                    result=result["result"],
                    service=self.service_name,
                    duration_ms=duration_ms,
                )

            if "error" in result:
                return MCPToolResult(
                    success=False,
                    error=result["error"].get("message", "未知错误"),
                    service=self.service_name,
                    duration_ms=duration_ms,
                )

            return MCPToolResult(
                success=False,
                error="响应格式异常",
                service=self.service_name,
                duration_ms=duration_ms,
            )

        except Exception as e:
            return MCPToolResult(
                success=False,
                error=str(e),
                service=self.service_name,
                duration_ms=int((time.time() - start_time) * 1000),
            )


class MCPToolRegistry:
    """
    MCP工具注册中心

    统一管理所有MCP服务，支持:
    - 服务初始化
    - 工具发现
    - 统一调用接口
    - 降级链路
    - 工具列表缓存
    """

    def __init__(self, use_cache: bool = True):
        self._clients: Dict[str, MCPClient] = {}
        self._tool_map: Dict[str, Dict[str, Any]] = {}  # tool_name -> {service, config}
        self._cache: Dict[str, Any] = {}  # 简单缓存
        self._use_cache = use_cache
        self._tool_cache = MCPToolCache()  # 工具列表缓存管理器
        self._initialized_from_cache = False

    def _init_from_cache(self) -> bool:
        """
        从缓存初始化工具映射

        Returns:
            是否成功从缓存初始化
        """
        if not self._use_cache or self._tool_cache.is_empty():
            return False

        try:
            # 从缓存加载工具列表
            for service_name, data in self._tool_cache.get_tools().items():
                tools = data.get("tools", [])
                for tool_data in tools:
                    tool = MCPTool(
                        name=tool_data.get("name", ""),
                        description=tool_data.get("description", ""),
                        input_schema=tool_data.get("input_schema", {}),
                        service=tool_data.get("service", service_name),
                    )
                    self._tool_map[tool.name] = {
                        "service": service_name,
                        "tool": tool,
                        "cached": True,
                    }

            self._initialized_from_cache = True
            logger.info(f"从缓存加载工具映射: {len(self._tool_map)}个工具")
            return True

        except Exception as e:
            logger.error(f"从缓存初始化失败: {e}")
            return False

    def register_service(
        self, service_name: str, force_refresh: bool = False
    ) -> MCPClient:
        """
        注册MCP服务

        Args:
            service_name: 服务名称(对应MCP_SERVICES中的服务)
            force_refresh: 是否强制刷新缓存
        """
        if service_name in self._clients and not force_refresh:
            return self._clients[service_name]

        service_config = MCP_SERVICES.get(service_name, {})
        service_type = service_config.get("type", "http")

        if service_type == "subprocess":
            client = SubprocessMCPClient(service_name)
        else:
            client = MCPClient(service_name)

        try:
            client.initialize()
            self._clients[service_name] = client
            logger.info(f"MCP服务注册成功: {service_name}")

            # 注册该服务的工具
            tools = client.list_tools()

            if self._use_cache and tools:
                # 更新工具缓存
                self._tool_cache.update_tools(service_name, tools)

            for tool in tools:
                self._tool_map[tool.name] = {
                    "service": service_name,
                    "tool": tool,
                    "client": client,
                }

            # 保存缓存
            if self._use_cache:
                self._tool_cache.save()

            return client

        except Exception as e:
            logger.error(f"MCP服务注册失败 {service_name}: {e}")
            raise

    def get_client(self, service_name: str) -> Optional[MCPClient]:
        """获取已注册的MCP客户端"""
        return self._clients.get(service_name)

    def call(self, tool_name: str, arguments: Dict[str, Any] = None) -> MCPToolResult:
        """
        统一工具调用接口（带监控）

        Args:
            tool_name: 工具名称
            arguments: 工具参数

        Returns:
            工具执行结果
        """
        start_time = time.time()

        # 解析工具名 - 优先从tool_map匹配
        if tool_name in self._tool_map:
            info = self._tool_map[tool_name]
            service_name = info["service"]
            actual_tool = tool_name
            client = self._clients.get(service_name)
        else:
            # 尝试按格式 service_tool 解析
            parts = tool_name.split("_", 1)
            if len(parts) == 2:
                service_name, actual_tool = parts[0], parts[1]
                client = self._clients.get(service_name)
                if not client:
                    try:
                        client = self.register_service(service_name)
                    except Exception as e:
                        get_tool_monitor().record_call(
                            tool_name,
                            service_name,
                            False,
                            0,
                            error=f"服务初始化失败: {e}",
                        )
                        return MCPToolResult(
                            success=False, error=f"服务初始化失败: {e}"
                        )
            else:
                # 工具名不包含下划线，尝试遍历所有已注册的服务
                client = None
                for svc_name, svc_client in self._clients.items():
                    # 检查该服务的工具是否匹配
                    if tool_name in [t.name for t in getattr(svc_client, "_tools", [])]:
                        client = svc_client
                        service_name = svc_name
                        actual_tool = tool_name
                        break

                if not client:
                    # 尝试注册所有服务
                    for svc_name in MCP_SERVICES:
                        if svc_name not in self._clients:
                            try:
                                self.register_service(svc_name)
                            except Exception:
                                continue

                    # 再次尝试查找
                    for svc_name, svc_client in self._clients.items():
                        if tool_name in [
                            t.name for t in getattr(svc_client, "_tools", [])
                        ]:
                            client = svc_client
                            service_name = svc_name
                            actual_tool = tool_name
                            break

                if not client:
                    get_tool_monitor().record_call(
                        tool_name, tool_name, False, 0, error=f"未知工具: {tool_name}"
                    )
                    return MCPToolResult(success=False, error=f"未知工具: {tool_name}")

        if not client:
            get_tool_monitor().record_call(
                tool_name, service_name, False, 0, error=f"服务未初始化"
            )
            return MCPToolResult(success=False, error=f"服务未初始化: {service_name}")

        result = client.call_tool(actual_tool, arguments)

        # 记录调用
        duration_ms = int((time.time() - start_time) * 1000)
        get_tool_monitor().record_call(
            tool_name, service_name, result.success, duration_ms, error=result.error
        )

        return result

    def call_with_fallback(
        self,
        tool_name: str,
        arguments: Dict[str, Any] = None,
        fallback_service: str = None,
    ) -> MCPToolResult:
        """
        带降级的工具调用

        Args:
            tool_name: 主工具名称
            arguments: 工具参数
            fallback_service: 降级服务名称
        """
        # 主调用
        result = self.call(tool_name, arguments)

        if result.success:
            return result

        # 降级调用
        if fallback_service:
            logger.info(f"触发MCP降级 [{tool_name} -> {fallback_service}]")
            try:
                fallback_client = self.register_service(fallback_service)
                # 从服务配置中获取工具名
                fallback_tool = (
                    tool_name.split("_", 1)[-1] if "_" in tool_name else tool_name
                )
                return fallback_client.call_tool(fallback_tool, arguments)
            except Exception as e:
                logger.error(f"MCP降级失败: {e}")

        return result

    def clear_cache(self):
        """清除缓存"""
        self._cache.clear()
        self._tool_cache.clear()
        self._initialized_from_cache = False

    def refresh_tool_cache(self) -> bool:
        """
        刷新工具缓存（强制从服务重新加载）

        Returns:
            是否刷新成功
        """
        self._tool_cache.refresh()
        self._tool_map.clear()
        self._initialized_from_cache = False

        # 重新注册所有服务
        for service_name in self._clients.keys():
            try:
                self.register_service(service_name, force_refresh=True)
            except Exception as e:
                logger.warning(f"刷新服务失败 {service_name}: {e}")

        return self._tool_cache.save()

    def get_services(self) -> List[str]:
        """获取已注册的服务列表"""
        return list(self._clients.keys())

    def get_tools(self) -> Dict[str, Dict[str, Any]]:
        """获取所有可用工具"""
        return self._tool_map.copy()

    def get_tools_by_service(self, service_name: str) -> List[Dict[str, Any]]:
        """
        获取指定服务的工具列表

        Args:
            service_name: 服务名称

        Returns:
            工具列表
        """
        tools = []
        for tool_name, info in self._tool_map.items():
            if info.get("service") == service_name:
                tool = info.get("tool")
                if tool:
                    tools.append(
                        {
                            "name": tool.name,
                            "description": tool.description,
                            "input_schema": tool.input_schema,
                        }
                    )
        return tools

    def get_tool_info(self, tool_name: str) -> Optional[Dict[str, Any]]:
        """
        获取工具详细信息

        Args:
            tool_name: 工具名称

        Returns:
            工具信息
        """
        if tool_name in self._tool_map:
            info = self._tool_map[tool_name]
            tool = info.get("tool")
            if tool:
                return {
                    "name": tool.name,
                    "description": tool.description,
                    "input_schema": tool.input_schema,
                    "service": info.get("service"),
                    "cached": info.get("cached", False),
                }

        # 尝试从缓存获取
        return self._tool_cache.get_tool_by_name(tool_name)

    def get_cache_info(self) -> Dict[str, Any]:
        """
        获取缓存信息

        Returns:
            缓存统计信息
        """
        return {
            **self._tool_cache.get_cache_info(),
            "initialized_from_cache": self._initialized_from_cache,
            "registered_services": len(self._clients),
            "loaded_tools": len(self._tool_map),
        }

    def get_all_tools_for_llm(self) -> List[Dict[str, Any]]:
        """
        获取适合LLM使用的工具列表格式

        Returns:
            标准化的工具列表
        """
        tools = []
        for tool_name, info in self._tool_map.items():
            tool = info.get("tool")
            if tool:
                tools.append(
                    {
                        "type": "function",
                        "function": {
                            "name": tool.name,
                            "description": tool.description,
                            "parameters": tool.input_schema,
                        },
                    }
                )
        return tools


# ==================== 工具调用监控器 ====================


class ToolCallMonitor:
    """工具调用监控器"""

    def __init__(self):
        self.stats_file = "data/tool_call_stats.json"
        self._stats: Dict[str, Any] = self._load()

    def _load(self) -> Dict[str, Any]:
        if os.path.exists(self.stats_file):
            try:
                with open(self.stats_file, "r", encoding="utf-8") as f:
                    return json.load(f)
            except (json.JSONDecodeError, IOError):
                pass
        return {
            "total_calls": 0,
            "total_duration_ms": 0,
            "by_tool": {},
            "by_service": {},
            "records": [],
        }

    def _save(self) -> None:
        os.makedirs(os.path.dirname(self.stats_file), exist_ok=True)
        with open(self.stats_file, "w", encoding="utf-8") as f:
            json.dump(self._stats, f, ensure_ascii=False, indent=2)

    def record_call(
        self,
        tool_name: str,
        service: str,
        success: bool,
        duration_ms: int,
        error: str = None,
    ) -> None:
        """记录工具调用"""
        self._stats["total_calls"] += 1
        self._stats["total_duration_ms"] += duration_ms

        # 按工具统计
        if tool_name not in self._stats["by_tool"]:
            self._stats["by_tool"][tool_name] = {
                "count": 0,
                "success": 0,
                "fail": 0,
                "total_ms": 0,
            }
        self._stats["by_tool"][tool_name]["count"] += 1
        self._stats["by_tool"][tool_name]["total_ms"] += duration_ms
        if success:
            self._stats["by_tool"][tool_name]["success"] += 1
        else:
            self._stats["by_tool"][tool_name]["fail"] += 1

        # 按服务统计
        if service not in self._stats["by_service"]:
            self._stats["by_service"][service] = {"count": 0, "success": 0, "fail": 0}
        self._stats["by_service"][service]["count"] += 1
        if success:
            self._stats["by_service"][service]["success"] += 1
        else:
            self._stats["by_service"][service]["fail"] += 1

        # 最近记录（保留100条）
        self._stats["records"].append(
            {
                "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "tool": tool_name,
                "service": service,
                "success": success,
                "duration_ms": duration_ms,
                "error": error,
            }
        )
        if len(self._stats["records"]) > 100:
            self._stats["records"] = self._stats["records"][-100:]

        self._save()

    def get_stats(self) -> Dict[str, Any]:
        return self._stats.copy()

    def reset(self) -> None:
        self._stats = {
            "total_calls": 0,
            "total_duration_ms": 0,
            "by_tool": {},
            "by_service": {},
            "records": [],
        }
        self._save()


_tool_monitor: Optional[ToolCallMonitor] = None


def get_tool_monitor() -> ToolCallMonitor:
    """获取工具监控单例"""
    global _tool_monitor
    if _tool_monitor is None:
        _tool_monitor = ToolCallMonitor()
    return _tool_monitor


# ==================== 全局MCP工具注册中心（线程安全） ====================
import threading

_mcp_registry: Optional[MCPToolRegistry] = None
_registry_lock = threading.Lock()


def get_mcp_registry() -> MCPToolRegistry:
    """获取MCP注册中心单例（线程安全）"""
    global _mcp_registry
    if _mcp_registry is None:
        with _registry_lock:
            if _mcp_registry is None:
                _mcp_registry = MCPToolRegistry()
    return _mcp_registry


def init_mcp_services(services: List[str] = None) -> MCPToolRegistry:
    """
    初始化MCP服务

    Args:
        services: 要初始化的服务列表，None则初始化所有

    Returns:
        MCP工具注册中心
    """
    registry = get_mcp_registry()
    services = services or list(MCP_SERVICES.keys())

    for service in services:
        if service in MCP_SERVICES:
            try:
                registry.register_service(service)
            except Exception as e:
                logger.warning(f"服务 {service} 初始化跳过: {e}")

    return registry


# ==================== 便捷工具函数 ====================


def weather_query(city: str) -> MCPToolResult:
    """天气查询快捷函数"""
    registry = get_mcp_registry()
    return registry.call("amap_weather", {"city": city})


def express_query(tracking_no: str) -> MCPToolResult:
    """快递查询快捷函数"""
    registry = get_mcp_registry()
    return registry.call("express_query", {"trackingNumber": tracking_no})


def web_search(query: str) -> MCPToolResult:
    """联网搜索快捷函数"""
    registry = get_mcp_registry()
    return registry.call("websearch_search", {"query": query})


def text_to_speech(text: str, voice: str = "xiaoxiao") -> MCPToolResult:
    """语音合成快捷函数"""
    registry = get_mcp_registry()
    return registry.call("tts_tts", {"text": text, "voice": voice})


# ==================== 测试入口 ====================

if __name__ == "__main__":
    print("=" * 50)
    print("MCP客户端测试")
    print("=" * 50)

    # 获取注册中心
    registry = get_mcp_registry()

    # 显示缓存信息
    print("\n--- 缓存状态 ---")
    cache_info = registry.get_cache_info()
    print(f"缓存版本: {cache_info['version']}")
    print(f"缓存文件: {cache_info['cache_file']}")
    print(f"缓存工具数: {cache_info['tools_count']}")
    print(f"缓存服务数: {cache_info['services_count']}")
    print(f"是否为空: {cache_info['is_empty']}")

    # 初始化MCP服务
    print("\n--- 初始化MCP服务 ---")
    registry = init_mcp_services(["amap-maps", "express", "websearch"])

    print(f"已注册服务: {registry.get_services()}")
    print(f"可用工具: {list(registry.get_tools().keys())}")

    # 显示LLM格式的工具列表
    print("\n--- LLM工具列表格式 ---")
    llm_tools = registry.get_all_tools_for_llm()
    for tool in llm_tools[:3]:  # 只显示前3个
        print(
            f"  - {tool['function']['name']}: {tool['function']['description'][:50]}..."
        )

    # 测试天气查询
    print("\n--- 测试天气查询 ---")
    result = weather_query("北京")
    print(f"结果: {result.result}")
    print(f"耗时: {result.duration_ms}ms")

    # 测试快递查询
    print("\n--- 测试快递查询 ---")
    result = express_query("SF1234567890")
    print(f"结果: {result.result}")
    print(f"耗时: {result.duration_ms}ms")

    # 保存缓存
    print("\n--- 缓存已保存 ---")
    print(f"缓存信息: {registry.get_cache_info()}")
