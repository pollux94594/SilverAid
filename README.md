# SilverAid 银发Agent助手

<div align="center">

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](https://opensource.org/licenses/MIT)
[![Python](https://img.shields.io/badge/Python-3.8+-green.svg)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.100+-lightgreen.svg)](https://fastapi.tiangolo.com/)

</div>

面向老年人的AI助手，基于Model Context Protocol (MCP) 和 LangChain 构建，提供反诈教育、情感陪伴、政策咨询、健康指导等功能。

## 核心功能

| 功能 | 说明 |
|------|------|
| **反诈Agent** | 基于真实案例库的电信诈骗防范教育 |
| **情感Agent** | 老年人情感陪伴与心理疏导 |
| **政策查询** | 国务院政策检索与正文解析 |
| **健康咨询** | 医疗健康信息查询、BMI计算、症状自查 |
| **12306火车票** | 火车票查询、过站查询、中转查询 |
| **RAG知识库** | 支持自定义知识库检索 |
| **语音交互** | TTS语音合成 + ASR语音识别 |

## 系统架构

```
┌─────────────────────────────────────────────────────────────┐
│                      Web UI (Chat)                          │
└─────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────┐
│                    FastAPI Server                            │
│                   (LangChain Agents)                         │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐        │
│  │  MainAgent  │  │ AntiFraud   │  │ Emotion     │        │
│  │             │  │ Agent       │  │ Agent       │        │
│  └─────────────┘  └─────────────┘  └─────────────┘        │
└─────────────────────────────────────────────────────────────┘
                              │
          ┌───────────────────┼───────────────────┐
          ▼                   ▼                   ▼
┌─────────────────┐ ┌─────────────────┐ ┌─────────────────┐
│   RAG Module    │ │   MCP Registry   │ │   User Profile  │
│  (FAISS+LLM)    │ │                 │ │   Management    │
└─────────────────┘ └─────────────────┘ └─────────────────┘
                              │
          ┌───────────────────┼───────────────────┐
          ▼                   ▼                   ▼
┌─────────────────┐ ┌─────────────────┐ ┌─────────────────┐
│  12306火车票    │ │  中央政策MCP    │ │  医疗健康MCP    │
└─────────────────┘ └─────────────────┘ └─────────────────┘
          │                   │                   │
          └───────────────────┼───────────────────┘
                              ▼
                    ┌─────────────────┐
                    │   MCP Clients    │
                    │  (HTTP/Subprocess)│
                    └─────────────────┘
```

## 项目结构

```
SilverAid/
├── agents/                  # Agent模块
│   ├── main_agent.py        # 主Agent
│   ├── anti_fraud_agent.py  # 反诈Agent
│   └── emotion_agent.py     # 情感Agent
├── tools/                   # 工具模块
├── prompts/                 # 提示词模板
├── segments/                # 知识库文档 (RAG)
├── data/                    # 数据存储
│   └── faiss_index.bin     # 向量索引
├── static/                  # 静态文件 (TTS音频)
├── web/                     # Web前端页面
├── users/                   # 用户档案管理
├── utils/                   # 工具函数
├── 12306-mcp/               # 12306火车票MCP服务
├── china-policy-mcp/        # 中国政策MCP服务
├── suncture-mcp/            # 医疗健康MCP服务
├── fastapi_server_langchain.py  # 主服务器
├── mcp_client.py            # MCP客户端
├── rag_module.py            # RAG检索模块
└── requirements.txt          # Python依赖
```

## 快速开始

### 环境要求

- Python 3.8+
- Node.js 18+ (用于MCP服务)
- API Keys:
  - 硅基流动 API Key (LLM + Embedding)
  - 阿里云 DashScope API Key (TTS/ASR)

### Windows 安装

```powershell
# 1. 克隆项目
git clone https://github.com/pollux94594/SilverAid.git
cd SilverAid

# 2. 创建虚拟环境
python -m venv venv
.\venv\Scripts\activate

# 3. 安装Python依赖
pip install -r requirements.txt

# 4. 安装Node.js依赖 (MCP服务)
cd 12306-mcp && npm install && npm run build && cd ..
cd china-policy-mcp && npm install && npm run build && cd ..
cd suncture-mcp && npm install && npm run build && cd ..

# 5. 配置环境变量
copy .env.example .env
# 编辑.env填入API密钥

# 6. 运行服务器
python fastapi_server_langchain.py
```

### Linux 安装

```bash
# 1. 克隆项目
git clone https://github.com/pollux94594/SilverAid.git
cd SilverAid

# 2. 创建虚拟环境
python3 -m venv venv
source venv/bin/activate

# 3. 安装Python依赖
pip install -r requirements.txt

# 4. 安装Node.js依赖 (MCP服务)
cd 12306-mcp && npm install && npm run build && cd ..
cd china-policy-mcp && npm install && npm run build && cd ..
cd suncture-mcp && npm install && npm run build && cd ..

# 5. 配置环境变量
cp .env.example .env
# 编辑.env填入API密钥

# 6. 运行服务器
python fastapi_server_langchain.py
```

### Docker 运行

```bash
# 构建镜像
docker build -t silveraid .

# 运行容器
docker run -p 8000:8000 \
  -e LLM_API_KEY=your_key \
  -e LLM_BASE_URL=https://api.siliconflow.cn/v1 \
  -e DASHSCOPE_API_KEY=your_key \
  silveraid
```

## MCP服务配置

### 12306火车票服务

```bash
cd 12306-mcp
npm install
npm run build

# 运行 (stdio模式)
node build/index.js

# 或 HTTP模式
node build/index.js --port 8080
```

### 中国政策MCP服务

```bash
cd china-policy-mcp
npm install
npm run build

# 运行 (stdio模式)
node build/index.js

# 或 SSE模式
npm install -g supergateway
npx supergateway --stdio "node build/index.js" --port 3100
```

### 医疗健康MCP服务

```bash
cd suncture-mcp
npm install
npm run build

# 运行
node dist/bin.js
```

## API接口

### 对话接口

```http
POST /api/chat
Content-Type: application/json

{
  "session_id": "user123",
  "message": "我收到陌生电话说医保卡被盗用",
  "agent_type": "main",
  "user_id": "user123"
}
```

### MCP工具调用

```http
POST /api/mcp/call
Content-Type: application/json

{
  "tool_name": "amap_weather",
  "arguments": {"city": "北京"}
}
```

### TTS语音合成

```http
POST /api/tts
Content-Type: application/json

{
  "text": "您好，有什么可以帮助您的？",
  "voice": "Mia",
  "speed": "medium"
}
```

## 配置说明

环境变量配置文件 `.env`:

```env
# LLM配置
LLM_API_KEY=your_siliconflow_api_key
LLM_BASE_URL=https://api.siliconflow.cn/v1
LLM_MODEL=Qwen/Qwen3-Omni-30B-A3B-Instruct

# Embedding配置
EMBEDDING_API_KEY=your_siliconflow_api_key
EMBEDDING_API_URL=https://api.siliconflow.cn/v1/embeddings
EMBEDDING_MODEL=BAAI/bge-large-zh-v1.5

# 阿里云服务 (TTS/ASR)
DASHSCOPE_API_KEY=your_dashscope_api_key

# MCP服务
BAIDLIAN_API_KEY=your_baiduan_api_key
```

## 访问地址

启动后访问：

- 对话页面: http://localhost:8000/chat
- 管理后台: http://localhost:8000/admin
- API文档: http://localhost:8000/docs

## 开发指南

### 添加新的MCP服务

在 `mcp_client.py` 的 `MCP_SERVICES` 字典中添加服务配置：

```python
"your-service": {
    "url": f"{BAIDLIAN_BASE_URL}/your-service/mcp",
    "name": "服务名称",
    "timeout": 10,
    "description": "服务描述",
}
```

### 添加新的Agent

1. 在 `agents/` 目录创建新的Agent类
2. 继承 `BaseAgent` 或 `RunnableWithMessageHistory`
3. 在 `fastapi_server_langchain.py` 注册

### 知识库管理

通过管理后台上传知识文档：

1. 访问 http://localhost:8000/admin
2. 上传 .txt 或 .json 格式的文档
3. 点击"重建索引"

## 许可证

MIT License

## 致谢

- [LangChain](https://github.com/langchain-ai/langchain) - LLM应用框架
- [Model Context Protocol](https://modelcontextprotocol.io/) - AI工具标准协议
- [硅基流动](https://siliconflow.cn/) - LLM API服务
- [阿里云DashScope](https://dashscope.aliyuncs.com/) - TTS/ASR服务
