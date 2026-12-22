# Residential Design 产品升级项目章程

| 项目 | 内容 |
| --- | --- |
| 文档编号 | RD-PMO-CH-001 |
| 版本 | v1.2（签批版；M6 终稿回填，2026-12-22） |
| 编制 | PMO（pmo-lead） |
| 批准 | Program Lead（lead）— **已批准，2026-12-21**；M6 终稿回填不改变批准范围；产品负责人最终验收待用户确认 |
| 编制日期 | 2026-12-21 |
| 依据 | 产品负责人经 Program Lead 下达的升级任务；仓库实测基线（2026-12-21 23:00–23:10 盘点）；Program Lead 签批与 CR-03 裁决（2026-12-21） |
| 关联文档 | [RACI 矩阵](raci.md) · [一日作战计划](one-day-execution-plan.md) · [风险台账](risk-register.md) · [质量门禁](quality-gates.md) · [复盘模板](retrospective-template.md) |

---

## 1. 背景

Residential Design（Residential Design）是一套住宅智能设计工作台，技术形态为 FastAPI 服务 + 原生前端（HTML/CSS/JS + 本地 Three.js）+ Blender/AutoCAD 原生 Worker + 外部语义智能体平台外接智能体。产品原则是**外接智能体只做语义理解，澄清、默认值、几何、规则与版本由确定性 Python 引擎生成**；前端只负责查看与选择，不直接改写权威几何。

外接智能体现状：外部语义智能体平台已发布「住宅设计语义服务智能体」，APPID `demo-app-id`，线上版本 `v1.0.1`，契约版本 `1.0`，使用文本模型 `external text model`，默认不启用视觉能力（`DESIGN_SEMANTIC_AGENT_VISION_ENABLED=false`）。图片类任务当前走确定性启发式或明确返回 `needs_provider`，不伪造识别结果。

## 2. 问题陈述

产品负责人评审结论：**当前产品仍是 Demo，不能直接用于正式演示与交付**。具体表现为三个可观察痛点，以及一组必须如实管理的能力边界：

| 编号 | 痛点 | 现象 | 归口工作流 |
| --- | --- | --- | --- |
| P1 | 墙体冲突 | 生成式住宅预览存在墙体几何冲突（用户反馈；冲突类型、数量与影响面由 Geometry Lead 在 M0/M1 诊断量化，PMO 不预填结论） | 几何 |
| P2 | 软装幼稚 | 家具、材质、配色与渲染语言偏卡通，未达到成熟住宅设计的克制质感 | 软装与材质 |
| P3 | 界面不正式 | 工作台视觉与信息架构呈暗色、青色强调的 Demo 风格，层级、密度与状态表达不专业 | 前端体验 |

能力边界（不是缺陷，但必须如实披露）：外接智能体为文本模型；「海报/手绘 → 平面图」返回 `needs_provider`，家具参考图定制为 `extraction_source=heuristic`，商品图转模型为按类别默认尺寸的参数化近似并标注需复核。本次升级**不**通过文案或界面暗示这些能力已经具备。

## 3. 基线事实（实测，2026-12-21）

以下为 PMO 在立项盘点时点亲自复核的事实，作为后续门禁对比的基线；并发实现开始后，一切以门禁时点重新采集的新鲜证据为准。

