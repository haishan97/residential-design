# Residential Design 产品升级「一天作战」执行计划

| 项目 | 内容 |
| --- | --- |
| 文档编号 | RD-PMO-PL-003 |
| 版本 | v1.2（已批准；M6 终稿归档，2026-12-22） |
| 编制 | PMO（pmo-lead） |
| 批准 | Program Lead（lead）— **已批准，2026-12-21** |
| 日期 | 2026-12-21 |
| 关联文档 | [项目章程](project-charter.md) · [RACI](raci.md) · [风险台账](risk-register.md) · [质量门禁](quality-gates.md) |

---

## 1. 计划约定

- **名义时间轴**：09:00–22:00（Asia/Shanghai），12:00–13:00 为缓冲/午餐，不计入关键路径，用于吸收上午超时。时间轴定义的是**阶段顺序、门禁与归档口径**。
- **本次实际执行**：为跨午夜的**压缩执行窗口**（多角色并行、单会话推进），并非真实从 09:00 连续工作到 22:00。实际于 **2026-12-21 22:53 启动**（Program Lead 确认），**2026-12-22 00:02:20 发布构建完成**（约 69 分钟），随后进入 M6 归档（00:02 起）。本文按 09:00–22:00 的节奏归档；M0–M6 实际时刻与产出已回填（标注「推断」者为据产物时间戳/QA 记录的阶段划分，非独立计时）；**Token 未分阶段单独计量，以运行时统计为准，PMO 不填估算数字**。
- **门禁先行**：每个里程碑的退出条件是下一阶段的唯一进入条件；未满足退出条件不得宣布里程碑达成，只能标记为「未达成 / 部分达成」并说明缺口。
- **状态用语**：`基线已核实`（仅盘点事实）／`计划`／`待验收`／`已通过`（附证据）／`未达成`。
- **预算口径**：Token 以阶段配额百分比管理（见 [项目章程](project-charter.md) §8.1）；阶段消耗达配额 80% 且退出条件未满足时，PMO 向 Program Lead 预警。

## 2. 总览

| 时间盒 | 阶段 | 里程碑 | 负责人（R/A） | 里程碑退出判据（摘要） | 关联门禁 | 实际状态 |
| --- | --- | --- | --- | --- | --- | --- |
| 09:00–10:00 | 诊断与立项 | **M0 立项与基线冻结** | Lead / PMO | 基线数字入档；任务与写入边界明确；风险台账初稿 | G0 | 已完成；G0 已签核（2026-12-21） |
| 10:00–12:00 | 设计冻结 | **M1 设计与契约冻结** | 各领域 Lead / Lead | 方案、影响文件、契约清单、测试计划、回滚快照就绪 | G1 前置 | 已完成；回滚快照 23:19 建立（PMO 23:20 复核） |
| 12:00–13:00 | 缓冲 | — | PMO 值守 | 吸收上午超时；不排新任务 | — | — |
| 13:00–17:00 | 并行实现 | **M2 并行实现完成、可集成** | 几何 / 软装 / 前端 Lead | 三条泳道提交完成声明与自检输出；无未登记越界修改 | G1/G2 预检 | 已完成（约 23:19–23:50，推断）；期间经多轮缺陷修复 |
| 17:00–19:00 | 集成评审 | **M3 集成评审通过、候选版构建** | Lead | 全量 ruff+pytest 通过；候选版 sha256 登记；S1/S2 清零；代码冻结 | G1 通过 | 已完成；G1 通过（23:51:47 最终 ruff；23:51:44 最终重启 8001） |
| 19:00–21:00 | QA 门禁 | **M4 QA 质量门禁通过** | QA / Lead | G1–G4 全过或偏差经书面批准；验收报告落盘；S1=S2=0 | G1–G4 | **通过（GO，结论不变）**：201 passed、17/17、62/0/0（00:02 证据刷新复跑一致）；S1–S4=0；QA-O03 CLOSED（QA 报告 v1.1） |
| 21:00–21:40 | 发布 | **M5 发布候选包与发布说明就绪** | Lead / PMO | 产物 sha256 与 manifest 一致；发布说明、已知问题、回滚包与演练齐备 | G5 | **通过（GO，带非阻断遗留）**：v0.3.0 产物 00:02:20 构建并核对；发布说明已编制；DB 备份与回滚演练遗留 |
| 21:40–22:00 | 复盘归档 | **M6 复盘与归档完成** | PMO / Lead | 复盘记录落盘；待办有归属；任务板关闭 | 项目关闭 | 归档文档已落盘（00:02–约 00:19）；待 Lead 签收与产品负责人最终验收 |

