"""
FastAPI Web服务 - LangChain 版本
流式SSE对话接口 + LangChain Agents + RAG
"""

import logging
import json
import os
from datetime import datetime
from pathlib import Path
from typing import List, Optional, Dict, Any, AsyncIterator

try:
    from dotenv import load_dotenv
except ImportError:
    print("Warning: dotenv not installed, skipping load_dotenv")
    def load_dotenv():
        pass

try:
    from fastapi import FastAPI, HTTPException, Depends, UploadFile, File
    from fastapi.middleware.cors import CORSMiddleware
    from fastapi.responses import (
        StreamingResponse,
        HTMLResponse,
        RedirectResponse,
        FileResponse,
    )
except ImportError:
        print("Error: fastapi not installed")
        exit(1)

from pydantic import BaseModel

# LangChain 相关
try:
    from langchain_openai import ChatOpenAI
except ImportError:
    print("Error: langchain_openai not installed")
    exit(1)

import sys

sys.path.insert(0, ".")

# 导入 LangChain Agents
try:
    from agents import MainAgent, AntiFraudAgent, EmotionAgent
    from tools import get_all_tools
    from rag_module import get_knowledge_base, get_personal_store
    from mcp_client import get_mcp_registry, init_mcp_services, get_tool_monitor
except ImportError as e:
    print(f"Error: local modules not found: {e}")
    exit(1)

# 意图识别由LLM根据Tool.description自动完成（已移除intent_detection模块）
lcel_detect_intent = None
get_intent_chain = None

load_dotenv()

# ==================== 日志配置 ====================

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)

# ==================== 配置 ====================

API_KEY = os.getenv("LLM_API_KEY", "")
BASE_URL = os.getenv("LLM_BASE_URL", "https://api.siliconflow.cn/v1")
LLM_MODEL = os.getenv("LLM_MODEL", "Qwen/Qwen3-Omni-30B-A3B-Instruct")

# ==================== LLM客户端 ====================

llm_client = ChatOpenAI(
    model=LLM_MODEL,
    base_url=BASE_URL,
    api_key=API_KEY,
    streaming=True,
)

# ==================== Agent 实例缓存 ====================

_agents: Dict[str, Any] = {}


def get_agent(agent_type: str) -> Any:
    """获取 Agent 实例"""
    global _agents

    if agent_type in _agents:
        return _agents[agent_type]

    agent_map = {
        "main": MainAgent,
        "anti_fraud": AntiFraudAgent,
        "emotion": EmotionAgent,
    }

    if agent_type not in agent_map:
        raise ValueError(f"未知的 Agent 类型: {agent_type}")

    _agents[agent_type] = agent_map[agent_type]()
    return _agents[agent_type]


# ==================== 应用初始化 ====================

app = FastAPI(title="银发Agent助手API - LangChain", version="2.0.0")

# CORS配置：从环境变量读取允许的 origins
# 默认允许所有来源（仅用于开发环境）
# 生产环境应设置为具体的域名，如：["https://example.com"]
# 多个域名用逗号分隔：CORS_ORIGINS=https://example.com,https://app.example.com
_cors_origins = os.getenv("CORS_ORIGINS", "*")
if _cors_origins == "*":
    _allowed_origins = ["*"]
else:
    _allowed_origins = [origin.strip() for origin in _cors_origins.split(",")]