| 维度 | 基线事实 | 证据来源 |
| --- | --- | --- |
| 运行时 | Python 3.11.7，仓库虚拟环境 `.venv` | `.\.venv\Scripts\python.exe --version` |
| 静态检查 | ruff 通过，`All checks passed!`，退出码 0 | `.\.venv\Scripts\python.exe -m ruff check src tests scripts` |
| 自动化测试 | **156 条通过**，退出码 0，耗时约 5.5 s | `.\.venv\Scripts\python.exe -m pytest -q` |
| 服务健康 | `127.0.0.1:8000` 与 `127.0.0.1:8001` 的 `/health` 均返回 200，`database=ok` | 盘点时点 HTTP 探测 |
| 外接智能体 | 住宅设计语义服务智能体 v1.0.1，契约 1.0，文本模型，视觉默认关闭 | `.env.example`、README |
| 产品版本与产物 | `pyproject.toml` 版本 0.1.0；`dist/` 存有 `rd-web-0.1.0.zip`（386,832 B，sha256 `bccf010d…`）、`rd-source-0.1.0.zip`（695,820 B）、`rd-android-0.1.0-debug.apk`（16,861 B）与 `update_manifest.json`（version 0.1.0，released_at 2026-11-25） | `pyproject.toml`、`dist/update_manifest.json` |
| 内置目录 | 盘点时点 `asset_catalog.json` 含 18 项材质、24 项资产；启动时校验目录条目均已在 `asset_licenses.json` 登记，未登记将阻止启动 | `src/residential_design/data/asset_catalog.json`、运行手册 §7 |
| 工作区状态 | 非干净工作区：27 个已跟踪文件修改/删除（+1725 / −2604 行），40 个未跟踪条目；本次升级不创建 git 提交 | `git status --porcelain`、`git diff --stat` |
| 回滚备份 | `backups/`、`tmp/rollback/` 尚不存在，回滚包尚未建立 | 盘点时点文件系统检查 |

> **版本裁决（CR-03，2026-12-21 批准并执行）**：本次升级目标版本定为 **v0.3.0（Professional Release Candidate）**；`pyproject.toml` 的 `version` 与 `config.py` 的 `app_version` 已由 Program Lead 更新为 **0.3.0**（PMO 23:25 复核），旧 0.1.0 产物保留于 `tmp/rollback/dist-0.1.0` 用于回滚。基线表中的 0.1.0 为升级前事实，不因版本裁决而改变。
>
> **证据纪律**：`docs/testing.md` 标题日期为 2026-11-24，记录的是外接智能体迁移之前的版本（150 条测试，含已删除的模型管理 API），不得作为本次验收证据。所有门禁结论必须来自当次命令输出、截图或探针响应，并登记时间戳与执行人。

## 4. 目标与成功指标

**愿景**：在「一天节奏」内，把 Residential Design 从演示感较强的原型升级为**可正式演示、可交付、可验证、可回滚**的专业住宅智能设计工作台。

**目标分解**：

- **O1 几何可信**：消除墙体拓扑冲突，保证预览、CAD、Blender 与前端消费同一份一致的几何事实，相机取景不裁切、不穿墙。
- **O2 软装成熟**：重构家具/材质目录的命名、配色与材质语言，提升 Blender 与 WebGL 的几何、材质、灯光质感，同时保持既有目录 ID 兼容。
- **O3 界面专业**：建立正式、克制、低饱和的设计系统与清晰的信息架构，保留全部既有功能与测试契约。
- **O4 交付可验证**：以 G0–G5 门禁和可复现证据替代口头结论；缺陷分级、变更受控。
- **O5 发布可回滚**：发布候选包、校验和、发布说明、已知问题与回滚预案齐备并演练。