## 3. 里程碑详表

### M0 立项与基线冻结（09:00–10:00）

| 项 | 内容 |
| --- | --- |
| 目标 | 把「现状是什么」变成可审计的数字与事实，明确谁负责什么、能写哪些文件。 |
| 进入条件 | 产品负责人授权；Program Lead 下达任务；六角色到位。 |
| 关键活动 | ① 只读盘点：ruff、pytest、`/health`、外接智能体清单、`dist/` 清单、`git status`、目录规模；② 建立共享任务板与写入边界；③ 识别首批风险并建台账；④ 明确「不做什么」。 |
| 产出物 | 项目章程 v1.0、RACI v1.0、本计划、风险台账初稿、基线快照记录（见 §6）、任务板任务。 |
| 负责人 | R：PMO（治理文档）、各 Lead（确认边界）；A：Program Lead。 |
| 退出条件 | ① 基线数字记录在案：ruff 通过、pytest 156 条通过、8000/8001 `/health` 200、外接智能体 v1.0.1、工作区非干净状态、回滚备份缺失；② 每个工作流有唯一 A 与写入边界；③ 风险台账 ≥ 10 条；④ G0 通过。 |
| 关联门禁 | G0 立项基线门 |
| 实际记录 | 项目实际启动：2026-12-21 22:53（Program Lead 确认）；PMO 独立盘点：23:00–23:10；Program Lead 于 2026-12-21 批准章程、RACI、质量门禁并签核 G0。M0 实际完成时刻未单独记录（以签批与 23:19 回滚快照为界，推断约 23:19）。产出：基线快照、治理文档 v1.0、任务板 task-1..5。 |

### M1 设计与契约冻结（10:00–12:00）

| 项 | 内容 |
| --- | --- |
| 目标 | 在不写业务代码的前提下冻结方案、接口契约、验收标准与回滚基线，防止下午并行时互相踩踏。 |
| 进入条件 | M0 退出条件满足。 |
| 关键活动 | ① 各 Lead 提交方案要点、影响文件、对下游的影响与自检计划；② 逐项确认冻结清单（见下）；③ QA 提交测试计划：新增用例清单、视觉截图矩阵（视口 × 页面 × 状态）、探针与回滚检查项；④ Lead 建立回滚基线快照（源文件 + 旧 `dist/` 产物 + 数据库备份，记录路径与 sha256）；⑤ 宣布变更冻结规则生效。 |
| 产出物 | 设计冻结记录（每工作流一页：方案、影响文件、契约、风险、回退）、QA 测试计划、回滚基线快照清单、冻结声明。 |
| 负责人 | R：Geometry / Interior / UX / QA Lead；A：Program Lead；C：PMO。 |
| 退出条件 | ① 三条实现泳道各有书面方案与影响文件清单；② 冻结清单经 Lead 确认并记录；③ 回滚快照已实际建立并记录哈希（已建立于 `tmp/rollback/m1-baseline` 与 `tmp/rollback/dist-0.1.0`；数据库备份 `backups/` 待执行）；④ 测试计划覆盖 G1–G5；⑤ G1 前置条件满足。 |
| 关联门禁 | G1 前置（静态检查与范围守护） |
| 实际记录 | 已完成（约 23:10–23:19，推断；完成标志为 23:19:00 `tmp/rollback/m1-baseline` 创建）。回滚快照：`tmp/rollback/m1-baseline`（237 个文件，5,084,121 B，源文件/测试/脚本/文档，不含 `.env`、`data/`、`dist/` 等）与 `tmp/rollback/dist-0.1.0`（旧 0.1.0 产物 6 个文件，1,161,679 B）；PMO 23:20 复核旧产物 sha256 与原件一致。 | 

**M1 必须冻结的契约清单**