app.add_middleware(
    CORSMiddleware,
    allow_origins=_allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# 禁用响应缓冲，确保流式输出即时发送
@app.middleware("http")
async def disable_buffering(request, call_next):
    response = await call_next(request)
    # 对于流式响应，禁用缓冲
    if hasattr(response, "headers") and "text/event-stream" in response.headers.get(
        "content-type", ""
    ):
        response.headers["X-Accel-Buffering"] = "no"
        response.headers["Cache-Control"] = "no-cache"
        response.headers["Connection"] = "keep-alive"
    return response


# ==================== 数据模型 ====================


class Message(BaseModel):
    role: str
    content: str


class ChatRequest(BaseModel):
    session_id: str
    message: str
    history: Optional[List[Message]] = []
    force_websearch: Optional[bool] = False
    agent_type: Optional[str] = None  # Agent类型，由前端指定
    image: Optional[str] = None  # base64编码的图片（可选）
    user_id: Optional[str] = ""  # 用户ID，用于读取用户档案


class UserInfoRequest(BaseModel):
    user_id: str
    info_type: str
    content: str


class AgentRequest(BaseModel):
    session_id: str
    history: Optional[List[Message]] = []
    force_websearch: Optional[bool] = False
    image: Optional[str] = None
    user_id: Optional[str] = ""


# ==================== 依赖注入 ====================


def get_kb():
    """知识库依赖"""
    return get_knowledge_base()


def get_ps():
    """旧版个人信息存储依赖（保留兼容）"""
    from rag_module import get_personal_store

    return get_personal_store()


def get_mcp():
    """MCP注册中心依赖"""
    from mcp_client import get_mcp_registry

    return get_mcp_registry()


def get_user_store():
    """用户信息存储依赖"""
    from users import get_user_store as _get_user_store

    return _get_user_store()


# ==================== 数据模型 ====================


class UserProfileRequest(BaseModel):
    """用户信息请求"""

    user_id: str
    section: str  # basic, health, emergency, preferences
    data: Dict[str, Any]


class UserFieldUpdateRequest(BaseModel):
    """用户单字段更新请求"""

    user_id: str
    section: str
    field: str
    value: Any


class EmergencyContact(BaseModel):
    """紧急联系人"""

    name: str
    relationship: str
    phone: str
    is_primary: bool = False


class HealthInfo(BaseModel):
    """健康信息"""

    chronic_diseases: Optional[List[str]] = []
    allergies: Optional[List[str]] = []
    medications: Optional[List[str]] = []
    blood_type: Optional[str] = ""
    height: Optional[str] = ""
    weight: Optional[str] = ""
    medical_history: Optional[str] = ""
    notes: Optional[str] = ""


class BasicInfo(BaseModel):
    """基本信息"""

    nickname: Optional[str] = ""
    gender: Optional[str] = ""
    age: Optional[str] = ""
    location: Optional[str] = ""
    occupation: Optional[str] = ""
    family_status: Optional[str] = ""
    bio: Optional[str] = ""


class UserProfileFullRequest(BaseModel):
    """完整用户信息请求"""

    user_id: str
    basic: BasicInfo
    health: HealthInfo
    emergency_contacts: List[EmergencyContact]


# ==================== 流式响应生成器 ====================


async def generate_stream(
    agent_type: str,
    message: str,
    history: List[Message],
    query: str = "",
    session_id: str = "default",
    image: Optional[str] = None,  # base64编码的图片
    user_profile: str = "",  # 用户档案信息
    user_id: str = None,  # 用户ID
) -> AsyncIterator[str]:
    """
    统一流式响应生成（LangGraph Agent）

    适配新的 LangGraph create_react_agent 流式输出
    当有图片时，直接使用多模态API调用
    """

    try:
        # 如果有图片，直接使用多模态API调用（跳过Agent）
        if image:
            logger.info(f"[Stream] 检测到图片，使用多模态直接调用")
            from openai import OpenAI

            client = OpenAI(
                base_url=os.getenv("LLM_BASE_URL", "https://api.siliconflow.cn/v1"),
                api_key=os.getenv("LLM_API_KEY", ""),
            )
            model_name = os.getenv("LLM_MODEL", "Qwen/Qwen3-Omni-30B-A3B-Instruct")

            # 构建多模态消息
            content_parts = [
                {
                    "type": "image_url",
                    "image_url": {"url": f"data:image/jpeg;base64,{image}"},
                }
            ]

            # 添加文本内容（包含用户档案信息）
            text_content = message
            if user_profile:
                text_content = f"{user_profile}\n\n用户消息：{message}"

            content_parts.append({"type": "text", "text": text_content})

            api_messages = [{"role": "user", "content": content_parts}]

            logger.info(f"[Stream] 调用多模态API...")
            # 注意：这里使用同步客户端是因为流式响应的特殊性，
            # 每个chunk之间的等待时间使同步阻塞影响较小
            response = client.chat.completions.create(
                model=model_name,
                messages=api_messages,
                stream=True,
                temperature=0.7,
            )

            for chunk in response:
                if chunk.choices and chunk.choices[0].delta.content:
                    content = chunk.choices[0].delta.content
                    data = {"content": content, "done": False}
                    yield f"data: {json.dumps(data, ensure_ascii=False)}\n\n"

            yield f"data: {json.dumps({'content': '', 'done': True}, ensure_ascii=False)}\n\n"
            return

        # 无图片时，使用正常的Agent调用
        agent = get_agent(agent_type)
        logger.info(f"[Stream] Agent: {agent_type}, Message: {message[:50]}...")

        # 构建历史消息
        history_dicts = [{"role": m.role, "content": m.content} for m in history[-10:]]
        logger.info(f"[Stream] History count: {len(history_dicts)}")

        # 如果有用户档案信息，在消息前添加
        full_message = message
        if user_profile:
            full_message = f"{user_profile}\n\n用户消息：{message}"
            logger.info(f"[Stream] 已注入用户档案信息，长度: {len(user_profile)}")

        # 流式调用 Agent
        chunk_count = 0
        full_content = ""

        async for chunk in agent.stream(
            full_message,
            history_dicts,
            thread_id=session_id,
            image=image,
            user_id=user_id,
        ):
            chunk_count += 1

            # 处理不同类型的 chunk
            if isinstance(chunk, str):
                # 普通文本内容
                if chunk.strip().startswith("data: "):
                    # 已经是 SSE 格式，直接 yield
                    yield chunk
                else:
                    # 普通文本，包装成 SSE
                    full_content += chunk
                    data = {"content": chunk, "done": False}
                    yield f"data: {json.dumps(data, ensure_ascii=False)}\n\n"
            elif isinstance(chunk, dict):
                # 字典格式（工具调用等）
                yield f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n"

        logger.info(f"[Stream] Done. Total chunks: {chunk_count}")
        yield f"data: {json.dumps({'content': '', 'done': True}, ensure_ascii=False)}\n\n"

    except Exception as e:
        logger.error(f"LLM stream error: {e}")
        import traceback

        logger.error(traceback.format_exc())
        yield f"data: {json.dumps({'error': str(e), 'done': True}, ensure_ascii=False)}\n\n"


# ==================== 路由：前端页面 ====================


@app.get("/chat", response_class=HTMLResponse)
async def chat_page():
    """对话页面"""
    with open("web/index.html", "r", encoding="utf-8") as f:
        return f.read()


@app.get("/", response_class=RedirectResponse)
async def root():
    return "/chat"


# ==================== 路由：静态文件 ====================


@app.get("/static/{filename}")
async def serve_static(filename: str):
    """提供TTS生成的静态音频文件"""
    file_path = Path("static") / filename
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="文件不存在")
    return FileResponse(str(file_path), media_type="audio/wav")