| 编号 | 指标 | 基线 | 目标 / 验收标准 | 实际结果（2026-12-22 归档） | 证据 | 状态 |
| --- | --- | --- | --- | --- | --- | --- |
| K1 | 静态检查 | ruff 通过 | 保持通过（检查范围 `src tests scripts`）；不得靠扩大 ignore 或删规则过关，确需调整须走变更控制 | ruff `All checks passed!`（首跑 23:51:47；QA 00:02:24 证据刷新复跑通过；PMO 2026-12-22 00:03 独立复跑 `ruff check src tests scripts/qa_smoke.py` 通过） | `docs/qa/evidence/final2_ruff.txt`、`final3_ruff.txt`；QA 报告 v1.1 §5；PMO 复跑 | **已达成** |
| K2 | 自动化测试 | 156 条通过 | 全量全绿，总数 ≥ 156；既有 156 条不得删除、跳过或以 xfail 掩盖；新增墙体拓扑、软装材质、发布质量回归测试 | 全量 **201 passed / 0 failed（首跑 12.71 s；QA 00:02:37 证据刷新复跑 10.48 s）**；`test_release_quality.py` **17/17**（刷新 17/17，1.05 s）；新增 geom 18（`test_wall_topology.py` 9 + `test_preview_cameras.py` 4 + `test_preview_layout_clearance.py` 5）+ interior 9 + QA 17 = 44 项；PMO 00:03 复跑 **201 passed（12.68 s）** | `final2_pytest_full.txt`、`final3_pytest_full.txt`、`final2_release_gate.txt`、`final3_release_gate.txt`；QA 报告 v1.1 §3、§5 | **已达成**（QA 口径 201 = 原有 157 + 18 + 9 + 17；基线 156，窗口内既有套件 +1，无删除/跳过） |
| K3 | 墙体拓扑 | 用户反馈存在冲突，尚未量化 | 拓扑校验冲突数为 0：无重复墙段、无共线重叠、T/L 交点无重叠墙段、内外墙分类与墙厚正确、`renderable` 与 CAD/Blender 消费一致；回归测试锁定 | 90/128/160㎡：墙 19/22/25（外 9；内 10/13/16），厚 240/120；零长度/重复/共线重叠/内部交叉=0，连通=1，悬空=0；门窗 6/7/8 全部 pass；落地家具嵌墙/堵门/轻微侵入=0；相机 4 机位全过；D01/D03/D04/D07/D09 全部 CLOSED | QA 报告 §5、§6；`smoke_final.txt`、`preview_final.json`、`final2_release_gate.txt`、`final_inspection.json` | **已达成** |
| K4 | 软装与材质 | 用户评价「幼稚」 | 目录命名、配色、材质体系与 Blender/WebGL 呈现升级为成熟住宅语言；测试锚定 ID 保持兼容；许可登记完整 | **Warm Quiet Luxury / 暖木静奢**；18 材质 / 24 资产 ID 全保留；目录最大饱和度 0.514；Blender `MATERIAL_PRESETS` 18/18、WebGL `MATERIAL_COLORS` 18/18；interior 新增 9 项测试通过；WebGL 最终实拍通过；原生 Blender 4 视图由 interior 自测 | QA 报告 §5；`test_interior_style.py`；`docs/qa/screenshots/final_03/04*.png`；`docs/release/v0.3.0-rc/visuals/native_*.png` | **已达成**（原生 Blender 为责任方自测，QA 静态校验 + WebGL 实测；遗留 R15） |
| K5 | 界面正式度 | 用户评价「不正式」 | 专业设计系统与信息架构落地；桌面与移动视口截图评审通过；无 JS 报错、无横向溢出；既有功能与测试契约不破坏 | 浅暖主题统一（`bodyBg rgb(242,239,233)`）；`final_inspection.json`（00:04:57）`problems=[]`；console/pageerror/失败请求=0；1440×900 与 390×844 无横向溢出；`/` DOM 27/27、`/plugins` 16/16；8 张 `final_*.png` 于 00:03:24–00:04:57 以最终 CSS（`styles.css` 23:58:10）+ spec v2 重拍；**QA 报告 v1.1 确认 QA-O03 CLOSED、S4=0**（00:04:19 重拍 `final_07_plugins.png` 单行徽标；PMO 目检一致） | QA 报告 v1.1 §5、§6；`final_inspection.json`；`docs/qa/screenshots/final_*.png` | **已达成**（报告头部「被测产品 v0.1.0」字样待下一修订同步，AI-05） |
| K6 | 外接智能体 | v1.0.1 文本模型，视觉默认关闭 | `POST /v1/system/agent/probe` 返回 ok 且 `app_version` 为 v1.0.1；`GET /v1/system/agent` 不泄露密钥；不启用未验证的视觉能力 | `GET /v1/system/agent` 200：`mode=external`、`source=external-agent:demo-app-id`、`credentials_available=true`、`vision_enabled=false`，无明文凭据；智能体包 v1.0.1 签名/提示词/版本/dist 副本完整性测试通过；23:58:49 Lead 追加**真实外接智能体专业总结消息**，23:59:03 返回模型「住宅设计语义服务智能体@v1.0.1」，项目升至 spec v2 / messages=4；**专用 `POST /v1/system/agent/probe` 未在最终只读门禁执行** | QA 报告 v1.1 §1.2、§2、§5；`final2_pytest_full.txt` | **部分达成**：状态、包完整性与真实消息链路已验证；专用探针为遗留（R05 / AI-02，非阻断） |
| K7 | 发布与回滚 | 旧 `dist/` 0.1.0 产物存在；无回滚备份 | 目标版本 v0.3.0（Professional Release Candidate，CR-03）；发布候选产物 sha256 与 `update_manifest.json` 一致；发布说明、已知问题、回滚包与演练记录齐备 | v0.3.0 产物 2026-12-22 00:02:20 生成：web 410,163 B、source 12,934,902 B、android-debug 16,861 B；manifest 全部条目 sha256/size 经 PMO 核对一致；web 包 17 项 / source 包 227 项无敏感条目；旧 0.1.0 未覆盖；回滚快照 `m1-baseline` 与 `dist-0.1.0` 已建立并复核；发布说明已编制；**`backups/` 数据库备份未执行、正式回滚演练未执行** | `dist/update_manifest.json`、`tmp/rollback/`、`release-notes-v0.3.0.md`；QA 报告 §8 | **部分达成**：产物与回滚包已验证；DB 备份与演练为遗留（R09 / AI-01、AI-03，非阻断） |
| K8 | 性能与缓存 | 未建立性能基线；仅测得 pytest 全量约 5.5 s | 计划阈值：pytest 全量 ≤ 20 s；演示项目预览接口与首屏交互无明显卡顿（QA 实测记录）；清缓存与旧缓存两种状态下均加载新版本资源 | pytest 全量 12.71 s（首跑）/ 10.48 s（QA 00:02 刷新）/ 12.68 s（PMO）≤20 s；WebGL SwiftShader Objects 460 · Tris 137,230，最终截图成功，帧率未量化；新会话截图通过；**`sw.js` 缓存名仍为 `rd-shell-v8` 未 bump，旧缓存场景未验证** | QA 报告 v1.1 §5、§9；`final_inspection.json`；`sw.js` | **部分达成**：pytest 阈值达成；WebGL 帧率与旧缓存验证为遗留（R07/R08，AI-04、AI-08） |

