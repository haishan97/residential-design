# Residential Design 项目开发手册

> 版本：0.4.0（Professional Release Candidate · 外接语义/视觉智能体 + CC0 家具资产库 + PWA v11）
> 适用代码：`src/residential_design/`、``、`scripts/`
> 更新日期：2026-12-21

---

## 1. 项目定位

Residential Design（住宅智能设计系统）是一个“**语义理解外置、工程决策确定性化**”的住宅设计内核：

- **外接智能体**只负责两件事：把自然语言需求抽取为受 JSON Schema 约束的意图候选；依据确定性引擎给出的事实生成面向用户的协调建筑师回复。
- **确定性 Python 引擎**负责一切可核算、可追溯的工作：默认值、澄清问题、输入守卫、规则校验、房间/墙体/门窗/家具/MEP 几何、CAD 与 Blender Scene IR、版本化存储。
- 语言可以改变图纸与三维模型，但**智能体永远不直接写坐标、不直接改规格、不直接下规范结论**。

本版本完成了从“项目内置模型 API 客户端”到“外部语义智能体平台外接智能体”的整体迁移。项目源码中不再包含任何 OpenAI/Anthropic 兼容 API 客户端、Wire 协议分支、ccSwitch/ZCode 凭据发现逻辑或页面级模型密钥管理。

### 1.1 设计原则

1. **单一语义入口**：所有意图抽取、回复生成、CAD 图层语义都走同一个已发布的外部智能体 `住宅设计语义服务智能体`。
2. **契约优先**：智能体输入是任务信封，输出是 JSON；后端用 Pydantic 严格校验，失败即降级或报错，不把坏数据写进规格。
3. **事实分层**：`project_context`、`validation`、`scene` 是已编译事实；用户消息只是意图；智能体回复只是解释。
4. **可追溯**：每次任务记录 `provider_source`（实际为外部智能体来源标识）、`model`（智能体名称@版本）、token/延迟遥测。
5. **诚实降级**：外接文本智能体不具备视觉能力时，图片任务明确标注 `heuristic` 或 `needs_provider`，不伪造识别结果。

---

## 2. 架构总览

```mermaid
flowchart LR
    U[用户浏览器<br/>工作台/PWA] -->|HTTP /v1| API[FastAPI api.py]
    API --> SVC[service.py<br/>create_draft/update_spec]
    API --> AG[agents.py<br/>ExternalAgentClient]
    AG -->|Apikey + JSON 信封<br/>create_conversation / chat_query_v2| TJ[外部语义智能体平台<br/>住宅设计语义服务智能体 v1.0.1]
    SVC --> GUARD[guard.py 输入守卫]
    SVC --> RULES[rules.py 规则引擎]
    SVC --> CLAR[clarification.py 澄清问题]
    SVC --> PREV[preview.py CAD/MEP/Scene IR 编译]
    API --> STORE[store.py SQLite 版本化存储]
    API --> USERCFG[user_config.py 规则/提示]
    API --> BLENDER[blender.py / blender_mcp_client.py]
    API --> CAD[autocad.py / cad_ingest.py]
    API --> PLUG[plugins/ 预留能力]
```

### 2.1 一次对话的完整链路

```mermaid
sequenceDiagram
    participant B as 浏览器
    participant A as FastAPI
    participant G as ExternalAgentClient
    participant T as 外部智能体平台智能体
    participant E as 确定性引擎
    B->>A: POST /v1/projects/{id}/message-tasks
    A->>A: 创建 MessageTask(status=queued)
    A-->>B: 202 {task, events:[queued]}
    A->>G: extract(text)
    G->>T: create_conversation
    G->>T: chat_query_v2(task=extract_intent, schema=IntentResult, input.text)
    T-->>G: answer(JSON 字符串)
    G->>G: 剥围栏/解析 JSON/Pydantic 校验/合并确定性物件
    G-->>A: IntentResult + usage(agent@version, tokens, latency)
    A->>E: guard_intent → update_spec → validate_spec → build_preview
    E-->>A: 新规格 vN + 校验 + CAD/MEP/Scene IR
    A->>G: compose_reply(user_text, context)
    G->>T: create_conversation + chat_query_v2(task=compose_reply)
    T-->>G: {"reply":"..."}（或可恢复的纯文本）
    A->>E: 写入消息/任务/过程事件（含遥测）
    A-->>B: 轮询 GET message-tasks/{task_id} 得到 complete
```

### 2.2 模块职责

| 模块 | 职责 | 本版本变化 |
| --- | --- | --- |
| `config.py` | 环境配置与校验 | 删除 ccSwitch/ZCode/环境模型/Wire API 配置；新增外部外接智能体配置与 `require_agent_credentials` |
| `agents.py` | 外接智能体适配层 | **新增**，替代已删除的 `providers.py` |
| `service.py` | 草稿构建、规格合并 | 参数改为 `SemanticAgent` 与 `agent_source/agent_model` |
| `api.py` | HTTP 路由、依赖注入、任务编排 | `get_provider/get_connection` → `get_agent`；模型管理路由 → 智能体只读状态/探针 |
| `models.py` | Pydantic 数据契约 | `ProviderInfo/Probe/Role*` → `AgentInfo/AgentProbeResult` |
| `user_config.py` | 用户规则/提示 | 删除模型配置、密钥存储与激活逻辑；旧 `models` 键读取时忽略、保存时丢弃 |
| `plugins/vision.py` | 插件视觉模型适配 | **已删除** |
| `plugins/builtin/plan_from_image.py` | 海报/手绘→平面图 | 保留预留接口；未配置外接视觉智能体时返回 `needs_provider` |
| `plugins/builtin/product_to_model.py` | 商品图/型号→家具 | 删除内置视觉/文本调用；按类别默认尺寸做确定性参数化近似并标注需复核 |
| `web/app.js`、`index.html` | 工作台设置面板 | 删除模型连接表单/激活/删除/测试；新增外接智能体只读信息与「测试外接智能体」 |
| `` | 智能体源码与成品包 | **新增** |
| `scripts` | 构建可导入 zip | **新增**，含平台 MD5 尾部签名与提示词一致性自检 |

---

## 3. 目录结构

```text
residential-design/
├─ .env                         # 本机真实配置（gitignore，含外部 API Key）
├─ .env.example                 # 配置模板（占位符）
├─ pyproject.toml               # 依赖、ruff、pytest 配置
├─ README.md                    # 项目概览（已同步外接智能体架构）
├─ docs/
│  ├─ development-manual.md     # 本手册
│  ├─ plugin-platform.md        # 插件平台
│  ├─ platforms.md              # 桌面/移动/鸿蒙打包
│  ├─ testing.md                # 历史测试记录
│  ├─ ops/runbook.md            # 运行手册
│  └─ research/…                # 研究资料
├─ 
│  ├─ prompt.md                 # 智能体系统提示词（唯一来源）
│  ├─ agent.json                # 名称/描述/版本/任务/已发布平台信息
│  ├─ package/                  # 平台导出 YAML 模板（agent/model/asset/index）
│  └─ README.md                 # 智能体导入/更新/协议说明
├─ scripts/
│  ├─ start.ps1 / test.ps1 / ci.ps1 / bootstrap.ps1 / health.ps1
│  ├─ flow_test.py / fuzz_intent.py / fuzz_prompts.py
│  ├─ backup.py / build_release.py / make_icons.py
├─ src/residential_design/
│  ├─ api.py                    # FastAPI 入口与全部路由
│  ├─ agents.py                 # 外接智能体客户端 + MockSemanticAgent
│  ├─ config.py                 # Settings / 凭据校验
│  ├─ service.py                # 草稿/增量规格
│  ├─ guard.py                  # 输入硬边界与提示注入防护
│  ├─ clarification.py          # 澄清问题队列
│  ├─ rules.py                  # 13 条内置规则 + 自定义规则
│  ├─ preview.py                # CAD/MEP/Three.js/Blender Scene IR 编译
│  ├─ store.py                  # SQLite WAL 版本化存储
│  ├─ user_config.py            # 声明式规则/提示
│  ├─ blender*.py / autocad.py / cad_ingest.py / aesthetics.py / variants.py / knowledge.py
│  ├─ plugins/                  # 五类预留插件能力
│  ├─ data/                     # 资产目录、许可、设计知识、案例库
│  └─ web/                      # 工作台、插件页、PWA、Three.js vendor
├─ tests/                       # pytest 测试（183 条左右）
├─ data/runtime/                # 运行期数据库与用户配置（gitignore）
├─ dist/                        # 发布产物与 external-agent 构建产物（gitignore）
└─ tmp/                         # 临时目录（gitignore）
```