# ==================== 路由：管理后台 ====================


@app.get("/admin", response_class=HTMLResponse)
async def admin_page():
    """管理后台"""
    try:
        with open("web/admin.html", "r", encoding="utf-8") as f:
            return f.read()
    except FileNotFoundError:
        return "<h1>Admin页面不存在</h1>"


@app.get("/api/admin/tool-stats")
async def get_tool_stats():
    """获取MCP工具调用统计"""
    monitor = get_tool_monitor()
    stats = monitor.get_stats()
    return {"success": True, "data": stats}


@app.post("/api/admin/tool-stats/reset")
async def reset_tool_stats():
    """重置工具调用统计"""
    monitor = get_tool_monitor()
    monitor.reset()
    return {"success": True, "message": "工具统计已重置"}


@app.post("/api/admin/upload")
async def upload_segment(file: UploadFile = File(...)):
    if not (file.filename.endswith(".txt") or file.filename.endswith(".json")):
        raise HTTPException(status_code=400, detail="只支持.txt或.json文件")
    save_path = Path("segments") / file.filename
    content = await file.read()

    # JSON文件上传前验证格式
    if file.filename.endswith(".json"):
        try:
            import json as json_lib

            json_lib.loads(content.decode("utf-8"))
        except json_lib.JSONDecodeError:
            raise HTTPException(
                status_code=400, detail="JSON格式不正确，请检查文件内容"
            )

    with open(save_path, "wb") as f:
        f.write(content)
    return {
        "success": True,
        "message": f"文件 {file.filename} 已上传",
        "path": str(save_path),
    }


@app.post("/api/admin/rebuild-index")
async def rebuild_index(kb=Depends(get_kb)):
    """
    重建RAG知识库索引
    使用智能批次处理，避免API请求过大
    """
    try:
        logger.info("开始重建索引...")
        kb.rebuild()
        count = kb.count()
        logger.info(f"索引重建完成，共 {count} 条知识")
        return {
            "success": True,
            "message": f"索引已重建，共 {count} 条知识",
            "count": count,
        }
    except Exception as e:
        error_msg = str(e)
        logger.error(f"索引重建失败: {error_msg}")

        if "Request Entity Too Large" in error_msg or "413" in error_msg:
            raise HTTPException(
                status_code=413, detail="请求过大，请稍后重试或减少文件数量"
            )
        elif "timeout" in error_msg.lower():
            raise HTTPException(status_code=504, detail="请求超时，请稍后重试")
        else:
            raise HTTPException(status_code=500, detail=error_msg)


@app.get("/api/admin/segments")
async def list_segments(page: int = 1, page_size: int = 10):
    """
    获取反诈案例文件列表（分页，支持.txt和.json）
    - page: 页码，从1开始
    - page_size: 每页数量，默认10
    """
    files = []
    seg_path = Path("segments")
    if seg_path.exists():
        for f in seg_path.glob("*.txt"):
            stat = f.stat()
            files.append(
                {
                    "name": f.name,
                    "size": stat.st_size,
                    "modified": datetime.fromtimestamp(stat.st_mtime).strftime(
                        "%Y-%m-%d %H:%M"
                    ),
                    "type": "txt",
                }
            )
        for f in seg_path.glob("*.json"):
            stat = f.stat()
            files.append(
                {
                    "name": f.name,
                    "size": stat.st_size,
                    "modified": datetime.fromtimestamp(stat.st_mtime).strftime(
                        "%Y-%m-%d %H:%M"
                    ),
                    "type": "json",
                }
            )

    # 按修改时间倒序排序
    files.sort(key=lambda x: x["modified"], reverse=True)

    # 计算分页
    total = len(files)
    total_pages = (total + page_size - 1) // page_size if total > 0 else 1
    page = max(1, min(page, total_pages))
    start = (page - 1) * page_size
    end = start + page_size
    page_files = files[start:end]

    return {
        "success": True,
        "data": {
            "files": page_files,
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": total_pages,
        },
    }