> 状态用语统一为：**基线已核实**（仅指盘点事实）、**计划 / 待验收**（尚未取得门禁证据）、**已通过**（附门禁证据）、**未达成 / 已回退**。任何未取得证据的事项不得写成「已完成」。

## 5. 范围与非目标

### 5.1 范围内（与任务板 write scope 一致）

| 工作流 | 范围 | 负责人 | 写入边界 |
| --- | --- | --- | --- |
| 几何 | 墙体共线重复/相邻墙段、T/L 交点重叠、内外墙分类、墙厚、`renderable` 与 CAD/Blender 一致性；相机机位避免裁切与穿墙 | Geometry Lead | `src/residential_design/preview.py`、必要时 `cad_ingest.py`、`tests/test_wall_topology.py`、`tests/test_preview_*` |
| 软装与材质 | `asset_catalog.json` 家具/材质/配色/命名重构；`blender_worker.py` 家具几何、材质、灯光；`workbench.js` WebGL 材质、相机、场景呈现 | Interior Lead | `src/residential_design/data/asset_catalog.json`、`blender_worker.py`、`web/workbench.js`、`tests/test_interior_style.py` |
| 前端体验 | 正式设计系统、字体层级、信息架构、面板密度、状态徽标、空状态、动效、响应式 | UX Lead | `web/index.html`、`web/styles.css`、`web/app.js`、`web/plugins.html`、可选 `web/design-system.css` |
| 外接智能体 | 仅登记与验证 v1.0.1 基线、执行探针与降级核对 | QA Lead（验证）/ Program Lead（裁决） | 不改智能体源码、提示词、线上版本与平台配置 |
| QA | 发布级验收、回归测试、截图巡检、API/性能/缓存/回滚检查、门禁报告 | QA Lead | `tests/test_release_quality.py`、`scripts/qa_smoke.py`、`docs/qa/` |
| 发布与文档 | 发布候选构建、发布说明、回滚预案、治理文档、复盘 | Program Lead / PMO | PMO 仅写 `docs/product/`；发布产物与 `dist/` 由 Program Lead 构建与保管 |

> **跨边界提示**：`asset_licenses.json` 不在 Interior Lead 已声明的写入边界内。若目录重构新增或改名资产/材质，必须走变更控制（见 [quality-gates.md](quality-gates.md) §6），由 Program Lead 指派同步许可登记；否则启动校验会阻止服务启动。优先方案是在既有 18 项材质、24 项资产范围内重构表现与命名映射，保持已登记 ID 集合不变。

