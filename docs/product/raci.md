# Residential Design 产品升级项目 RACI 矩阵

| 项目 | 内容 |
| --- | --- |
| 文档编号 | RD-PMO-RA-002 |
| 版本 | v1.1（已批准） |
| 编制 | PMO（pmo-lead） |
| 批准 | Program Lead（lead）— **已批准，2026-12-21** |
| 日期 | 2026-12-21 |
| 关联文档 | [项目章程](project-charter.md) · [一日作战计划](one-day-execution-plan.md) · [质量门禁](quality-gates.md) |

---

## 1. 目的与使用规则

本文定义本次升级项目中每个角色的职责、写入边界与决策权，用 RACI 矩阵回答「谁执行、谁最终负责、谁必须事先咨询、谁事后知会」，避免多头负责与越界修改。

**图例**

| 字母 | 含义 | 行为约定 |
| --- | --- | --- |
| **R** | Responsible，执行者 | 实际完成工作并对交付质量负责；每行至少一个 R |
| **A** | Accountable，最终负责人 | 对结果负最终责任、拥有该行的批准权；**每行有且仅有一个 A** |
| **C** | Consulted，事先咨询 | 决策或实施前须征询意见，双向沟通 |
| **I** | Informed，事后知会 | 结果或决定作出后单向通报 |
| **—** | 不参与 | 无需参与该行工作 |

**治理原则**

1. **领域交付的 A 是领域负责人**（几何、软装、前端、QA 各自对专业结论负责）；**跨域集成、发布放行与范围裁决的 A 是 Program Lead**；**最终验收与范围外变更的 A 是产品负责人（用户）**。
2. **PMO 不拥有技术 A**：PMO 对治理文档与流程负责，对技术方案只提供流程意见，不代替技术负责人裁决。
3. **QA 独立**：测试、探针、缺陷分级与验收结论由 QA Lead 独立给出；实现方不得修改 QA 证据或结论；异议由 Program Lead 裁决并记录。
4. **A 可被咨询但不能被绕过**：R 不得在未获 A 批准的情况下变更公共接口、目录 ID 集合、测试基线或写入边界外文件。
5. **用户未在压缩窗口内签署时**：M5 只能标记为「发布候选（RC）/ 演示候选版」，不得宣称为「已验收正式版」；最终验收栏保持待签。

## 2. 角色清单与写入边界

| 角色 | 成员 | 定位 | 写入边界（任务板 write scope） | 明确不可做 |
| --- | --- | --- | --- | --- |
| 产品负责人 | 用户 | 需求发起人、最终验收人 | 不直接写仓库文件 | — |
| Program Lead | `lead` | 总集成、优先级裁决、门禁主席、发布放行 | 跨域集成所需的公共文件（如 `README.md`、发布产物 `dist/`）；不替领域 Lead 重写其负责文件，除非该 Lead 已释放或发生 S1 应急并记录 | 不绕过 QA 伪造绿灯；不创建 git 提交 |
| PMO | `pmo-lead` | 项目治理、计划、风险、变更记录、复盘 | **仅 `docs/product/`** | 不改业务代码、测试、`docs/qa/`、`dist/`；不替技术负责人做技术裁决 |
| Geometry Lead | `geom-lead` | 墙体拓扑、相机、几何一致性 | `src/residential_design/preview.py`、必要时 `cad_ingest.py`、`tests/test_wall_topology.py`、`tests/test_preview_*` | 不改 `web/`、`blender_worker.py`、`asset_catalog.json`、`app.js`、`styles.css`、`index.html` |
| Interior Lead | `interior-lead` | 软装材质、Blender/WebGL 渲染语言 | `src/residential_design/data/asset_catalog.json`、`blender_worker.py`、`web/workbench.js`、`tests/test_interior_style.py` | 不改 `preview.py`、`app.js`、`styles.css`、`index.html`；不改 `asset_licenses.json`（需走 CR） |
| UX Lead | `ux-lead` | 设计系统、信息架构、工作台视觉 | `web/index.html`、`web/styles.css`、`web/app.js`、`web/plugins.html`、可选 `web/design-system.css` | 不改 `workbench.js`、`preview.py`、`blender_worker.py`；不删除既有功能入口 |
| QA Lead | `qa-lead` | 独立验收、回归测试、缺陷分级、门禁报告 | `tests/test_release_quality.py`、`scripts/qa_smoke.py`、`docs/qa/` | 不直接修改他人实现文件；发现缺陷先报告负责人或 Lead |