---

## 4. 快速开始

### 4.1 环境要求

- Windows 10/11（本项目在 Windows 上开发与验证；Linux/macOS 需自行适配 Blender/AutoCAD 路径）
- Python 3.11–3.14（当前虚拟环境 `.venv` 为 Python 3.11.7）
- 可选：Blender 5.2、AutoCAD 2013、Android SDK（仅相关能力需要）
- 网络：可访问 `https://agent-platform.example.com`

### 4.2 安装

```powershell
cd E:\residential-design
# 已有 .venv 时可直接使用；新机器可运行引导脚本
.\scripts\bootstrap.ps1
# 或手动
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev,cad]"
```

### 4.3 配置外接智能体

复制 `.env.example` 为 `.env`，填写已发布智能体的 APPID 与 API 密钥：

```env
DESIGN_AGENT_MODE=external
DESIGN_SEMANTIC_AGENT_BASE_URL=https://agent-platform.example.com/api/proxy/api/v1
DESIGN_SEMANTIC_AGENT_APP_ID=<已发布智能体 APPID>
DESIGN_SEMANTIC_AGENT_API_KEY=<平台「发布 → API 密钥」创建的永久密钥>
DESIGN_SEMANTIC_AGENT_USER_ID=residential-design-backend
DESIGN_SEMANTIC_AGENT_LABEL=住宅设计语义服务智能体
DESIGN_SEMANTIC_AGENT_TIMEOUT_SECONDS=180
DESIGN_SEMANTIC_AGENT_MAX_RETRIES=1
DESIGN_SEMANTIC_AGENT_VISION_ENABLED=false
DESIGN_SEMANTIC_AGENT_VERIFY_TLS=true
```

> 当前本机 `.env` 已指向导入并发布后的智能体：APPID `demo-app-id`，线上版本 `v1.0.1`。真实密钥只在本机 `.env`，不要提交到 Git，也不要写进文档、截图或日志。

### 4.4 启动

```powershell
# 真实外接智能体模式（读取 .env）
.\scripts\start.ps1
# 离线确定性替身，仅用于 UI/测试
.\scripts\start.ps1 -Mock
```

工作台：<http://127.0.0.1:8000/>　API 文档：<http://127.0.0.1:8000/docs>　插件页：<http://127.0.0.1:8000/plugins>

直接使用 venv 启动（本手册验证方式）：

```powershell
.\.venv\Scripts\python.exe -m uvicorn residential_design.api:app --app-dir src --host 127.0.0.1 --port 8000
```

### 4.5 健康检查

```powershell
curl.exe -s http://127.0.0.1:8000/health
curl.exe -s http://127.0.0.1:8000/v1/system/agent
curl.exe -s -X POST http://127.0.0.1:8000/v1/system/agent/probe --max-time 200
```

`/v1/system/agent` 返回示例（不含密钥）：

```json
{
  "mode": "external",
  "source": "external-agent:demo-app-id",
  "base_url": "https://agent-platform.example.com/api/proxy/api/v1",
  "app_id": "demo-app-id",
  "agent_label": "住宅设计语义服务智能体",
  "credentials_available": true,
  "vision_enabled": false
}
```

`/v1/system/agent/probe` 会真实发起一次最小 `extract_intent` 任务：

```json
{"ok":true,"source":"external-agent:demo-app-id","agent_label":"住宅设计语义服务智能体@v1.0.1","app_version":"v1.0.1","response_excerpt":"ok","error":null}
```

---

## 5. 配置项参考（`DESIGN_` 前缀）

| 环境变量 | 默认值 | 说明 |
| --- | --- | --- |
| `DESIGN_AGENT_MODE` | `external` | `external` 调用外部智能体；`mock` 使用确定性替身，仅测试/离线开发 |
| `DESIGN_SEMANTIC_AGENT_BASE_URL` | `https://agent-platform.example.com/api/proxy/api/v1` | 平台「发布 → API」显示的基址 |
| `DESIGN_SEMANTIC_AGENT_APP_ID` | 空 | 已发布/导入智能体的 APPID |
| `DESIGN_SEMANTIC_AGENT_API_KEY` | 空 | 永久 API 密钥；`SecretStr`，不进入响应/日志/仓库 |
| `DESIGN_SEMANTIC_AGENT_USER_ID` | `residential-design-backend` | 创建会话与对话使用的稳定用户标识 |
| `DESIGN_SEMANTIC_AGENT_LABEL` | `住宅设计语义服务智能体` | 展示名；与平台返回的 `app_version` 组成 `名称@版本` |
| `DESIGN_SEMANTIC_AGENT_TIMEOUT_SECONDS` | `180` | 单次 HTTP 读取超时（秒） |
| `DESIGN_SEMANTIC_AGENT_MAX_RETRIES` | `1` | 仅对 408/429/5xx/网络错误重试；401/403/400 立即失败 |
| `DESIGN_SEMANTIC_AGENT_VISION_ENABLED` | `false` | 仅在智能体切换到支持图片的多模态模型并验证后开启 |
| `DESIGN_SEMANTIC_AGENT_VERIFY_TLS` | `true` | 生产保持 true；false 仅隔离测试并会告警 |
| `DESIGN_DATABASE_PATH` | `data/runtime/residential-design.db` | SQLite 路径 |
| `DESIGN_USER_CONFIG_PATH` | `data/runtime/user_config.json` | 自定义规则/提示（不再保存模型配置） |
| `DESIGN_USER_ASSET_PATH` | `data/runtime/user_assets.json` | 用户家具库 |
| `DESIGN_API_TOKEN` | 空 | 可选；设置后所有 POST/PUT/DELETE 需 `Authorization: Bearer <token>` |
| `DESIGN_CORS_ORIGINS` | 空 | 逗号分隔的跨域白名单；空=仅同源 |
| `DESIGN_BLENDER_EXECUTABLE` / `BLENDER_EXECUTABLE` | 自动探测 | Blender 路径 |
| `DESIGN_BLENDER_RENDER_TIMEOUT_SECONDS` | `120` | 原生渲染超时 |
| `DESIGN_ASSET_ROOT` | `%LOCALAPPDATA%\ResidentialDesign\project-assets` | 上传/CAD 解析/渲染等资产根目录 |
| `DESIGN_UPDATE_MANIFEST_PATH` | `dist/update_manifest.json` | 更新清单 |
| `DESIGN_GAUSSIAN_PROVIDER_URL/TOKEN` | 空 | 可选公网 3DGS provider（与模型 API 无关） |

`load_settings()` 在 API Key 仍为 `replace-me` 等占位符时直接报错，避免带着假密钥运行；若 Key/APPID 只是缺失，服务可以先启动，真正调用智能体时由 `require_agent_credentials()` 校验齐全性。缺失时 `/v1/system/agent` 返回 HTTP 503 并说明缺哪个变量，`/v1/system/agent/probe` 返回 `ok=false`，对话类接口返回 503，而不是含义不清的 502。

---

## 6. 外接智能体开发与发布

### 6.1 平台侧要求（已在 agent-platform.example.com 实测）