### 5.2 范围外（非目标）

- **不改外接智能体**：不修改 v1.0.1 的模型、提示词、发布包或平台渠道配置；不启用 `DESIGN_SEMANTIC_AGENT_VISION_ENABLED`；不把启发式或占位结果包装成视觉识别。
- **不改后端契约**：不新增业务路由、不改数据库 schema、不做数据迁移；如确需，按范围外变更提交产品负责人批准。
- **不更换技术栈**：不引入 React/Vue 等框架重写前端，不替换 FastAPI、SQLite、Three.js、Blender、AutoCAD 链路。
- **不做原生端正式发布**：Windows/macOS/Linux 安装包、iOS、HarmonyOS 及 Android release 签名不在本次范围；现有 APK 为 debug keystore 签名的 WebView 外壳，更新清单中桌面/移动条目为源码包占位，不得宣称为可安装正式二进制。
- **不采购、不引入未授权商业素材**：沿用现有许可策略；内置演示素材 `Project-Internal-Demo-1.0` 不可商用、不可再分发。
- **不创建 git 提交、不推送、不打标签**（任务明确约束）。
- **不承诺既有硬阻塞项**：3D 高斯真实重建、商品图逐件 CAD 重建、iOS Simulator/macOS 原生构建等仍维持未执行状态。
- **不以功能扩张为目标**：本次是质量、专业度与交付治理升级，不新增产品功能面。

## 6. 主要交付物

| 类别 | 交付物 | 负责人 | 状态 |
| --- | --- | --- | --- |
| 治理文档 | `docs/product/`：`project-charter.md`（本文）、`raci.md`、`one-day-execution-plan.md`、`risk-register.md`、`quality-gates.md`、`release-notes-v0.3.0.md`、`retrospective-v0.3.0.md`、`retrospective-template.md` | PMO | **已完成**（M6 终稿归档，2026-12-22；待 Lead 签收） |
| 几何交付 | 墙体拓扑、外墙/内墙与墙厚、门窗校验、家具净空、相机；新增回归 18 项 | Geometry Lead | **已完成 / 验收通过**（D01/D03/D04/D07/D09 关闭） |
| 软装交付 | Warm Quiet Luxury 目录、Blender/WebGL 管线 18/18、原生渲染 4 视图；新增测试 9 项 | Interior Lead | **已完成 / 验收通过**（D02 关闭；原生 Blender 为自测，QA 静态校验 + WebGL 实测） |
| 前端交付 | 浅暖专业设计系统、主工作台与插件页统一、截图自检；S4 徽标单行修复；`styles.css` 最终微调 | UX Lead | **已完成 / 验收通过**（D05 关闭；QA 报告 v1.1 确认 QA-O03 CLOSED、S4=0） |
| QA 交付 | `docs/qa/acceptance-report.md` v1.1（GO，44 KB，证据刷新 00:05）、`scripts/qa_smoke.py`（62 项）、`tests/test_release_quality.py`（17 项）、缺陷清单（D01–D09 全 CLOSED、QA-O03 CLOSED） | QA Lead | **已交付 / GO**；报告头部「被测产品 v0.1.0」字样同步为后续行动 AI-05 |
| 发布交付 | v0.3.0（Professional Release Candidate）产物、`update_manifest.json`、`release-notes-v0.3.0.md`、回滚包；数据库备份与正式回滚演练 | Program Lead | **部分完成**：产物已构建并经 PMO 核对一致（2026-12-22 00:02:20）；发布说明已编制待签批；`backups/` 与正式回滚演练为遗留（AI-01、AI-03） |

## 7. 干系人