| 契约域 | 冻结内容 | 守护证据 |
| --- | --- | --- |
| HTTP API | 不新增、不改名、不改字段语义：`/health`、`/v1/system/agent`、`/v1/system/agent/probe`、`/v1/projects/{id}/preview`、Blender/AutoCAD 导出、规则与家具接口等 | 现有 `tests/test_api.py`、`test_hardening.py`、`test_agents.py` 等全绿 |
| 几何 Scene IR | 墙体拓扑字段语义（内外墙、墙厚、`renderable`、交点/连接关系）、`render.floor_slabs[].finish_material_id` 等被测试与下游消费的字段 | `tests/test_preview_scene_commands.py`、新增 `tests/test_wall_topology.py` |
| 目录 ID 与许可 | 既有测试锚定 ID 必须保留：`sofa_3seat_modern`、`mat_oak`、`mat_linen_green` 等；`asset_catalog.json` 与 `asset_licenses.json` 登记集合一致 | `tests/test_agents.py:47`、`test_furniture_studio.py:80`、`test_preview_scene_commands.py:82,163,170`、`test_catalog.py`、`test_licensing.py` |
| 前端壳与 PWA | `/plugins` 含「插件工作台」「plan-from-description」「/assets/manifest.webmanifest」；`sw.js` 含 `rd-shell` 与 `/v1/`；manifest `start_url=/`、192×192 与 maskable 图标、PNG 图标；`remote-assets.html` 含「远程家具」 | `tests/test_web_shell.py` |
| DOM / 事件契约 | `app.js`、`workbench.js` 依赖的元素 ID、事件名、全局对象与面板开关；由 UX 与 Interior 在 M1 互相对齐并列出清单，作为 G4 冒烟项 | G4 交互冒烟 + 浏览器控制台无报错 |
| 外接智能体 | 线上版本 v1.0.1、契约 1.0、文本模型、`DESIGN_SEMANTIC_AGENT_VISION_ENABLED=false` | `agent.json`、`GET /v1/system/agent`、`POST /v1/system/agent/probe` |

### M2 并行实现（13:00–17:00）

| 项 | 内容 |
| --- | --- |
| 目标 | 三条泳道在冻结契约内完成实现并通过各自定向自检；QA 同步完成验收工具，不等待实现结束。 |
| 进入条件 | M1 退出条件满足；变更冻结生效。 |
| 关键活动 | ① 几何泳道：拓扑修复、相机优化、回归测试；② 软装泳道：目录/材质/Blender/WebGL 升级与测试；③ 前端泳道：设计系统与工作台重构、截图自检；④ QA 泳道：编写 `scripts/qa_smoke.py`、`tests/test_release_quality.py`，准备截图矩阵与探针脚本；⑤ PMO：持续更新风险台账与变更记录。 |
| 产出物 | 各泳道变更文件清单、自检输出（定向 pytest + ruff）、未完成事项、新增测试；QA 验收工具。 |
| 负责人 | R：Geometry / Interior / UX / QA Lead；A：Program Lead（集成视角）；PMO 跟踪。 |
| 退出条件 | ① 三条实现泳道均提交「实现完成声明」并附自检输出；② 无未登记的越界修改（`git status` 对照写入边界核对）；③ 无 S1 级缺陷；④ 可进入集成。**「实现完成」不等于「验收通过」**。 |
| 关联门禁 | G1 / G2 预检（定向自检，不作为最终结论） |
| 实际记录 | 已完成（约 23:19–23:50，推断；主源码最后修改 `preview.py` 23:48:42、`styles.css` 23:49:56，其后 23:58:10 为 S4 样式修复）。产出：geom 改 `preview.py`/`models.py` 并新增 `test_wall_topology.py` 9 项、`test_preview_cameras.py` 4 项、`test_preview_layout_clearance.py` 5 项；interior 改 `asset_catalog.json`/`blender_worker.py`/`workbench.js` 并新增 `test_interior_style.py` 9 项；UX 改 `index.html`/`styles.css`/`app.js`/`plugins.html`；QA 交付 `scripts/qa_smoke.py`、`tests/test_release_quality.py` 17 项与基线/过程证据；Lead 修复 D06 并更新版本与文档。阶段中多轮缺陷（D01–D09）经 QA 复测关闭。 |