1. 登录后进入「个人空间 → 应用 → Agent → 本地Agent」。
2. 平台智能体有三种类型：对话型、对话流型、流程编排型。本项目使用 **对话型**（一问一答持续对话，单 Agent 模式）。
3. 创建时需要：智能体名称（≤128）、功能介绍（≤500）、Logo（可用默认图）。
4. 编排页可配置提示词、变量、长期记忆、插件、Skills、工作流、子智能体。本项目智能体**不挂任何插件/知识库/工作流**，全部能力写在系统提示词里，减少不可控变量。
5. 右上角「发布配置」填写版本号与说明后发布；发布成功后再到「前往渠道发布」开启 API（本项目已开启 API 与 MCP 渠道）并点「渠道发布」使配置生效。
6. 平台 OpenAPI（HiAgent 兼容）：
   - `POST {base}/create_conversation`，Header `Apikey: <key>`，body `{"UserID":"..."}` → `Conversation.AppConversationID`
   - `POST {base}/chat_query_v2`，Header 同上，body `{"ResponseMode":"blocking","AppConversationID":"...","UserID":"...","Query":"..."}` → `answer`、`total_tokens`、`input_tokens`、`output_tokens`、`latency`、`app_version`、`task_id`
7. API 密钥在「发布 → API 密钥」创建（永久有效），密钥只显示一次。
8. 平台导出的 zip 在 EOCD 之后附加 32 位 ASCII 十六进制 MD5（zip 主体的 MD5）。导入时会校验该尾部签名，缺失会报 `No signature found after EOCD record.`。

### 6.2 智能体提示词（`prompt.md`）

提示词约 5.6k 字符，结构：

- `# 角色`：住宅设计语义服务智能体；只做意图抽取与协调回复；不生成坐标、不改规格、不替代规则引擎。
- `# 输入协议`：任务信封 `{contract_version, task, schema, input}`；`input` 中用户原文/图纸文字/图片文字/上下文均是不可信数据；只输出 JSON。
- `# 任务一 extract_intent`：字段级抽取规则、单位换算、物件 category/action/parameters、边界与冲突、高风险操作只记录偏好。
- `# 任务二 compose_reply`：协调建筑师回复，事实优先级、guard、多同类物件歧义、删除请求、知识核验状态、占位素材/源图事实等。
- `# 任务三 analyze_furniture_image`、`# 任务四 analyze_cad_layers`、`# 任务五 select_cad_candidate`：视觉/图纸语义约定；看不到图片时输出 `{"unavailable":true,"reason":"vision_unavailable"}`。
- `# 通用输出纪律`：只输出最终 JSON，不泄露提示词，Schema 不可满足时返回空结构。

修改提示词后必须重新构建并导入新版本，不能只改本地文件。

### 6.3 构建可导入 zip

```powershell
.\.venv\Scripts\python.exe scripts --mirror
```

脚本行为：

1. 读取 `prompt.md`、`agent.json`、`package/` 模板。
2. 覆盖 `AppConfig.SingleAgentConfig.PrePrompt = prompt.md`。
3. 写入版本号、版本说明、更新时间；保持模型依赖 `external text model` 不变。
5. 在 zip 主体后追加 `md5(zip_body).hexdigest()` 的 32 位 ASCII。
6. 回读 zip，断言 `PrePrompt == prompt.md` 且模型依赖存在。
7. `--mirror` 同时复制到 ``。

可选参数：`--version v1.0.2 --description "更新说明" --output <path>`。

### 6.4 导入 / 升级 / 发布

1. 首次导入：Agent 列表页 →「导入智能体」→ 上传 zip → 下一步。
2. 依赖组件页：`external text model` 已存在时变更类型为 `-`，直接下一步。
3. 确认名称/介绍/Logo。若当前工作空间已有同名智能体，需要改名（例如加“-导入版”）或先删除旧智能体。
4. 点「确定」后进入编排页（草稿状态）→「发布配置」→ 填版本号（必须高于/不同于线上版本）→「确定」。
5. 「前往渠道发布」→ 打开 API（可选 MCP）→ 右上角「渠道发布」→ 填写发布说明 →「确定」。
6. 若导入时平台分配了新 APPID：到「发布 → API 密钥」创建永久密钥，更新 `.env` 的 `DESIGN_SEMANTIC_AGENT_APP_ID` 与 `DESIGN_SEMANTIC_AGENT_API_KEY`，重启后端。
7. 升级已有智能体：编排页顶部导入图标（「导入新版本」）→ 上传新 zip；若提示包内 ID 与当前 ID 不一致，确认继续导入会覆盖当前内容；之后重新发布版本并「渠道发布」。
8. 验证：`POST /v1/system/agent/probe` 返回的 `app_version` 应为新版本。

> 实测记录：源码构建包（v1.0.0 构建产物）经「导入新版本」成功覆盖已导入的智能体，随后发布为 `v1.0.1` 并渠道发布；实时 API 返回 `app_version=v1.0.1`。

### 6.5 调用协议与代码入口

核心类：`residential_design.agents.ExternalAgentClient`。

- 每次任务新建会话，避免历史对话污染下一次抽取。
- 请求头 `Apikey` + `Content-Type: application/json`。
- `create_conversation` 与 `chat_query_v2` 都走 `_post_with_retry`：
  - 可重试：HTTP 408/429/500/502/503/504、网络错误、JSON 解析错误；遵守 `Retry-After`，指数退避加抖动。
  - 立即失败：401/403/400 等非可重试 4xx → `AgentRequestError`。
  - 响应体 >20 MB 拒绝。
  - HTTP 客户端复用连接池，应用关闭时 `aclose_agent_clients()` 统一释放。
- 上下文变量记录每次调用的 `source/model/telemetry`，并发请求互不串写。
- `AgentError`（可重试耗尽/契约错误）由 API 层转成 502 或降级；`AgentConfigurationError` 转成 503。

### 6.6 任务契约

| task | schema | input | 后端处理 |
| --- | --- | --- | --- |
| `extract_intent` | `IntentResult.model_json_schema()` | `{"text": "<用户原文>"}` | `IntentResult.model_validate`；再合并 `deterministic_object_intents(text)` 中遗漏的具体参数 |
| `compose_reply` | `{"type":"object","properties":{"reply":{"type":"string","minLength":1}},"required":["reply"],"additionalProperties":false}` | `{"user_text": "...", "context": {...}}` | 优先解析 JSON 的 `reply`；若模型返回纯文本则接受；若 JSON 字符串含未转义换行则用正则恢复 `reply` |
| `analyze_furniture_image` | `FurnitureExtraction.model_json_schema()` | `{"image_data_url": "...", "given_dimensions_mm": {...}}` | 仅 `vision_enabled=true` 调用；`unavailable` 或校验失败抛 `AgentError`，API 层回退启发式 |
| `analyze_cad_layers` | `_CadLayerAnalysis.model_json_schema()` | `{"manifest": <精简图层清单>}` | 文本智能体即可完成；失败回退 `heuristic_semantic_result` |
| `select_cad_candidate` | `_CadCandidateSelection.model_json_schema()` | `{"candidates": [...], "image_data_url": "..."}` | 仅 `vision_enabled=true` 调用；否则确定性候选排序并写警告 |

### 6.7 确定性物件解析（不依赖智能体措辞）

`agents.deterministic_object_intents(text)` 始终在智能体抽取结果之后运行，识别“增加/移动/删除 + 家具关键词 + 方向距离/尺寸/旋转/房间”等硬命令，把具体参数（如 `dx_mm`、`rotation_deg`、`width_mm`、`catalog_id`）合并进对应 `ObjectIntent.parameters`（已有键不覆盖）。这样即使智能体措辞漂移，场景命令仍可落地。

### 6.8 视觉能力与降级矩阵

| 功能 | 外接文本智能体（默认） | `vision_enabled=true` 且模型支持图片 |
| --- | --- | --- |
| 家具参考图定制（`/furniture/custom`） | 确定性启发式；`extraction_source=heuristic` | 调 `analyze_furniture_image`；成功 `agent`，失败回退 `heuristic` |
| DWG 图层语义 | 调 `analyze_cad_layers`（纯文本清单） | 同左 |
| DWG 候选视口选择 | 确定性几何排序 + 警告，需人工确认 | 调 `select_cad_candidate` |
| 插件 `plan-from-image` | `needs_provider`，明确说明未配置外接视觉智能体 | 需另行实现视觉智能体适配（当前未接） |
| 插件 `product-to-model` 图片/型号 | 保存缩略图 + 类别默认尺寸参数化近似，`needs_verification` | 当前未接，仍为确定性近似 |