| 角色 | 成员 | 主要关切 | 治理职责 |
| --- | --- | --- | --- |
| 产品负责人（用户） | 用户 | 产品是否达到可正式演示/交付的专业水准 | 最终验收接受或拒收；范围外变更与验收标准变更的批准人 |
| Program Lead | lead | 总集成、优先级、发布结果 | 跨域裁决、门禁主席、发布 Go/No-Go、对外汇报 |
| PMO | pmo-lead | 流程完整、证据可审计、风险与变更受控 | 维护章程/RACI/计划/风险/门禁/复盘；记录 CR 与门禁结论；不写业务代码 |
| Geometry Lead | geom-lead | 墙体拓扑正确、CAD/Blender/前端几何一致 | 几何方案与实现、回归测试、拓扑证据 |
| Interior Lead | interior-lead | 软装与渲染质感、目录兼容 | 目录/Blender/WebGL 实现与自检 |
| UX Lead | ux-lead | 界面正式度、信息架构、契约不破坏 | 设计系统与前端实现、截图自检 |
| QA Lead | qa-lead | 独立验收、缺陷暴露、门禁证据 | 测试与探针执行、缺陷分级、验收报告；不直接修改他人文件 |
| 外部依赖方 | 外部语义智能体平台（外接智能体 v1.0.1） | 平台可用性、版本稳定 | 只读依赖；本次无权也不计划变更 |
| 运行环境 | 本机 Windows / PowerShell / `.venv` Python 3.11.7；Blender 5.2、AutoCAD 2013 为本机已检测工具（README 记载） | 工具可用性影响原生渲染验证 | Lead/QA 在门禁中实测确认；不可用时如实标注「未验证」 |

## 8. 预算与约束

### 8.1 时间与 Token 预算

本次名义节奏为 09:00–22:00 的「一天作战」，**实际执行为同一自然日内的压缩窗口**，按阶段节奏归档，不伪造真实时钟时刻；实际起止以 M6 回填为准。Token 以**阶段配额（占本项目会话预算的百分比）**管理；绝对配额由运行时与 Program Lead 掌握，PMO 不虚报实际消耗数值。

| 阶段 | 名义时间盒 | Token 配额 | 预算控制规则 |
| --- | --- | --- | --- |
| 诊断与立项（M0） | 09:00–10:00 | 10% | 只做只读盘点与基线记录，不展开实现 |
| 设计冻结（M1） | 10:00–12:00 | 10% | 冻结接口、目录 ID、DOM 契约与验收标准；避免返工消耗 |
| 并行实现（M2） | 13:00–17:00 | 40% | 各领域在写入边界内一次做对；跨域沟通走 Lead 或直接对端，减少广播 |
| 集成评审（M3） | 17:00–19:00 | 15% | 只做集成、冲突消解与候选版构建；禁止搭车新需求 |
| QA 门禁（M4） | 19:00–21:00 | 15% | 一次全量回归 + 一次截图套件 + 限量真实探针；失败修复按缺陷分级 |
| 发布与复盘（M5–M6） | 21:00–22:00 | 10% | 只做发布包、说明、回滚核对与事实复盘 |
| 合计 | 12:00–13:00 为缓冲，不计入关键路径 | 100% | 阶段消耗达配额 80% 且退出条件未满足时，PMO 向 Lead 预警；由 Lead 决定把 S3/S4 移入待办而非延期 |

### 8.2 外部调用、并发与算力预算

- **外接智能体真实调用**：`POST /v1/system/agent/probe` 每次会真实调用外接智能体一次；配置超时 180 s、最多重试 1 次，单次探针最坏约 360 s 量级（估算）。每个门禁窗口真实探针 ≤ 3 次，避免挤占 19:00–21:00 QA 窗口与触发平台限流。`DESIGN_AGENT_MODE=mock` 仅用于离线 UI/开发，mock 结果不是设计事实。
- **并发**：团队 6 个角色（Program Lead + 5 名 teammate）并行；共享文件系统，写入范围互不重叠，重叠即冲突风险（见风险台账 R04）。
- **本地算力**：仅使用本机与现有 `.venv`；pytest 全量基线约 5.5 s，可在每个门禁全量复跑。原生 Blender/AutoCAD 渲染耗时在门禁中实测记录，不设未经测量的承诺。
- **无新增采购**：不新增付费服务、不采购素材、不增加云资源。

### 8.3 约束条件

