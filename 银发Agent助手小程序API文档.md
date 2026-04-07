# 银发Agent助手 - 小程序API接口文档

## 概述

本文档为小程序开发提供后端API参考，涵盖所有HTTP接口的请求/响应格式、认证方式、错误处理等。

**后端服务地址**: `http://localhost:8000`  
**生产环境**: 请根据实际情况修改 `API_BASE`

---

## 目录

1. [认证与用户管理](#1-认证与用户管理)
2. [对话接口](#2-对话接口)
3. [语音合成(TTS)](#3-语音合成tts)
4. [语音识别(ASR)](#4-语音识别asr)
5. [用户档案管理](#5-用户档案管理)
6. [管理后台接口](#6-管理后台接口)
7. [MCP工具接口](#7-mcp工具接口)
8. [流式响应格式](#8-流式响应格式)
9. [错误码说明](#9-错误码说明)

---

## 1. 认证与用户管理

### 1.1 获取/创建用户档案

获取指定用户ID的档案，如果不存在则自动创建。

**请求**

```
GET /api/profile/get-or-create?user_id={user_id}
```

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| user_id | string | 是 | 用户唯一标识 |

**响应**

```json
{
  "success": true,
  "message": "获取成功",
  "data": {
    "user_id": "user_123456_abc123",
    "basic": {
      "nickname": "张阿姨",
      "gender": "女",
      "age": "65",
      "location": "北京",
      "occupation": "退休",
      "family_status": "",
      "bio": ""
    },
    "health": {
      "chronic_diseases": ["高血压"],
      "allergies": [],
      "medications": [],
      "blood_type": "O型",
      "height": "160cm",
      "weight": "65kg",
      "medical_history": "",
      "notes": ""
    },
    "emergency": {
      "contacts": [
        {"name": "王小明", "relationship": "儿子", "phone": "13800138000", "is_primary": true}
      ],
      "family_doctor": {"name": "", "phone": "", "hospital": ""},
      "medical_insurance": ""
    },
    "preferences": {}
  }
}
```

### 1.2 获取用户档案

获取用户完整档案信息。

**请求**

```
GET /api/profile/get?user_id={user_id}
```

### 1.3 创建用户档案

为新用户创建档案。

**请求**

```
POST /api/profile/create?user_id={user_id}
```

**响应**

```json
{
  "success": true,
  "message": "创建成功",
  "data": { /* 用户档案对象 */ }
}
```

---

## 2. 对话接口

### 2.1 主对话接口 (流式SSE)

主Agent对话接口，支持流式输出、图片输入。

**请求**

```
POST /api/chat
Content-Type: application/json
```

**请求体**

```json
{
  "session_id": "session_1234567890",
  "message": "帮我查一下明天北京到上海的火车票",
  "history": [
    {"role": "user", "content": "你好"},
    {"role": "assistant", "content": "您好！有什么可以帮您的？"}
  ],
  "force_websearch": false,
  "image": null,
  "user_id": "user_123456_abc123",
  "agent_type": null
}
```

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| session_id | string | 是 | 会话ID，用于区分不同对话 |
| message | string | 是 | 用户发送的消息内容 |
| history | array | 否 | 历史消息，最多10条 |
| force_websearch | boolean | 否 | 是否强制联网搜索，默认false |
| image | string | 否 | base64编码的图片（可选） |
| user_id | string | 否 | 用户ID，用于加载用户档案 |
| agent_type | string | 否 | Agent类型，默认"main" |

**响应**: 流式SSE，详见 [流式响应格式](#8-流式响应格式)

### 2.2 反诈Agent对话接口

**请求**

```
POST /api/agent/anti_fraud
Content-Type: application/json
```

**请求体**

```json
{
  "session_id": "session_1234567890",
  "history": [
    {"role": "user", "content": "刚才有个电话说我中奖了"}
  ],
  "force_websearch": false,
  "image": null,
  "user_id": "user_123456_abc123"
}
```

### 2.3 情感陪伴Agent对话接口

**请求**

```
POST /api/agent/emotion
Content-Type: application/json
```

---

## 3. 语音合成(TTS)

### 3.1 文本转语音

将文本转换为语音输出。

**请求**

```
POST /api/tts
Content-Type: application/json
```

**请求体**

```json
{
  "text": "您好，有什么可以帮助您的？",
  "voice": "Mia",
  "speed": "medium"
}
```

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| text | string | 是 | 要转换的文本，最大500字符 |
| voice | string | 否 | 音色选择，默认"Mia" |
| speed | string | 否 | 语速：slow/medium/fast，默认medium |

**响应**

```json
{
  "success": true,
  "audio_url": "/static/tts_abc123def456.wav",
  "text": "您好，有什么可以帮助您的？",
  "voice": "Mia",
  "speed": "medium"
}
```

**音频获取**

```
GET /static/tts_abc123def456.wav
```

---

## 4. 语音识别(ASR)

### 4.1 语音转文字

上传音频文件，识别为文字。

**请求**

```
POST /api/asr
Content-Type: multipart/form-data
```

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| file | file | 是 | 音频文件 (WAV格式, 16kHz, 单声道) |

**音频格式要求**

- 格式：WAV (PCM)
- 采样率：16000 Hz
- 声道：单声道
- 位深度：16-bit

**响应**

```json
{
  "success": true,
  "text": "帮我查一下天气"
}
```

---

## 5. 用户档案管理

### 5.1 获取LLM上下文字符串

获取用户档案用于填充LLM上下文。

**请求**

```
GET /api/profile/llm-context?user_id={user_id}
```

**响应**

```json
{
  "success": true,
  "data": {
    "称呼": "张阿姨",
    "性别": "女",
    "年龄": "65",
    "慢性疾病": "高血压",
    "过敏信息": "",
    "紧急联系人": [
      {"姓名": "王小明", "关系": "儿子", "电话": "13800138000"}
    ]
  }
}
```

### 5.2 完整更新用户档案

**请求**

```
POST /api/profile/update-full
Content-Type: application/json
```

**请求体**

```json
{
  "user_id": "user_123456_abc123",
  "basic": {
    "nickname": "张阿姨",
    "gender": "女",
    "age": "65",
    "location": "北京",
    "occupation": "退休",
    "family_status": "子女在外地",
    "bio": ""
  },
  "health": {
    "chronic_diseases": ["高血压", "糖尿病"],
    "allergies": ["青霉素"],
    "medications": ["降压药"],
    "blood_type": "O型",
    "height": "160cm",
    "weight": "65kg",
    "medical_history": "",
    "notes": ""
  },
  "emergency_contacts": [
    {
      "name": "王小明",
      "relationship": "儿子",
      "phone": "13800138000",
      "is_primary": true
    }
  ]
}
```

### 5.3 更新档案分类

更新用户档案的某个分类（basic/health/emergency/preferences）。

**请求**

```
POST /api/profile/update-section
Content-Type: application/json
```

**请求体**

```json
{
  "user_id": "user_123456_abc123",
  "section": "health",
  "data": {
    "chronic_diseases": ["高血压"],
    "blood_type": "O型"
  }
}
```

### 5.4 更新档案单个字段

**请求**

```
POST /api/profile/update-field
Content-Type: application/json
```

**请求体**

```json
{
  "user_id": "user_123456_abc123",
  "section": "basic",
  "field": "nickname",
  "value": "张阿姨"
}
```

### 5.5 删除用户档案

**请求**

```
DELETE /api/profile/delete?user_id={user_id}
```

---

## 6. 管理后台接口

### 6.1 健康检查

**请求**

```
GET /health
```

**响应**

```json
{
  "status": "ok",
  "version": "2.0.0",
  "framework": "LangChain",
  "timestamp": "2024-01-15T10:30:00.000000",
  "model": "Qwen/Qwen3-Omni-30B-A3B-Instruct"
}
```

### 6.2 获取MCP工具统计

**请求**

```
GET /api/admin/tool-stats
```

**响应**

```json
{
  "success": true,
  "data": {
    "total_calls": 150,
    "tools": {
      "weather_tool": 45,
      "train_search_tool": 30,
      "flight_search_tool": 25
    }
  }
}
```

### 6.3 重置工具统计

**请求**

```
POST /api/admin/tool-stats/reset
```

### 6.4 上传知识库文件

**请求**

```
POST /api/admin/upload
Content-Type: multipart/form-data
```

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| file | file | 是 | .txt或.json文件 |

### 6.5 重建知识库索引

**请求**

```
POST /api/admin/rebuild-index
```

### 6.6 获取知识库文件列表

**请求**

```
GET /api/admin/segments?page=1&page_size=10
```

**响应**

```json
{
  "success": true,
  "data": {
    "files": [
      {"name": "anti_fraud_case1.txt", "size": 1024, "modified": "2024-01-15 10:30", "type": "txt"}
    ],
    "total": 5,
    "page": 1,
    "page_size": 10,
    "total_pages": 1
  }
}
```

### 6.7 获取文件内容

**请求**

```
GET /api/admin/segments/{filename}/content
```

### 6.8 删除知识库文件

**请求**

```
DELETE /api/admin/segments/{filename}
```

---

## 7. MCP工具接口

### 7.1 调用MCP工具

直接调用MCP注册表中的工具。

**请求**

```
POST /api/mcp/call
Content-Type: application/json
```

**请求体**

```json
{
  "tool_name": "weather_tool",
  "arguments": {
    "city": "北京"
  }
}
```

**响应**

```json
{
  "success": true,
  "result": {
    "city": "北京",
    "weather": "晴",
    "temperature": "15℃",
    "wind": "北风3级"
  },
  "error": null,
  "service": "amap-maps",
  "duration_ms": 245
}
```

### 7.2 获取所有工具列表

**请求**

```
GET /api/mcp/tools/all
```

**响应**

```json
{
  "success": true,
  "count": 50,
  "tools": [
    {"name": "weather_tool", "description": "查询城市天气预报"},
    {"name": "train_search_tool", "description": "搜索火车票"}
  ]
}
```

### 7.3 初始化MCP服务

**请求**

```
POST /api/mcp/init
Content-Type: application/json
```

**请求体**

```json
["amap-maps", "train-ticket"]
```

---

## 8. 流式响应格式

对话接口返回 SSE (Server-Sent Events) 流式响应。

### 8.1 数据格式

每个数据块格式为 `data: {json}\n\n`

### 8.2 消息类型

#### 8.2.1 RAG状态消息

```json
{
  "type": "rag_status",
  "intent": "auto",
  "matched": true,
  "count": 3,
  "details": [
    {
      "type": "冒充客服诈骗",
      "text": "案例描述...",
      "similarity": 0.85
    }
  ],
  "websearch": false,
  "agent": "main"
}
```

#### 8.2.2 思考过程消息

```json
{
  "type": "reasoning",
  "content": "用户问的是天气，我需要调用天气工具..."
}
```

#### 8.2.3 工具调用开始

```json
{
  "type": "tool_start",
  "tool": "weather_tool",
  "id": "call_abc123"
}
```

#### 8.2.4 工具调用结果

```json
{
  "type": "tool_result",
  "tool": "weather_tool",
  "content": "北京今天天气晴，气温15-25度",
  "collapsed": false
}
```

#### 8.2.5 文本内容消息

```json
{
  "content": "根据查询结果，北京今天天气晴朗，",
  "done": false
}
```

#### 8.2.6 响应完成消息

```json
{
  "content": "",
  "done": true
}
```

#### 8.2.7 错误消息

```json
{
  "error": "抱歉，服务出现了一些问题",
  "done": true
}
```

### 8.3 前端处理示例

```javascript
const response = await fetch(`${API_BASE}/api/chat`, {
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({ /* 请求体 */ })
});

const reader = response.body.getReader();
const decoder = new TextDecoder();
let buffer = '';

while (true) {
  const { done, value } = await reader.read();
  if (done) break;
  
  buffer += decoder.decode(value, { stream: true });
  const lines = buffer.split('\n');
  buffer = lines.pop();
  
  for (const line of lines) {
    if (!line.startsWith('data: ')) continue;
    
    const data = JSON.parse(line.slice(6));
    
    switch (data.type) {
      case 'rag_status':
        // 处理RAG状态
        break;
      case 'tool_result':
        // 处理工具结果
        break;
      case 'reasoning':
        // 处理思考过程
        break;
      default:
        if (data.content) {
          // 显示文本内容
        }
        if (data.done) {
          // 对话结束
        }
    }
  }
}
```

---

## 9. 错误码说明

### HTTP状态码

| 状态码 | 说明 |
|--------|------|
| 200 | 请求成功 |
| 400 | 请求参数错误 |
| 404 | 资源不存在 |
| 413 | 请求过大 |
| 500 | 服务器内部错误 |
| 504 | 请求超时 |

### 业务错误码

| 错误信息 | 说明 |
|----------|------|
| 用户已存在 | 创建用户时用户ID已存在 |
| 用户不存在 | 获取/删除用户时用户ID不存在 |
| 未知的Agent类型 | agent_type参数不正确 |
| 无效的分类 | section参数不是basic/health/emergency/preferences |

---

## 附录

### A. 小程序端示例代码

#### 用户档案模块

```javascript
// 初始化用户
async function initUser() {
  const userId = wx.getStorageSync('user_id') || '';
  
  if (!userId) {
    // 创建新用户
    const newUserId = 'user_' + Date.now() + '_' + Math.random().toString(36).substr(2, 9);
    wx.setStorageSync('user_id', newUserId);
    return newUserId;
  }
  
  return userId;
}

// 获取/创建用户档案
async function getOrCreateProfile(userId) {
  const res = await wx.request({
    url: `${API_BASE}/api/profile/get-or-create`,
    method: 'GET',
    data: { user_id: userId }
  });
  return res.data;
}

// 更新用户健康信息
async function updateHealthInfo(userId, healthData) {
  const res = await wx.request({
    url: `${API_BASE}/api/profile/update-section`,
    method: 'POST',
    header: { 'Content-Type': 'application/json' },
    data: {
      user_id: userId,
      section: 'health',
      data: healthData
    }
  });
  return res.data;
}
```

#### 对话模块

```javascript
// 发送消息（流式）
function sendMessage(userId, message, history = []) {
  return wx.request({
    url: `${API_BASE}/api/chat`,
    method: 'POST',
    header: {
      'Content-Type': 'application/json'
    },
    data: {
      session_id: 'session_' + Date.now(),
      message: message,
      history: history.slice(-10),
      force_websearch: false,
      user_id: userId
    }
  });
}
```

#### 语音识别模块

```javascript
// 录音并识别
async function recordAndRecognize() {
  // 开始录音
  const recorderManager = wx.getRecorderManager();
  
  recorderManager.start({
    format: 'wav',
    sampleRate: 16000,
    numberOfChannels: 1,
    encodeBitRate: 48000
  });
  
  // 停止录音并发送
  recorderManager.onStop(async (res) => {
    const tempFilePath = res.tempFilePath;
    
    // 上传到服务器识别
    const res2 = await wx.uploadFile({
      url: `${API_BASE}/api/asr`,
      filePath: tempFilePath,
      name: 'file'
    });
    
    const data = JSON.parse(res2.data);
    if (data.success) {
      return data.text; // 返回识别文字
    }
  });
}
```

#### 语音合成模块

```javascript
// 文字转语音并播放
async function textToSpeech(text) {
  const res = await wx.request({
    url: `${API_BASE}/api/tts`,
    method: 'POST',
    header: { 'Content-Type': 'application/json' },
    data: {
      text: text,
      voice: 'Mia',
      speed: 'medium'
    }
  });
  
  if (res.data.success) {
    // 播放音频
    const audio = wx.createInnerAudioContext();
    audio.src = `${API_BASE}${res.data.audio_url}`;
    audio.play();
    return audio;
  }
}
```

### B. 注意事项

1. **跨域问题**: 小程序开发时需配置合法域名，后端需设置 `CORS_ORIGINS` 环境变量
2. **流式响应**: 对话接口使用SSE，需要使用 `wx.request` 并处理 `onMessageUpdate`
3. **音频格式**: ASR要求WAV格式(16kHz, 单声道, PCM)，录音时需按此配置
4. **用户ID**: 建议在本地生成并缓存，避免每次都创建新用户
5. **历史记录**: 建议在本地缓存最近10条对话历史，减少网络传输

### C. 环境变量配置

后端 `.env` 文件示例:

```env
# LLM配置
LLM_API_KEY=your_api_key
LLM_BASE_URL=https://api.siliconflow.cn/v1
LLM_MODEL=Qwen/Qwen3-Omni-30B-A3B-Instruct

# 阿里云服务
DASHSCOPE_API_KEY=your_dashscope_key

# CORS配置（多个域名用逗号分隔）
CORS_ORIGINS=https://your-miniprogram.com
```

---

*文档版本: 1.0.0*  
*最后更新: 2024年*