> **共享目录提示**：`tests/` 下多人新增不同文件是允许的，但既有测试文件（如 `test_agents.py`、`test_preview_scene_commands.py`、`test_web_shell.py`）属于基线契约，任何修改须走变更控制。`web/` 下 Interior Lead 只写 `workbench.js`，UX Lead 只写 `index.html`、`styles.css`、`app.js`、`plugins.html`、`design-system.css`，两者通过 DOM ID 与事件契约协作，不得互改文件。

## 3. RACI 矩阵

> 列缩写：**Lead** = Program Lead；**PMO** = 项目治理；**几何** = Geometry Lead；**软装** = Interior Lead；**前端** = UX Lead；**QA** = QA Lead；**用户** = 产品负责人。

### 3.1 几何工作流（墙体拓扑 / 相机 / 几何一致性）

| 编号 | 工作项 | Lead | PMO | 几何 | 软装 | 前端 | QA | 用户 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| G1 | 墙体冲突诊断与量化（冲突类型、位置、影响面） | C | I | **R/A** | C | C | C | I |
| G2 | 拓扑修复实现（`preview.py`，必要时 `cad_ingest.py`） | C | I | **R/A** | C | C | C | I |
| G3 | CAD / Blender / 前端几何消费一致性验证 | **A** | I | C | C | C | R | I |
| G4 | 相机机位与取景优化（不裁切、不穿墙） | I | I | **R/A** | C | C | C | I |

### 3.2 软装与材质工作流

| 编号 | 工作项 | Lead | PMO | 几何 | 软装 | 前端 | QA | 用户 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| I1 | 材质/家具目录、命名与配色体系重构 | C | I | I | **R/A** | C | C | C |
| I2 | Blender Worker 家具几何、材质、灯光升级 | I | I | C | **R/A** | I | C | I |
| I3 | WebGL（`workbench.js`）材质、相机、场景呈现升级 | I | I | C | **R/A** | C | I | I |
| I4 | 资产许可登记与目录合规核对 | C | I | — | **R/A** | — | C | I |

> I4 说明：若目录重构新增或改名资产/材质，需同步 `asset_licenses.json`。该文件不在 Interior Lead 写入边界内，Interior Lead 须向 Program Lead 提交 CR，由 Lead 指派同步；未登记条目会导致启动校验失败（运行手册 §7）。

### 3.3 前端体验工作流

| 编号 | 工作项 | Lead | PMO | 几何 | 软装 | 前端 | QA | 用户 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| U1 | 设计系统与视觉规范（色彩、字体、层级、密度） | C | I | — | C | **R/A** | C | C |
| U2 | 工作台信息架构与页面重构 | C | I | I | C | **R/A** | C | C |
| U3 | 响应式、空状态、动效与状态表达 | I | I | — | I | **R/A** | C | I |
| U4 | 前端测试契约兼容自检（既有功能与 DOM 契约不破坏） | I | I | — | C | **R/A** | C | — |

### 3.4 外接智能体工作流

| 编号 | 工作项 | Lead | PMO | 几何 | 软装 | 前端 | QA | 用户 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A1 | 外接智能体 v1.0.1 基线登记与探针（`GET /v1/system/agent`、`POST /v1/system/agent/probe`） | **A** | I | — | — | — | R | I |
| A2 | 智能体不可用时的降级与故障隔离（mock 仅限离线 UI/开发，不作设计事实） | **A** | I | — | — | C | R | I |
| A3 | 智能体线上版本、提示词、模型或平台配置变更（**本次范围外**，仅 CR 触发） | R | C | — | — | — | C | **A** |

### 3.5 QA 与验收工作流

| 编号 | 工作项 | Lead | PMO | 几何 | 软装 | 前端 | QA | 用户 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Q1 | 测试计划与新增回归测试（含 `tests/test_release_quality.py`、`scripts/qa_smoke.py`） | I | I | C | C | C | **R/A** | — |
| Q2 | 自动化全量执行（ruff + pytest）并保留原始输出 | I | I | I | I | I | **R/A** | — |
| Q3 | 视觉评审截图巡检（桌面/移动、主工作台/CAD/WebGL/插件页） | **A** | I | C | C | C | R | C |
| Q4 | 缺陷分级（S1–S4）、跟踪与关闭 | C | I | I | I | I | **R/A** | I |
| Q5 | API、性能、缓存与回滚验收 | **A** | I | — | — | C | R | I |

### 3.6 发布工作流

