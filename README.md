# Residential Design

住宅智能设计系统的第一阶段可运行内核。LLM 只提取需求意图；澄清、默认值、几何和规则结论由确定性 Python 代码生成。

## 当前能力

- 默认只读跟随 ccSwitch 当前 Codex Provider；
- 支持 OpenAI 兼容的 Responses 与 Chat Completions 协议；
- GLM 意图提取结果经过 Pydantic 严格 Schema 校验；
- 必问项按优先级排序，每轮最多返回 3 个问题；
- 默认值全部进入可见假设清单；
- Shapely 检查房间多边形，确定性检查门洞与宿主墙；
- 项目元数据、消息、记忆和规格版本按 `project_id` 隔离存储；
- 提供 CAD 模型空间：建筑/水电视图、专业图层显隐、选择、平移、缩放、全图与两点测量；
- 提供 Three.js WebGL 三维工作区：轨道旋转/平移/缩放、透视/顶/前视图、透明墙、水电显隐、场景树与对象属性；
- 提供桌面/移动端自适应的项目、记忆、对话和双工作区界面，移动端属性面板以抽屉呈现；
- 提供离线 mock 模式和协议级测试。

当前右侧不是静态图片或简易三维说明：CAD 工作台直接消费确定性预览数据，Blender 工作台直接消费相同 Scene IR 并在浏览器 WebGL 中生成可交互场景。前端只负责查看与选择，不直接改写权威几何；规格变更仍由服务端生成新版本并触发规则重检。

当前机器已检测到 Blender 5.2.0 LTS（默认路径 `C:\Program Files\Blender Foundation\Blender 5.2\blender.exe`）。浏览器中的 Blender 工作台使用 Three.js 做实时交互；点击原生渲染接口时，服务端会用同一份确定性 Scene IR 调用 Blender 5.2 `--background` Worker，输出 `.blend` 和 PNG。若部署到其他机器，可设置 `DESIGN_BLENDER_EXECUTABLE` 或 `BLENDER_EXECUTABLE` 覆盖路径。

## CAD 与 Blender 工作区

CAD 工作区包含建筑平面和水电综合两个专业视图。建筑视图显示房间、墙体、门窗、家具及尺寸；水电视图按冷水、热水、排水、强电、弱电和燃气分层显示点位与路由。图元选择会在属性面板显示面积、尺寸、宿主墙、系统、管径、坡度和标高等确定性字段。

Blender 工作区使用本地打包的 Three.js 与 OrbitControls 渲染 Scene IR。可选择房间、墙体、家具和水电路由，并在 Outliner 与属性面板中联动定位。透明墙和水电开关用于管线检查，顶视图和前视图用于快速检查平面及立面关系。原生 Worker 通过 `POST /v1/projects/{project_id}/blender/render` 生成版本隔离的 `data/runtime/blender/<project>/v<version>/scene.blend` 和 `render.png`。

第三方前端依赖及许可证见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。

## 澄清问答与专业规则面板

新项目生成后，对话面板会出现「待确认问题」卡片区：结构形式/厨房形式/新旧房等带选项的问题**点选即答**，面积范围/层高/卫生间数量等以小表单输入（带范围校验）。每提交一次答案，规格自动递增新版本，问题队列按优先级补位；全部答完后项目进入「规则校验通过」状态。

对话面板另有「规则审查提示」区，逐条展示确定性规则引擎的审查结论（规则 ID + 规范说明，按严重级别着色）。当前 12 条规则覆盖：必问输入完整性、卫生间数量匹配、房间几何、门洞宿主校验、净高候选值、门洞/入户门尺寸、窗台护栏、改造源图门槛、楼面构造层、开放式厨房燃气报警与切断联动、冰箱独立回路。规则阈值来自 `data/design_knowledge.json`（含 `verification_status` 字段标记候选/已核状态）。

## 家具工作台

Blender 工作台的场景树中选中任意家具或墙体，特性面板即出现对应的调整控件；所有改动以覆盖层（overlay）持久化到 `project_furniture_overlays` / `project_custom_furniture` 表，预览编译、原生 Blender 渲染和 WebGL 视口共用同一份合并结果，不修改权威规格版本。