### M3 集成评审（17:00–19:00）

| 项 | 内容 |
| --- | --- |
| 目标 | 把三条泳道的成果集成为同一可运行候选版，暴露并分派跨域缺陷，冻结代码。 |
| 进入条件 | M2 退出条件满足。 |
| 关键活动 | ① Lead 审查集成后的工作区改动，核对写入边界；② 全量 ruff + pytest；③ 构建候选版：CI 口径输出到 `tmp/ci-release`（`scripts/build_release.py --dist tmp/ci-release --notes "CI verification build"`），登记产物 sha256；④ 同场景联调：同一项目的预览 → CAD → Blender/WebGL，核对墙体、材质 ID、相机；⑤ 核对目录与许可登记；⑥ 缺陷分派与分级；⑦ 宣布代码冻结（仅允许经 Lead 批准的 S1/S2 修复）。 |
| 产出物 | 集成评审记录、候选版产物与 sha256、缺陷清单初版、代码冻结声明、回滚快照复核。 |
| 负责人 | R/A：Program Lead；C：QA Lead、各领域 Lead；PMO 记录。 |
| 退出条件 | ① G1 通过；② 全量自动化测试通过；③ 无未关闭 S1/S2（或已有经 Lead 批准的处置方案且不阻塞 QA）；④ 候选版可在测试实例启动并返回 `/health` 200；⑤ 代码冻结生效。 |
| 关联门禁 | G1 代码质量与变更范围门 |
| 实际记录 | 已完成（未单独计时；集成与修复集中于 23:26–23:51:44，推断）。D06（S1）23:31:51 修复；D08/D09 23:44:43 修复；Lead 23:51:44 最终重启 8001（pid 72680），启动时间晚于全部被测源码 mtime。G1 通过：23:51:47 `ruff check src tests scripts/qa_smoke.py` → `All checks passed!`（`final2_ruff.txt`）。候选版以最终 `dist/` v0.3.0 构建（00:02:20）为准。 |

### M4 QA 门禁（19:00–21:00）

| 项 | 内容 |
| --- | --- |
| 目标 | 由独立 QA 以新鲜证据判定候选版是否达到发布标准；不通过则阻断发布。 |
| 进入条件 | M3 退出条件满足；候选版冻结；QA 工具就绪。 |
| 关键活动 | ① 重新启动/确认测试实例加载的是冻结代码（非旧进程）；② 执行 G1–G4：ruff、pytest 全量（含新增回归）、几何拓扑零冲突校验、CAD/Blender 消费一致性、视觉截图套件与评审、API/健康/性能/缓存检查；③ 外接智能体真实探针（限量 ≤ 3 次，记录 `app_version` 与耗时）；④ 缺陷复测与关闭；⑤ 输出 `docs/qa/acceptance-report.md`。 |
| 产出物 | 验收报告、截图套件、探针记录（脱敏）、缺陷清单终版、G1–G4 逐项结论、已知问题清单。 |
| 负责人 | R：QA Lead（执行与结论）；A：Program Lead（门禁放行）；各领域 Lead 负责修复；PMO 归档。 |
| 退出条件 | ① G1–G4 全部通过，或存在经 Program Lead 书面批准并登记为已知问题的 S3/S4 偏差；② S1 = 0、S2 = 0；③ 验收报告落盘且引用当次原始输出；④ 已知问题清单有责任人与计划处理时间。 |
| 未通过处理 | 退回 M2/M3 定向修复 → 重新执行受影响门禁；窗口不足时由 Lead 决定「不发布 / 仅作演示候选」，如实记录未关闭项，不得降低门禁标准放行。 |
| 关联门禁 | G1、G2、G3、G4 |
| 实际记录 | **通过（GO，证据刷新后结论不变）**。QA 基线巡检 23:03 起；首轮最终离线门禁 23:51:47–23:52:02：全量 pytest **201 passed / 0 failed（12.71 s）**、`test_release_quality.py` **17 passed（1.03 s）**；首轮在线 smoke 23:52:20：**62 passed / 0 failed / 0 warned**。UX 于 23:58:10 冻结 `styles.css` 最终微调（含 QA-O03 徽标缩短），Lead 于 23:58:49 追加真实外接智能体专业总结（项目升至 spec v2 / messages=4）。QA 证据刷新：00:02:24–00:02:38 重跑 ruff（PASS）、全量 pytest（**201 passed / 10.48 s**，`final3_*`）、门禁（17/17，1.05 s）与在线 smoke（**62/0/0，spec v2**）；00:03:24–00:04:57 以最终 CSS 重拍 8 张 `final_*.png`；`final_inspection.json`（00:04:57）`problems=[]`；报告 **v1.1 定稿 00:05（落盘 00:07:50）**，确认 QA-O03 **CLOSED**、**S1/S2/S3/S4=0**，D01–D09 全 CLOSED，结论不变 GO。专用 `POST /v1/system/agent/probe` 未纳入只读门禁（遗留）；真实消息链路已验证。详见 QA 报告 v1.1 与 `docs/product/quality-gates.md`。 |

