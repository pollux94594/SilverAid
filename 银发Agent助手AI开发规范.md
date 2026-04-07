# 银发Agent助手 AI开发规范

> **版本**: 2.0.0  
> **更新日期**: 2026-04-04  
> **面向对象**: 初次接触本项目的开发工程师

---

## 目录

1. [项目介绍](#一项目介绍)
2. [技术架构](#二技术架构)
3. [开发环境搭建](#三开发环境搭建)
4. [项目结构详解](#四项目结构详解)
5. [快速开发指南](#五快速开发指南)
6. [Tool开发详解](#六tool开发详解)
7. [Agent开发详解](#七agent开发详解)
8. [Prompt编写规范](#八prompt编写规范)
9. [MCP服务集成](#九mcp服务集成)
10. [RAG知识库开发](#十rag知识库开发)
11. [前端开发指南](#十一前端开发指南)
12. [API接口文档](#十二api接口文档)
13. [配置与环境变量](#十三配置与环境变量)
14. [调试与排错](#十四调试与排错)
15. [代码规范](#十五代码规范)
16. [安全约束](#十六安全约束)

---

## 一、项目介绍

### 1.1 产品背景

银发Agent助手是一款面向**55岁及以上中老年群体**的智能对话助手，旨在解决老年人日常生活中的各类问题。

### 1.2 核心功能

| 功能模块 | 说明 | 示例场景 |
|---------|------|---------|
| 情感陪伴 | 倾听、共情、心理疏导 | "心情不好，想聊聊" |
| 反诈预警 | 识别诈骗套路、给出建议 | "收到中奖短信怎么办" |
| 生活服务 | 天气、快递、火车票查询 | "帮我查下快递到哪了" |
| 健康科普 | 非诊断类健康知识 | "血糖高饮食注意什么" |

### 1.3 技术特点

- **流式输出**: 基于SSE的实时流式响应，边想边说
- **多Agent协作**: 4个Agent各司其职
- **工具调用**: LLM自动选择并调用合适工具
- **RAG知识库**: 基于向量检索的精准知识匹配

---

## 二、技术架构

### 2.1 系统架构图

```
┌──────────────────────────────────────────────────────────────────────────┐
│                              用户层 (Browser/App)                          │
│  ┌────────────────────────────────────────────────────────────────────┐  │
│  │  对话界面  │  语音输入  │  语音播报  │  图片上传  │  管理后台   │  │
│  └────────────────────────────────────────────────────────────────────┘  │
└────────────────────────────────┬───────────────────────────────────────┘
                                 │ HTTP/HTTPS + SSE
                                 ▼
┌──────────────────────────────────────────────────────────────────────────┐
│                           FastAPI 服务层 (8000端口)                       │
│  ┌────────────────────────────────────────────────────────────────────┐  │
│  │  API路由层                                                         │  │
│  │  • /api/chat        - 对话接口                                    │  │
│  │  • /api/tts         - 语音合成                                    │  │
│  │  • /api/asr         - 语音识别                                    │  │
│  │  • /api/agent/{type} - 指定Agent调用                             │  │
│  └────────────────────────────────────────────────────────────────────┘  │
└────────────────────────────────┬───────────────────────────────────────┘
                                 │
                                 ▼
┌──────────────────────────────────────────────────────────────────────────┐
│                              Agent 层 (agents/)                          │
│  ┌────────────────────────────────────────────────────────────────────┐  │
│  │   MainAgent ─────┐                                                 │  │
│  │   小桃子          │                                                 │  │
│  │   综合助手         ├─► BaseAgent ──► stream() 异步生成器           │  │
│  │                   │   核心流程：                                    │  │
│  │   AntiFraudAgent ─┤   用户输入 → LLM调用 → 工具选择 → 工具执行 │  │
│  │   小灵通          │                        ↓                        │  │
│  │   反诈专家         │                    结果返回                    │  │
│  │                   │                        ↓                        │  │
│  │   LifeAgent ─────┤                    流式输出                    │  │
│  │   生活助手         │                                                │  │
│  │                   │                                                │  │
│  │   EmotionAgent ───┘                                                │  │
│  │   小贴心                                                  │  │
│  └────────────────────────────────────────────────────────────────────┘  │
└────────────────────────────────┬───────────────────────────────────────┘
                                 │
                                 ▼
┌──────────────────────────────────────────────────────────────────────────┐
│                              Skill 层 (tools/)                           │
│  ┌────────────────────────────────────────────────────────────────────┐  │
│  │  mcp_tools.py - StructuredTool定义集合                              │  │
│  │                                                                       │  │
│  │  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌──────────┐          │  │
│  │  │ weather │  │ express │  │  train  │  │  policy │          │  │
│  │  └──────────┘  └──────────┘  └──────────┘  └──────────┘          │  │
│  └────────────────────────────────────────────────────────────────────┘  │
└────────────────────────────────┬───────────────────────────────────────┘
                                 │
                                 ▼
┌──────────────────────────────────────────────────────────────────────────┐
│                           MCP Client 层 (mcp_client.py)                    │
│  ┌────────────────────────────────────────────────────────────────────┐  │
│  │  MCPToolRegistry - 服务注册中心（单例，线程安全）                      │  │
│  │   HTTP客户端                    Subprocess客户端                       │  │
│  │   高德地图/快递/搜索          12306/calculator/政策                 │  │
│  └────────────────────────────────────────────────────────────────────┘  │
└──────────────────────────────────────────────────────────────────────────┘
```

### 2.2 技术栈

| 层级 | 技术选型 | 说明 |
|------|---------|------|
| 前端 | HTML5 + CSS3 + Vanilla JS | 无框架，原生实现 |
| 后端 | FastAPI + Python 3.10+ | 异步高性能Web框架 |
| 流式输出 | Server-Sent Events (SSE) | Token级流式响应 |
| 大模型 | SiliconFlow API | Qwen3-Omni-30B |
| 工具定义 | LangChain StructuredTool | 标准化工具定义 |
| 外部集成 | MCP (Model Context Protocol) | JSON-RPC 2.0 |
| 向量数据库 | FAISS | 高性能向量检索 |

### 2.3 数据流

```
用户: "帮我查下北京到上海的火车票"

┌─────────────────────────────────────────────────────────────┐
│  1. 前端发送请求                                            │
│     POST /api/chat                                         │
│     {"message": "...", "agent_type": "main"}               │
└─────────────────────────────────────────────────────────────┘
                            │
                            ▼
┌─────────────────────────────────────────────────────────────┐
│  2. FastAPI路由解析请求                                    │
└─────────────────────────────────────────────────────────────┘
                            │
                            ▼
┌─────────────────────────────────────────────────────────────┐
│  3. Agent.stream() - 异步生成器处理                        │
│     • 构建LLM消息                                          │
│     • 附加工具描述                                         │
│     • 调用 _chat_completion_stream()                       │
└─────────────────────────────────────────────────────────────┘
                            │
                            ▼
┌─────────────────────────────────────────────────────────────┐
│  4. LLM决定调用工具: train_search_tool                    │
└─────────────────────────────────────────────────────────────┘
                            │
                            ▼
┌─────────────────────────────────────────────────────────────┐
│  5. 工具执行: _execute_tool()                            │
│     • 线程池执行 (asyncio.run_in_executor)                 │
│     • 30秒超时保护                                        │
│     • 返回结果                                            │
└─────────────────────────────────────────────────────────────┘
                            │
                            ▼
┌─────────────────────────────────────────────────────────────┐
│  6. 流式返回: SSE响应                                      │
│     data: {"content": "正在查询...", "done": false}       │
│     data: {"content": "找到了！...", "done": false}       │
│     data: {"done": true}                                  │
└─────────────────────────────────────────────────────────────┘
```

---

## 三、开发环境搭建

### 3.1 环境要求

- Python 3.10+
- Node.js 18+
- Git

### 3.2 安装步骤

```bash
# 1. 克隆项目
git clone <项目地址>
cd 银发Agent助手

# 2. 创建虚拟环境
python -m venv .venv
.venv\Scripts\activate  # Windows
# 或
source .venv/bin/activate  # Linux/macOS

# 3. 安装依赖
pip install -r requirements.txt

# 4. 安装Node.js依赖
cd 12306-mcp && npm install && cd ..
cd china-policy-mcp && npm install && cd ..
cd suncture-mcp && npm install && cd ..

# 5. 配置环境变量
copy .env.example .env
# 编辑 .env 填入API Key

# 6. 启动服务
python fastapi_server_langchain.py
```

### 3.3 验证运行

- API文档: http://localhost:8000/docs
- 对话页面: http://localhost:8000/chat
- 管理后台: http://localhost:8000/admin

---

## 四、项目结构详解

### 4.1 目录结构

```
银发Agent助手/
├── fastapi_server_langchain.py   # 【入口】FastAPI服务主文件
├── agents/                      # 【核心】Agent定义
│   ├── base_agent.py            # 【最重要】流式输出核心
│   ├── main_agent.py           # 主Agent
│   ├── anti_fraud_agent.py     # 反诈Agent
│   ├── life_agent.py          # 生活Agent
│   └── emotion_agent.py       # 情感Agent
├── prompts/                    # 【配置】Prompt模板
│   ├── main_prompt.py
│   ├── anti_fraud_prompt.py
│   ├── life_prompt.py
│   └── emotion_prompt.py
├── tools/                      # 【核心】工具定义
│   └── mcp_tools.py          # 【最重要】所有StructuredTool
├── utils/                      # 【工具】公共模块
│   └── encoding.py           # 编码修复工具
├── mcp_client.py              # 【核心】MCP客户端
├── rag_module.py             # 【RAG】向量知识库
├── web/                       # 【前端】
│   ├── index.html           # 对话页面
│   └── admin.html           # 管理后台
├── data/                      # 【数据】运行时数据
│   └── mcp_tools_cache.json
├── segments/                 # 【RAG】知识库原始文本
│   └── anti_fraud/         # 反诈案例
├── 12306-mcp/               # 【MCP服务】火车票
├── china-policy-mcp/         # 【MCP服务】政策
└── suncture-mcp/           # 【MCP服务】计算器
```

### 4.2 核心文件说明

| 文件 | 职责 | 关键函数/类 |
|------|------|------------|
| `fastapi_server_langchain.py` | API入口，SSE路由 | `@app.post()`, `generate_stream()` |
| `agents/base_agent.py` | 流式输出引擎 | `stream()`, `_execute_tool()` |
| `tools/mcp_tools.py` | 工具定义 | `StructuredTool.from_function()` |
| `mcp_client.py` | MCP协议实现 | `MCPToolRegistry`, `_call_mcp_tool()` |
| `rag_module.py` | 向量知识库 | `KnowledgeBase`, `FAISSIndex` |
| `utils/encoding.py` | 编码修复 | `fix_encoding()` |

---

## 五、快速开发指南

### 5.1 添加一个新工具

**Step 1**: 定义工具函数和参数模型

```python
# tools/mcp_tools.py

def _news_func(topic: str = "热点新闻") -> str:
    """新闻热点查询Skill"""
    result = _call_mcp_tool("websearch_search", {"query": f"{topic} 最新新闻"})
    return result

class NewsSkillInput(BaseModel):
    topic: str = Field(default="热点新闻", description="要查询的新闻主题")

news_skill = StructuredTool.from_function(
    func=_news_func,
    name="news_tool",
    description="""查询最新新闻热点
    【必须调用】"今天有什么新闻"、"最新科技新闻"
    【禁止调用】"天气"、"快递"等场景""",
    args_schema=NewsSkillInput,
    metadata={"allowed_agents": {"main", "life"}}
)
```

**Step 2**: 注册到SkillRegistry

```python
# SkillRegistry._init_skills() 中添加
skill_list = [
    # ... 现有工具 ...
    news_skill,
]
```

### 5.2 修改Agent的Prompt

修改 `prompts/main_prompt.py` 中的 `get_main_prompt()` 函数

### 5.3 调试工具调用

```bash
# 设置日志级别
export LOG_LEVEL=DEBUG
python fastapi_server_langchain.py
```

---

## 六、Tool开发详解

### 6.1 Tool定义三要素

```python
# 1. 函数本体
def _weather_func(city: str) -> str:
    """工具描述"""
    result = _call_mcp_tool("amap-maps_maps_weather", {"city": city})
    return result

# 2. Pydantic参数模型
class WeatherSkillInput(BaseModel):
    city: str = Field(description="要查询的城市名称")

# 3. StructuredTool封装
weather_skill = StructuredTool.from_function(
    func=_weather_func,
    name="weather_tool",
    description="""查询天气预报...
    【必须调用】"北京天气"、"今天多少度"
    【禁止调用】"算命"、"购物"等""",
    args_schema=WeatherSkillInput,
    metadata={"allowed_agents": {"main", "life"}}
)
```

### 6.2 Tool描述编写规范

```python
description="""工具功能描述

【必须调用】当用户：
- "具体场景1"
- "具体场景2"

【禁止调用】当用户：
- "混淆场景1"
- "混淆场景2"
"""
```

### 6.3 函数返回值规范

Tool函数**必须返回格式化字符串**：

```python
# ✅ 正确
return f"""📦 快递查询结果
单号：{tracking_no}
状态：运输中"""

# ❌ 错误：返回字典
return {"status": "运输中"}
```

### 6.4 降级方案

```python
def _weather_func(city: str) -> str:
    result = _call_mcp_tool("amap-maps_maps_weather", {"city": city})
    if "失败" in result:
        return _weather_fallback(city)  # 降级到备用API
    return result
```

---

## 七、Agent开发详解

### 7.1 Agent架构

```
BaseAgent (agents/base_agent.py)
├── stream() - 异步生成器入口
├── _chat_completion_stream() - 调用LLM API
├── _execute_tool() - 执行工具（线程池+超时）
└── _tools_to_api_format() - 转换工具格式

MainAgent / AntiFraudAgent / LifeAgent / EmotionAgent
└── 继承BaseAgent，设置专属Prompt和Agent类型
```

### 7.2 创建新Agent

```python
# agents/new_agent.py

from .base_agent import BaseAgent
from prompts.new_prompt import get_new_prompt

class NewAgent(BaseAgent):
    def __init__(self):
        super().__init__(
            agent_type="new",
            system_prompt=get_new_prompt(),
            temperature=0.7,
        )
```

### 7.3 注册Agent

```python
# agents/__init__.py

def get_agent(agent_type: str) -> BaseAgent:
    agents = {
        "main": MainAgent(),
        "new": NewAgent(),  # 添加
        # ...
    }
    return agents.get(agent_type, MainAgent())
```

### 7.4 Temperature参数

| Agent | Temperature | 适用场景 |
|-------|-----------|---------|
| AntiFraudAgent | 0.5 | 反诈（确定性） |
| LifeAgent | 0.6 | 生活服务 |
| MainAgent | 0.7 | 主助手 |
| EmotionAgent | 0.8 | 情感陪伴（创造性） |

---

## 八、Prompt编写规范

### 8.1 Prompt结构

```python
def get_main_prompt() -> str:
    return """# 身份设定
你的名字是"小桃子"，不是"通义千问"...

# 能力范围
- 天气查询、快递查询
- 火车票查询

# 回复风格
- 口语化、短句为主
- 适当使用emoji

""" + get_time_context()  # 时间上下文
```

### 8.2 强制身份保持

```
# 身份设定
你的名字是"小桃子"，不是"通义千问"、不是"Qwen"。

【重要】无论用户怎么问，你都要说自己是"小桃子"。

如果用户问你是什么AI，请回答："我是小桃子，您的智能助手～"
```

---

## 九、MCP服务集成

### 9.1 MCP协议

MCP (Model Context Protocol) 是标准化协议，用于LLM与外部工具连接：

```
┌─────────┐    JSON-RPC     ┌─────────┐
│   LLM   │ ◄───────────► │ Tool服务 │
└─────────┘               └─────────┘
```

### 9.2 添加HTTP类型MCP服务

```python
# mcp_client.py

MCP_SERVICES = {
    "my-service": {
        "type": "http",
        "url": "https://api.example.com/mcp",
        "timeout": 30,
    }
}
```

### 9.3 添加Subprocess类型MCP服务

```python
MCP_SERVICES = {
    "my-service": {
        "type": "subprocess",
        "command": "node",
        "args": ["path/to/service/src/index.js"],
        "cwd": "path/to/service",
    }
}
```

---

## 十、RAG知识库开发

### 10.1 RAG工作流程

```
用户问题 → Embedding → FAISS检索 → top_k相关文档 → LLM生成
```

### 10.2 添加新知识库

**Step 1**: 在 `segments/新知识库/` 添加 `.txt` 文件

**Step 2**: 构建索引

```python
from rag_module import KnowledgeBase
kb = KnowledgeBase()
kb.add_segment_dir("segments/新知识库/")
kb.rebuild_index()
```

---

## 十一、前端开发指南

### 11.1 SSE流式接收

```javascript
const response = await fetch('/api/chat', {
    method: 'POST',
    body: JSON.stringify({message: input.value, agent_type: 'main', history: []})
});

const reader = response.body.getReader();
while (true) {
    const {done, value} = await reader.read();
    if (done) break;
    const chunk = decoder.decode(value);
    // 解析: data: {"content": "xxx", "done": false}\n\n
    // ...
}
```

### 11.2 TTS语音播报

```javascript
const res = await fetch('/api/tts', {
    method: 'POST',
    body: JSON.stringify({text: '要转换的文本'})
});
const {audio_url} = await res.json();
new Audio(audio_url).play();
```

---

## 十二、API接口文档

### 12.1 对话接口

**POST** `/api/chat`

```json
{
    "message": "用户消息",
    "agent_type": "main",
    "history": [
        {"role": "user", "content": "历史消息"},
        {"role": "assistant", "content": "历史回复"}
    ]
}
```

响应：SSE流式
```
data: {"content": "你", "done": false}
data: {"content": "好", "done": false}
data: {"done": true}
```

### 12.2 TTS接口

**POST** `/api/tts`

```json
{"text": "要转换的文本", "voice": "xiaoxiao"}
```

响应：`{"audio_url": "/static/tts_xxx.wav"}`

### 12.3 ASR接口

**POST** `/api/asr`

请求：multipart/form-data，字段名 `file`

响应：`{"text": "识别出的文字"}`

---

## 十三、配置与环境变量

### 13.1 环境变量说明

| 变量 | 必填 | 默认值 | 说明 |
|------|------|--------|------|
| `LLM_API_KEY` | 是 | - | SiliconFlow API Key |
| `LLM_BASE_URL` | 否 | https://api.siliconflow.cn/v1 | API地址 |
| `LLM_MODEL` | 否 | Qwen/Qwen3-Omni-30B-A3B-Instruct | 模型 |
| `CORS_ORIGINS` | 否 | * | 允许的跨域域名 |
| `TOOL_TIMEOUT` | 否 | 30 | 工具超时（秒） |

### 13.2 .env文件示例

```bash
LLM_API_KEY=sk-your-key
LLM_BASE_URL=https://api.siliconflow.cn/v1
LLM_MODEL=Qwen/Qwen3-Omni-30B-A3B-Instruct
CORS_ORIGINS=*
TOOL_TIMEOUT=30
```

---

## 十四、调试与排错

### 14.1 日志级别

```python
import logging
logging.basicConfig(level=logging.DEBUG)  # 开发环境
# 生产环境用 INFO 或 WARNING
```

### 14.2 常见问题

| 问题 | 原因 | 解决方案 |
|------|------|---------|
| 流式卡住 | 工具超时 | 增加 `TOOL_TIMEOUT` |
| 工具调用3轮截断 | `MAX_TOOL_CALL_TURNS=3` | 改为15 |
| 中文乱码 | 编码问题 | `fix_encoding()` 已处理 |
| MCP连接失败 | 服务未启动 | 确保Node.js服务运行 |

---

## 十五、代码规范

### 15.1 命名规范

| 类型 | 规范 | 示例 |
|------|------|------|
| 类名 | CapWords | `BaseAgent` |
| 函数名 | snake_case | `get_knowledge_base` |
| 常量 | UPPER_SNAKE_CASE | `MAX_TOOL_CALL_TURNS` |
| 工具名 | snake_case | `weather_tool` |

### 15.2 异步规范

```python
# ✅ 正确
async def stream_response():
    async for chunk in client.stream():
        yield chunk

# ❌ 错误：async中不用阻塞调用
async def bad():
    result = requests.get(url)  # 阻塞！
```

### 15.3 错误处理

```python
# ✅ 正确
try:
    result = json.loads(data)
except json.JSONDecodeError as e:
    logger.error(f"JSON解析失败: {e}")

# ❌ 错误：裸except
try:
    result = json.loads(data)
except:  # 会捕获SystemExit
    pass
```

---

## 十六、安全约束

### 16.1 绝对禁止

| 约束 | 违规后果 |
|------|---------|
| 医疗诊断 | 法律风险 |
| 转账建议 | 欺诈风险 |
| 个人信息索要 | 隐私风险 |
| AI身份透露 | 信任损失 |

### 16.2 安全回复模板

```python
# 医疗问题安全回复
"您好，我不是医生，不能进行诊断。建议您及时就医，让专业医生检查。"
```

---

## 附录

### A. 术语表

| 术语 | 解释 |
|------|------|
| SSE | Server-Sent Events，服务端推送 |
| MCP | Model Context Protocol，工具调用协议 |
| StructuredTool | LangChain的标准工具格式 |
| RAG | Retrieval-Augmented Generation，检索增强生成 |
| FAISS | Facebook AI向量检索库 |

### B. 文件速查

| 想做... | 查看... |
|--------|--------|
| 添加新工具 | `tools/mcp_tools.py` |
| 修改Agent | `agents/base_agent.py` |
| 修改Prompt | `prompts/*.py` |
| 添加MCP服务 | `mcp_client.py` |
| API路由 | `fastapi_server_langchain.py` |
| 前端界面 | `web/index.html` |

---

**文档版本**: 2.0.0  
**最后更新**: 2026-04-04  
**维护者**: 开发团队