- **面料可挑**：沙发/床/椅/柜自带 `finish_options`（头层牛皮黑、油蜡皮棕、纳帕皮奶白、科技布、棉麻等）。点击色板即调用 `PATCH /v1/projects/{id}/furniture/{asset_id}/transform` 提交 `finish_material_id`；目录材质 ID 或任意 `#rrggbb` 自定义色均可，颜色按 sRGB→线性转换，视口与渲染一致。
- **位置可调**：视口内按住家具直接拖拽（射线打到地面平面，拖拽时自动锁轨道相机；顶视图下射线穿透吊顶命中下方家具），或用方向微调（±100 mm）、±15° 旋转、恢复默认（`DELETE .../transform`）。落点限制在建筑轮廓内并吸附毫米整数。工具栏「贴墙吸附」（磁铁图标，默认开）在拖拽时让家具背面自动贴向最近的墙并把朝向转进房间；碰撞时家具实时变红、松手弹回，服务端同步以 409 `FOOTPRINT_CONFLICT` 拒绝重叠落位。
- **墙面可选**：选中墙类图元后出现六色墙漆色板，`POST /v1/projects/{id}/walls/finish` 写入 `wall_color_hex`，两套渲染器同步生效。
- **淘宝图 → 家具**：素材库标签底部的「上传参考图定制家具」对话框接受商品图（PNG/JPG/WEBP ≤8 MB）+ 客户给定宽深高；配置的视觉角色（`DESIGN_VISION_PRIMARY_*`，默认 Kimi）解析类别/主色/面料/坐垫数/扶手/腿式，失败自动回退意图模型，离线 mock 走确定性启发式。参考图文字按不可信证据处理，解析来源记录在 `custom_params.extraction_source` 供审计。
- **电器目录**：65 寸壁挂电视、悬浮电视柜、壁挂空调、立式柜机已在素材库，支持对话添加（“客厅加一台空调”）与“加入场景”按钮。
- **渲染版本归档**：`GET /v1/projects/{id}/blender/renders` 除当前规格版本的效果图外，额外返回 `versions`（所有历史版本目录的渲染图分组），图库标签提供「版本对比」下拉，可并排比较任意两个规格版本的同一机位，无需重新渲染。

同项目内的刷新保留当前相机视角，切换项目才重置到设计机位。原生渲染的定制沙发按 `cushion_count` 参数化生成坐垫与靠包数量。

AutoCAD 平面链路使用 `ezdxf` 生成可编辑 DXF，图层包含 `A-WALL`、`A-ROOM`、`A-OPENING` 以及冷/热水、排水、强电、弱电、燃气图层；DXF 含 `A3`（建筑平面，冻结水电层）与 `A3-MEP`（水电综合图）两个图纸空间布局。PDF 导出同样是两页：第 1 页住宅平面施工图，第 2 页「住宅水电综合图」（浅色房间底图 + 六系统管线路由 + 点位符号 + 图例 + 独立图号 M-xxx）。检测到本机 AutoCAD 2013 安装在 `E:\CAD2013\AutoCAD 2013\acad.exe`；调用导出接口时可用 `open_document=true` 自动打开生成的 DXF。DWG 另存由 AutoCAD 完成，避免在服务端伪造 DWG 转换结果。

项目现在自带一个本地 Blend-MCP stdio Server，不需要额外安装 MCP SDK：`python -m residential_design.blender_mcp_server`。它实现 MCP JSON-RPC 的 `initialize`、`tools/list` 和 `tools/call`，提供 `blender_version`、`render_scene` 两个工具；后端通过 `blender_mcp_client.py` 启动并调用它，再由 Server 调用 Blender 5.2。若要替换为其他 MCP Server，可设置 `BLENDER_MCP_COMMAND`；HTTP Server 可设置 `BLENDER_MCP_ENDPOINT` 作为后续扩展入口。接口会明确返回当前是否使用内置 Server。

## ccSwitch 接入

默认配置为：

```env
DESIGN_PROVIDER_MODE=ccswitch
```

应用首先只读 ccSwitch 当前 Codex Provider：