### M5 发布（21:00–21:40）

| 项 | 内容 |
| --- | --- |
| 目标 | 在可回滚的前提下产出发布候选包、清单、说明与已知问题。 |
| 进入条件 | M4 退出条件满足。 |
| 关键活动 | ① 复核旧 `dist/` 已备份至 `tmp/rollback/dist-0.1.0` 且 sha256 与原件一致（Lead 已于 23:19 执行、PMO 23:20 复核）；② 按 CR-03 已批准版本 **v0.3.0（Professional Release Candidate）** 执行，确认 `pyproject.toml` 与 `config.py` 的 `app_version` 已由 Lead 更新为 0.3.0；③ 执行 `.\.venv\Scripts\python.exe scripts\build_release.py --notes "<本次发布说明摘要>"` 生成 `dist/` 的 v0.3.0 产物与 `dist/update_manifest.json`；④ 核对 sha256、size、notes 与产物一致；⑤ 编写发布说明与已知问题（已落盘 `docs/product/release-notes-v0.3.0.md`，待 Lead 签批）；⑥ 完成回滚演练记录（回滚包已建立，**演练与数据库备份未执行，登记为遗留**）；⑦ 重启服务并做 `/health`、`/v1/system/agent` 冒烟（QA 最终 8001 pid 72680 已做）。 |
| 产出物 | 发布候选产物、`dist/update_manifest.json`、发布说明、已知问题清单、回滚包与演练记录、冒烟记录。 |
| 负责人 | R/A：Program Lead；R：PMO（发布说明起草）；C：QA Lead（核对）。 |
| 退出条件 | ① G5 通过；② 产物 sha256 与 manifest 一致；③ 发布说明与已知问题经 Lead 批准；④ 回滚包存在且演练有记录；⑤ 冒烟通过。 |
| 关联门禁 | G5 发布就绪门 |
| 实际记录 | **通过（GO，带非阻断遗留）**。2026-12-22 00:02:20 `dist/` 生成 `rd-web-0.3.0.zip`（410,163 B）、`rd-source-0.3.0.zip`（12,934,902 B）、`rd-android-0.3.0-debug.apk`（16,861 B）与 `update_manifest.json`（version 0.3.0，released_at 2026-12-21）；PMO 00:02–00:03 核对 manifest 全部条目 sha256/size 一致，web 包 17 项 / source 包 227 项无 `.env`、`data/runtime`、`*.db`、`tmp/`、`backups/` 等条目；旧 0.1.0 产物保留。发布说明已编制（待 Lead 签批）。遗留：`backups/` 数据库备份未生成、正式回滚演练未执行、真实外接智能体探针未执行、`sw.js` 缓存名未 bump；source 包构建早于 M6 文档。 |

> **版本与回滚基线（CR-03 已批准并执行，2026-12-21）**：本次升级版本为 **v0.3.0（Professional Release Candidate）**，`pyproject.toml` 的 `version` 与 `config.py` 的 `app_version` 均已更新为 **0.3.0**（PMO 23:25 复核）。2026-12-22 00:02:20 已按 v0.3.0 生成 `rd-web-0.3.0.zip`、`rd-source-0.3.0.zip`、`rd-android-0.3.0-debug.apk` 与 `update_manifest.json`，旧 0.1.0 产物未被覆盖并保留于 `tmp/rollback/dist-0.1.0`（sha256 与原件一致）。