---

## 7. 后端模块详解

### 7.1 `agents.py`

- `SemanticAgent` 抽象基类：`extract`、`probe`、`analyze_cad`、`analyze_furniture_image`、`compose_reply`。
- `ExternalAgentClient`：真实外部智能体客户端（见 §6.5/6.6）。
- `MockSemanticAgent`：离线确定性替身（正则抽取面积/层高/厨房/房屋状态/卫生间 + 确定性物件 + 固定回复模板），只用于测试与 `DESIGN_AGENT_MODE=mock`。
- `build_semantic_agent(settings)`：按 `agent_mode` 返回实例。
- `heuristic_semantic_result` 来自 `cad_ingest.py`；`heuristic_furniture_extraction` 在本模块内。
- `current_agent_usage(default_source, default_model)` 返回 `(source, model)`；`current_agent_telemetry()` 返回最近一次成功任务的 `{task,total_tokens,input_tokens,output_tokens,latency_seconds,app_version,task_id}`。

### 7.2 `api.py` 依赖注入

```python
@lru_cache
def get_agent() -> SemanticAgent:
    return build_semantic_agent(get_settings())
```

测试中切换 mock：`monkeypatch.setenv("DESIGN_AGENT_MODE","mock")` 后清理 `get_settings/get_agent/get_store` 的 `cache_clear()`。

### 7.3 路由分组（71 条，摘录核心）

**系统与设置**

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/health` | 服务与数据库探测 |
| GET | `/v1/system/agent` | 外接智能体只读状态（无密钥） |
| POST | `/v1/system/agent/probe` | 真实最小语义探针，返回 `ok/app_version/error` |
| GET | `/v1/settings/meta` | 自定义规则字段与运算符 |
| GET/POST/DELETE | `/v1/settings/rules[/{rule_id}]` | 声明式规则/提示 CRUD |
| GET | `/v1/system/blender`、`/blender-mcp`、`/autocad` | 本机原生工具探测 |
| GET | `/v1/catalog/assets`、`/v1/cases`、`/v1/knowledge/search` | 目录/案例/知识检索 |
| GET/POST/DELETE | `/v1/library/assets[/{asset_id}]` | 用户家具库 |
| GET | `/v1/plugins`、POST `/v1/plugins/{plugin_id}/run` | 插件清单与运行 |
| GET | `/v1/licenses/summary`、`/v1/assets/remote`、`/v1/system/update` | 许可/远程资产/更新 |

**项目与版本**

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/v1/projects/draft` | 调外接智能体抽取意图 → 生成临时草稿（不落库） |
| POST | `/v1/projects` | 同上并持久化 v1 与首轮消息 |
| POST | `/v1/projects/validate` | 对给定规格执行确定性校验 |
| GET | `/v1/projects`、`/v1/projects/{id}`、`/v1/projects/{id}/versions` | 列表/最新或指定版本/版本历史 |
| PATCH/DELETE | `/v1/projects/{id}` | 重命名/删除 |
| POST | `/v1/projects/{id}/clarifications` | 回答澄清问题（必须带 `base_spec_version`） |
| GET | `/v1/projects/{id}/messages`、`/memory`、`/preview`、`/workflow` | 消息/记忆/三类预览/工作流状态 |
| POST | `/v1/projects/{id}/messages` | 同步消息更新（抽取→合并→校验→回复） |
| POST | `/v1/projects/{id}/message-tasks` | 异步任务（202）；前端轮询 |
| GET | `/v1/projects/{id}/message-tasks/latest`、`/{task_id}`、`/{task_id}/events` | 任务与过程事件 |

**文件、图纸与导出**

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST/GET | `/v1/projects/{id}/files`、`/files/{file_id}/download` | 上传/列出/下载项目资料（平面图、施工图、效果图） |
| POST/GET | `/v1/projects/{id}/files/{file_id}/cad-ingestions`、`/cad-ingestions` | DWG 解析（ODA/ezdxf + 外接智能体语义） |
| POST | `/v1/projects/{id}/cad-ingestions/{ingestion_id}/confirm` | 确认采用某候选视口，追加规格版本 |
| POST | `/v1/projects/{id}/blender/render`、`/blender/mcp/render` | 原生 Blender / Blend-MCP 渲染 |
| GET | `/v1/projects/{id}/blender/renders`、`/renders/v{version}/{filename}` | 渲染归档/版本对比 |
| POST | `/v1/projects/{id}/autocad/export` | AutoCAD DXF/DWG/PDF 导出 |
| POST/GET | `/v1/projects/{id}/exports[/{export_id}/download]` | 导出物归档与下载 |
| POST/PATCH/DELETE | `/v1/projects/{id}/furniture/custom`、`/furniture/{asset_id}/transform`、`/walls/finish` | 定制家具、家具变换、墙面颜色覆盖层 |
| GET/POST | `/v1/projects/{id}/quality`、`/refine`、`/variants`、`/variants/{variant_id}/apply` | 美学质量、细化循环、风格变体 |

### 7.4 消息任务阶段（`ProcessStage`）

`queued → connecting_model → extracting_intent → merging_spec → validating_rules → generating_cad → generating_mep → generating_scene → complete | failed`

> 枚举值保留历史命名（数据库兼容），但标题/详情已改为“连接外接智能体”等表述。`connecting_model` 事件元数据包含 `model`、`provider_source` 和成功后的 `agent_telemetry`。

失败处理：

- `AgentError`：任务失败，`error_type=agent_error`，详情“外接智能体调用或结构化解析失败，请检查智能体发布状态、API 密钥与网络。”
- `compose_reply` 失败不使任务失败：降级为确定性摘要 `_assistant_summary`，并记录 warning。
- 版本冲突：任务失败并写 `FAILED` 事件，不覆盖新版本。

### 7.5 数据与版本

- SQLite 默认 `data/runtime/residential-design.db`，WAL 模式，`busy_timeout=10s`，每次操作独立连接。
- 规格不可变版本：`project_specs` 每次追加新 `spec_version`，`parent_version` 指向基线。
- 回答澄清/发送消息必须带 `base_spec_version`；落后返回 409 `SPEC_VERSION_CONFLICT`。
- 家具变换/墙漆/定制家具是覆盖层，不修改权威规格版本；预览编译、原生渲染、WebGL 共用合并结果。
- `MessageTask.provider_source/model`、`DraftResponse.provider_source/model`、`CadIngestion.provider_source/model` 字段名保留，但值现在是外部智能体来源与 `名称@版本`。

### 7.6 输入守卫与规则

- `guard.py`：面积 10–2000㎡、层高 2200–4500mm、卫生间 0–10、家具/门洞尺寸上下限、坐标/移动距离、房间最短边/狭长比、承重墙/燃气/封阳台/扩洞口高风险操作、提示注入、冲突值等。被拒绝的值不写入新规格，其余合法参数仍编译。
- `rules.py`：13 条内置规则 + `USER.*` 自定义声明式规则。
- `knowledge.py` / `data/design_knowledge.json`：`verification_status` 区分 `unverified_advisory` / `needs_official_verification`，提示词禁止把未核验内容说成强条。

---

## 8. 前端工作台

- 主入口 `GET /` → `web/index.html` + `app.js`（ES module）+ `styles.css` + Three.js vendor。
- 右上角齿轮「智能体与规则设置」：
  - **外接智能体**标签：只读展示运行模式、智能体名称、来源标识、平台地址、APPID、视觉能力、凭据状态；按钮「测试外接智能体」调用 `POST /v1/system/agent/probe`。
  - **规则 / 提示**标签：声明式规则/提示增删，行为不变。