@app.delete("/api/admin/segments/{filename}")
async def delete_segment(filename: str):
    file_path = Path("segments") / filename
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="文件不存在")
    os.remove(file_path)
    return {"success": True, "message": f"已删除 {filename}"}


@app.get("/api/admin/segments/{filename}/content")
async def get_segment_content(filename: str):
    """获取反诈案例文件内容"""
    file_path = Path("segments") / filename
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="文件不存在")

    try:
        with open(file_path, "r", encoding="utf-8") as f:
            content = f.read()

        file_type = "json" if filename.endswith(".json") else "txt"
        return {
            "success": True,
            "content": content,
            "type": file_type,
            "filename": filename,
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ==================== 路由：主对话接口 ====================


@app.post("/api/chat")
async def chat(request: ChatRequest, kb=Depends(get_kb), store=Depends(get_user_store)):
    """主对话接口 - LangChain Agent"""
    try:
        # 意图识别由LLM根据Tool.description自动完成
        # agent_type 也由前端传递或默认使用 main
        agent_type = request.agent_type or "main"

        # 读取用户档案信息
        user_profile = ""
        if request.user_id:
            profile_data = store.get_all_fields(request.user_id)
            if profile_data:
                # 构建用户信息上下文
                profile_lines = []
                if profile_data.get("称呼"):
                    profile_lines.append(f"- 用户称呼：{profile_data['称呼']}")
                if profile_data.get("性别"):
                    profile_lines.append(f"- 性别：{profile_data['性别']}")
                if profile_data.get("年龄"):
                    profile_lines.append(f"- 年龄：{profile_data['年龄']}")
                if profile_data.get("慢性疾病"):
                    profile_lines.append(f"- 慢性疾病：{profile_data['慢性疾病']}")
                if profile_data.get("过敏信息"):
                    profile_lines.append(f"- 过敏信息：{profile_data['过敏信息']}")
                if profile_data.get("紧急联系人"):
                    contacts = profile_data["紧急联系人"]
                    if contacts:
                        contact_strs = [
                            f"{c['姓名']}({c['关系']}:{c['电话']})"
                            for c in contacts
                            if c.get("姓名")
                        ]
                        if contact_strs:
                            profile_lines.append(
                                f"- 紧急联系人：{', '.join(contact_strs)}"
                            )

                if profile_lines:
                    user_profile = "\n\n【用户个人信息】\n" + "\n".join(profile_lines)
                    logger.info(
                        f"[UserProfile] 已加载用户 {request.user_id} 的档案信息"
                    )

        # RAG 状态（仅用于前端显示，实际由Agent处理）
        rag_status = {
            "type": "rag_status",
            "intent": "auto",
            "matched": False,
            "count": 0,
            "details": [],
            "websearch": request.force_websearch,
            "agent": agent_type,
        }

        async def stream_with_status():
            # 先发送 RAG 状态
            yield f"data: {json.dumps(rag_status, ensure_ascii=False)}\n\n"
            # 再发送 Agent 响应（传入用户档案信息）
            async for chunk in generate_stream(
                agent_type,
                request.message,
                request.history,
                request.message,
                request.session_id,
                request.image,
                user_profile,
                user_id=request.user_id,
            ):
                yield chunk

        return StreamingResponse(
            stream_with_status(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ==================== 意图预处理函数 ====================


def _is_suspicious_fraud_content(message: str) -> bool:
    """
    关键词匹配判断用户消息是否涉及可疑诈骗场景

    只有涉及具体诈骗场景才需要RAG检索：
    - 陌生来电、短信、链接
    - 金钱、转账、验证码
    - 冒充公检法、客服
    - 中奖、退款、补贴诱惑

    不需要RAG的情况：
    - 问候、闲聊
    - 情感陪伴需求
    - 通用反诈知识询问
    - 生活问题（天气、快递等）
    """
    import re

    msg_lower = message.lower()

    # 诈骗相关关键词（需要RAG）
    fraud_keywords = [
        # 验证码相关
        r"验证码",
        r"收验证码",
        r"给验证码",
        r"发验证码",
        # 金钱相关
        r"转账",
        r"汇款",
        r"打钱",
        r"付钱",
        r"钱款?",
        r"金钱",
        # 中奖相关
        r"中奖",
        r"获奖",
        r"奖金",
        r"奖品",
        # 冒充相关
        r"冒充",
        r"自称",
        r"假(?:冒)?",
        r"冒充的",
        # 公检法相关
        r"公安",
        r"警察",
        r"法院",
        r"检察院",
        r"警官",
        r"民警",
        r"police",
        r"fbi",
        # 电话短信相关
        r"陌生电话",
        r"陌生短信",
        r"来电",
        r"陌生来电",
        r"电话.*诈骗",
        # 链接二维码
        r"点击链接",
        r"扫描二维码",
        r"不明链接",
        r"陌生链接",
        # 投资理财
        r"投资",
        r"理财",
        r"高回报",
        r"稳赚",
        r"投资款",
        # 其他诈骗场景
        r"诈骗",
        r"骗",
        r"骗子",
        r"骗局",
        r"欺诈",
        r"涉嫌",
        r"洗钱",
        r"犯罪",
        r"犯法",
        r"冻结",
        r"封号",
        r"账户异常",
    ]

    # 非诈骗场景关键词（不需要RAG）
    safe_keywords = [
        # 问候闲聊
        r"^你好",
        r"您好",
        r"早上好",
        r"晚上好",
        r"hi",
        r"hello",
        r"在[吗嘛]$",
        r"好[呀啊]",
        r"忙吗",
        # 情感需求
        r"心情不好",
        r"心里烦",
        r"难过",
        r"郁闷",
        r"不开心",
        r"想聊天",
        r"找人说话",
        r"倾诉",
        r"陪我说",
        # 通用询问
        r"怎么预防",
        r"如何防范",
        r"防骗",
        r"防欺诈",
        r"哪些骗局",
        r"常见诈骗",
        r"诈骗类型",
        # 生活问题
        r"天气",
        r"快递",
        r"温度",
        r"下雨",
        r"晴天",
    ]

    # 先检查是否是安全场景（不需要RAG）
    for pattern in safe_keywords:
        if re.search(pattern, msg_lower):
            logger.info(f"[Intent] 检测到安全场景，跳过RAG: {pattern}")
            return False

    # 再检查是否包含诈骗关键词
    for pattern in fraud_keywords:
        if re.search(pattern, msg_lower):
            logger.info(f"[Intent] 检测到诈骗相关场景，需要RAG: {pattern}")
            return True

    # 默认不需要RAG（除非明确是诈骗场景）
    return False


# ==================== 意图预处理函数结束 ====================


# ==================== 路由：子Agent接口 ====================


@app.post("/api/agent/{agent_type}")
async def agent_chat(
    agent_type: str,
    request: AgentRequest,
    kb=Depends(get_kb),
    store=Depends(get_user_store),
):
    """子Agent对话接口 - LangChain Agent

    反诈Agent通过关键词预处理判断是否需要RAG检索
    """

    valid_types = ["anti_fraud", "emotion"]
    if agent_type not in valid_types:
        raise HTTPException(status_code=400, detail=f"未知的Agent类型: {agent_type}")

    # 读取用户档案信息
    user_profile = ""
    if request.user_id:
        profile_data = store.get_all_fields(request.user_id)
        if profile_data:
            profile_lines = []
            if profile_data.get("称呼"):
                profile_lines.append(f"- 用户称呼：{profile_data['称呼']}")
            if profile_data.get("性别"):
                profile_lines.append(f"- 性别：{profile_data['性别']}")
            if profile_data.get("年龄"):
                profile_lines.append(f"- 年龄：{profile_data['年龄']}")
            if profile_data.get("慢性疾病"):
                profile_lines.append(f"- 慢性疾病：{profile_data['慢性疾病']}")
            if profile_data.get("过敏信息"):
                profile_lines.append(f"- 过敏信息：{profile_data['过敏信息']}")
            if profile_data.get("紧急联系人"):
                ec = profile_data["紧急联系人"]
                ec_list = [
                    f"{c.get('name', '')}({c.get('relation', '')}: {c.get('phone', '')})"
                    for c in ec
                    if isinstance(c, dict)
                ]
                if ec_list:
                    profile_lines.append(f"- 紧急联系人：{', '.join(ec_list)}")
            if profile_lines:
                user_profile = "\n\n【用户个人信息】\n" + "\n".join(profile_lines)

    # 获取用户最新消息
    latest_msg = request.history[-1].content if request.history else request.message

    # RAG检索结果（通过关键词预处理判断）
    rag_results = None
    need_rag = False

    if agent_type == "anti_fraud" and kb:
        # 关键词预处理判断是否需要RAG
        need_rag = _is_suspicious_fraud_content(latest_msg)

        if need_rag:
            try:
                rag_results = kb.search(latest_msg, top_k=3)
                logger.info(
                    f"[Intent] 预判断需要RAG，检索到 {len(rag_results) if rag_results else 0} 条结果"
                )
            except Exception as e:
                logger.error(f"RAG检索失败: {e}")
        else:
            logger.info(f"[Intent] 预判断不需要RAG，直接回复")

    rag_status = {
        "type": "rag_status",
        "intent": agent_type,
        "matched": bool(rag_results),
        "count": len(rag_results) if rag_results else 0,
        "details": rag_results or [],
        "websearch": request.force_websearch,
        "agent": agent_type,
    }

    async def stream_with_status():
        yield f"data: {json.dumps(rag_status, ensure_ascii=False)}\n\n"
        async for chunk in generate_stream(
            agent_type,
            request.history[-1].content if request.history else "",
            request.history,
            session_id=request.session_id,
            image=request.image,
            user_profile=user_profile,
            user_id=request.user_id,
        ):
            yield chunk

    return StreamingResponse(
        stream_with_status(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


# ==================== 路由：用户信息接口 ====================


@app.get("/api/user/info")
async def get_user_info(user_id: str, ps=Depends(get_ps)):
    info = ps.get_all(user_id)
    return {
        "success": True,
        "message": "获取成功",
        "data": {"user_id": user_id, "info": info},
    }


@app.post("/api/user/update")
async def update_user_info(request: UserInfoRequest, ps=Depends(get_ps)):
    ps.set(request.user_id, request.info_type, request.content)
    return {"success": True, "message": f"已更新{request.info_type}", "data": None}


@app.delete("/api/user/delete")
async def delete_user_info(user_id: str, info_type: str, ps=Depends(get_ps)):
    ps.delete(user_id, info_type)
    return {"success": True, "message": f"已删除{info_type}", "data": None}


# ==================== 路由：用户档案管理接口（新版）====================


@app.post("/api/profile/create")
async def create_user_profile(user_id: str, store=Depends(get_user_store)):
    """
    创建新用户档案

    Args:
        user_id: 用户ID
    """
    try:
        if store.exists(user_id):
            return {"success": False, "message": "用户已存在", "data": None}

        user_info = store.create_user(user_id)
        return {"success": True, "message": "创建成功", "data": user_info.to_dict()}
    except Exception as e:
        logger.error(f"创建用户档案失败: {e}")
        return {"success": False, "message": str(e), "data": None}


@app.get("/api/profile/get")
async def get_user_profile(user_id: str, store=Depends(get_user_store)):
    """
    获取用户档案

    Args:
        user_id: 用户ID
    """
    try:
        user_info = store.get_user(user_id)

        if not user_info:
            return {"success": False, "message": "用户不存在", "data": None}

        return {"success": True, "message": "获取成功", "data": user_info.to_dict()}
    except Exception as e:
        logger.error(f"获取用户档案失败: {e}")
        return {"success": False, "message": str(e), "data": None}


@app.get("/api/profile/get-or-create")
async def get_or_create_profile(user_id: str, store=Depends(get_user_store)):
    """
    获取或创建用户档案

    Args:
        user_id: 用户ID
    """
    try:
        user_info = store.get_or_create_user(user_id)
        return {"success": True, "message": "获取成功", "data": user_info.to_dict()}
    except Exception as e:
        logger.error(f"获取/创建用户档案失败: {e}")
        return {"success": False, "message": str(e), "data": None}


@app.post("/api/profile/update-full")
async def update_full_profile(
    request: UserProfileFullRequest, store=Depends(get_user_store)
):
    """
    完整更新用户档案

    Args:
        request: 包含用户ID和完整信息的数据
    """
    try:
        # 获取现有用户或创建新用户
        user_info = store.get_or_create_user(request.user_id)

        # 更新基本信息
        user_info.basic = request.basic.model_dump()

        # 更新健康信息
        user_info.health = request.health.model_dump()

        # 更新紧急联系人
        user_info.emergency = {
            "contacts": [c.model_dump() for c in request.emergency_contacts],
            "family_doctor": {"name": "", "phone": "", "hospital": ""},
            "medical_insurance": "",
        }

        # 保存
        store.save(user_info)

        return {"success": True, "message": "更新成功", "data": user_info.to_dict()}
    except Exception as e:
        logger.error(f"更新用户档案失败: {e}")
        return {"success": False, "message": str(e), "data": None}


@app.post("/api/profile/update-section")
async def update_profile_section(
    request: UserProfileRequest, store=Depends(get_user_store)
):
    """
    更新用户档案的某个分类

    Args:
        request: 包含用户ID、分类和数据
    """
    try:
        user_info = store.get_user(request.user_id)

        if not user_info:
            return {"success": False, "message": "用户不存在", "data": None}

        section_map = {
            "basic": user_info.basic,
            "health": user_info.health,
            "emergency": user_info.emergency,
            "preferences": user_info.preferences,
        }

        if request.section not in section_map:
            return {
                "success": False,
                "message": f"无效的分类: {request.section}",
                "data": None,
            }

        # 合并数据
        section_map[request.section].update(request.data)

        store.save(user_info)

        return {
            "success": True,
            "message": f"更新成功: {request.section}",
            "data": user_info.to_dict(),
        }
    except Exception as e:
        logger.error(f"更新用户档案失败: {e}")
        return {"success": False, "message": str(e), "data": None}


@app.post("/api/profile/update-field")
async def update_profile_field(
    request: UserFieldUpdateRequest, store=Depends(get_user_store)
):
    """
    更新用户档案的单个字段

    Args:
        request: 包含用户ID、分类、字段名和新值
    """
    try:
        store.update_field(
            request.user_id, request.section, request.field, request.value
        )

        user_info = store.get_user(request.user_id)

        return {
            "success": True,
            "message": f"更新成功: {request.section}.{request.field}",
            "data": user_info.to_dict() if user_info else None,
        }
    except ValueError as e:
        return {"success": False, "message": str(e), "data": None}
    except Exception as e:
        logger.error(f"更新用户档案字段失败: {e}")
        return {"success": False, "message": str(e), "data": None}


@app.delete("/api/profile/delete")
async def delete_user_profile(user_id: str, store=Depends(get_user_store)):
    """
    删除用户档案

    Args:
        user_id: 用户ID
    """
    try:
        success = store.delete_user(user_id)

        if success:
            return {"success": True, "message": "删除成功", "data": None}
        else:
            return {"success": False, "message": "用户不存在", "data": None}
    except Exception as e:
        logger.error(f"删除用户档案失败: {e}")
        return {"success": False, "message": str(e), "data": None}


@app.get("/api/profile/llm-context")
async def get_profile_for_llm(user_id: str, store=Depends(get_user_store)):
    """
    获取用户档案信息用于LLM上下文

    Args:
        user_id: 用户ID
    """
    try:
        context = store.get_all_fields(user_id)

        if not context:
            return {"success": False, "message": "用户不存在", "data": None}

        return {"success": True, "message": "获取成功", "data": context}
    except Exception as e:
        logger.error(f"获取LLM上下文失败: {e}")
        return {"success": False, "message": str(e), "data": None}


# ==================== 健康检查 ====================


@app.get("/health")
async def health_check():
    return {
        "status": "ok",
        "version": "2.0.0",
        "framework": "LangChain",
        "timestamp": datetime.now().isoformat(),
        "model": LLM_MODEL,
    }


# ==================== 路由：MCP工具接口 ====================


class MCPRequest(BaseModel):
    tool_name: str
    arguments: Dict[str, Any] = {}


@app.post("/api/mcp/call")
async def mcp_call(request: MCPRequest, mcp=Depends(get_mcp)):
    """通用MCP工具调用接口"""
    try:
        result = mcp.call(request.tool_name, request.arguments)
        return {
            "success": result.success,
            "result": result.result,
            "error": result.error,
            "service": result.service,
            "duration_ms": result.duration_ms,
        }
    except Exception as e:
        logger.error(f"MCP调用失败: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/mcp/init")
async def mcp_init_services(services: Optional[List[str]] = None):
    """初始化MCP服务"""
    try:
        registry = init_mcp_services(services)
        return {
            "success": True,
            "services": registry.get_services(),
            "tools": list(registry.get_tools().keys()),
        }
    except Exception as e:
        logger.error(f"MCP服务初始化失败: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/mcp/tools/all")
async def mcp_list_all_tools():
    """获取所有工具"""
    tools = get_all_tools()
    return {
        "success": True,
        "count": len(tools),
        "tools": [{"name": t.name, "description": t.description} for t in tools],
    }


# ==================== 路由：TTS语音合成接口 ====================


class TTSRequest(BaseModel):
    text: str
    voice: str = "Mia"  # 默认使用 Mia 音色
    speed: str = "medium"  # 语速: slow, medium, fast


@app.post("/api/tts")
async def text_to_speech(request: TTSRequest):
    """
    阿里云TTS语音合成接口

    直接调用阿里云DashScope API，生成WAV音频文件
    返回音频文件URL供前端播放

    语速控制 (speed):
    - slow: 较慢语速
    - medium: 正常语速 (默认)
    - fast: 较快语速
    """
    import base64
    import uuid
    import wave

    try:
        import dashscope

        # 设置API Key
        api_key = os.getenv("DASHSCOPE_API_KEY") or os.getenv("BAIDLIAN_API_KEY", "")
        dashscope.api_key = api_key
        dashscope.base_http_api_url = "https://dashscope.aliyuncs.com/api/v1"

        # 语速指令映射
        speed_instructions = {
            "slow": "语速较慢，舒缓平和",
            "medium": "语速适中，自然流畅",
            "fast": "语速较快，清晰明快",
        }
        instruction = speed_instructions.get(
            request.speed, speed_instructions["medium"]
        )

        # 流式调用TTS
        audio_chunks = []
        response = dashscope.MultiModalConversation.call(
            model="qwen3-tts-instruct-flash",
            text=request.text[:500],  # 限制文本长度
            voice=request.voice,
            language_type="Chinese",
            instructions=instruction,
            optimize_instructions=True,
            stream=True,
        )

        for chunk in response:
            if chunk.output and chunk.output.audio:
                audio_data = chunk.output.audio.data
                if audio_data:
                    audio_chunks.append(base64.b64decode(audio_data))
                if chunk.output.finish_reason == "stop":
                    break

        if audio_chunks:
            # 合并所有音频块
            combined_audio = b"".join(audio_chunks)

            # 保存为临时WAV文件到static目录
            static_dir = Path("static")
            static_dir.mkdir(exist_ok=True)

            filename = f"tts_{uuid.uuid4().hex}.wav"
            wav_path = static_dir / filename

            with wave.open(str(wav_path), "wb") as wav_file:
                wav_file.setnchannels(1)
                wav_file.setsampwidth(2)  # 16-bit
                wav_file.setframerate(24000)
                wav_file.writeframes(combined_audio)

            logger.info(f"[TTS] 音频已生成: {wav_path}")

            return {
                "success": True,
                "audio_url": f"/static/{filename}",
                "text": request.text[:100],
                "voice": request.voice,
                "speed": request.speed,
            }
        else:
            return {"success": False, "error": "语音合成失败：无音频数据"}

    except ImportError as e:
        logger.error(f"[TTS] 依赖未安装: {e}")
        return {"success": False, "error": f"TTS依赖未安装: {str(e)}"}
    except Exception as e:
        logger.error(f"[TTS] 调用失败: {e}")
        return {"success": False, "error": f"语音合成出错: {str(e)}"}


# ==================== 路由：ASR语音识别接口 ====================


@app.post("/api/asr")
async def audio_to_text(file: UploadFile = File(...)):
    """
    阿里云Paraformer语音识别接口

    接收前端上传的音频文件，识别为文字
    支持格式: wav (16kHz, 单声道, PCM)
    """
    from http import HTTPStatus
    import uuid

    try:
        from dashscope.audio.asr import Recognition

        # 保存上传的音频文件
        static_dir = Path("static")
        static_dir.mkdir(exist_ok=True)

        file_ext = (
            file.filename.split(".")[-1].lower() if "." in file.filename else "wav"
        )
        temp_filename = f"asr_{uuid.uuid4().hex}.wav"
        temp_path = static_dir / temp_filename

        # 写入临时文件
        content = await file.read()
        with open(temp_path, "wb") as f:
            f.write(content)

        logger.info(f"[ASR] 收到音频文件: {temp_filename}, 大小: {len(content)} bytes")

        # 设置DashScope API Key
        import dashscope

        api_key = os.getenv("DASHSCOPE_API_KEY") or os.getenv("BAIDLIAN_API_KEY", "")
        dashscope.api_key = api_key
        dashscope.base_http_api_url = "https://dashscope.aliyuncs.com/api/v1"

        # 调用Paraformer识别 (使用wav格式)
        recognition = Recognition(
            model="paraformer-realtime-v2",
            format="wav",
            sample_rate=16000,
            language_hints=["zh", "en"],
            callback=None,
        )

        result = recognition.call(str(temp_path))

        # 识别完成后删除临时文件
        try:
            temp_path.unlink()
        except:
            pass

        if result.status_code == HTTPStatus.OK:
            sentences = result.get_sentence()
            if sentences:
                text = sentences[0].get("text", "")
                logger.info(f"[ASR] 识别成功: {text}")
                return {"success": True, "text": text}
            else:
                return {"success": False, "error": "未能识别出文字"}
        else:
            logger.error(f"[ASR] 识别失败: {result.message}")
            return {"success": False, "error": f"识别失败: {result.message}"}

    except ImportError as e:
        logger.error(f"[ASR] 依赖未安装: {e}")
        return {"success": False, "error": f"ASR依赖未安装: {str(e)}"}
    except Exception as e:
        logger.error(f"[ASR] 调用失败: {e}")
        import traceback

        logger.error(traceback.format_exc())
        return {"success": False, "error": f"语音识别出错: {str(e)}"}


# ==================== 定时清理静态文件 ====================
import threading
import time


def clean_old_files():
    """清理static目录中超过24小时的音频文件"""
    static_dir = Path("static")
    if not static_dir.exists():
        return

    now = datetime.now()
    cleaned = 0

    for file in static_dir.glob("tts_*.wav"):
        try:
            mtime = datetime.fromtimestamp(file.stat().st_mtime)
            age = (now - mtime).total_seconds()
            if age > 24 * 3600:
                file.unlink()
                cleaned += 1
        except Exception as e:
            logger.warning(f"清理文件失败 {file}: {e}")

    if cleaned > 0:
        logger.info(f"[Cleanup] 已清理 {cleaned} 个过期音频文件")


def cleanup_task():
    """定时清理任务：每天12点执行"""
    while True:
        try:
            now = datetime.now()
            if now.hour == 12 and now.minute == 0:
                logger.info("[Cleanup] 开始清理过期音频文件...")
                clean_old_files()
        except Exception as e:
            logger.error(f"[Cleanup] 清理任务出错: {e}")
        time.sleep(60)


def start_cleanup_timer():
    """启动定时清理线程"""
    cleanup_thread = threading.Thread(target=cleanup_task, daemon=True)
    cleanup_thread.start()
    logger.info("[Cleanup] 定时清理任务已启动 (每天12点执行)")


# ==================== 启动 ====================

if __name__ == "__main__":
    import uvicorn

    logger.info("=" * 50)
    logger.info("银发Agent助手 API服务启动 (LangChain版)")
    logger.info("=" * 50)

    # 初始化MCP服务
    logger.info("正在初始化MCP服务...")
    try:
        mcp_registry = init_mcp_services()
        logger.info(f"MCP服务初始化完成: {mcp_registry.get_services()}")
    except Exception as e:
        logger.warning(f"MCP服务初始化警告: {e}")

    logger.info(f"API地址: http://localhost:8000")
    logger.info(f"对话页面: http://localhost:8000/chat")
    logger.info(f"管理后台: http://localhost:8000/admin")
    logger.info("=" * 50)

    # 启动定时清理任务
    start_cleanup_timer()

    uvicorn.run(app, host="::", port=8000)