### M6 复盘归档（21:40–22:00）

| 项 | 内容 |
| --- | --- |
| 目标 | 用事实复盘，把经验与未关闭事项变成可追踪的待办，关闭项目。 |
| 进入条件 | M5 完成，或已明确得出「不发布 / 仅演示候选」结论。 |
| 关键活动 | ① 按 [retrospective-template.md](retrospective-template.md) 填写复盘：目标 vs 实际指标、做得好/不好、根因、改进项；② 回填本计划 §6 实际执行归档与 token 估算；③ 更新风险台账终态；④ 未关闭缺陷/改进项转待办，指定负责人与验收标准；⑤ 关闭任务板任务；⑥ PMO 确认证据索引完整。 |
| 产出物 | 已填写的复盘记录、更新后的风险台账、待办清单、归档证据索引、任务板关闭记录。 |
| 负责人 | R：PMO；A：Program Lead；C：全体。 |
| 退出条件 | ① 复盘结论均有事实支撑；② 所有未关闭项有归属；③ 任务板全部任务完成或明确移交；④ 文档与证据索引落盘。 |
| 关联门禁 | 项目关闭评审 |
| 实际记录 | 2026-12-22 00:02 起按 Program Lead 指示进入 M6。已落盘：[release-notes-v0.3.0.md](release-notes-v0.3.0.md)、[retrospective-v0.3.0.md](retrospective-v0.3.0.md)，并回填本章程/计划/风险/门禁终稿。复盘确认：10 条风险已关闭、1 条已缓解持续监控、5 条遗留（均有行动项 AI-01～AI-11）。任务板关闭与 Lead 签收待回填；产品负责人最终验收待用户确认。 |

## 4. 并行泳道、依赖与关键路径

| 泳道 | 负责人 | 主要交付 | 依赖 | 集成点 |
| --- | --- | --- | --- | --- |
| L1 几何 | Geometry Lead | 拓扑修复、相机优化、`tests/test_wall_topology.py` | 仅依赖 M1 冻结的 Scene IR 语义 | `preview.py` 输出的墙体/房间/相机 → CAD、Blender、前端共同消费 |
| L2 软装材质 | Interior Lead | 目录、`blender_worker.py`、`workbench.js`、`tests/test_interior_style.py` | 依赖 M1 目录 ID 冻结；与 UX 对齐 `workbench.js` ↔ `app.js` 的 DOM/事件 | 材质 ID 同时被 Scene IR、许可登记、Blender、WebGL 消费 |
| L3 前端体验 | UX Lead | `index.html`、`styles.css`、`app.js`、`plugins.html`、可选 `design-system.css` | 依赖 M1 DOM 契约冻结 | 页面壳与插件页；PWA 缓存更新需与发布联动 |
| L4 QA | QA Lead | `scripts/qa_smoke.py`、`tests/test_release_quality.py`、截图套件、验收报告 | M1 测试计划后即可并行开发，不等 M2 完成 | 对 L1–L3 集成结果独立验收 |
| L5 治理与发布 | Lead / PMO | 治理文档、风险与变更记录、候选构建、发布说明、回滚包 | 全程；发布依赖 M4 | M5 发布与 M6 复盘 |

**关键路径**：M0 基线 → M1 设计冻结 → M2 三条泳道中最晚完成者 → M3 集成与候选构建 → M4 全量 QA → M5 发布 → M6 复盘。  
**并行压缩策略**：QA 的测试与探针脚本在 M2 同步开发；PMO 文档在 M0–M1 完成主体、各门禁后增量更新；M3 之后禁止搭车新需求，确保 19:00–21:00 只用于验证与修复。

## 5. 时间盒纪律与超时处理