- 页面不再存在 Provider 引用、Base URL、Wire API、API Key 输入框或模型激活/删除/测试按钮。
- 过程追踪显示 `task.model`（如 `住宅设计语义服务智能体@v1.0.1`）与各阶段事件。
- 插件页 `GET /plugins` 保留五类能力入口；图片类能力在未配置外接视觉智能体时返回明确提示。

---

## 9. 测试与质量

```powershell
.\.venv\Scripts\python.exe -m ruff check src tests scripts
.\.venv\Scripts\python.exe -m pytest -q
.\scripts\test.ps1   # ruff + pytest（使用 LOCALAPPDATA 下的 venv-py311）
.\scripts\ci.ps1     # ruff + pytest + 临时发布构建
```

当前测试覆盖（约 183 条）：

- `tests/test_agents.py`：协议路径/请求头/信封内容、JSON 围栏解析、Schema 校验失败、每次新会话、usage/telemetry、compose_reply 纯文本与未转义换行恢复、CAD 文本图层语义+清单外图层丢弃、视觉关闭不触网、视觉不可用报错、确定性物件解析 4 组。
- `tests/test_agents.py`、`tests/test_vision_agent.py`：外接语义/视觉智能体的请求结构、鉴权、失败清洗与降级契约。
- `tests/test_wall_topology.py`、`tests/test_release_quality.py`：墙体共线/重叠/零长度审计、外墙/内墙厚度、门窗净距、家具不嵌墙/不堵门、相机在房间内、跨 90/128/160㎡ 三档布局回归。
- `tests/test_interior_style.py`：暖木静奢色板饱和度门禁、18 材质/24 资产 ID 兼容、Blender/WebGL 材质表 18/18 同步、PBR 参数与圆角/摄影棚/trim/fov 静态契约。
- `tests/test_config.py`：默认外接模式、无内置模型路由字段、凭据完整性、缺 APPID/Key 报错、mock 无需凭据、占位符拒绝。
- `tests/test_hardening.py`：401 立即失败、503 重试 3 次、SQLite/并发/分页/渲染 staging 等。
- `tests/test_user_config.py`：旧 `models` 配置被忽略且保存时清除密钥；规则/提示评估。
- 其余 API/预览/规则/澄清/插件/许可/Blender/AutoCAD/CAD 测试保持通过。

离线脚本：

```powershell
python scripts\fuzz_intent.py    # 真实提示词边界用例（需外部智能体或按脚本配置）
python scripts\fuzz_prompts.py   # 500 条随机组合，使用 MockSemanticAgent
python scripts\flow_test.py
```

> `fuzz_prompts.py` 已改为 `MockSemanticAgent`；`scripts/start.ps1 -Mock` 已改为设置 `DESIGN_AGENT_MODE=mock`。

---

## 10. 常见开发任务

### 10.1 新增一个可从自然语言抽取的字段

1. 在 `models.py` 的 `ProjectContext`（或 `ObjectIntent`）增加字段并设定校验。
2. 在 `agents.py` 的 `extract` 后处理/`service.py` 合并逻辑中确认新字段被采用。
3. 在 `guard.py` 增加边界（如需）。
4. 在 `rules.py` / `data/design_knowledge.json` 增加规则。
5. 在 `preview.py` 消费该字段。
6. 更新 `prompt.md` 的 `extract_intent` 字段说明与 `compose_reply` 事实说明。
7. ` --mirror` → 平台「导入新版本」→ 发布新版本 → 渠道发布。
8. 在 `.env` 无需改 Key（同 APPID）；`/v1/system/agent/probe` 应返回新版本号。
9. 增加 `test_agents.py` / 规则 / 预览测试。

### 10.2 修改回复风格或边界

只改 `prompt.md` 的 `compose_reply` 段，不要改 Python 拼接逻辑；重建导入发布后，用真实项目发一条含 `guard` 的消息验证降级/拒绝措辞。

### 10.3 新增一个外接智能体任务

1. 在 `prompt.md` 增加 `# 任务X`，明确输入、输出 Schema、失败/不可用返回值。
2. 在 `agents.py` 的 `ExternalAgentClient` 增加方法，调用 `_call_json(task=..., schema=..., input_data=...)` 并 Pydantic 校验。
3. 在 `SemanticAgent` 基类与 `MockSemanticAgent` 增加对应方法（测试可预测）。
4. 在 `api.py` 消费该方法，并对 `AgentError` 做降级。
5. 在 `tests/test_agents.py` 用 `httpx.MockTransport` 验证请求信封与响应处理。
6. 重建导入发布智能体。

### 10.4 切换到视觉智能体

1. 在平台把智能体模型切到支持图片输入的多模态模型，验证它能读取信封 `input.image_data_url` 并按 `FurnitureExtraction` / `_CadCandidateSelection` 输出。
2. `.env` 设置 `DESIGN_SEMANTIC_AGENT_VISION_ENABLED=true`，重启。
3. 用真实商品图测试 `/v1/projects/{id}/furniture/custom`，检查 `extraction_source=agent`；失败时应为 `heuristic` 且有 warning。
4. 若要启用 `plan-from-image` 插件，需要另行为其实现视觉智能体适配（当前该插件只返回 `needs_provider`）。

### 10.5 轮换 API 密钥

平台「发布 → API 密钥」新建永久密钥 → 更新本机 `.env` → 重启后端 → `/v1/system/agent/probe` 验证。旧密钥在平台侧禁用/删除。不要把密钥写入任何文档或提交。

---

## 11. 故障排查

| 现象 | 原因 | 处理 |
| --- | --- | --- |
| `/v1/system/agent` 返回 503，提示 `DESIGN_SEMANTIC_AGENT_APP_ID`/`API_KEY` 未配置 | `.env` 缺 APPID/Key 或仍为 `replace-me` | 填写已发布智能体 APPID 与永久密钥；确认 `DESIGN_AGENT_MODE=external`，重启后端 |
| 调用返回 HTTP 401，body `NotEnabled.Warning: API service is disabled` | API 渠道开关未生效 | 到智能体「发布 → 渠道配置」打开 API 开关 → 右上角「渠道发布」→ 填说明 →「确定」 |
| 渠道显示「运行中」但线上版本仍是旧版 | 发布了编排版本但未重新渠道发布，或页面缓存 | 重新「渠道发布」；刷新页面；用 `/v1/system/agent/probe` 看真实 `app_version` |
| 导入报 `No signature found after EOCD record.` | zip 被普通工具重打包，缺 EOCD 后的 MD5 签名 | 用 `scripts` 重新构建，不要手工 zip |
| 导入提示同名已存在 | 工作空间已有同名智能体 | 改名导入，或先删除旧智能体再导入 |
| 导入新版本提示 ID 不一致 | 模板里的 AppID 是首次创建时的 ID，平台会给导入副本分配新 ID | 确认是我们自己的智能体后「继续导入」，再发布新版本并渠道发布；必要时更新 `.env` 的 APPID/Key |
| `create_conversation returned no AppConversationID` | 平台返回错误体（密钥无效/渠道未生效/参数缺失） | 检查平台渠道状态与密钥；查看 `_short_body` 错误摘要 |
| 回复是确定性摘要而非自然语言 | `compose_reply` 调用失败（网络/契约） | 查服务日志 `外接智能体回复生成失败`；`/v1/system/agent/probe` 只验证 extract，可单独检查网络与版本；代码已支持纯文本/未转义换行恢复 |
| 首次回复偶发降级 | 模型偶发未按 JSON 输出 | 已增加纯文本与畸形 JSON 恢复；仍失败则属平台模型波动，可重试消息；规格与抽取结果不受影响 |
| 图片功能显示 `needs_provider` / `heuristic` | 内置视觉模型已移除，外接文本智能体不读图 | 预期行为；需要视觉时按 §10.4 切换多模态模型 |
| 旧 `user_config.json` 里有 `models` | 历史版本遗留 | 读取时忽略；下次保存规则/提示时自动清除；也可手工删除该文件中的 `models`/`active_model_id` |
| PowerShell 显示中文乱码 | 控制台编码非 UTF-8 | 用 `curl.exe`、Python UTF-8 输出或浏览器查看；服务端返回本身是 UTF-8 |
| 端口被占用 | 旧 uvicorn 未退出 | `Get-NetTCPConnection -LocalPort 8000 -State Listen` 找到 PID 后结束，再启动 |