```text
%USERPROFILE%\.cc-switch\cc-switch.db
```

如果数据库不可用，再回退到 ccSwitch 已写入的 `%USERPROFILE%\.codex\config.toml` 和 `%USERPROFILE%\.codex\auth.json`。读取内容仅包括当前 `model_provider`、`base_url`、`wire_api`、配置模型和 `OPENAI_API_KEY`。密钥只用于请求头，不写入项目、响应或日志。项目不会写 ccSwitch 数据库，也不会切换当前供应商。

## 已配置的角色路由

项目只保存外部配置引用，不复制 ZCode 或 ccSwitch 密钥：

```env
DESIGN_INTENT_PROVIDER=ccswitch:ahei
DESIGN_INTENT_MODEL=gpt-5.6-sol
DESIGN_INTENT_FALLBACK_PROVIDER=zcode:ahei
DESIGN_INTENT_FALLBACK_MODEL=glm-5.3

DESIGN_VISION_PRIMARY_PROVIDER=zcode:ahei
DESIGN_VISION_PRIMARY_MODEL=kimi-k3
DESIGN_VISION_SECONDARY_PROVIDER=zcode:ahei-ds
DESIGN_VISION_SECONDARY_MODEL=deepseek-v4-flash-vision-exp
DESIGN_VISION_SECONDARY_TEXT_FALLBACK_MODEL=deepseek-v4-pro
```

实际来源：

- `zcode:ahei`：读取 ZCode `ahei`，Anthropic Messages，`https://ai.ahei.xin/v1/messages`；
- `zcode:ahei-ds`：读取 ZCode `ahei-ds`，Anthropic Messages；
- `ccswitch:ahei`：读取 ccSwitch 当前 ahei Codex Provider，Responses API。

需求解析先调用 GPT-5.6-Sol，只有请求或 Schema 验证失败时才调用 GLM。Kimi 是主视觉模型。DeepSeek Vision 是目标交叉审查模型，但 2026-08-25 实测仍返回上游 503；`deepseek-v4-pro` 文本探针可用，只能作为审查文字复核，不能代替图片审查。

### 2026-08-25 实测状态

| 角色 | 模型 | 验证结果 | 当前处理 |
| --- | --- | --- | --- |
| 需求主模型 | `gpt-5.6-sol` | Responses 探针及完整住宅需求解析成功 | 90 秒超时，最多重试 1 次 |
| 需求备用 | `glm-5.3` | Anthropic 文本探针成功；完整 Schema 请求可能超过 45 秒 | 仅在主模型失败后调用，45 秒超时且不重试 |
| 主视觉 | `kimi-k3` | 文本探针和真实 PNG 输入均成功 | 可用 |
| 交叉视觉 | `deepseek-v4-flash-vision-exp` | 文本/图片请求均由上游返回 503 | 保留配置并报告降级，不伪造双视觉通过 |
| 文字复核 | `deepseek-v4-pro` | Anthropic 文本探针成功 | 仅复核结构化文字，不代替视觉输入 |

供应商探针只验证一个最小请求。正式发布仍需要针对项目渲染图执行图片、结构化 JSON、超时和并发测试。

如需脱离 ccSwitch，复制 `.env.example` 为 `.env` 并配置：

```env
DESIGN_PROVIDER_MODE=environment
DESIGN_MODEL_BASE_URL=https://gateway.example/v1
DESIGN_MODEL_API_KEY=replace-me
DESIGN_MODEL_WIRE_API=responses
```

## 安装

PowerShell：

```powershell
cd "D:\HuaweiMoveData\Users\86180\Documents\简单问答\residential-design"
.\scripts\bootstrap.ps1
```

本机的 `py -3.11` 注册信息仍指向已经不存在的旧 Anaconda 路径。引导脚本因此使用当前可执行的 Python 3.11，并把虚拟环境创建在 `%LOCALAPPDATA%\ResidentialDesign\venv-py311`。这也规避了 Anaconda 在中文项目路径下创建虚拟环境和读取 editable `.pth` 失败的问题。

## 测试

```powershell
.\scripts\test.ps1
```

离线启动：

```powershell
.\scripts\start.ps1 -Mock
```