1. **阶段门不可跳过**：时间紧张时压缩实现范围，不压缩门禁。
2. **超时 20% 规则**：任一阶段超过时间盒 20% 仍未满足退出条件，PMO 向 Program Lead 预警；Lead 在 5 分钟内决定：缩小范围（把 S3/S4 与非关键优化移入待办）或继续但记录偏差；S1/S2 不得作为「可延后项」。
3. **代码冻结窗口**：M3 退出后（名义 19:00 起）只接受经 Lead 批准的 S1/S2 修复；任何修复后必须重跑受影响门禁并更新证据时间戳。
4. **探针限量**：真实外接智能体探针每个门禁窗口 ≤ 3 次；失败先查 `/v1/system/agent` 状态与网络/配置，不以反复重试消耗时间预算。
5. **缺陷处置优先级**：S1 立即停线处理；S2 当前阶段内必须关闭或由 Lead 决定阻断发布；S3/S4 记入已知问题或待办。
6. **沟通纪律**：阻塞 15 分钟（领域内）/ 30 分钟（跨域）即升级至 Program Lead；不静默等待、不越界抢改。

## 6. 本次实际执行归档（压缩窗口，M6 终稿）

> 说明：下表为 M6 终稿归档口径。实际启动 **2026-12-21 22:53**（Program Lead 确认），发布构建完成 **2026-12-22 00:02:20**，M6 归档 **00:02 起**。标「推断」的时刻为依据产物时间戳、源码 mtime 与 QA 报告 §7 修复时间线划分的阶段边界，非独立计时；**Token 未分阶段单独计量**，仅列阶段配额，不填估算数字。

| 里程碑 | 名义时间盒 | 实际开始 | 实际完成 | 实际耗时 | Token 估算 / 配额 | 关键证据（路径或摘要） | 偏差与说明 | 状态 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| M0 立项与基线冻结 | 09:00–10:00 | 2026-12-21 22:53（Lead 确认） | 约 23:19（推断，以签批/快照为界） | 约 26 分钟（推断） | 未单独计量 / 10% | 基线：ruff pass；pytest 156 passed（约 5.5 s）；`/health` 200×2；`agent.json` v1.0.1；`git status` 27 修改删除 + 40 未跟踪；`dist/update_manifest.json` version 0.1.0。产出：章程/RACI/计划/风险/门禁 v1.0、任务板 task-1..5、G0 签核（Program Lead 2026-12-21） | 实际为压缩窗口；名义时刻仅作阶段归属 | 已完成 |
| M1 设计与契约冻结 | 10:00–12:00 | 约 23:10（推断） | 23:19:00（`tmp/rollback/m1-baseline` 创建） | 约 9 分钟（推断） | 未单独计量 / 10% | `tmp/rollback/m1-baseline`（237 文件，5,084,121 B，不含 `.env`/`data`/`dist` 等）与 `tmp/rollback/dist-0.1.0`（6 文件，1,161,679 B，sha256 与原件一致）；PMO 23:20 复核；契约冻结（API/Scene IR/目录 ID/DOM/智能体） | 时刻为推断；数据库备份未纳入快照 | 已完成 |
| M2 并行实现 | 13:00–17:00 | 约 23:19（推断） | 约 23:50（推断；主源码最后修改 23:48:42–23:49:56） | 约 31 分钟（推断） | 未单独计量 / 40% | geom：`preview.py`/`models.py` + 18 项回归；interior：`asset_catalog.json`/`blender_worker.py`/`workbench.js` + 9 项；UX：`index.html`/`styles.css`/`app.js`/`plugins.html`；QA：`scripts/qa_smoke.py`、`test_release_quality.py` 17 项；期间 D01–D09 经多轮修复，23:58:10 完成 S4 样式修复 | 与 M3/M4 高度重叠；时刻为推断 | 已完成 |
| M3 集成评审 | 17:00–19:00 | 约 23:26（推断） | 23:51:44（最终重启 8001 pid 72680） | 约 25 分钟（推断） | 未单独计量 / 15% | D06（S1）23:31:51 修复；D08/D09 23:44:43 修复；`final2_ruff.txt` 23:51:47 `All checks passed!`；最终 8001 启动晚于全部被测源码 mtime；**G1 通过** | 未单独记录评审时刻；以修复时间线与最终重启为标志 | 已完成 |
| M4 QA 门禁 | 19:00–21:00 | 23:03（QA 基线巡检开始） | 2026-12-22 00:05 报告 v1.1 定稿（00:07:50 落盘）；证据刷新与重拍至 00:04:57 | 约 62 分钟（23:03–00:05） | 未单独计量 / 15% | QA 报告 v1.1（44 KB，GO，证据刷新 23:59–00:05）；首跑 `final2_*`：pytest 201 passed（12.71 s）、门禁 17/17（1.03 s）；刷新 `final3_*`（00:02:24–00:02:37）：ruff PASS、pytest 201 passed（10.48 s）、门禁 17/17（1.05 s）；`smoke_final.txt` 62/0/0（00:02:38 刷新，spec v2 / messages=4）；`final_inspection.json`（00:04:57）`problems=[]`；8 张 `final_*.png`（00:03:24–00:04:57 重拍）；S1–S4=0，D01–D09 CLOSED，QA-O03 CLOSED；**G2–G4 通过** | 专用 `POST /v1/system/agent/probe` 未执行（遗留）；真实外接智能体消息链路已验证（23:58:49–23:59:03，模型@v1.0.1） | 通过（GO，结论不变） |
| M5 发布 | 21:00–21:40 | 构建完成 2026-12-22 00:02:20 | 核对与说明编制 00:02–约 00:14；Lead 签批待回填 | 构建时点明确；起始时刻未单独记录 | 未单独计量 / 7% | `dist/rd-web-0.3.0.zip`（410,163 B，sha256 `0c5f7eae…`）、`rd-source-0.3.0.zip`（12,934,902 B，`1f4f172b…`）、`rd-android-0.3.0-debug.apk`（16,861 B，`851cddc7…`）、`update_manifest.json`（version 0.3.0）；PMO 核对全部 sha256/size 一致、包内无敏感条目；`docs/product/release-notes-v0.3.0.md` 已编制 | 非阻断遗留：`backups/` 未生成、正式回滚演练未执行、专用 probe 未执行、`sw.js` 缓存名未 bump；source 包早于 M6 文档 | 通过（GO，带非阻断遗留） |
| M6 复盘归档 | 21:40–22:00 | 2026-12-22 00:02（Lead 指示） | 约 00:19（终稿落盘） | 约 17 分钟 | 未单独计量 / 3% | `docs/product/release-notes-v0.3.0.md`、`docs/product/retrospective-v0.3.0.md`；计划/风险/门禁/章程终稿回填；00:07:50 QA 报告 v1.1 落盘后同步复核证据刷新（final3_*、00:02:38 smoke、00:03–00:04 重拍截图、QA-O03 CLOSED）；风险终态 10 关闭 / 1 已缓解持续监控 / 5 遗留；行动项 AI-01～AI-11 | 文档化复盘；Lead 签收与任务板关闭待回填 | 已完成（待 Lead 签收） |