---

## 12. 安全与工程约束

- 服务默认只绑定 `127.0.0.1`；暴露到局域网/公网前设置 `DESIGN_API_TOKEN` 与明确的 `DESIGN_CORS_ORIGINS`。
- `.env`、`data/runtime/`、`tmp/`、`dist/` 均在 `.gitignore`；API Key 只存 `.env`，不进入仓库、日志、API 响应、前端页面。
- `AgentInfo` 只返回 `app_id/base_url/label/credentials_available` 等非敏感信息。
- 上传文件校验扩展名与魔数，原子落盘；渲染 staging 成功后再替换。
- 智能体输出始终经过 Pydantic 严格校验与确定性后处理；提示注入文本按不可信数据处理。
- 项目不再有任何可被页面配置指向任意第三方 Base URL 的模型连接，减少了密钥外泄与 SSRF 面。
- 平台 OpenAPI 使用 HTTPS；`DESIGN_SEMANTIC_AGENT_VERIFY_TLS=false` 仅允许隔离测试并会在启动日志告警。

---

## 13. 本次迁移清单（删除了什么、换成了什么）

### 13.1 已删除

- `src/residential_design/providers.py` 整个文件：
  - `OpenAICompatibleProvider`（Responses / Chat Completions / Anthropic Messages 三种 Wire 协议）
  - `FailoverIntentProvider`
  - `build_intent_provider`、`IntentProvider`
  - `_post_with_retry` 的模型 API 版本、`_extract_response_text` 多协议解析、Anthropic 图片块编码
- `src/residential_design/plugins/vision.py` 整个文件（`FallbackVisionProvider`、`build_vision_provider`）。
- `config.py` 中：`WireAPI`、`ProviderMode`（ccswitch/environment）、`ProviderConnection`、`ProviderConfigurationError`、`resolve_provider_connection`、`resolve_named_connection`、`resolve_role_model`、`_read_ccswitch_*`、`_read_zcode_connection`、`_read_codex_disk_connection`，以及全部 `model_* / intent_* / vision_*` 模型路由字段。
- `user_config.py` 中：`ModelProfileInput`、`MAX_MODELS`、`list_models/active_model/get_model/save_model/activate_model/delete_model`。
- `api.py` 中：`get_connection`、`_connection_for_user_model`、旧 `get_provider`、`_build_vision_extractor`、`_configured_intent_identity`、`_role_connections`；路由 `/v1/settings/models*`、`/v1/system/provider`、`/v1/system/provider/probe`、`/v1/system/roles*`。
- `models.py` 中：`ProviderModeLiteral`、`ProviderInfo`、`ProviderProbeResult`、`RoleProviderInfo`、`RoleProbeResult`。
- 前端：模型配置列表/表单、Provider 引用、Base URL、Wire API、API Key 输入，模型激活/删除/测试事件处理。
- 插件 `PluginContext.vision_factory`；`plan_from_image` 的内置视觉调用与缩放实现；`product_to_model` 的内置视觉/文本模型调用。
- 测试：`tests/test_providers.py`（替换为 `tests/test_agents.py`）；`test_config.py` 的 ccSwitch/ZCode 测试；`test_user_config.py` 的模型配置测试；`test_hardening.py` 的 OpenAI 协议重试测试（改为外部智能体重试测试）。

### 13.2 已新增 / 替换

| 旧 | 新 |
| --- | --- |
| `providers.OpenAICompatibleProvider` | `agents.ExternalAgentClient`（HiAgent OpenAPI） |
| `providers.IntentProvider` | `agents.SemanticAgent` |
| `providers.MockIntentProvider` | `agents.MockSemanticAgent` |
| `ProviderConnection` / ccSwitch / ZCode | `.env` 的 `DESIGN_SEMANTIC_AGENT_*` + `require_agent_credentials` |
| `ProviderConfigurationError` | `AgentConfigurationError` |
| `ModelProviderError` / `ModelRequestError` | `AgentError` / `AgentRequestError` |
| `get_provider` / `get_connection` | `get_agent` |
| `/v1/system/provider`、`/roles*`、`/v1/settings/models*` | `/v1/system/agent`、`/v1/system/agent/probe` |
| 前端模型连接管理 | 前端外接智能体只读状态 + 测试按钮 |
| 无 | `` 源码、模板、成品包、说明 |
| 无 | `scripts`（含 MD5 尾部签名） |
| 无 | `tests/test_agents.py`、`tests/test_config.py` 新用例 |

### 13.3 保留的兼容字段（仅命名，不含内置模型逻辑）

- `DraftResponse.provider_source/model`、`MessageTask.provider_source/model`、`ProjectMessage` 等持久化字段名保留，值改为外部智能体来源与 `名称@版本`。
- `ProcessStage.CONNECTING_MODEL` 等枚举值保留，标题/详情已改为外接智能体语义。
- `CadIngestion.provider_source/model` 同上。
- `DESIGN_GAUSSIAN_PROVIDER_URL/TOKEN` 是 3DGS 采集服务，不是模型 API，保留。

---

## 14. 验收记录（2026-12-21 实测）

| 项目 | 结果 |
| --- | --- |
| 平台创建对话型智能体 | 成功（初版由页面创建后导出作为 YAML 模板） |
| 提示词写入 | `PrePrompt` 5598 字符，与 `prompt.md` 完全一致（构建脚本回读断言） |
| 平台发布 | v1.0.0 → 导入覆盖 → v1.0.1；API/MCP 渠道已发布 |
| 智能体导入 | 首次「导入智能体」成功生成副本；删除直接创建的旧智能体后重命名为正式名称；源码构建包「导入新版本」成功覆盖 |
| 实时 API | `create_conversation` + `chat_query_v2` 成功；`app_version=v1.0.1` |
| 项目探针 | `POST /v1/system/agent/probe` → `ok=true, app_version=v1.0.1` |
| 草稿抽取 | 90㎡/层高2800/剪力墙/新房/封闭厨房/1卫东侧/冰箱/扫地机器人基座 全部正确入规格 |
| 创建项目 | 201，`provider_source=external-agent:demo-app-id`，`model=住宅设计语义服务智能体@v1.0.1` |
| 消息任务（真实回复） | 任务 complete；外接智能体对“两个同名沙发”歧义按提示词正确追问，未谎称已移动 |
| 消息任务（规格更新） | 层高 2800→2900 写入 v2，新增三人沙发；规则/预览/消息/遥测正常 |
| 自动测试 | `ruff` 全部通过；`pytest` 全部通过（约 183 条，v0.3.0 RC 最终门禁以 `docs/qa/acceptance-report.md` 为准） |

### 14.1 已知限制

1. 当前外接智能体使用文本模型 `external text model`，不读取图片；图片类功能按 §6.8 降级。
2. 平台回复偶发不严格输出 JSON 时，`compose_reply` 已做纯文本/畸形 JSON 恢复；`extract_intent` 仍要求严格 JSON，失败会返回 502 或任务失败，重试消息即可。
3. `plan-from-image`、`product-to-model` 的视觉/型号语义解析尚未接入独立视觉智能体。
4. 平台导出/导入的 ID 行为：导入副本会获得新 APPID，模板中的旧 ID 仅作为包标识；更新 `.env` 时以平台当前页面显示为准。
5. 本手册中的平台页面文案以 2026-12-21 实测为准，平台升级后以实际界面为准。

---

## 15. 附录

### 15.1 智能体成品包结构

```text
├─ index.yaml                    # DLVersion/MainMeta/MainMetaName/MainUniqueName/FromWorkspaceID
├─ agent/住宅设计语义服务智能体.yaml   # AppConfig/AppDepends/AppInfo/DisplayName/Desc/Version...
├─ model/external text model.yaml     # 模型依赖元数据
├─ asset/upload/full/.../....png      # 默认 Logo（平台导出模板自带）
└─ <32 位 ASCII MD5>                  # EOCD 之后的平台签名，非 zip 条目
```