| 编号 | 工作项 | Lead | PMO | 几何 | 软装 | 前端 | QA | 用户 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| R1 | 发布候选构建、sha256 与 `update_manifest.json` 核对 | **R/A** | I | — | — | — | C | I |
| R2 | 发布说明、已知问题清单与文档同步 | **A** | R | C | C | C | C | I |
| R3 | 发布放行 Go / No-Go | **R/A** | C | I | I | I | C | I |
| R4 | 回滚预案、回滚包与演练 | **R/A** | C | — | — | — | C | I |
| R5 | 最终验收签署 | R | C | I | I | I | C | **A** |

### 3.7 文档工作流

| 编号 | 工作项 | Lead | PMO | 几何 | 软装 | 前端 | QA | 用户 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| D1 | 章程、RACI、作战计划、风险台账、质量门禁 | C | **R/A** | I | I | I | C | I |
| D2 | 验收报告 `docs/qa/acceptance-report.md` 与缺陷清单 | C | I | I | I | I | **R/A** | I |
| D3 | `README.md` / 开发手册同步（如行为或能力描述变化） | **R/A** | C | C | C | C | C | I |
| D4 | 复盘与归档（`retrospective-template.md` 填写、待办移交） | **A** | R | C | C | C | C | I |

## 4. 关键决策权与升级路径

| 决策事项 | 提议 | 批准（A） | 必须咨询 | 升级条件 |
| --- | --- | --- | --- | --- |
| 领域内实现方案（不跨边界、不改接口） | 领域 Lead | 领域 Lead | 受影响的下游角色 | 下游认为影响其契约时升级至 Lead |
| 跨域接口/契约调整（Scene IR 字段、DOM ID、目录 ID） | 任一方 | Program Lead | 全部受影响 Lead + QA | 影响验收标准时升级至产品负责人 |
| 写入边界外文件修改（如 `asset_licenses.json`） | 需求方 | Program Lead | 文件归属方、QA | 涉及许可或商业素材时升级至产品负责人 |
| 测试基线变更（修改/删除既有用例、调整 ruff 规则） | QA 或实现方 | Program Lead | QA、受影响领域 Lead | 涉及降低验收标准时升级至产品负责人 |
| 范围外事项（新功能、新依赖、智能体变更、原生发布） | 任一方 | 产品负责人 | Lead、PMO | — |
| 缺陷分级争议 | QA 初判 | Program Lead 裁决 | 报告方、责任方 | 产品负责人保留最终否决权 |
| 发布 Go / No-Go | QA 提交结论 | Program Lead | QA、PMO | 产品负责人保留最终否决权 |
| 最终验收接受 / 拒收 | Program Lead 提交 | 产品负责人 | QA、PMO | — |

**升级时限**：在压缩执行窗口内，领域内阻塞超过 15 分钟未解、或跨域阻塞超过 30 分钟未解，必须升级至 Program Lead；不得静默等待或擅自扩大修改范围。

## 5. 沟通节奏与交接约定

- **不设额外例会**：以任务板状态流转与阶段门同步替代会议。共享任务流程：`list → get → claim（带当前 revision）→ 执行 → complete`；被指派的后续任务由 `send_message` 触达。
- **开工同步**：各 Lead 领取任务后在任务描述中确认写入边界与验收标准；有重叠疑虑立即告知 Lead 与 PMO。
- **异常即报**：发现跨边界缺陷、契约冲突、外部依赖异常，第一时间报告责任 Lead 并抄送 Program Lead；QA 发现缺陷只报告不代改。
- **阶段门交接物**：每个里程碑交接必须附「变更文件清单 + 自检命令与输出 + 未完成事项与风险」。无证据的口头「已完成」不计入退出条件。
- **PMO 记录**：门禁结论、风险状态变化、CR 决策、缺陷分级争议均由 PMO 登记；技术细节由责任 Lead 提供原文。

## 6. 维护

本矩阵由 PMO 维护，随任务板或写入边界调整同步更新；任何角色变更、写入边界扩大或决策权调整须经 Program Lead 批准并记录于本文修订历史。复盘时评估 RACI 是否出现职责真空或重复，输出改进项。

| 版本 | 日期 | 修订人 | 说明 |
| --- | --- | --- | --- |
| v1.0 | 2026-12-21 | PMO（pmo-lead） | 首次发布，覆盖 7 条工作流、29 项工作 |
| v1.1 | 2026-12-21 | PMO（pmo-lead） | 记录 Program Lead 于 2026-12-21 批准本文；职责、写入边界与 RACI 矩阵内容无变更 |
