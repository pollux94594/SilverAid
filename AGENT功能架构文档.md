# 银发Agent助手 - 功能架构文档

> **版本**: 2.0.0  
> **更新日期**: 2026-04-04  
> **文档目的**: 详细说明系统各模块的工作原理、数据流向、工具分配

---

## 目录

1. [系统架构总览](#一系统架构总览)
2. [Agent详细介绍](#二agent详细介绍)
3. [MCP服务与工具分配](#三mcp服务与工具分配)
4. [数据流与调用链路](#四数据流与调用链路)
5. [核心技术细节](#五核心技术细节)
6. [项目模块说明](#六项目模块说明)
7. [工具定义规范](#七工具定义规范)
8. [RAG知识库架构](#八rag知识库架构)

---

## 一、系统架构总览

### 1.1 整体架构图

```
┌────────────────────────────────────────────────────────────────────────────────┐
│                              用户交互层 (Client)                              │
│  ┌──────────────────────────────────────────────────────────────────────────┐ │
│  │                    Web浏览器 / 移动端H5 / 小程序                           │ │
│  │   ┌────────────┐  ┌────────────┐  ┌────────────┐  ┌────────────────┐    │ │
│  │   │  文字输入   │  │  语音输入   │  │  图片上传   │  │   TTS语音播报   │    │ │
│  │   └────────────┘  └────────────┘  └────────────┘  └────────────────┘    │ │
│  └──────────────────────────────────────────────────────────────────────────┘ │
└─────────────────────────────────┬──────────────────────────────────────────────┘
                                  │
                                  │ HTTP / HTTPS
                                  ▼
┌────────────────────────────────────────────────────────────────────────────────┐
│                            FastAPI 服务层 (port:8000)                          │
│  ┌──────────────────────────────────────────────────────────────────────────┐ │
│  │                           API路由层 (routes)                              │ │
│  │  ┌─────────────┐  ┌─────────────┐  ┌──────────────┐  ┌───────────────┐   │ │
│  │  │ /api/chat   │  │ /api/tts   │  │ /api/asr    │  │/api/agent/{} │   │ │
│  │  └─────────────┘  └─────────────┘  └──────────────┘  └───────────────┘   │ │
│  │                                                                          │ │
│  │  ┌─────────────────────────────────────────────────────────────────┐  │ │
│  │  │                     流式响应生成器                                  │  │ │
│  │  │   generate_stream() - 统一入口，管理历史消息，用户画像注入           │  │ │
│  │  └─────────────────────────────────────────────────────────────────┘  │ │
│  └──────────────────────────────────────────────────────────────────────────┘ │
└─────────────────────────────────┬──────────────────────────────────────────────┘
                                  │
                                  │ 内部调用
                                  ▼
┌────────────────────────────────────────────────────────────────────────────────┐
│                            Agent 层 (agents/)                                  │
│  ┌──────────────────────────────────────────────────────────────────────────┐ │
│  │   ┌────────────┐  ┌────────────┐  ┌────────────┐  ┌────────────┐       │ │
│  │   │ MainAgent  │  │AntiFraud  │  │ LifeAgent  │  │EmotionAgent│       │ │
│  │   │  小桃子    │  │  小灵通    │  │  生活助手  │  │   小贴心   │       │ │
│  │   └─────┬──────┘  └─────┬──────┘  └─────┬──────┘  └─────┬──────┘       │ │
│  │         └────────────────┴────────────────┴────────────────┘             │ │
│  │                              │                                          │ │
│  │                    ┌────────▼────────┐                               │ │
│  │                    │   BaseAgent     │                               │ │
│  │                    │   流式输出核心   │                               │ │
│  │                    │ • stream()      │                               │ │
│  │                    │ • 工具调用循环   │                               │ │
│  │                    │ • 历史消息管理   │                               │ │
│  │                    └─────────────────┘                               │ │
│  └──────────────────────────────────────────────────────────────────────────┘ │
└─────────────────────────────────┬──────────────────────────────────────────────┘
                                  │
                                  │ 工具调用 (tool.invoke)
                                  ▼
┌────────────────────────────────────────────────────────────────────────────────┐
│                            Skill 层 (tools/)                                   │
│  ┌──────────────────────────────────────────────────────────────────────────┐ │
│  │                        mcp_tools.py (StructuredTool集合)                   │ │
│  │  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌──────────┐ │ │
│  │  │ weather │  │ express  │  │  train   │  │  flight  │  │  policy  │ │ │
│  │  │  _tool  │  │  _tool   │  │  _search │  │  _search │  │  _search │ │ │
│  │  └──────────┘  └──────────┘  └──────────┘  └──────────┘  └──────────┘ │ │
│  │                                                                          │ │
│  │  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌──────────┐                │ │
│  │  │  bazi   │  │  anti   │  │  web    │  │  calc   │                │ │
│  │  │  _tool  │  │ _fraud  │  │ _search │  │  _tools │                │ │
│  │  └──────────┘  └──────────┘  └──────────┘  └──────────┘                │ │
│  └──────────────────────────────────────────────────────────────────────────┘ │
└─────────────────────────────────┬──────────────────────────────────────────────┘
                                  │
                                  │ _call_mcp_tool()
                                  ▼
┌────────────────────────────────────────────────────────────────────────────────┐
│                          MCP Client 层 (mcp_client.py)                          │
│  ┌──────────────────────────────────────────────────────────────────────────┐ │
│  │                      MCPToolRegistry (单例，线程安全)                       │ │
│  │  ┌──────────────────────────────────────────────────────────────────┐   │ │
│  │  │                      服务发现与注册                                  │   │ │
│  │  │  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌──────────┐        │   │ │
│  │  │  │ HTTP     │  │Subprocess │  │  Tool    │  │ Encoding │        │   │ │
│  │  │  │ Client   │  │  Client   │  │  Cache   │  │  Fix    │        │   │ │
│  │  │  └──────────┘  └──────────┘  └──────────┘  └──────────┘        │   │ │
│  │  └──────────────────────────────────────────────────────────────────┘   │ │
│  └──────────────────────────────────────────────────────────────────────────┘ │
└─────────────────────────────────┬──────────────────────────────────────────────┘
                                  │
        ┌─────────────────────────┼─────────────────────────┐
        │                         │                         │
        ▼                         ▼                         ▼
┌───────────────┐     ┌─────────────────┐     ┌─────────────────┐
│  高德地图MCP  │     │   本地MCP服务   │     │  第三方MCP服务  │
│  (HTTP)      │     │  • 12306火车票  │     │  • express快递  │
│  阿里云百炼   │     │  • calculator   │     │  • websearch   │
│              │     │  • china-policy │     │  • bazi八字    │
└───────────────┘     └─────────────────┘     └─────────────────┘
```

### 1.2 技术栈总览

| 层级 | 技术选型 | 说明 |
|------|---------|------|
| **前端** | HTML5 + CSS3 + Vanilla JS | 无框架，原生实现，减少依赖 |
| **后端** | FastAPI + Python 3.10+ | 异步高性能Web框架 |
| **流式输出** | Server-Sent Events (SSE) | 实现Token级流式响应 |
| **大模型调用** | SiliconFlow API | OpenAI兼容接口，Qwen3-Omni-30B |
| **工具定义** | LangChain StructuredTool | 标准化工具定义规范 |
| **外部集成** | MCP (Model Context Protocol) | JSON-RPC 2.0 协议 |
| **向量数据库** | FAISS | Facebook开源，高性能向量检索 |
| **Embedding** | BAAI/bge-large-zh-v1.5 | 中文向量模型 |
| **HTTP客户端** | httpx | 同步/异步HTTP客户端 |

---

## 二、Agent详细介绍

### 2.1 四大Agent总览

| Agent | 名称 | 角色定位 | Temperature | 工具数量 | 核心场景 |
|-------|------|---------|------------|---------|----------|
| **MainAgent** | 小桃子 | 主对话助手，综合性AI助手 | 0.7 | 全部26个 | 通用对话、多工具协调 |
| **AntiFraudAgent** | 小灵通 | 反诈专家 | 0.5 | 10个 | 可疑电话/短信/链接识别 |
| **LifeAgent** | 生活助手 | 生活服务 | 0.6 | 21个 | 快递/天气/出行/计算 |
| **EmotionAgent** | 小贴心 | 情感陪伴 | 0.8 | 1个 | 倾听、共情、心理疏导 |

### 2.2 MainAgent（小桃子）

**角色定位**: 
- 面向55岁+中老年群体的综合性AI助手
- 统一调度所有工具，协调多工具完成任务
- 亲切、口语化、适老化表达

**系统提示词结构**:
```
# 身份设定
你的名字是"小桃子"，不是"通义千问"、不是"Qwen"...

# 能力范围
- 天气查询、快递查询、火车票查询
- 联网搜索、地图导航
- 情感陪伴、健康科普
- 反诈风险识别

# 回复风格
- 口语化表达，短句为主
- 每句不超过20字
- 适当使用emoji
- 重点信息重复强调
```

**工具分配**: 全部26个工具（见第三章）

**对话示例**:
```
用户：帮我查下从北京到上海的火车票
小桃子：好的，我来帮您查一下北京到上海的火车票！
       请稍等～
       （调用train_search_tool）
       找到了！以下是北京到上海的高铁：
       🚄 G1次 08:00-12:28 二等座553元
       🚄 G5次 09:00-13:28 二等座553元
       需要我帮您订票吗？
```

### 2.3 AntiFraudAgent（小灵通）

**角色定位**:
- 专注于诈骗识别和防范建议
- 基于RAG知识库中的真实诈骗案例进行匹配
- 冷静、专业、给出明确建议

**Temperature设置理由**: 0.5（偏低）
- 反诈场景需要更确定性、一致的回答
- 避免LLM产生幻觉，给出错误的防骗建议

**核心工具**: `anti_fraud_retriever`
- 从RAG知识库检索相似诈骗案例
- 结合案例给出具体应对建议

**工作流程**:
```
用户描述可疑情况
    │
    ▼
调用 anti_fraud_retriever (RAG检索)
    │
    ▼
获取相似诈骗案例 (top_k=3)
    │
    ▼
结合案例生成防骗建议
    │
    ▼
返回结构化建议（识别理由 + 应对步骤）
```

**工具分配**: 10个工具
- weather_tool（保留通用能力）
- geo_tool、location_search_tool（位置查询）
- driving_navigation_tool、walking_navigation_tool、transit_navigation_tool（路线规划）
- express_tool（快递查询辅助）
- train_search_tool（火车票查询辅助）
- websearch_tool（联网搜索）
- **anti_fraud_retriever**（核心，RAG检索）

**对话示例**:
```
用户：刚才收到一条短信，说我中了一等奖，要我点链接领取
小灵通：这是典型的中奖诈骗！千万不要点击链接！
       
       📱【诈骗类型】短信中奖诈骗
       
       【套路解析】
       这类诈骗通常：
       • 声称你中了"一等奖"、"特等奖"
       • 要求点击陌生链接领取
       • 诱导填写银行卡信息
       
       【正确应对】
       1. 不要点击任何链接
       2. 不要回复或拨打短信中的电话
       3. 直接删除短信
       4. 如果已经填写信息，立即报警
       
       如有疑问，可以拨打反诈热线：96110
```

### 2.4 LifeAgent（生活助手）

**角色定位**:
- 专注于日常生活服务
- 快递查询、天气查询、出行规划
- 实用主义，直接给出解决方案

**Temperature设置理由**: 0.6（中等）
- 生活服务需要稳定、可预测的回答
- 但也要有一定创造性解决边界问题

**差异化工具**:
- `bazi_tool`（八字排盘）- 仅LifeAgent可用
- 贷款计算、复利计算等财务工具

**工具分配**: 21个工具
- 高德地图系列（13个）
- 快递MCP（3个）
- 12306火车票（5个）
- 联网搜索（1个）
- 八字排盘（1个）- 仅此Agent
- 计算器MCP（2个）- 贷款、复利

**对话示例**:
```
用户：我的快递到哪了，运单号是SF1234567890
生活助手：（调用express_tool查询）
       📦 您的快递信息：
       快递公司：顺丰速运
       当前状态：运输中
       最新位置：上海市浦东新区转运中心
       预计送达：明天 18:00 前
       
       需要帮您联系快递员吗？
```

### 2.5 EmotionAgent（小贴心）

**角色定位**:
- 纯粹的情感陪伴
- 倾听、共情、温暖陪伴
- **不主动调用工具**，除非用户明确要求

**Temperature设置理由**: 0.8（偏高）
- 情感场景需要更自然、人性化的回复
- 允许一定的创造性和情感表达

**工具分配**: 仅1个工具
- `websearch_tool`（仅在用户明确要求联网时调用）

**设计原则**:
- 优先使用自然语言回应
- 不主动建议用户使用工具
- 强调倾听，不打断用户
- 适时表达理解和关心

**对话示例**:
```
用户：今天心情不好，老伴儿又跟我吵架了...
小贴心：抱抱您～听起来今天不太开心呢。
       
       两个人生活在一起难免有磕磕绊绊，
       能跟我说说是因为什么事情吗？
       
       也许说出来会好受一些的。
```

---

## 三、MCP服务与工具分配

### 3.1 MCP服务来源总览

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                              MCP服务集成架构                                  │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                             │
│   ┌─────────────────────────────────────────────────────────────────────┐   │
│   │                      阿里云百炼MCP平台                                 │   │
│   │   (SiliconFlow代理，实际调用高德/快递/搜索等服务)                      │   │
│   │  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐  ┌───────────┐  │   │
│   │  │ amap-maps  │  │   express   │  │  websearch  │  │   bazi    │  │   │
│   │  │  (13个工具) │  │  (3个工具)  │  │  (1个工具)  │  │  (1个工具)│  │   │
│   │  └─────────────┘  └─────────────┘  └─────────────┘  └───────────┘  │   │
│   └─────────────────────────────────────────────────────────────────────┘   │
│                                     │                                       │
│   ┌─────────────────────────────────┼───────────────────────────────────┐   │
│   │                                 │                                    │   │
│   ▼                                 ▼                                    ▼   │
│   ┌───────────────┐     ┌─────────────────┐     ┌─────────────────┐        │
│   │  高德地图服务  │     │    12306 MCP    │     │   calculator    │        │
│   │  (amap-maps)  │     │  (本地自建)     │     │   (本地npm)     │        │
│   │  天气/地图    │     │   火车票查询    │     │    数学计算     │        │
│   └───────────────┘     └─────────────────┘     └─────────────────┘        │
│                                                                             │
│   ┌─────────────────────────────────────────────────────────────────────┐   │
│   │                         其他本地/第三方MCP服务                          │   │
│   │  ┌─────────────────┐  ┌─────────────────┐  ┌─────────────────────┐     │   │
│   │  │  china-policy  │  │    OpenSky     │  │    其他服务...      │     │   │
│   │  │  政策检索/正文  │  │  航班追踪(4个)  │  │                     │     │   │
│   │  └─────────────────┘  └─────────────────┘  └─────────────────────┘     │   │
│   └─────────────────────────────────────────────────────────────────────┘   │
│                                                                             │
└─────────────────────────────────────────────────────────────────────────────┘
```

### 3.2 各MCP服务详情

#### 3.2.1 高德地图MCP (amap-maps)

**来源**: 阿里云百炼平台代理

**服务地址**: `https://dashscope.aliyuncs.com/api/v1/mcps/amap-maps/mcp`

**提供工具** (共13个):

| 工具名称 | 功能 | 输入参数 | 返回值示例 |
|---------|------|---------|-----------|
| `geo_tool` | 地址转经纬度 | address, city | {"lat": 39.904, "lon": 116.407} |
| `regeocode_tool` | 经纬度转地址 | location | {"province": "北京", "city": "北京市"} |
| `text_search_tool` | 地点关键词搜索 | keywords | [{"name": "天安门", "location": "..."}] |
| `around_search_tool` | 周边搜索 | location, keywords | 附近POI列表 |
| `driving_navigation_tool` | 驾车路线规划 | from, to | {"distance": "15km", "duration": "30min"} |
| `walking_navigation_tool` | 步行路线规划 | from, to | {"distance": "1km", "duration": "15min"} |
| `transit_navigation_tool` | 公共交通规划 | from, to | {"lines": [...], "duration": "45min"} |
| `bicycling_navigation_tool` | 骑行路线规划 | from, to | {"distance": "8km", "duration": "35min"} |
| `navi_launch_tool` | 唤起导航APP | lon, lat | 跳转高德App |
| `take_taxi_tool` | 唤起打车APP | lon, lat | 跳转滴滴/高德打车 |
| `ip_location_tool` | IP定位 | ip | {"city": "北京市"} |
| `poi_detail_tool` | POI详情查询 | id | {"rating": "4.5", "tel": "..."} |
| `weather_tool` | 天气预报 | city | {"temp": "25°C", "weather": "晴"} |

#### 3.2.2 快递MCP (express)

**来源**: 阿里云百炼平台代理

**提供工具** (共3个):

| 工具名称 | 功能 | 输入参数 |
|---------|------|---------|
| `express_tool` | 快递物流查询 | trackingNumber |
| `express_company_tool` | 获取快递公司列表 | 无 |
| `express_identify_tool` | 单号识别公司 | trackingNumber |

#### 3.2.3 12306火车票MCP

**来源**: 本地自建服务 (`flight_ticket_mcp_server/`)

**启动方式**: Node.js subprocess

**提供工具** (共5个):

| 工具名称 | 功能 | 输入参数 | 返回值示例 |
|---------|------|---------|-----------|
| `train_date_tool` | 获取预售日期范围 | departure_date | {"max_date": "2026-04-20"} |
| `train_station_tool` | 车站代码查询 | station_name | {"code": "BJP", "name": "北京"} |
| `train_search_tool` | 火车票搜索 | from, to, date | [{"train_no": "G1", "from": "北京南", ...}] |
| `train_transfer_tool` | 中转查询 | from, transfer, to | [{"legs": [...], "duration": "8h"}] |
| `train_route_tool` | 列车经停站 | train_no, date | [{"station": "北京南", "arrive": "08:00", ...}] |

#### 3.2.4 计算器MCP

**来源**: 本地npm包 (`suncture-mcp`)

**启动方式**: Node.js subprocess

**提供工具** (共10个):

| 工具名称 | 功能 | 输入参数 |
|---------|------|---------|
| `calc_basic_tool` | 基础运算 | expression (如 "2+3*4") |
| `calc_sqrt_tool` | 平方根 | number |
| `calc_mean_tool` | 平均值 | numbers (数组) |
| `calc_sum_tool` | 求和 | numbers (数组) |
| `calc_convert_tool` | 单位转换 | value, from_unit, to_unit |
| `calc_circle_tool` | 圆计算 | radius, type (area/perimeter) |
| `calc_loan_tool` | 贷款月供 | principal, rate, years |
| `calc_compound_interest_tool` | 复利计算 | principal, rate, years |

#### 3.2.5 政策检索MCP (china-policy-mcp)

**来源**: GitHub (https://github.com/Flativ/china-policy-mcp)

**启动方式**: Node.js subprocess

**提供工具** (共2个):

| 工具名称 | 功能 | 输入参数 |
|---------|------|---------|
| `policy_search_tool` | 政策检索 | query |
| `policy_fulltext_tool` | 政策正文 | policy_id |

#### 3.2.6 航班追踪MCP (OpenSky)

**来源**: 本地服务调用OpenSky API

**提供工具** (共4个):

| 工具名称 | 功能 | 输入参数 |
|---------|------|---------|
| `flight_status_tool` | 航班实时状态 | flight_number, date |
| `airport_flights_tool` | 机场航班查询 | airport_code, type |
| `flights_in_area_tool` | 区域航班查询 | min_lat, max_lat, min_lon, max_lon |
| `track_multiple_flights_tool` | 批量跟踪 | flight_numbers, date |

#### 3.2.7 联网搜索MCP (websearch)

**来源**: 阿里云百炼平台

**提供工具** (共1个):

| 工具名称 | 功能 | 输入参数 |
|---------|------|---------|
| `websearch_tool` | 联网搜索 | query |

#### 3.2.8 八字排盘MCP (bazi)

**来源**: 阿里云百炼平台

**提供工具** (共1个):

| 工具名称 | 功能 | 输入参数 |
|---------|------|---------|
| `bazi_tool` | 八字排盘 | name, birth_time |

---

## 四、数据流与调用链路

### 4.1 完整对话流程

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                            用户对话完整流程                                    │
└─────────────────────────────────────────────────────────────────────────────┘

用户输入
    │
    ▼
┌─────────────────────────────────────────┐
│  FastAPI /api/chat                      │
│  1. 解析请求 JSON                       │
│  2. 验证用户ID、Agent类型                │
│  3. 构建历史消息列表                     │
└─────────────────────────────────────────┘
    │
    ▼
┌─────────────────────────────────────────┐
│  generate_stream()                       │
│  1. 获取用户画像 (UserStore)            │
│  2. 注入系统提示词 (Prompt)             │
│  3. 选择Agent实例                       │
└─────────────────────────────────────────┘
    │
    ▼
┌─────────────────────────────────────────┐
│  BaseAgent.stream()                     │
│  1. 构建LLM消息格式                     │
│  2. 添加工具描述 (tools=[])             │
└─────────────────────────────────────────┘
    │
    ▼
┌─────────────────────────────────────────┐
│  _chat_completion_stream()               │
│  1. 调用SiliconFlow API (SSE流式)       │
│  2. 实时解析SSE响应                      │
│  3. 区分: content片段 / tool_calls      │
└─────────────────────────────────────────┘
    │
    ├──[文本内容]──▶ yield chunk ──▶ 前端显示
    │
    └──[工具调用]──▶ 进入工具调用循环
                          │
                          ▼
                    ┌─────────────────┐
                    │ _execute_tool()  │
                    │ 1. 查找工具定义  │
                    │ 2. 线程池执行   │◀── asyncio.run_in_executor()
                    │ 3. 30秒超时保护  │
                    │ 4. 返回结果     │
                    └─────────────────┘
                          │
                          ▼
                    ┌─────────────────┐
                    │ 工具结果注入消息 │
                    │ role=tool       │
                    │ content=结果    │
                    └─────────────────┘
                          │
                          │ 继续循环 (最多15轮)
                          │
                          ▼
                    ┌─────────────────┐
                    │ LLM决定结束     │
                    │ (无tool_calls) │
                    └─────────────────┘
                          │
                          ▼
                    yield done:true
                          │
                          ▼
                    前端显示最终结果
```

### 4.2 工具调用时序图

```
┌────────┐     ┌────────┐     ┌────────┐     ┌────────┐     ┌────────┐
│  用户  │     │ 前端   │     │ FastAPI │     │ Agent  │     │ 工具层  │
└───┬────┘     └───┬────┘     └───┬────┘     └───┬────┘     └───┬────┘
    │             │             │             │             │
    │ 用户输入     │             │             │             │
    │────────────▶│             │             │             │
    │             │ SSE请求     │             │             │
    │             │────────────▶│             │             │
    │             │             │ 路由+流式响应│             │
    │             │             │────────────▶│             │
    │             │             │             │             │
    │             │             │  ┌─────────────────────────────────┐
    │             │             │  │ for turn in range(15):        │
    │             │             │  │   LLM调用                      │
    │             │             │  │       │                        │
    │             │             │  │   检测tool_calls              │
    │             │             │  │       │                        │
    │             │             │  │   有工具 ──▶ _execute_tool()  │
    │             │             │  │       │                        │
    │             │             │  │       ▼                        │
    │             │             │  │   工具结果 ──▶ 添加工具消息  │
    │             │             │  │       │                        │
    │             │             │  │   继续循环                      │
    │             │             │  │       │                        │
    │             │             │  │   无工具 ──▶ 结束             │
    │             │             │  └─────────────────────────────────┘
    │             │             │             │             │
    │             │   SSE流式    │             │             │
    │             │◀────────────│◀────────────│             │
    │             │   chunk     │             │             │
    │             │             │             │             │
    │◀────────────│             │             │             │
    │ 显示文本     │             │             │             │
```

### 4.3 MCP服务调用流程

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                            MCP服务调用流程                                     │
└─────────────────────────────────────────────────────────────────────────────┘

工具函数 (_xxx_func)
    │
    ▼
_call_mcp_tool("服务_工具名", {参数})
    │
    ▼
┌─────────────────────────────────────────┐
│  MCPToolRegistry.call()                  │
│  1. 解析工具名 "服务_工具名"             │
│  2. 查找对应MCPClient                   │
│  3. 构建JSON-RPC 2.0请求                │
└─────────────────────────────────────────┘
    │
    ▼
┌─────────────────────────────────────────┐
│  MCPClient._send_request()              │
│  1. HTTP: requests.post() / httpx      │
│     或                                   │
│     Subprocess: stdin/stdout JSON-RPC   │
│  2. 添加认证头                          │
│  3. 发送请求                            │
│  4. 处理响应 (编码修复)                  │
└─────────────────────────────────────────┘
    │
    ▼
┌─────────────────────────────────────────┐
│  编码修复 (fix_encoding)                  │
│  问题: 12306返回GBK被误读为Latin-1      │
│  解决: 检测Latin-1字符比例，重编码       │
└─────────────────────────────────────────┘
    │
    ▼
    返回工具结果字符串
```

---

## 五、核心技术细节

### 5.1 流式输出实现

**技术选择**: Server-Sent Events (SSE)

**为什么不用WebSocket**:
- SSE更适合"服务器推送"场景（一对多）
- 实现简单，HTTP协议层面支持
- 自动重连机制内置

**SSE格式**:
```
data: {"content": "你", "done": false}

data: {"content": "好", "done": false}

data: {"content": "！", "done": false}

data: {"done": true}
```

**BaseAgent.stream() 实现**:
```python
async def stream(self, message: str, history: List[dict], ...):
    """异步生成器，逐token yield到SSE响应"""
    messages = [{"role": "user", "content": message}]
    
    for turn in range(MAX_TOOL_CALL_TURNS):  # 最多15轮
        async for chunk in self._chat_completion_stream(messages, tools):
            if chunk["type"] == "content":
                # 实时输出文本
                yield f'data: {{"content": "{chunk['content']}", "done": false}}\n\n'
            elif chunk["type"] == "tool_calls":
                # 执行工具
                result = await self._execute_tool(tool_name, args)
                # 添加工具结果到消息
                messages.append({"role": "tool", "content": result})
    
    yield f'data: {{"done": true}}\n\n'
```

### 5.2 工具执行线程池

**问题**: `tool.invoke()` 是同步阻塞调用，会卡住async事件循环

**解决方案**: `asyncio.run_in_executor()`

```python
async def _execute_tool(self, tool_name: str, arguments: dict) -> str:
    loop = asyncio.get_event_loop()
    try:
        # 在线程池中执行，不阻塞事件循环
        result = await asyncio.wait_for(
            loop.run_in_executor(None, tool.invoke, arguments),
            timeout=30.0  # 30秒超时
        )
    except asyncio.TimeoutError:
        return "工具执行超时，请重试"
    return str(result)[:2000]  # 限制长度
```

### 5.3 历史消息管理

```python
# 只保留最近10条历史消息，避免上下文过长
history_dicts = [{"role": m.role, "content": m.content} for m in history[-10:]]

# 构建完整消息
messages = [
    {"role": "system", "content": system_prompt},  # 系统提示词
    *history_dicts,                                 # 历史对话
    {"role": "user", "content": message}            # 当前输入
]
```

### 5.4 用户画像注入

```python
def _build_user_profile_context(user_id: str) -> str:
    """构建用户画像上下文"""
    store = UserStore()
    user = store.get_user(user_id)
    
    if not user:
        return ""
    
    sections = ["【用户信息】"]
    if user.basic.name:
        sections.append(f"姓名：{user.basic.name}")
    if user.basic.age:
        sections.append(f"年龄：{user.basic.age}岁")
    if user.health.chronic_diseases:
        sections.append(f"慢性病：{', '.join(user.health.chronic_diseases)}")
    
    return "\n".join(sections)
```

---

## 六、项目模块说明

### 6.1 目录结构

```
银发Agent助手/
│
├── fastapi_server_langchain.py      # 【入口】FastAPI服务，~1450行
│   ├── API路由定义 (@app.post /api/chat 等)
│   ├── 流式响应生成器 (generate_stream)
│   ├── 用户画像注入 (_build_user_profile_context)
│   ├── TTS/ASR接口
│   └── CORS配置
│
├── agents/                          # 【核心】Agent层
│   ├── base_agent.py               # 【最重要】~580行
│   │   ├── BaseAgent类
│   │   ├── stream() - 异步生成器入口
│   │   ├── _chat_completion_stream() - LLM调用
│   │   ├── _execute_tool() - 工具执行(线程池+超时)
│   │   └── _tools_to_api_format() - 工具格式转换
│   │
│   ├── main_agent.py              # MainAgent
│   ├── anti_fraud_agent.py        # AntiFraudAgent
│   ├── life_agent.py              # LifeAgent
│   └── emotion_agent.py           # EmotionAgent
│
├── prompts/                        # 【配置】Prompt模板
│   ├── main_prompt.py             # 主Agent提示词
│   ├── anti_fraud_prompt.py       # 反诈提示词
│   ├── life_prompt.py             # 生活助手提示词
│   └── emotion_prompt.py           # 情感陪伴提示词
│
├── tools/                          # 【核心】工具层
│   ├── __init__.py                # 导出所有StructuredTool
│   └── mcp_tools.py               # 【最重要】~2300行
│       ├── _call_mcp_tool() - MCP调用封装
│       ├── _format_result() - 结果格式化
│       ├── SkillRegistry类 - 工具注册中心
│       └── 20+个StructuredTool定义
│
├── utils/                          # 【工具】公共模块
│   └── encoding.py                 # 编码修复（解决GBK乱码）
│
├── mcp_client.py                   # 【核心】~1500行
│   ├── MCPToolRegistry类 - 单例，服务注册中心
│   ├── MCPClient类 - HTTP/Subprocess客户端
│   ├── MCPServiceUnavailableError - 异常类
│   └── MCP_SERVICES配置 - 服务地址/配置
│
├── rag_module.py                   # 【RAG】~850行
│   ├── KnowledgeBase类 - 知识库封装
│   ├── FAISSIndex类 - 向量索引
│   ├── EmbeddingService类 - 向量生成
│   └── get_knowledge_base() - 单例获取
│
├── users/                          # 【数据】用户模块
│   └── user_store.py              # 用户信息存储
│
├── web/                            # 【前端】
│   ├── index.html                 # 对话页面
│   └── admin.html                 # 管理后台
│
├── data/                           # 【数据】运行时数据
│   ├── mcp_tools_cache.json       # MCP工具缓存
│   └── faiss_index.bin            # 向量索引文件
│
├── segments/                       # 【RAG】知识库原始文本
│   └── anti_fraud/                # 反诈案例库
│       └── *.txt                  # 分段文本
│
├── 12306-mcp/                     # 【MCP服务】12306火车票
│   ├── src/index.ts              # 服务入口
│   └── package.json
│
├── china-policy-mcp/              # 【MCP服务】政策检索
│   ├── src/index.ts
│   └── package.json
│
└── suncture-mcp/                 # 【MCP服务】计算器
    ├── src/index.ts
    └── package.json
```

### 6.2 核心文件职责矩阵

| 文件 | 职责 | 关键类/函数 |
|------|------|------------|
| `fastapi_server_langchain.py` | API入口、SSE路由、用户画像 | `generate_stream()`, `@app.post()` |
| `agents/base_agent.py` | 流式输出引擎、工具循环 | `BaseAgent.stream()`, `_execute_tool()` |
| `tools/mcp_tools.py` | 工具定义、格式化 | `SkillRegistry`, `_call_mcp_tool()` |
| `mcp_client.py` | MCP协议实现 | `MCPToolRegistry`, `MCPClient` |
| `rag_module.py` | 向量知识库 | `KnowledgeBase`, `FAISSIndex` |
| `utils/encoding.py` | 编码修复 | `fix_encoding()` |

---

## 七、工具定义规范

### 7.1 LangChain StructuredTool标准

```python
# 工具定义三要素：
# 1. 函数本体 (_xxx_func)
# 2. Pydantic参数模型 (XxxSkillInput)
# 3. StructuredTool封装

# ========== 1. 函数本体 ==========
def _weather_func(city: str) -> str:
    """
    天气查询Skill
    
    调用高德地图API查询天气预报
    失败时降级使用Open-Meteo免费API
    
    Args:
        city: 城市名称
        
    Returns:
        格式化天气信息字符串
    """
    result = _call_mcp_tool("amap-maps_maps_weather", {"city": city})
    if "失败" in result:
        return _weather_fallback(city)  # 降级
    return result


# ========== 2. Pydantic参数模型 ==========
class WeatherSkillInput(BaseModel):
    """天气查询输入参数"""
    city: str = Field(
        description="要查询的城市名称",
        examples=["北京", "上海"]
    )


# ========== 3. StructuredTool封装 ==========
weather_skill = StructuredTool.from_function(
    func=_weather_func,
    name="weather_tool",           # 唯一标识
    description="""查询天气预报
    
    【必须调用】
    - "北京天气怎么样"
    - "今天多少度"
    - "明天要下雨吗"
    
    【禁止调用】
    - "帮我算命"（用bazi_tool）
    """,
    args_schema=WeatherSkillInput,
    metadata={
        "allowed_agents": {"main", "life"}  # 允许的Agent
    }
)
```

### 7.2 Tool描述编写原则

**好描述的特征**:
1. 清晰的功能说明
2. 具体的使用示例（用引号包裹用户可能说的话）
3. 明确的禁止场景
4. 自然语言风格

**示例对比**:

❌ 不好:
```python
description="天气查询工具"
```

✅ 好:
```python
description="""查询城市天气预报

当用户问天气相关问题时必须调用：
- "北京天气怎么样"
- "今天多少度"
- "明天会不会下雨"
- "空气湿度怎么样"

不要在以下情况调用：
- 用户问时间（"现在几点"）
- 用户问日期（"今天几号"）
- 用户问计算（"1+1等于几"）
"""
```

### 7.3 工具注册流程

```python
# 1. 定义工具 (tools/mcp_tools.py)
weather_skill = StructuredTool.from_function(...)

# 2. 注册到 SkillRegistry
class SkillRegistry:
    def _init_skills(self):
        self._skills = {
            weather_skill.name: weather_skill,
            # ... 其他工具
        }
    
    def get_skills_by_agent(self, agent_type: str):
        """根据Agent类型过滤可用工具"""
        return [
            s for s in self._skills.values()
            if agent_type in s.metadata.get("allowed_agents", set())
        ]

# 3. BaseAgent获取可用工具
class BaseAgent:
    def __init__(self):
        self.tools = get_tools_by_agent(self.agent_type)
```

---

## 八、RAG知识库架构

### 8.1 RAG工作流程

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                              RAG工作流程                                    │
└─────────────────────────────────────────────────────────────────────────────┘

                           ┌──────────────────┐
                           │   segments/目录   │
                           │  原始文本文件     │
                           │  (~100+条案例)   │
                           └────────┬─────────┘
                                    │
                                    │ 文档加载
                                    ▼
                           ┌──────────────────┐
                           │  文档分段落       │
                           │  ~500字/段落     │
                           └────────┬─────────┘
                                    │
                                    │ Embedding生成
                                    ▼
                           ┌──────────────────┐
                           │  向量存储         │
                           │  (FAISS Index)   │
                           └────────┬─────────┘
                                    │
                         ┌───────────┴───────────┐
                         │                       │
                         ▼                       ▼
              ┌──────────────────┐    ┌──────────────────┐
              │  AntiFraudAgent   │    │   MainAgent      │
              │  反诈案例检索      │    │   (仅当识别到    │
              │                   │    │   诈骗场景时)    │
              └──────────────────┘    └──────────────────┘
```

### 8.2 Embedding与向量检索

```python
# Embedding服务 (rag_module.py)
class EmbeddingService:
    def __init__(self, api_url, api_key, model):
        self.model = model
        self.session = httpx.Client()
    
    def encode(self, texts: List[str]) -> List[List[float]]:
        """批量生成向量"""
        response = self.session.post(
            self.api_url,
            json={
                "model": self.model,
                "input": texts,
                "extra_body": {"normalize_embeddings": True}
            }
        )
        return [item["embedding"] for item in response.json()["data"]]

# FAISS向量索引 (rag_module.py)
class FAISSIndex:
    def __init__(self, dimension: int = 1024):
        self.index = faiss.IndexFlatIP(dimension)  # 内积索引
        self.dimension = dimension
    
    def add(self, embeddings: np.ndarray):
        """添加向量"""
        # 注意：需要L2归一化才能计算余弦相似度
        faiss.normalize_L2(embeddings)
        self.index.add(embeddings)
    
    def search(self, query_embedding: np.ndarray, k: int = 5):
        """向量检索"""
        faiss.normalize_L2(query_embedding)
        distances, indices = self.index.search(query_embedding, k)
        return distances, indices
```

### 8.3 知识库内容来源

**segments/anti_fraud/** 目录包含:

| 文件类型 | 内容 | 数量 |
|---------|------|------|
| `*.txt` | 真实诈骗案例分段文本 | ~100个 |
| JSON格式 | 结构化案例数据 | ~50个 |

**案例结构**:
```json
{
    "id": "case_001",
    "type": "短信诈骗",
    "title": "假冒银行积分兑换诈骗",
    "scenarios": [
        "收到银行短信，说积分可以兑换现金",
        "短信包含陌生链接",
        "要求输入银行卡信息"
    ],
    "signs": [
        "短信来源是私人号码",
        "链接不是银行官网",
        "要求提供验证码"
    ],
    "response": [
        "不要点击链接",
        "不要输入任何信息",
        "删除短信",
        "如有疑问拨打银行官方电话"
    ]
}
```

---

## 九、关键配置参数

### 9.1 系统级配置

| 参数 | 值 | 文件位置 | 说明 |
|------|-----|---------|------|
| `MAX_TOOL_CALL_TURNS` | 15 | `agents/base_agent.py` | 工具调用最大轮数 |
| `MAX_HISTORY_MESSAGES` | 10 | `agents/base_agent.py` | 历史消息保留条数 |
| `MAX_TOOL_RESULT_LENGTH` | 2000 | `agents/base_agent.py` | 工具结果最大长度 |
| `TOOL_EXECUTION_TIMEOUT` | 30秒 | `agents/base_agent.py` | 工具执行超时 |

### 9.2 Agent配置

| Agent | Temperature | 工具数量 | 定位 |
|-------|-----------|---------|------|
| MainAgent | 0.7 | 26个 | 综合助手 |
| AntiFraudAgent | 0.5 | 10个 | 反诈专家 |
| LifeAgent | 0.6 | 21个 | 生活服务 |
| EmotionAgent | 0.8 | 1个 | 情感陪伴 |

### 9.3 API配置

| 服务 | 配置项 | 值 |
|------|--------|-----|
| SiliconFlow | `LLM_BASE_URL` | https://api.siliconflow.cn/v1 |
| SiliconFlow | `LLM_MODEL` | Qwen/Qwen3-Omni-30B-A3B-Instruct |
| 百炼MCP | `BAIDLIAN_API_KEY` | API Key |

---

## 十、部署与启动

### 10.1 环境要求

- Python 3.10+
- Node.js 18+ (用于MCP服务)
- Windows 10+ / Linux / macOS

### 10.2 启动顺序

```bash
# 1. 安装Python依赖
pip install -r requirements.txt

# 2. 安装Node.js依赖 (12306 MCP等)
cd 12306-mcp && npm install
cd ../china-policy-mcp && npm install
cd ../suncture-mcp && npm install

# 3. 启动FastAPI服务
python fastapi_server_langchain.py

# 4. 访问
# API文档: http://localhost:8000/docs
# 对话页面: http://localhost:8000/chat
```

### 10.3 MCP服务管理

```bash
# MCP服务通过mcp_client.py自动管理
# Subprocess类型的MCP服务会在首次调用时自动启动

# 12306 MCP
node 12306-mcp/src/index.js

# Calculator MCP  
node suncture-mcp/src/index.js

# China Policy MCP
node china-policy-mcp/src/index.js
```

---

**文档版本**: 2.0.0  
**最后更新**: 2026-04-04