跟随 ccSwitch 启动：

```powershell
.\scripts\start.ps1
```

API 文档：<http://127.0.0.1:8000/docs>

前端工作台：<http://127.0.0.1:8000/>

## API

检查服务：

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health
```

查看当前模型连接，不返回密钥：

```powershell
Invoke-RestMethod http://127.0.0.1:8000/v1/system/provider
```

查看所有角色路由：

```powershell
Invoke-RestMethod http://127.0.0.1:8000/v1/system/roles
```

检查原生 Blender Worker：

```powershell
Invoke-RestMethod http://127.0.0.1:8000/v1/system/blender
```

检查 AutoCAD 与 Blend-MCP：

```powershell
Invoke-RestMethod http://127.0.0.1:8000/v1/system/autocad
Invoke-RestMethod http://127.0.0.1:8000/v1/system/blender-mcp
```

为最新版规格生成原生 Blender 文件和 PNG：

```powershell
$projectId = (Invoke-RestMethod http://127.0.0.1:8000/v1/projects)[0].project_id
Invoke-RestMethod -Method Post `
    "http://127.0.0.1:8000/v1/projects/$projectId/blender/render"
```

生成并在 AutoCAD 中打开最新版平面图：

```powershell
Invoke-RestMethod -Method Post `
    "http://127.0.0.1:8000/v1/projects/$projectId/autocad/export?open_document=true"
```

返回结果中的 `blend_path` 和 `image_path` 是版本隔离的本地绝对路径；Worker 失败时返回 `ok=false` 和可追溯错误，不会伪造渲染成功。

逐角色探针：

```powershell
Invoke-RestMethod -Method Post `
    http://127.0.0.1:8000/v1/system/roles/intent_primary/probe
```

执行最小真实模型探针：

```powershell
Invoke-RestMethod -Method Post http://127.0.0.1:8000/v1/system/provider/probe
```

也可以指定模型 ID，区分网关连通性与某个角色模型是否存在：

```powershell
Invoke-RestMethod -Method Post `
    "http://127.0.0.1:8000/v1/system/provider/probe?model=gpt-5.6-sol"
```

创建需求草稿：

```powershell
$body = @{
    text = "90平方米新房，层高2.8米，剪力墙结构，一个卫生间在东侧，封闭厨房，需要冰箱和扫地机器人基座"
} | ConvertTo-Json

Invoke-RestMethod `
    -Method Post `
    -Uri http://127.0.0.1:8000/v1/projects/draft `
    -ContentType "application/json" `
    -Body $body
```

### 创建版本化项目

`/v1/projects/draft` 只生成临时草稿；以下接口会持久化不可变版本：

```powershell
$created = Invoke-RestMethod `
    -Method Post `
    -Uri http://127.0.0.1:8000/v1/projects `
    -ContentType "application/json" `
    -Body (@{ text = "80平方米，其他尽量合理" } | ConvertTo-Json)

$projectId = $created.spec.project_id
```

回答当前版本最多三个开放问题：

```powershell
$answers = @{
    base_spec_version = 1
    answers = @(
        @{
            question_id = "required.floor_height"
            value = @{ value = 2.8; unit = "m" }
        },
        @{
            question_id = "required.structure_type"
            value = "frame"
        },
        @{
            question_id = "required.bathrooms"
            value = @{ count = 1; locations = @("东侧") }
        }
    )
} | ConvertTo-Json -Depth 6

Invoke-RestMethod `
    -Method Post `
    -Uri "http://127.0.0.1:8000/v1/projects/$projectId/clarifications" `
    -ContentType "application/json" `
    -Body $answers
```

查询最新版、指定版本和版本历史：

```text
GET /v1/projects/{project_id}
GET /v1/projects/{project_id}?version=1
GET /v1/projects/{project_id}/versions
```

项目工作台接口：

```text
GET  /v1/projects
GET  /v1/projects/{project_id}/messages
POST /v1/projects/{project_id}/messages
GET  /v1/projects/{project_id}/memory
GET  /v1/projects/{project_id}/preview
```

消息更新必须携带 `base_spec_version`。模型只提取新意图和参数，服务端合并到新规格版本后重新运行确定性校验与预览。

回答请求必须携带 `base_spec_version`。如果服务端已经存在更新版本，返回 HTTP 409 和 `SPEC_VERSION_CONFLICT`，不会覆盖新数据。数据库默认位于 `data/runtime/residential-design.db`，该运行文件不进入 Git。

## 运维与工程化

### 日志与可观测性

- 服务启动时输出 SQLite 数据库绝对路径，便于备份与排查；
- 每个请求都会记录 `方法 路径 -> 状态码 耗时`，并附带 `X-Request-ID` 响应头（可透传外部 ID 用于串联日志）；
- 后台消息任务失败会记录完整 traceback（含任务与项目 ID），不再只留下异常类名；
- 进程重启时自动把遗留的 `queued/running` 消息任务标记为失败，杜绝"永远进行中"的任务；
- `/health` 会实际探测数据库（`SELECT ... LIMIT 1`），数据库损坏时返回 503。

### 数据层

- SQLite 已启用 WAL 模式（`PRAGMA journal_mode=WAL`），读写在多数场景下不再互斥；
- 每次操作使用独立连接，用完即关，`busy_timeout=10s`；
- 消息序号在 `BEGIN IMMEDIATE` 事务内分配，并发发送消息不会产生序号冲突 500；
- 列表接口（项目/消息/版本/文件/导出/CAD 解析记录）统一支持 `limit`（1–1000，默认 200）与 `offset` 分页参数。

### 模型供应商层

- 重试只针对可重试状态码（408/429/5xx），401/400 等配置类错误立即失败，不再浪费重试；
- 429/503 响应遵循 `Retry-After`；重试退避带随机抖动；
- HTTP 客户端按供应商实例复用连接池（connect 超时 10 秒，与读取超时分离），应用关闭时统一释放；
- 供应商响应体超过 20 MB 直接拒绝；
- `DESIGN_MODEL_VERIFY_TLS=false` 会在启动日志中告警；
- 故障转移的实际来源/模型按请求记录（ContextVar），并发请求不会互相串写 provenance。

### 安全

- 服务默认只绑定 `127.0.0.1`（`scripts/start.ps1`），不要直接暴露到局域网或公网；
- 如需放开访问，设置 `DESIGN_API_TOKEN=<token>`：所有 POST/PUT/DELETE 请求必须携带 `Authorization: Bearer <token>`，GET 保持只读放行；
- 上传文件校验扩展名与魔数，落盘使用原子 `.part` → rename，写入失败自动清理；
- CAD 解析确认与规格版本追加失败时会回滚确认状态，避免出现"已确认但无规格版本"的不一致。

### Blender 渲染链路

- 渲染先写入独立 staging 目录，成功后才原子替换到版本目录；渲染失败会清理该变体的旧输出，绝不会把上一次的渲染文件当作新结果返回；
- `blender_worker.py` 顶层捕获异常并以非零码退出，Blender `--background` 静默吞错的问题已封堵；
- Blend-MCP stdio 客户端有整体超时看门狗、stderr 落盘防管道死锁，`id=null` 协议错误立即失败；
- MCP Server 的 stdin/stdout 强制 UTF-8，中文请求在任何 Windows 区域设置下都不会乱码。

### 代码质量

```powershell
.\scripts\test.ps1   # ruff check + pytest
```

- `ruff` 配置见 `pyproject.toml`（含中文字符串、FastAPI 依赖注入等有意豁免项）；
- LLM 返回的 `*_mm`/`*_deg` 参数在 Pydantic 层做数值清洗，无法解析的值丢弃而不是让整个项目 500；
- 规则引擎与预览层对所有模型控制的参数做了防御性强转，坏参数降级为 WARNING/默认值而不是崩溃。

## 下一阶段

1. 扩充墙、房间、门窗和参数化物件目录；
2. 将现有 CAD Scene IR 接入 AutoCAD 模板、标注样式和图框，并补充 ODA DWG 导出 Worker；
3. 在现有内置 Blend-MCP 工具上补充材质资产、漫游视频、漫游控制和双向状态回写；
4. 双视觉模型结构化审查与确定性归并。