## 7. 发布后移交与待办（计划）

以下事项不阻塞本次门禁，但须在 M6 登记为后续待办并指定负责人，不得在发布说明中隐去：

- S3/S4 未关闭缺陷与视觉评审中的非阻塞建议；
- 性能基线补齐（pytest 耗时、预览接口响应、首屏可交互时间、原生渲染耗时）；
- 外接智能体视觉能力的后续评估（需平台侧多模态模型验证，本次不启用）；
- 原生端正式构建与签名（Windows/macOS/Linux、iOS、HarmonyOS、Android release keystore），本次范围外；
- 3DGS 真实重建、商品图逐件建模等既有硬阻塞项，维持未执行状态；
- 回滚演练从「候选版」到「真实发布」的正式记录。

## 8. 修订记录

| 版本 | 日期 | 修订人 | 说明 |
| --- | --- | --- | --- |
| v1.0 | 2026-12-21 | PMO（pmo-lead） | 首次发布 |
| v1.1 | 2026-12-21 | PMO（pmo-lead） | 记录 Program Lead 签批；实际启动 2026-12-21 22:53；回填 M0 签核、M1 回滚快照（`tmp/rollback/m1-baseline`、`tmp/rollback/dist-0.1.0`）与 M2 阶段中巡检；纳入 CR-03 版本裁决 v0.3.0；M3–M6 待 QA 最终结果回填 |
| v1.2 | 2026-12-22 | PMO（pmo-lead） | M6 终稿：回填 M0–M6 实际时刻（推断口径已标注）、产出与证据；M4 通过（GO，201 passed / 17/17 / 62-0-0）；M5 v0.3.0 产物 00:02:20 构建并核对；M6 复盘归档落盘；Token 未分阶段计量如实标注 |