1. **写入边界**：PMO 仅写 `docs/product/`；其余角色遵守 [raci.md](raci.md) 与任务板 write scope；不得修改他人负责的文件，发现缺陷先报告负责人或 Lead。
2. **版本控制**：不创建 git 提交、不推送；回滚依赖变更前快照、旧 `dist/` 产物与数据库备份，而非 git 历史。
3. **真实性与保密**：不把计划写成结果；不编造测试、截图、探针数据；不在文档、日志、截图中出现 `.env` 密钥、API Key 或令牌。
4. **平台与环境**：Windows + PowerShell；脚本 `scripts/test.ps1`、`scripts/ci.ps1` 默认取 `DESIGN_VENV_ROOT` 或 `%LOCALAPPDATA%\ResidentialDesign\venv-py311`，使用仓库 `.venv` 时须显式设置 `DESIGN_VENV_ROOT=E:\residential-design\.venv` 或直接调用 `.venv` 内 Python，避免误用其他解释器。

## 9. 授权与决策权限

- **授权来源**：产品负责人经 Program Lead 下达本次升级任务并授权在章程范围内执行；Program Lead 代表项目向产品负责人汇报。
- **Program Lead**：在范围内拥有技术方案裁决权、优先级调整权、跨域变更批准权与发布放行权（Go/No-Go）。
- **领域 Lead**：在各自写入边界内自主设计与实现；涉及边界外文件、公共接口、目录 ID 集合、依赖或测试基线变更时，须提交变更请求（CR）并经 Program Lead 批准。
- **PMO**：维护治理文档、风险台账、变更记录与门禁证据索引；对流程偏差有预警权与升级权，不替技术负责人做技术裁决。
- **QA Lead**：独立执行验收并给出通过/不通过结论；实现方不得修改 QA 结论；对结论有异议由 Program Lead 裁决并记录理由。
- **产品负责人**：保留最终验收接受/拒收权、范围外变更批准权与否决权。
- **明确不授权**：git commit/push/tag；修改外接智能体线上版本、提示词、密钥或平台配置；向公网发布或部署；超出 write scope 的写入；引入商业素材或新依赖；以跳过/删除测试方式达成绿灯。
- **升级路径**：领域内争议 → 领域 Lead；跨域、范围、预算或门禁争议 → Program Lead 裁决并记入 CR 台账；涉及验收标准或范围外事项 → 产品负责人决定。

## 10. 假设、依赖与终止条件

- **假设**：156 条测试基线稳定可复跑；外接智能体 v1.0.1 在门禁时点可用；演示数据与运行库可隔离，不在生产数据上试验。
- **依赖**：外部智能体平台外接智能体；`.venv` Python 3.11.7；本地 vendored Three.js；可选 Blender 5.2 / AutoCAD 2013（可用性以门禁实测为准；不可用不阻塞 WebGL/CAD 主链路，但原生渲染须标注「未验证」）。
- **正常终止**：M6 复盘归档完成、任务板全部关闭、证据索引齐备即结束。
- **提前终止**：发生 S1 级数据损坏、密钥泄露或产品负责人撤销授权时，Program Lead 立即停止实现、保全证据并按回滚预案恢复；复盘记录终止原因。

## 11. 批准

| 角色 | 姓名 / 代理 | 签署 | 日期 |
| --- | --- | --- | --- |
| 编制 | PMO（pmo-lead） | 已编制 | 2026-12-21 |
| 审核批准 | Program Lead（lead） | **已批准**（批准 project-charter.md、raci.md、quality-gates.md；批准 CR-03 版本裁决） | 2026-12-21 |
| 最终验收 | 产品负责人（用户） | **待用户确认**（未签署前仅可称发布候选/演示候选，不得称已验收正式版） | — |

> 本章程已由 Program Lead 于 2026-12-21 批准并生效，作为本次升级的执行与验收依据；产品负责人最终验收仍待用户确认。

## 12. 修订记录

| 版本 | 日期 | 修订人 | 说明 |
| --- | --- | --- | --- |
| v1.0 | 2026-12-21 | PMO（pmo-lead） | 首次编制送审 |
| v1.1 | 2026-12-21 | PMO（pmo-lead） | 记录 Program Lead 签批；纳入 CR-03 版本裁决（v0.3.0 Professional Release Candidate）；更新 K7 与发布交付状态 |
| v1.2 | 2026-12-22 | PMO（pmo-lead） | M6 终稿：K1–K8 回填实际结果（K1–K5 达成；K6–K8 部分达成并如实列遗留）；依据 QA 报告 v1.1（00:05 证据刷新）更新 K2/K5/K6/K8 与交付物状态；产品负责人最终验收仍待用户确认 |