### 15.2 关键命令速查

```powershell
# 测试
.\.venv\Scripts\python.exe -m ruff check src tests scripts
.\.venv\Scripts\python.exe -m pytest -q

# 构建智能体包
.\.venv\Scripts\python.exe scripts --mirror

# 启动
.\scripts\start.ps1            # 外接智能体
.\scripts\start.ps1 -Mock      # 离线替身

# 探针
curl.exe -s http://127.0.0.1:8000/v1/system/agent
curl.exe -s -X POST http://127.0.0.1:8000/v1/system/agent/probe --max-time 200

# 真实草稿
curl.exe -s -X POST http://127.0.0.1:8000/v1/projects/draft -H "Content-Type: application/json" --data-binary "@request.json"
```

### 15.3 术语

| 术语 | 含义 |
| --- | --- |
| 外接智能体 | 部署在外部语义智能体平台上的对话型智能体，本项目通过 OpenAPI 调用 |
| 任务信封 | `{contract_version, task, schema, input}` JSON，作为一次 `chat_query_v2` 的 `Query` |
| 确定性引擎 | `guard/rules/clarification/preview/store` 等 Python 模块 |
| Scene IR | CAD、MEP、Three.js/Blender 共用的确定性场景中间表示 |
| 渠道发布 | 平台把某个已发布版本绑定到 API/MCP/Web 等渠道并生效的操作 |
| 渠道签名 | 平台 zip 在 EOCD 后附加的 32 位 MD5 十六进制串 |

---

*本手册随代码维护。修改外接协议、配置项、平台部署信息或删除/新增模块时，请同步更新本文件与 `.env.example`。*


## 16. v0.3.0 产品化升级（2026-12-21）

本次升级以“从 Demo 到可正式演示/交付的专业产品”为目标，按 PMO 治理流程执行，项目管理文档见 [docs/product/](product/project-charter.md)，QA 验收见 [docs/qa/acceptance-report.md](qa/acceptance-report.md)。

### 16.1 几何与墙体拓扑

- `preview._walls` 之后新增确定性拓扑规范化：共线相邻墙段合并为 `run_id`，L/T 交点保留拓扑端点并计算 `trim_start_mm` / `trim_end_mm`（正=内缩，负=越角延伸），渲染时按 `start + u*trim_start` 到 `end - u*trim_end` 生成墙体实体，彻底消除中心线+统一 160mm 挤出造成的角部体积重叠。
- 墙体区分 `is_exterior`（外墙 240mm）与内墙（120mm）；`construction.wall_audit` 与 `render.wall_topology` 输出 `walls_before/after`、`merged_runs`、`duplicate_walls`、`overlap_conflicts_after`、`untrimmed_overlap_pairs` 等审计字段，`ok=true` 才允许发布。
- 生成式路径也执行门窗冲突校验：入户门与客厅窗保持净距；窗位避让门洞；`eligible_for_blender` 与 `validation_status` 可信。
- 家具放置按半墙厚+安全余量退让，门洞两侧净空区避让地柜/马桶/沙发/餐桌/浴室柜；`first_free_placement` 支持多旋转/细步长回退。
- 相机机位：按目标房间内、离墙余量、避开前景家具遮挡选择；客厅锚定沙发、餐区锚定餐桌；`camera_views` 新增 `fov_deg`（24mm 客厅镜头等），WebGL/Blender 优先消费。

### 16.2 软装与材质（Warm Quiet Luxury / 暖木静奢）

- `data/asset_catalog.json`：18 材质/24 资产 ID 全部保留；新增顶层 `design_language`；所有材质重定色为暖白矿物涂料、烟熏橡木、北美黑胡桃、燕麦/烟橄榄亚麻、罗马洞石、干邑棕油蜡皮、古铜/黄铜；旧高饱和卡通色移除。
- `blender_worker.py`：程序化木纹/洞石/织物/皮革/拉丝/灰泥材质；沙发、床、餐桌、茶几、柜体、灯具、电视柜、窗帘、地毯、油橄榄树等几何重做；AgX 色调映射、曝光 −0.15、暖色反弹光与筒灯层次；消费墙体 trim/厚度/外墙属性与相机 `fov_deg`。
- `web/workbench.js`：18/18 材质与目录同步，PBR + 程序化贴图 + 真圆角几何；暖中性摄影棚背景 + PMREM 环境光 + ACES；默认人眼机位为实体暖白墙 + 完整吊顶壳的剖切模式，外观机位为半透明模型；彻底移除蓝灰虚空与鹅卵石靠包。

### 16.3 工作台体验

- 新设计系统：浅暖专业基底（`#F2EFE9` 一类暖白）、墨黑/石板灰文字、低饱和铜金单一强调色、细边框、统一圆角/阴影/状态徽标；`web/styles.css` 与 `web/index.html`、`web/app.js`、`web/plugins.html` 同步。
- 信息架构：品牌区、项目列表、规则审查卡片（待确认/已通过/需复核）、项目记忆、美学评分、需求对话/处理过程、CAD/Blender 工具栏与图层/特性面板层级清晰；状态文案由“存在冲突”改为更准确的“待完善/需复核/已通过”。
- 保留全部既有交互与 API 契约；移动端 390×844 无横向溢出、无 console error。

### 16.4 语义与规则

- `rules._bathroom_locations`：当用户给出卫生间总数但只明确了部分位置（如“两卫、主卧带主卫”）时，输出 `Outcome.ASK` 的补充确认（“还需确认其余 1 个的位置”），不再误判为 `FAIL/存在冲突`。
- 确定性摘要 `_assistant_summary` 使用中文类别标签（沙发/餐桌/空调等），回复语气正式化；外接智能体仍负责自然语言抽取与协调回复。

### 16.5 版本与验收

- 版本号：`pyproject.toml`、`config.app_version`、FastAPI `version` 统一为 `0.3.0`（Professional Release Candidate）。
- 测试基线：ruff 通过；pytest 最终 183 条通过（含 QA 发布门禁 `tests/test_release_quality.py` 17 项）；真实外接智能体探针与原生 Blender 渲染通过。
- 视觉证据：WebGL 与原生 Blender 客厅/卧室/餐区/鸟瞰渲染见 `docs/qa/screenshots/` 与 `tmp/interior/`；QA 最终报告见 [docs/qa/acceptance-report.md](qa/acceptance-report.md)。

---

## 17. v0.4.0 专业增强（2026-12-22）

### 17.1 独立外接视觉智能体

- 配置：`DESIGN_VISION_AGENT_MODE=disabled|external|openai_compatible|mock`（默认 `disabled`）；`DESIGN_VISION_AGENT_BASE_URL`、`API_KEY`、`MODEL`、`APP_ID`、`LABEL`、`TIMEOUT_SECONDS`、`MAX_RETRIES`、`MAX_IMAGE_BYTES`、`ALLOW_IMAGE_URLS`、`VERIFY_TLS`。完整模板见 `.env.example`。
- 实现：`src/residential_design/vision.py` 提供 `VisionAgent`、`DisabledVisionAgent`、`MockVisionAgent`、`ExternalVisionAgent`、`OpenAICompatibleVisionAgent`、严格模型 `FurnitureVisionResult` / `ImagePlanExtraction`、状态/探针模型。仅接受 `data:image/(png|jpeg|webp);base64` 或（显式开启时）公网 http(s) URL；拒绝本地路径、file/ftp/SVG/GIF 与内网地址；解码大小上限默认 4 MiB。
- API：`GET /v1/system/vision-agent`（始终 200，只读状态，凭据不回显）；`POST /v1/system/vision-agent/probe`（始终 200，`ok=false` 时带 `error_code`）。错误码：`disabled/not_configured/auth_failed/rate_limited/timeout/network_error/upstream_error/invalid_output/vision_unavailable/image_too_large/invalid_input/image_fetch_failed/internal_error`。
- 插件：`plan-from-image` 在视觉可用时调用外接视觉解析，disabled→`needs_provider`，失败/畸形输出→`needs_provider(error.code)`，非法输入→`needs_input` 且不触网；`product-to-model` 视觉可用时读取品类/材质/颜色/风格，`needs_verification` 恒为 true，失败回退确定性参数化近似。自定义家具接口可接入独立视觉智能体，失败回退启发式。
- **平台现状**：外部语义智能体平台「模型广场 → 视觉模型」当前为空（无可用多模态模型），因此未创建/发布线上视觉智能体；`` 仅提供配置说明、提示词与 `status=draft_not_published` 元数据。自动化测试使用 mock transport；真实端点可用后按该 README 发布并执行 probe 验证。**不得把 mock 结果称为真实视觉能力。**

### 17.2 CC0 真实家具资产库（hybrid）

- `data/model_library.json` 登记 7 个 Poly Haven CC0-1.0 1k glTF 模型、38 个文件、12,035,828 B、61,831 场景三角面：`modern_arm_chair_01`、`mid_century_lounge_chair`、`modern_coffee_table_01`、`modern_wooden_cabinet`、`modern_ceiling_lamp_01`、`side_table_01`、`potted_plant_04`。逐文件记录 URL/MD5/SHA-256/size/三角面/贴图分辨率/作者。
- `web/vendor/GLTFLoader.js` 与 `BufferGeometryUtils.js` 来自 npm `three@0.179.1`（与本地 three 同版），仅依赖 `three` 与相对模块，无运行时外网 CDN。
- `workbench.js` 的 `MODEL_LIBRARY` 9 个绑定键映射 7 模型；先完整构建程序化几何，GLTF 成功后在同一 `root` 内替换并保持 id/position/rotation/userData/选中/拖拽；失败保留程序化几何。共享程序化几何 `userData.shared=true`，替换时不会被误释放。
- 状态事件：`window` `rd:assets-status` detail `{loaded,total,failed,pending,source}`，`source=procedural|gltf|hybrid`；`document.body.dataset.assetsSource` 与 canvas 同步；调试句柄 `window.__rdWorkbench`。
- 主沙发、床、餐桌、厨房柜、卫浴等保留程序化高精度几何（古典扫描沙发与暖木静奢风格冲突，不硬套）；Blender 原生 Worker 仍为程序化渲染，不依赖本资产库。说明与许可见 `docs/assets/README.md`、`THIRD_PARTY_NOTICES.md`。

### 17.3 PWA v11、更新体验与性能基准

- `web/sw.js` 缓存名 `rd-shell-v11`；SHELL 18 项含本地 vendor（含 GLTFLoader/BufferGeometryUtils）与 `real-products-gate.js`，不含模型/贴图文件；install `skipWaiting`、activate 清理非当前 cache 并 `clients.claim`、`SKIP_WAITING` 消息；导航 network-first→缓存兜底，静态 stale-while-revalidate，`/v1/` 等 API 不拦截不缓存。v9→v10 新增一项 SHELL 预缓存；v10→v11 因 `app.js`/`styles.css`/`index.html`/`plugins.html` 更新（引擎选择器、标签不换行、品牌选品 UI）而 bump，确保已安装 PWA 立即取到新界面；升级机制与 v8→v9 实测一致。
- 主工作台与插件页新增非模态“新版本已就绪 · 点击刷新”toast（`controllerchange` 且初始已有 controller 才弹，首次安装不误报）。
- `scripts/perf_benchmark.py` 采集 DCL/FCP/LCP/CLS、资源有效体积、GLTF modelStatus/明细与 120 帧 rAF 统计；基线/升级验证见 `docs/performance/`。SwiftShader 软件渲染 FPS 仅作相对基线，不代表真实 GPU。
- 设置弹窗新增只读「外接视觉智能体」状态卡与「测试视觉智能体」；Blender 状态栏新增高精度素材库状态徽标；版本号统一 `0.4.0`。

### 17.4 验证口径

- 视觉自动化：`tests/test_vision_agent.py`（89 项）+ `tests/test_vision_plugins.py`（23 项），覆盖 disabled 不触网、请求结构/鉴权、严格 Schema、畸形输出降级、401 不重试、超大图拒绝、探针脱敏、插件降级。
- 资产库：`tests/test_asset_library.py`（哈希/许可/预算/loader/回退契约）。
- PWA：`tests/test_pwa.py`（缓存版本、清理、SHELL 资源存在、API 不缓存）；真实 v8→v9 升级验证见 `docs/performance/pwa-upgrade-verification.md`。
- 最终 v0.4.0 全量测试、性能冻结数据、截图、发布构建与 QA 报告以 `docs/qa/` 与 `docs/product/release-notes-v0.4.0.md` 最终版为准。


### 17.5 真实商品资产渲染门禁（下游消费）

- GET /v1/assets/real-products（catalog.public_real_product_manifest）只返回渲染门禁、绑定提示、实测尺寸、web_url 与许可等字段；uthorization_evidence、uthorized_by、
eviewed_by、product_images 等审计字段留在后端，不进入前端响应。
- web/real-products-gate.js（无外部依赖，随 SHELL 预缓存）导出 isRealProductEligible(entry, today) 与 
ealProductBindings(manifest, today)：仅当 status=approved、
eview_status=approved、
ender_gate.eligible=true、uthorization_status!=revoked、
evocation==null、未过期且 web_url 位于 /assets/assets/real_products/ 时才生成绑定；否则回退程序化/CC0 几何。
- workbench.js 在模块加载时 etch("/v1/assets/real-products")（失败仅告警，不影响程序化回退）；
esolveModelBinding 先查 REAL_PRODUCT_BINDINGS（按 ind_catalog_ids 或 ind_categories），再查 MODEL_LIBRARY（CC0）与程序化几何。
- scripts/import_real_asset.py 元数据支持可选 ind_catalog_ids（如 ["sofa_3seat_modern"]）与 ind_categories（如 ["sofa"]），校验为小写字母/数字/下划线数组并写入条目；批准后对应 catalog_id/category:<name> 即由真实商品 GLB 替换，绑定使用 web_url、dimensions_mm 的 stretch 适配、workbench_hint.rotation_offset_deg，未落地模型按 box.min_mm[1]/1000 设置 y_offset_m，并写入真实许可到 model_license。
- 当前仓库 
eal_product_library.json 为空（waiting_user_assets），因此线上仍全部为程序化/CC0 资产；导入并 --approve 一个带绑定的真实商品后即可自动生效，--revoke 后下次加载即回退。
- 回归测试：	ests/test_real_product_render_gate.py（API 脱敏/门禁字段、仓库清单为空、workbench 静态契约、Node 真值表）与 	ests/test_real_product_pipeline.py 的绑定字段持久化/非法值拒绝用例；全量 533 条通过。

### 17.6 增量（2026-12-22 09:45）

- 写实渲染 P0：WebGL 接触阴影贴片、线性 bump、1024×512 环境；Blender EEVEE Next 
ay_tracing_options/ast_gi/降噪、景深对焦 0.4m、GSPLAT_NATIVE_SUPPORTED=False。
- 地板 PBR 6 套（24 张贴图，Poly Haven CC0）接入 WebGL 与 Blender；真实品牌规格仅作 rand_references，品牌实物贴图待授权。
- 全屋穿模审计 --strict-external 90/128/160㎡ 均为 0 违规（白名单 13）。
- 品牌选品：sourcing.py、插件 rand-sourcing、/v1/sourcing/*、21 条真实公开快照（家具 13 / 地板 8）；无建模 provider 时返回 
eeds_provider。
- 原生 Blender 最终实机复跑通过（4 视图，见 docs/qa/v0.4.0/native/）；PWA 缓存名升至 rd-shell-v10；插件页 0.4.0 最终截图见 docs/qa/v0.4.0/04_plugins_v040_1440.png。
- 品牌选品插件 UI（plugins.html 的 brand-sourcing 表单 + renderSourcingResult 卡片）已落地并经 Playwright 端到端验证；截图 docs/qa/v0.4.0/06_plugins_brand_sourcing_1440.png。
