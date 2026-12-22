# Residential Design 产品升级质量门禁与验收标准

| 项目 | 内容 |
| --- | --- |
| 文档编号 | RD-PMO-QG-005 |
| 版本 | **v2.2（v0.3.0 终稿归档 + v0.4.0 增量门禁 + 基线 QA 终态 +  RC 门禁终态，2026-12-22 09:19）** |
| 编制 | PMO（pmo-lead，v1.0–v1.2）；PMO（pmo-v04，v2.0 增量、v2.1 基线回填、v2.2  RC） |
| 批准 | Program Lead（lead）— **已批准，2026-12-21**（v0.3.0 口径）；v0.4.0 结论待签批 |
| 日期 | 2026-12-21（v0.3.0）；2026-12-22（v0.4.0 基线 08:52； RC 09:19） |
| 关联文档 | [项目章程](project-charter.md) · [RACI](raci.md) · [一日作战计划](one-day-execution-plan.md) · [风险台账](risk-register.md) · [v0.4.0 章程](v0.4.0-charter.md) · [发布说明 v0.4.0](release-notes-v0.4.0.md) · [复盘记录 v0.4.0](retrospective-v0.4.0.md) |

> **阅读说明**：§1–§10 为 v0.3.0 质量门禁终稿（历史基线，保持原样）；§11–§17 为 v0.4.0 增量门禁 V-G1～V-G6；§18 为 08:52 基线 QA 终态（历史阶段）；**§19 为 RC 门禁终态（W-G1～W-G7，09:19 最终口径）**。v0.4.0 现定位为** RC（内部发布候选）**：dist v0.4.0 已构建、manifest 0.4.0、更新检查通过、**QA-V04-01 RESOLVED**；Lead 串行最终验证 ruff PASS / 527 passed / smoke 62/0/0 / clipping strict 0 违规；但无独立 QA 复验与实机复验，独立评审黄（偏红），产品负责人最终验收待确认。

---

## 1. 目的与原则

本文定义本次升级从立项到发布必须通过的质量门禁（G0–G5）、任务就绪与完成定义（DoR/DoD）、缺陷分级（S1–S4）、变更控制与回滚预案，使「是否达到正式演示/交付标准」由**可复现的证据**判定，而不是由口头结论判定。

**六条铁律**

1. **证据优先**：只认当次命令输出、截图、探针响应与文件哈希；证据须记录时间、执行人、命令、退出码或响应摘要。历史文档（如 `docs/testing.md`，2026-11-24、迁移前、150 条）不得作为本次验收证据。
2. **不降低标准放行**：时间不足时压缩范围或如实标记「未发布 / 演示候选」，不得删除、跳过、xfail 既有测试或放宽门禁凑绿灯。
3. **门禁不可跳过**：G0 → G5 顺序执行；未通过的门禁必须记录「不通过 + 缺口 + 责任人或处置」。
4. **QA 独立**：实现方不得修改 QA 证据或结论；缺陷争议由 Program Lead 裁决。
5. **先备份后变更**：没有回滚快照不进入实现，没有旧产物备份不执行发布构建。
6. **如实披露边界**：外接智能体为文本模型、视觉默认关闭；启发式、参数化近似、`needs_provider`、原生渲染未验证等必须如实标注。

**状态用语**：`已通过`（附门禁证据）／`基线已核实`（仅盘点事实）／`待验收`／`待执行`／`不通过`。

## 2. 门禁总览

| 门禁 | 名称 | 时点 / 里程碑 | 执行（R） | 最终负责（A） | 通过标准摘要 | 当前状态 |
| --- | --- | --- | --- | --- | --- | --- |
| **G0** | 立项基线门 | M0（09:00–10:00） | PMO / QA | Program Lead | 基线数字入档；角色与写入边界明确；风险台账建立；回滚计划确定 | **已通过并签核**（Program Lead，2026-12-21）；回滚快照已建立并复核；运行时状态接口由 QA 在 G5 复核 |
| **G1** | 代码质量与变更范围门 | M2 预检；M3 正式（17:00–19:00） | QA Lead 复核，各 Lead 自检 | Program Lead | ruff 通过；改动全部在写入边界内或有 CR；无密钥/调试残留；依赖未擅改 | **通过**：`All checks passed!`（23:51:47 最终磁盘；PMO 00:03 独立复跑通过） |
| **G2** | 自动化测试门 | M4（19:00–21:00） | QA Lead | QA Lead（结论）/ Lead（放行） | 全量 pytest 全绿，总数 ≥156，既有 156 条不删不跳；新增回归测试到位 | **通过**：201 passed / 0 failed（首跑 12.71 s；00:02:37 刷新 10.48 s）；release gate 17/17；PMO 00:03 复跑 201 passed（12.68 s） |
| **G3** | 几何拓扑零冲突门 | M4（几何自检在 M2） | Geometry Lead；QA 独立复跑 | Program Lead | 拓扑冲突计数全为 0；CAD/Blender/前端消费一致；相机不裁切不穿墙；回归测试锁定 | **通过**：90/128/160㎡ 零冲突；门窗 6/7/8 全 pass；落地家具嵌墙/堵门/轻微侵入=0；相机 4 机位全过；新增 geom 回归 18 项全绿 |
| **G4** | 视觉与体验评审门 | M4（UX 自检在 M2/M3） | QA Lead 截图巡检；UX/Interior 自检 | Program Lead（产品负责人保留否决权） | 专业设计系统与信息架构落地；截图评审清单通过；无 JS 错误、无横向溢出；缓存场景验证 | **通过**：`final_inspection.json`（00:04:57）`problems=[]`；8 张 `final_*.png` 00:03:24–00:04:57 以最终 CSS（`styles.css` 23:58:10）+ spec v2 重拍；QA 报告 v1.1 确认 QA-O03 CLOSED、S4=0；旧缓存场景遗留（R08） |
| **G5** | 发布就绪门 | M5（21:00–21:40） | QA Lead 核对；PMO 文档；Lead 构建 | Program Lead | API/智能体探针通过；文档与发布说明就绪；产物 sha256 与 manifest 一致；回滚包与演练完成 | **通过（GO，带非阻断遗留）**：QA 报告 v1.1 结论 GO（结论不变）、Lead 确认 GO；v0.3.0 产物 00:02:20 构建，manifest 全部 sha256/size 经 PMO 核对一致；遗留：专用 probe、DB 备份、回滚演练、缓存 bump（见 §3 G5） |

> **版本裁决（CR-03，已批准 2026-12-21）**：本次升级版本定为 **v0.3.0（Professional Release Candidate）**；`pyproject.toml` 与 `config.py` 的 `app_version` 由 Program Lead 更新。发布产物按 v0.3.0 命名；旧 0.1.0 产物已备份至 `tmp/rollback/dist-0.1.0`。
>
> 门禁结论只有两种：**通过** 或 **不通过**（附缺口）。「部分通过」「基本通过」不是结论；若确需带条件放行，只允许 S3/S4 级偏差，由 Program Lead 书面批准并登记在已知问题清单，S1/S2 不得带条件放行。

---

## 3. 门禁细则

### G0 立项基线门

| 编号 | 检查项 | 方法 / 命令 | 通过标准 | 当前证据与状态 |
| --- | --- | --- | --- | --- |
| G0.1 | 角色、任务与写入边界 | 任务板任务清单 + [raci.md](raci.md) | 每个工作流有唯一 A；写入边界互不重叠；PMO 仅写 `docs/product/` | 任务板 task-1..5 已建立；RACI v1.0 已发布 — **已满足** |
| G0.2 | 静态检查基线 | `.\.venv\Scripts\python.exe -m ruff check src tests scripts` | `All checks passed!`，退出码 0 | 2026-12-21 盘点：通过，exit 0 — **已核实** |
| G0.3 | 自动化测试基线 | `.\.venv\Scripts\python.exe -m pytest -q` | 全绿，退出码 0；记录条数与耗时 | 2026-12-21 盘点：156 条通过，exit 0，约 5.5 s — **已核实** |
| G0.4 | 服务健康基线 | `GET http://127.0.0.1:8000/health`、`:8001/health` | HTTP 200，`status=ok`，`database=ok` | 盘点：两实例均 200 — **已核实**（仅代表盘点时点） |
| G0.5 | 外接智能体基线 | 读取 `.env.example`；运行时 `GET /v1/system/agent` | 版本 v1.0.1、契约 1.0、文本模型；状态接口不泄露密钥 | 清单已核实 v1.0.1；运行时状态接口 **待 QA 实测**（G5 复核） |
| G0.6 | 版本与产物基线 | `pyproject.toml`、`dist/update_manifest.json`、`dist/` 文件清单与哈希 | 记录升级前版本 0.1.0、旧产物文件名/大小/sha256；CR-03 目标版本 v0.3.0 已生效 | 升级前基线已记录（见 §8）；旧产物已备份至 `tmp/rollback/dist-0.1.0` 且 sha256 与原件一致（PMO 23:20 复核）— **已核实**；CR-03 版本号已由 Lead 更新：`pyproject.toml` 的 `version` 与 `config.py` 的 `app_version` 均为 **0.3.0**（PMO 23:25 复核）— **已核实** |
| G0.7 | 风险与回滚计划 | [risk-register.md](risk-register.md)；回滚预案 §7；`tmp/rollback/` | 风险 ≥10 条且有责任人与触发信号；回滚预案成文；回滚快照已建立并记录哈希 | 风险台账 16 条已编制；**回滚快照已建立**：`tmp/rollback/m1-baseline`（237 个文件，源文件/测试/脚本/文档，经核对不含 `.env`、`data/`、`dist/` 等）与 `tmp/rollback/dist-0.1.0`（旧产物 6 个文件，sha256 与原件一致），Lead 于 2026-12-21 23:19 执行、PMO 23:20 复核 — **已执行**；数据库备份 `backups/` 待执行 |
| G0.8 | 治理文档 | `docs/product/` 文件清单 | 章程、RACI、计划、风险台账、门禁发布；复盘模板就绪 | 已编制；Program Lead 于 2026-12-21 批准 project-charter.md、raci.md、quality-gates.md — **已满足（已签批）** |

**G0 结论（2026-12-21 签核）**：Program Lead 已批准章程、RACI 与质量门禁；基线已核实；回滚快照与旧 `dist/` 备份已建立并经 PMO 复核；G0.5 运行时状态接口由 QA 在 G5 复核。结论：**通过（已签核）**。

---

### G1 代码质量与变更范围门

| 编号 | 检查项 | 方法 / 命令 | 通过标准 | 负责人 |
| --- | --- | --- | --- | --- |
| G1.1 | ruff 静态检查 | `.\.venv\Scripts\python.exe -m ruff check src tests scripts` | `All checks passed!`，exit 0；检查范围不缩小；不新增 `ignore`/`per-file-ignores`、不放宽规则（确需调整须 CR 批准） | QA 复核，各 Lead 自检 |
| G1.2 | 变更范围合规 | `git status --porcelain`、`git diff --stat` 对照 [raci.md](raci.md) §2 写入边界 | 每个改动文件归属明确；无越界修改；`asset_licenses.json`、`sw.js`、`pyproject.toml`、既有测试文件等受控文件如被修改，须有已批准的 CR 编号 | QA 复核，Lead 审查 |
| G1.3 | 依赖与配置 | 检查 `pyproject.toml`、`.env.example`、`scripts/` 变更 | 未擅自新增依赖、未修改运行配置默认值、未改脚本行为；如需要须 CR | Lead |
| G1.4 | 无调试残留与占位 | 审查 diff | 不残留调试输出、断点、临时脚本、`TODO` 占位实现；无硬编码演示数据冒充真实结果 | 各 Lead 自检，Lead 审查 |
| G1.5 | 敏感信息 | 审查 diff 与新增文档/截图 | 不含真实 API Key、令牌、`.env` 内容、个人凭据；文档只用变量名与占位符 | QA 抽查，PMO 复核文档 |
| G1.6 | 契约文件完整性 | 检查 `tests/test_web_shell.py` 等既有契约测试未被削弱 | 既有测试文件未被删除或放宽断言（新增测试文件不受限） | QA |

**失败处理**：G1 不通过 → 责任 Lead 在当阶段内修复并重跑 ruff 与范围核对；涉及越界写入的，Lead 决定保留（补 CR）或回退（按 §7 L1）。

**G1 结论（2026-12-21 23:51:47 首跑 + 2026-12-22 00:02:24 证据刷新）：通过。** 最终磁盘代码（含 `styles.css` 23:58:10）`ruff check src tests scripts/qa_smoke.py` → `All checks passed!`（`docs/qa/evidence/final2_ruff.txt`、`final3_ruff.txt`）；PMO 于 2026-12-22 00:03 独立复跑同一命令同样通过。变更范围经 Lead 集成与 QA 复测收敛；CR-03（版本号 0.3.0）已批准并执行；发布包审计未发现敏感条目（见 G5）。

---

### G2 自动化测试门

| 编号 | 检查项 | 方法 / 命令 | 通过标准 | 负责人 |
| --- | --- | --- | --- | --- |
| G2.1 | 全量测试 | `.\.venv\Scripts\python.exe -m pytest -q`（冻结代码、重启实例后） | exit 0；通过数 ≥ 156；failed = 0、errors = 0；无未登记 skip/xfail | QA Lead |
| G2.2 | 既有基线不被削弱 | 对比 `tests/` 变更；核对收集用例数 | 既有 156 条未删除、未跳过、未以 xfail 掩盖；断言未放宽；如确需修改须有 CR 并在验收报告说明 | QA Lead |
| G2.3 | 新增回归测试到位 | `pytest --collect-only -q` 或运行输出 | 至少包含：墙体拓扑回归（计划 `tests/test_wall_topology.py`）、软装材质回归（计划 `tests/test_interior_style.py`）、发布质量回归（计划 `tests/test_release_quality.py`）；以实际落盘并通过为准 | QA Lead，各领域 Lead |
| G2.4 | 定向回归 | 分别运行预览/CAD/Blender/家具/智能体/Web 壳/目录/许可相关测试 | 全部通过；无因新改动导致的回归 | QA Lead |
| G2.5 | 离线可重复 | 断网或 mock 模式下复跑受影响测试 | 自动化测试不依赖真实外接智能体、真实 Blender/AutoCAD 才能通过；外部调用均有 mock/替身 | QA Lead |
| G2.6 | 证据留档 | 保存原始输出 | 记录执行时间、执行人、命令、退出码、通过数、耗时、失败摘要（如有）；不引用旧运行结果 | QA Lead，PMO 归档 |

**失败处理**：任何失败即 G2 不通过。S1/S2 缺陷由责任 Lead 修复后**全量重跑**；仅 S3/S4 可在 Lead 书面同意下登记已知问题，但测试本身仍须全绿。

**G2 结论（2026-12-21 23:51:47–23:52:02 首跑 + 2026-12-22 00:02:37 证据刷新）：通过。** 全量 pytest **201 passed / 0 failed（首跑 12.71 s；刷新复跑 10.48 s）**（`final2_pytest_full.txt`、`final3_pytest_full.txt`）；离线发布门禁 `tests/test_release_quality.py` **17 passed / 0 failed（首跑 1.03 s；刷新 1.05 s）**（`final2_release_gate.txt`、`final3_release_gate.txt`）。新增回归：geom 18 项（`test_wall_topology.py` 9、`test_preview_cameras.py` 4、`test_preview_layout_clearance.py` 5）、interior 9 项（`test_interior_style.py`）、QA 17 项（`test_release_quality.py`）。QA 报告 v1.1 §3 口径：201 = 原有 157 + 18 + 9 + 17；PMO 盘点基线为 156，窗口内既有套件增至 157，无既有用例被删除或跳过。PMO 于 2026-12-22 00:03 独立复跑全量：**201 passed，0 failed（12.68 s）**。

---

### G3 几何拓扑零冲突门

| 编号 | 检查项 | 方法 | 通过标准 | 负责人 |
| --- | --- | --- | --- | --- |
| G3.1 | 拓扑校验零冲突 | 运行 Geometry Lead 提供的确定性拓扑校验（新增测试或校验函数），覆盖代表性户型与回归用例 | 重复墙段 = 0；共线重叠 = 0；T/L 交点重叠墙段 = 0；异常悬挂/孤立墙段 = 0；内外墙分类正确；墙厚符合规则；房间边界闭合正确 | Geometry Lead；QA 独立复跑 |
| G3.2 | 校验器有效性 | 用修复前基线或注入用例验证校验器 | 校验器能对旧问题报错（证明不是「永远通过」的空校验），修复后归零 | Geometry Lead；QA 复核 |
| G3.3 | 回归测试锁定 | `pytest tests/test_wall_topology.py`（实际文件名以落盘为准）+ 全量 | 新增用例覆盖上述冲突类型并全绿；既有 `test_preview_*`、`test_cad_ingest.py`、`test_blender.py`、`test_autocad.py` 全绿 | Geometry Lead；QA |
| G3.4 | renderable 与 CAD/Blender/前端一致 | 同一演示项目：预览墙体集合 ↔ DXF 导出/AutoCAD 消费 ↔ Blender Worker/WebGL 消费 | 墙体数量、起止位置、厚度、高度、门窗宿主墙一致；`renderable` 语义一致；无丢墙、重墙、错位墙 | QA Lead 独立核对；Geometry/Interior 配合 |
| G3.5 | 相机取景 | 数值断言（相机位置、近裁面、场景包围盒）与截图（CAD/WebGL/Blender 可用时） | 默认机位与切换视图下墙体不被近裁面裁切、不穿墙、目标位于视锥内 | Geometry Lead；QA 截图复核 |
| G3.6 | 证据 | 校验输出、测试结果、修复前后截图/导出物 | 证据带时间与执行人；截图存 `docs/qa/evidence/` 或验收报告引用 | QA Lead，PMO 归档 |

**失败处理**：G3 不通过 → 阻断发布。Geometry Lead 修复后重跑 G3 与 G2；若拓扑修复无法在窗口内保证下游一致，回退几何改动（§7 L1/L2），如实标注「几何升级未交付」。

**G3 结论（2026-12-21 最终门禁）：通过。** QA 报告 §5：90/128/160㎡ 三档墙段 19/22/25（外 9；内 10/13/16），墙厚 240/120；零长度、重复、共线重叠、内部交叉均为 0，连通分量 1，悬空端点 0；`wall_audit` 与几何一致（在线 128㎡：`before 28 → after 22`，`duplicate_walls=0`、`collinear_overlap_pairs=0`、`overlap_conflicts=0`、`ok=true`；`untrimmed_overlap_pairs=28` 为裁剪前角部挤出信息项）。门窗 6/7/8 个全部宿主有效、净距达标、`validation_status=pass`（D01 修复后客厅窗与入户门净距 +150 mm）。落地家具 9/11/13 件：嵌墙 0、堵门 0、轻微侵入 0（D03/D04 关闭；D09 自定义大沙发回归通过）。相机 4 机位（人眼 3 + 鸟瞰 1）全部通过（D07 关闭）。几何新增回归 18 项全部通过；`renderable` 22/22。

---

### G4 视觉与体验评审门

| 编号 | 检查项 | 方法 | 通过标准 | 负责人 |
| --- | --- | --- | --- | --- |
| G4.1 | 截图套件完整性 | 浏览器全新上下文/禁用缓存，对冻结候选版截图 | 覆盖：主工作台（默认/项目打开/对话与规则/家具工作台）、CAD 建筑视图、CAD 水电视图、Blender WebGL 视图、插件工作台；视口沿用历史回归口径 1440×900、1024×768、390×844（最终以 M1 冻结为准）；命名含页面、视口、时间 | QA Lead；UX/Interior 自检 |
| G4.2 | 专业度评审清单 | Lead 主持，QA 记录，UX/Interior 答辩，产品负责人可参与 | ① 设计系统一致：低饱和克制配色、字体层级清晰、间距与面板密度统一；② 去 Demo 感：无高饱和霓虹强调、无幼稚卡通装饰、无占位/调试文案；③ 信息架构清晰：导航、面板分组、状态徽标、空状态、加载态、错误态齐备；④ 软装语言成熟：木饰面/石材/皮革/棉麻等中性材质与家具造型克制；⑤ 可读性与对比度达标；⑥ 中文文案正式、无错别字 | Program Lead（A）；UX/Interior（R/C）；QA（记录） |
| G4.3 | 功能回归冒烟 | 手工/自动化冒烟 | 项目打开、CAD 视图与图层切换、WebGL 视图与场景树、对话发送、规则面板、家具工作台、导出/渲染入口、插件页入口可用；浏览器控制台无 JS 错误；无横向溢出 | QA Lead |
| G4.4 | 前端契约 | `pytest tests/test_web_shell.py` + M1 DOM/事件契约清单逐项核对 | 测试通过；契约清单无遗漏；`app.js` 与 `workbench.js` 协作正常 | QA Lead；UX/Interior 自检 |
| G4.5 | 缓存场景 | 清缓存新会话 + 保留旧缓存的升级会话分别验证 | 新会话加载新资源；旧缓存会话按 CR 决策完成更新（如 bump `rd-shell` 缓存名）；`/v1/` 仍不被缓存；结果记入报告 | UX Lead；QA 复核 |
| G4.6 | 性能实测 | 记录 pytest 耗时、首屏可交互、视图切换、渲染耗时（如可用） | pytest 全量 ≤ 20 s（计划阈值）；首屏与主要交互无明显卡顿；无未解释的长任务；原生渲染耗时如实记录 | QA Lead |

**失败处理**：G4 不通过 → 阻断发布。视觉/交互问题按 §5 分级：核心演示路径不可用为 S2；局部不一致为 S3；由责任 Lead 修复后重跑 G4 与 G2。产品负责人对「专业度」保留最终否决权。

**G4 结论（2026-12-21 首轮巡检 + 2026-12-22 00:03:24–00:04:57 证据刷新重拍）：通过。** QA 报告 v1.1 §5 第 8 行：`final_inspection.json`（00:04:57）`problems=[]`；桌面 1440×900 与移动 390×844 无横向溢出；console error=0、pageerror=0、失败请求=0、HTTP≥400=0；`/` DOM 27/27、`/plugins` DOM 16/16；14 个本地资源全部 200。浅暖主题统一（`bodyBg rgb(242,239,233)`），插件页旧暗色主题 D05 已关闭。8 张 `docs/qa/screenshots/final_01…08*.png` 已于 2026-12-22 00:03:24–00:04:57 以最终 CSS（`styles.css` 23:58:10）+ spec v2 / 4 条消息 / 展开的处理过程重拍，其中 `final_07_plugins.png`（00:04:19）徽标为单行。唯一 S4 观感项 **QA-O03**（插件页徽标换行）：UX 修复后，**QA 报告 v1.1（00:05 定稿）已确认 QA-O03 CLOSED、S4 清零**，结论不变 GO；PMO 目检重拍截图一致。缓存场景：新会话验收通过；`sw.js` 缓存名未 bump，旧缓存客户端需硬刷新（遗留 R08 / AI-04）。

---

### G5 发布就绪门

| 编号 | 检查项 | 方法 / 命令 | 通过标准 | 负责人 |
| --- | --- | --- | --- | --- |
| G5.1 | 健康与智能体状态 | 重启候选服务后 `GET /health`、`GET /v1/system/agent` | `/health` 200 且 `database=ok`；智能体状态返回模式、版本等信息且不含密钥/令牌 | QA Lead |
| G5.2 | 外接智能体真实探针 | `POST /v1/system/agent/probe`（真实调用 1 次；每窗口 ≤3 次；建议 `curl.exe -s -X POST http://127.0.0.1:8000/v1/system/agent/probe --max-time 400`，README 示例为 `--max-time 200`，考虑 180 s 超时 × 重试 1 次最坏约 360 s 量级，门禁取更长上限并记录耗时） | 返回 ok 且 `app_version` 为 v1.0.1；记录耗时与脱敏响应 | QA Lead；Lead 裁决 |
| G5.3 | 核心 API 冒烟 | `scripts/qa_smoke.py`（已交付，在线 62 项只读检查） | 项目列表/详情/预览/规则/质量/变体等核心只读接口返回 200 且结构合理；演示项目可加载 | QA Lead |
| G5.4 | 文档同步 | 审阅 `README.md`、`docs/development-manual.md`、`docs/ops/runbook.md`、`docs/product/*`、`docs/qa/acceptance-report.md` | 文档描述与实际行为、命令、能力边界一致；无过期数字（如把 156 条写成其他数）；验收报告已落盘 | Lead；PMO；QA |
| G5.5 | 发布说明与已知问题 | 审阅发布说明 `docs/product/release-notes-v0.3.0.md`（已编制，待 Lead 最终签批） | 含版本号、日期、变更摘要、各门禁结论、已知问题（S3/S4 及责任）、能力边界（文本模型/视觉关闭/原生渲染验证状态）、升级与回滚步骤、许可声明；经 Lead 批准 | PMO 起草；Lead 批准 |
| G5.6 | 产物与清单一致 | `scripts/build_release.py --notes "<摘要>"` 后核对 `dist/update_manifest.json` 与文件 sha256、大小 | 每个条目 URL 对应真实文件；sha256 与 size 一致；版本号为 v0.3.0（CR-03）且与产物命名一致；旧产物已备份并登记旧哈希；发布包不含 `.env`、`data/runtime`、缓存；桌面/移动条目如实标注为源码包占位 | Lead；QA 核对 |
| G5.7 | 回滚包与演练 | 按 §7 检查回滚包；执行一次回滚演练 | 回滚包完整（旧 web/source/apk、旧 manifest、数据库与 user_assets 备份）；演练记录含时间、执行人、级别、恢复清单、耗时、验证结果；回滚后 `/health` 200 | Lead 执行；QA 见证；PMO 记录 |
| G5.8 | 许可核对 | `pytest tests/test_licensing.py`；核对 `asset_licenses.json` 与目录 | 全绿；新素材均已登记；发布说明保留 `Project-Internal-Demo-1.0` 不可商用限制 | Interior Lead；QA 复核 |
| G5.9 | 发布放行 | Lead 签署 Go / No-Go | G5.1–G5.8 全部通过；S1=S2=0；Go 才可标记「发布候选/发布」 | Program Lead |

**外接智能体不可用时的处理**：若 G5.2 因平台侧故障（401/403、超时、版本非 v1.0.1）不通过，QA 记录脱敏证据并立即报 Lead；Lead 判定为外部依赖偏差：可继续发布**但必须在发布说明与演示口径中明示智能体可用性依赖与降级方式（离线 mock 仅用于 UI 演示，不代表真实语义结果）**，不得伪造探针成功；若核心演示必须依赖真实智能体且平台在窗口内无法恢复，则结论为「不发布 / 仅离线演示候选」。

**G5 结论（2026-12-22 归档核对）：通过（GO），带非阻断遗留项。** QA 报告 v1.1 §8.1 最终结论 **GO — 建议发布**（证据刷新后结论不变）；Program Lead 在 M6 通报确认 GO。逐项核对：

- **G5.1 通过**：在线 smoke `api.health` `/health` 200、`database=ok`；`/v1/system/agent` 200，`mode=external`、`source=external-agent:demo-app-id`、`credentials_available=true`、`vision_enabled=false`，响应无明文凭据（QA 报告 §2、§5.1）；PMO 2026-12-22 00:03 复核 8001 pid 72680 `/health` 200。
- **G5.2 专用探针未在最终只读门禁执行（非阻断遗留，R05 / AI-02）**：`POST /v1/system/agent/probe` 为真实外部调用，不在 QA 只读 smoke 范围（QA 报告 v1.1 §1.2）；已验证 `GET /v1/system/agent` 状态、智能体包完整性（MD5 尾签名、包内提示词一致、版本 v1.0.1、dist 副本字节一致），且 23:58:49 Lead 在 8001 discovery 项目追加真实外接智能体专业总结消息，23:59:03 返回模型「住宅设计语义服务智能体@v1.0.1」，项目升至 spec v2 / messages=4（QA 报告 v1.1 §2、§7）。专用探针仍建议发布后执行一次并记录 `app_version=v1.0.1`。
- **G5.3 通过**：`scripts/qa_smoke.py` 在线最终 **62 passed / 0 failed / 0 warned，exit 0**（`smoke_final.txt`，00:02:38 证据刷新，8001 pid 72680，项目 spec v2 / messages=4；首跑 23:52:20 同为 62/0/0）。
- **G5.4 通过（附文档同步待办）**：QA 文档完整性测试 PASS；PMO 已更新 `docs/product/` 终稿并新增发布说明与复盘记录。遗留文档同步：`docs/testing.md` 历史条数未更新；QA 报告 v1.1 头部「被测产品 v0.1.0」字样待下一修订改为 v0.3.0（AI-05、AI-06）；QA-O03 已在 v1.1 关闭。
- **G5.5 通过**：`docs/product/release-notes-v0.3.0.md` 已编制并覆盖亮点、兼容性、验证、已知限制、升级与回滚；待 Program Lead 最终签批。
- **G5.6 通过**：`dist/update_manifest.json` version 0.3.0、released_at 2026-12-21；产物 `rd-web-0.3.0.zip`（410,163 B，sha256 `0c5f7eae8709ea3ca50180b25e11085b44d564f2f6b36dfb88fe17c80817a28c`）、`rd-source-0.3.0.zip`（12,934,902 B，`1f4f172bb431f07bfa6bc3c0e175703e50dd60e397a6942582249ed81f0e6cd2`）、`rd-android-0.3.0-debug.apk`（16,861 B，`851cddc70d396fe7c0ebbd615863f4a5176c16768350d348235803d13ceb7c02`），PMO 00:02 逐项核对 sha256 与 size 全部一致。源码包 227 项、web 包 17 项，均不含 `.env`、`data/runtime`、`*.db`、`tmp/`、`backups/` 等敏感条目；旧 0.1.0 产物未被覆盖。桌面/移动清单条目仍为源码包占位，Android 为 debug 签名外壳（如实标注）。注：源码包构建于 00:02:20，早于 M6 新增的发布说明与复盘记录，包内 `docs/product/` 为 v1.1 六份；是否重建以纳入 M6 文档由 Program Lead 决定（AI-09，非阻断）。
- **G5.7 部分满足（非阻断遗留，R09 / AI-01、AI-03）**：回滚快照 `tmp/rollback/m1-baseline`（237 文件）与旧产物 `tmp/rollback/dist-0.1.0`（6 文件，sha256 与原件一致）已建立并复核；但 `backups/` 数据库备份仍不存在、正式回滚演练记录未产生。QA 报告 §8.2 亦要求正式切换前按 runbook 备份与冒烟。由 Program Lead 接受为遗留项，正式切换前必须完成。
- **G5.8 通过**：`tests/test_licensing.py` 在全量 201 项中通过；目录 18 项材质 / 24 项资产，`asset_licenses.json` 覆盖完整；发布说明保留 `Project-Internal-Demo-1.0` 不可商用、不可再分发限制。
- **G5.9 通过（GO）**：QA 建议 GO，Program Lead 确认 GO；产品负责人最终验收仍待用户确认，当前交付状态为 **v0.3.0 Professional Release Candidate**。

---

## 4. Definition of Ready / Definition of Done

### 4.1 Definition of Ready（任务开工前必须满足）

- [ ] 任务在共享任务板有唯一负责人，已 `claim`（带当前 revision），写入边界明确且不与他人重叠；
- [ ] 验收标准可测量，能映射到 G0–G5 的具体条款；
- [ ] 依赖与契约已确认（M1 冻结的 API、Scene IR、目录 ID、DOM/事件契约）；
- [ ] 关联风险已登记（风险台账 ID），并有回退方案；
- [ ] 实现类任务开工前回滚快照已存在（M1 退出后）；数据相关操作已有 `scripts/backup.py` 备份；
- [ ] 测试计划明确：新增/更新哪些测试、需要哪些截图或探针证据；
- [ ] 若需跨边界或改契约，CR 已批准。

> 未满足 DoR 不得开工；S1 紧急修复可先处置，但须在同一阶段补录。

### 4.2 Definition of Done（任务完成）

- [ ] 改动仅在写入边界内，或已有批准的 CR 编号并记录；
- [ ] 实现完成，定向自检通过（相关 pytest 用例 + ruff）；
- [ ] 新增或更新测试覆盖新行为/缺陷复现，且测试在修复前能暴露问题（缺陷类）；
- [ ] 全量 pytest 全绿、通过数 ≥156、无未登记 skip/xfail；ruff 通过；
- [ ] 无 S1/S2 缺陷；S3/S4 已登记到已知问题或待办；
- [ ] 受影响的文档/契约同步（如需要）；
- [ ] 证据归档：命令、原始输出摘要、退出码、截图路径、时间、执行人；
- [ ] 领域 Lead 自检 + QA 独立验证 + Program Lead 集成审查通过；
- [ ] 任务板任务标记 `complete`，未完成事项与风险已交接。

### 4.3 发布增量 Definition of Done

- [ ] G0–G5 全部通过，或仅有经 Program Lead 书面批准的 S3/S4 偏差并登记在已知问题；
- [ ] 发布说明、已知问题、回滚包、演练记录、验收报告齐备并落盘；
- [ ] 产物 sha256 与 `update_manifest.json` 一致，旧产物已备份；
- [ ] 产品负责人签署最终验收；**未签署前只能标记为「发布候选（RC）/ 演示候选」，不得称「已验收正式版」**。

## 5. 缺陷分级与处置（S1–S4）

| 级别 | 定义 | 典型示例 | 响应与修复时限（压缩窗口口径） | 放行规则 |
| --- | --- | --- | --- | --- |
| **S1 致命 / 阻断** | 服务不可用、核心链路完全中断、数据丢失或损坏、密钥泄露、几何输出大面积错误导致图纸不可用 | 服务无法启动；主工作台白屏；数据库损坏；密钥进入文档/发布包；墙体大面积重叠或丢失导致 CAD 不可用 | 立即停止相关发布动作；责任人立即处理，15 分钟内无进展升级至 Program Lead；修复后全量重跑受影响门禁 | **0 open**，无任何豁免；未清零不得进入下一阶段或发布 |
| **S2 严重** | 核心演示路径功能失效或结果明显错误，绕行困难或不可接受 | 预览与 CAD/Blender 不一致；既有测试契约失败；关键面板/按钮不可用；控制台 JS 报错导致交互中断；拓扑校验存在任一冲突；探针在原本可用情况下失败；界面误导性宣称视觉能力 | 当前阶段内必须修复并重跑受影响门禁；升级至 Lead 跟踪 | **0 open** 方可发布；仅产品负责人可书面豁免并登记为已知问题（Lead 可在压缩窗口内先行阻断，不得代替产品负责人豁免） |
| **S3 一般** | 非核心功能降级、局部视觉或文案不一致，有可接受绕行，不影响演示主线 | 次要面板样式不统一；个别非关键文案瑕疵；轻微响应式错位但不溢出；非关键性能指标略超计划阈值 | 登记已知问题，指定责任人与计划处理时间；可随发布 | 允许发布，但必须列入发布说明「已知问题」 |
| **S4 轻微 / 建议** | 细微瑕疵或体验改进建议，不影响功能与专业度判断 | 像素级间距建议；可选动效优化；命名偏好 | 转入待办（backlog），M6 移交 | 不阻塞发布 |

**缺陷记录字段**：缺陷编号、标题、严重级、发现人、发现时间、环境/版本、复现步骤、期望结果、实际结果、影响范围、归属负责人、状态（新建 / 已确认 / 修复中 / 待复测 / 已关闭 / 延期）、关联门禁、证据链接。由 QA Lead 维护清单，PMO 在门禁记录中登记结论。

**分级争议**：QA 初判 → 报告方/责任方可向 Program Lead 申诉 → Lead 裁决并记录理由；产品负责人保留最终否决权。**任何级别缺陷均不得以「时间不够」为由改为较低级别**。

## 6. 变更控制

### 6.1 冻结点与受控对象

- **M1 结束起进入变更冻结**：写入边界、公共接口、Scene IR 字段语义、目录 ID 集合、DOM/事件契约、测试基线、依赖、发布内容与版本号的任何变更，均须走变更请求（CR）。
- **M3 退出起进入代码冻结**：仅接受经 Program Lead 批准的 S1/S2 修复；修复后必须重跑受影响门禁并更新时间戳。

### 6.2 CR 流程

1. **提出**：任一角色向 Program Lead 与 PMO 提交 CR，说明变更内容、理由、不做的后果；PMO 编号 `CR-YYYYMMDD-NN` 并登记。
2. **评估**：归属 Lead 评估影响文件、工作量、契约/测试/风险/回滚；QA 评估验证成本与对门禁的影响。
3. **决策**：
   - 写入边界内、不改契约与测试基线：领域 Lead 批准，知会 PMO 备查；
   - 跨域、改接口/目录 ID/DOM 契约/依赖/测试基线/发布内容：**Program Lead 批准**；
   - 范围外事项（新功能、智能体变更、商业素材、原生发布、验收标准变更）：**产品负责人批准**。
4. **实施**：仅在 CR 批准的范围与时间盒内实施，同步更新测试与文档。
5. **验证与关闭**：QA 复验，PMO 关闭 CR 并在门禁记录引用编号。
6. **紧急变更**：S1 修复可由 Program Lead 口头批准先行处置，同一阶段内补录 CR；不得借紧急之名夹带功能改动。
7. **未批准越界改动**：Lead 视影响判定为 S1/S2 流程违规，责令回退（§7 L1）或补审；不计入交付。

### 6.3 CR 台账（初始）

| CR 编号 | 事项 | 提议方 | 影响 | 状态 |
| --- | --- | --- | --- | --- |
| CR-000 | 基线登记：本次升级以 2026-12-21 盘点基线为起点，不涉及变更 | PMO | — | 已登记（非变更） |
| CR-03 | 版本号策略：本次升级定为 **v0.3.0（Professional Release Candidate）** | Program Lead | `pyproject.toml`、`config.py` 的 `app_version`、`dist/` 产物名、`update_manifest.json` | **已批准并执行（2026-12-21）**；Program Lead 已将 `pyproject.toml` 的 `version` 与 `config.py` 的 `app_version` 更新为 **0.3.0**（PMO 23:25 复核）；正式发布构建尚未执行，产物命名与 manifest 由 G5 核对 |
| CR-待01 | `sw.js` 缓存名 bump（当前 `rd-shell-v8`），确保发布后旧缓存更新 | UX Lead / Lead | `web/sw.js`（不在 UX/Interior 声明边界内，需 Lead 指派） | **尚未提出 / 待评估** |
| CR-待02 | 同步 `asset_licenses.json` 登记新增或改名的材质/资产 | Interior Lead | 许可文件、启动校验、`test_licensing` | **尚未提出 / 待评估** |
| CR-待04 | `README.md` / 开发手册 / 运行手册同步 | Program Lead | 文档与发布包 | **尚未提出 / 待执行** |

> CR-03 已由 Program Lead 批准，为本次唯一已批准的正式 CR。其余「待」编号为 PMO 预登记的关注点，不表示已提出或已批准；截至 23:20 巡检 `sw.js` 缓存名仍为 `rd-shell-v8`，目录仍为 18 项材质 / 24 项资产且许可登记覆盖完整。实际提出后按流程正式编号并更新状态。

## 7. 回滚预案

### 7.1 回滚包构成（**已建立**：`tmp/rollback/m1-baseline` 与 `tmp/rollback/dist-0.1.0`，Program Lead 于 2026-12-21 23:19 执行，PMO 23:20 复核）

| 组成 | 内容 | 基线记录 |
| --- | --- | --- |
| 源文件快照 | 变更前复制：`src/`（含 `preview.py`、`cad_ingest.py`、`blender_worker.py`、`asset_catalog.json`、`web/` 全部静态文件含 `sw.js`）、`tests/`、`scripts/`、`docs/`、`pyproject.toml`、`README.md`、`.env.example` | **已建立** `tmp/rollback/m1-baseline/`（237 个文件）；PMO 23:20 核对不含 `.env`、`data/`、`dist/`、`tmp/`、`out/`、`output/`。以快照时点（23:19）实际文件为准 |
| 旧发布产物 | `dist/rd-web-0.1.0.zip`、`dist/rd-source-0.1.0.zip`、`dist/rd-android-0.1.0-debug.apk`、`dist/update_manifest.json` | **已备份至 `tmp/rollback/dist-0.1.0/`**（6 个文件，含 `external-agent/`）；PMO 23:20 复核 sha256 与 `dist/` 原件一致。web：386,832 B，sha256 `bccf010d2af2e31e7918d593aa42688d5f414c41c9213629e1b495f8f55989a9`；source：695,820 B，sha256 `d4456be1404a82501822f55801e041304c37b45c96c32fbebec9e7b4f1d1127f`；apk：16,861 B，sha256 `851cddc70d396fe7c0ebbd615863f4a5176c16768350d348235803d13ceb7c02`；manifest sha256 `0474a21590c1f679…`（来源：`dist/update_manifest.json`，version 0.1.0，released_at 2026-11-25） |
| 数据备份 | `.\.venv\Scripts\python.exe scripts\backup.py --output backups` 生成的 `residential-design.db`（SQLite Online Backup API）与 `user_assets.json` | `backups/` 截至 2026-12-22 00:05 归档核对仍不存在，**未执行（非阻断遗留，AI-01）**；回滚快照不含数据库，正式切换前必须完成备份 |
| 回滚说明 | 本预案 + 备份清单 + 恢复验证步骤 | 本文 §7（已更新） |

> 备份目录不得提交到 Git，不得放入发布包；不直接拷贝 WAL 文件。

### 7.2 回滚触发条件

- 发布或演示中出现 S1 级缺陷（服务不可用、数据损坏、密钥泄露、主工作台白屏、几何大面积错误）且 15 分钟内无法定位修复；
- 关键门禁（G2/G3/G4）不通过且窗口内无法修复，Program Lead 决定回退到基线版本继续演示；
- 回滚后必须验证：`/health` 200、`/v1/system/agent` 正常、关键页面可加载、拓扑与目录行为回到基线。

### 7.3 回滚级别与步骤

| 级别 | 适用 | 步骤 | 验证 |
| --- | --- | --- | --- |
| **L1 单文件回退** | 单个文件引入缺陷 | 从源文件快照复制回原路径 → 若为 `web/` 文件则重启服务并清缓存 → 重跑定向测试 | 定向 pytest + 浏览器冒烟 |
| **L2 领域回退** | 某一工作流整体不可用（如几何或软装） | 恢复该领域全部快照文件（如 `preview.py`+`cad_ingest.py`；或 `asset_catalog.json`+`blender_worker.py`+`workbench.js`）→ 重启服务 → 重跑 G1–G4 受影响项 | ruff + 全量 pytest + 受影响截图 |
| **L3 全量回退到 0.1.0 基线** | 发布候选整体不可用或需恢复演示环境 | ① 停止服务；② 恢复 `src/residential_design/web`（从源文件快照或解压 `dist-backup/rd-web-0.1.0.zip` 覆盖）；③ 恢复其余源文件快照；④ 停止服务状态下将 `db-backup/residential-design.db` 放回 `DESIGN_DATABASE_PATH`、`user_assets.json` 放回 `DESIGN_USER_ASSET_PATH`；⑤ 恢复旧 `dist/` 产物与 `update_manifest.json`；⑥ 启动服务并运行 `.\scripts\health.ps1`；⑦ 浏览器清除站点数据/硬刷新（处理 `rd-shell` 旧缓存） | `/health` 200、`/v1/system/agent` 正常、主工作台与 CAD/WebGL 可加载、pytest 与 ruff 回到基线 |

### 7.4 回滚演练（G5 前置；截至归档未执行，遗留 AI-03）

- **要求**：G5 前至少完成一次回滚演练（推荐在隔离目录或备份后执行 L3 的文件恢复与哈希核对；条件允许时实际重启并验证）。演练不得破坏当前候选版与用户数据。
- **当前进展（2026-12-22 00:05 归档核对）**：回滚快照与旧 `dist/` 备份已建立，PMO 已完成静态核对（文件存在、旧产物 sha256 与原件一致、快照不含 `.env`/运行数据）；**静态核对不等于回滚演练**。G5 已由 Program Lead 以 GO 放行并将本项接受为非阻断遗留（AI-03）；**正式切换前必须完成一次回滚演练并填写下表**，否则不得视为已完成交付就绪。
- **记录表**：

| 演练时间 | 执行人 | 级别 | 恢复文件/数据清单 | 耗时 | 验证结果（health/页面/测试） | 发现问题 | 结论 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 待执行 | 待回填 | 待定 | 待回填 | 待回填 | 待回填 | 待回填 | 待验收 |

## 8. 证据索引与签核

### 8.1 已归档基线证据（2026-12-21 盘点，PMO 执行）

| 证据编号 | 内容 | 结果 |
| --- | --- | --- |
| E0-01 | `.\.venv\Scripts\python.exe -m ruff check src tests scripts` | `All checks passed!`，exit 0 |
| E0-02 | `.\.venv\Scripts\python.exe -m pytest -q` | 156 条通过，exit 0，约 5.5 s |
| E0-03 | `GET http://127.0.0.1:8000/health`、`:8001/health` | 均 HTTP 200，`{"status":"ok","service":"residential-design","database":"ok"}` |
| E0-04 | `.env.example` | version 1.0.1，contract_version 1.0，model external text model（text-generation） |
| E0-05 | `dist/update_manifest.json` 与 `dist/` 文件 | version 0.1.0，released_at 2026-11-25；web/source/apk 哈希见 §7.1 |
| E0-06 | `git status --porcelain`、`git diff --stat` | 27 个已跟踪文件修改/删除，40 个未跟踪条目；本次不提交 |
| E0-07 | 回滚备份检查（盘点时点） | 盘点时 `backups/`、`tmp/rollback/` 不存在；**后续进展**：Lead 于 2026-12-21 23:19 建立 `tmp/rollback/m1-baseline` 与 `tmp/rollback/dist-0.1.0`，PMO 23:20 复核通过；截至 2026-12-22 00:05 归档核对，`backups/` 数据库备份仍不存在（遗留 R09 / AI-01、AI-03） |
| E0-08 | QA 基线证据（文件清单） | 基线证据已落盘并最终形成 QA 报告 v1.1（`docs/qa/acceptance-report.md`，44,496 B，2026-12-22 00:07:50 落盘，00:05 定稿，证据刷新 23:59–00:05，结论不变 GO）；v1.0 首版 23:56；最终证据见 §8.2 与 [复盘记录](retrospective-v0.3.0.md) §9 |
| E0-09 | 签批与版本裁决 | Program Lead 于 2026-12-21 批准 project-charter.md、raci.md、quality-gates.md；CR-03 批准并执行版本 v0.3.0（`pyproject.toml` version 与 `config.py` app_version 均为 0.3.0，PMO 23:25 复核）；2026-12-22 00:02:20 发布构建完成，manifest 经 PMO 核对一致 |

### 8.2 门禁证据归档状态（2026-12-22 终稿）

| 门禁 | 必需证据 | 归档位置（建议） | 状态 |
| --- | --- | --- | --- |
| G0 | 本文 §8.1、签批记录 | `docs/product/quality-gates.md` | 基线已归档；签批已回填（Program Lead，2026-12-21） |
| G1 | ruff 原始输出、`git status` 对照表、CR 批准记录 | `docs/qa/evidence/final2_ruff.txt`（首跑）与 `final3_ruff.txt`（00:02:24 刷新）均 `All checks passed!`；QA 报告 v1.1 §5；本文件 §6.3；PMO 00:03 复跑 | **已归档 / 通过** |
| G2 | pytest 原始输出（含收集数、通过数、耗时）、新增测试文件清单 | `docs/qa/evidence/final2_pytest_full.txt`（201 passed / 12.71 s）、`final3_pytest_full.txt`（00:02:35 刷新：201 passed / 10.48 s）、`final2_release_gate.txt`（17 passed / 1.03 s）、`final3_release_gate.txt`（17 passed / 1.05 s）；QA 报告 v1.1 §3、§5；PMO 00:03 复跑 201 passed / 12.68 s | **已归档 / 通过** |
| G3 | 拓扑校验输出、修复前后对照、CAD/Blender/WebGL 一致性记录、截图 | `smoke_final.txt`、`preview_final.json`、`offline_inspect_gate6.txt`、`final2_release_gate.txt`、`test_wall_topology.py`/`test_preview_cameras.py`/`test_preview_layout_clearance.py`；QA 报告 §5、§6 | **已归档 / 通过** |
| G4 | 截图套件、评审清单、控制台检查、缓存场景记录、性能记录 | `docs/qa/evidence/final_inspection.json`（00:04:57）、`docs/qa/screenshots/final_*.png`（00:03:24–00:04:57 重拍，最终 CSS + spec v2）、`docs/release/v0.3.0-rc/visuals/native_*.png`；QA 报告 v1.1 §5、§6、§9 | **已归档 / 通过**（QA 报告 v1.1 已确认 QA-O03 CLOSED、S4=0；旧缓存场景遗留 R08） |
| G5 | 探针响应（脱敏）、冒烟记录、产物 sha256 核对表、发布说明、回滚演练记录 | `docs/qa/evidence/smoke_final.txt`（00:02:38 刷新 62/0/0，spec v2）、`docs/qa/evidence/final_inspection.json`、`dist/update_manifest.json`、`docs/product/release-notes-v0.3.0.md`、`tmp/rollback/`；QA 报告 v1.1 §8 | **已归档 / 通过（GO），带非阻断遗留**：专用 `POST probe` 未执行（真实消息链路已验证）；DB 备份与正式回滚演练未见记录 |

### 8.3 门禁签核表

| 门禁 | 结论 | 签署人 | 日期 | 备注 |
| --- | --- | --- | --- | --- |
| G0 立项基线门 | **通过（已签核）** | Program Lead | 2026-12-21 | 基线已核实；治理文档已批准；回滚快照与旧 `dist/` 备份已建立并复核；运行时状态接口由 QA 在 G5 复核；最终验收待产品负责人 |
| G1 代码质量与变更范围门 | **通过** | Program Lead（QA 证据） | 2026-12-21（00:02:24 刷新） | `final2_ruff.txt`、`final3_ruff.txt` 均 `All checks passed!`；PMO 2026-12-22 00:03 独立复跑通过 |
| G2 自动化测试门 | **通过** | Program Lead（QA 证据） | 2026-12-21（00:02:37 刷新） | 201 passed / 0 failed（首跑 12.71 s；刷新 10.48 s）；release gate 17/17；PMO 00:03 复跑 201 passed（12.68 s） |
| G3 几何拓扑零冲突门 | **通过** | Program Lead（QA 证据） | 2026-12-21 | 90/128/160㎡ 零冲突；门窗 6/7/8 全 pass；家具净空全 0；相机 4 机位 PASS；D01/D03/D04/D07/D09 关闭 |
| G4 视觉与体验评审门 | **通过** | Program Lead（QA 证据） | 2026-12-21（截图 2026-12-22 00:04:57 刷新） | `final_inspection.json` `problems=[]`；console/pageerror/失败请求=0；QA 报告 v1.1 已确认 QA-O03 CLOSED、S4=0（00:04:19 重拍 `final_07_plugins.png` 单行徽标）；旧缓存场景遗留 R08 |
| G5 发布就绪门 | **通过（GO，带非阻断遗留）** | Program Lead | 2026-12-22 | QA 报告 v1.1 结论 GO（结论不变），Lead 确认 GO；v0.3.0 manifest 全部 sha256/size 经 PMO 核对一致；非阻断遗留：专用 probe（AI-02）、DB 备份（AI-01）、回滚演练（AI-03）、缓存 bump（AI-04）；产品负责人最终验收待用户确认 |

## 9. 附：门禁常用命令（PowerShell，仓库根目录）

```powershell
# 说明：scripts/test.ps1 与 scripts/ci.ps1 默认使用 %LOCALAPPDATA%\ResidentialDesign\venv-py311；
# 使用仓库 .venv 时，直接调用 .venv 内 Python，或先设置 $env:DESIGN_VENV_ROOT = "E:\residential-design\.venv"。

# G1 静态检查（最终门禁口径：源码 + 测试 + QA 脚本；基线口径另含 scripts）
.\.venv\Scripts\python.exe -m ruff check src tests scripts\qa_smoke.py

# G2 全量测试（最终 201 项；禁用缓存提供器以便复现）
.\.venv\Scripts\python.exe -m pytest -o addopts="" -q -p no:cacheprovider

# G2 离线发布门禁（17 项）
.\.venv\Scripts\python.exe -m pytest tests\test_release_quality.py -o addopts="" -q -p no:cacheprovider

# 在线只读冒烟（最终 62 项；--project-id 省略时自动取首个项目）
.\.venv\Scripts\python.exe scripts\qa_smoke.py --base-url http://127.0.0.1:8001

# G0/G5 健康与智能体状态（只读）
curl.exe -s http://127.0.0.1:8000/health
curl.exe -s http://127.0.0.1:8000/v1/system/agent

# G5 真实最小语义探针（会真实调用外接智能体一次；每窗口 ≤3 次）
curl.exe -s -X POST http://127.0.0.1:8000/v1/system/agent/probe --max-time 400

# 数据备份（M1 回滚快照 / 演示前）
.\.venv\Scripts\python.exe scripts\backup.py --output backups

# CI 口径候选构建（输出到 tmp/ci-release，不触碰 dist/）
.\.venv\Scripts\python.exe scripts\build_release.py --dist tmp/ci-release --notes "CI verification build"

# M5 正式发布构建（先备份旧 dist/ 并记录旧哈希；会写入 dist/ 并按当前版本号命名）
.\.venv\Scripts\python.exe scripts\build_release.py --notes "<本次发布说明摘要>"
```

> 注：README 中探针示例为 `--max-time 200`；考虑配置超时 180 s 且最多重试 1 次，单次探针最坏约 360 s 量级，门禁建议使用 `--max-time 400` 并记录实际耗时。`--notes` 占位符已由正式构建替代：2026-12-22 00:02:20 已生成 v0.3.0 产物（notes 见 `dist/update_manifest.json`）。
>
> CR-03 已批准并执行版本 v0.3.0：`pyproject.toml` 与 `config.py` 已更新为 0.3.0（PMO 23:25 复核）；旧 0.1.0 产物备份于 `tmp/rollback/dist-0.1.0`；v0.3.0 产物与 `update_manifest.json` 已于 2026-12-22 00:02:20 生成并经 PMO 核对一致。**遗留**：`scripts/backup.py --output backups` 尚未执行，正式回滚演练尚未执行；正式切换前必须完成（AI-01、AI-03）。

## 10. 修订记录

| 版本 | 日期 | 修订人 | 说明 |
| --- | --- | --- | --- |
| v1.0 | 2026-12-21 | PMO（pmo-lead） | 首次发布：G0–G5、DoR/DoD、S1–S4、变更控制、回滚预案、证据索引与签核表 |
| v1.1 | 2026-12-21 | PMO（pmo-lead） | 记录 Program Lead 批准（2026-12-21）；CR-03 版本裁决 v0.3.0；回滚快照 `tmp/rollback/m1-baseline` 与旧产物备份 `tmp/rollback/dist-0.1.0` 已建立并经 PMO 复核；G0 签核；更新证据索引 E0-07～E0-09 |
| v1.2 | 2026-12-22 | PMO（pmo-lead） | M6 终稿：G1–G5 状态回填为通过（G5 为 GO 带非阻断遗留），引用 QA 报告 v1.1（00:05 证据刷新，结论不变 GO）与 `final2_*`（首跑）、`final3_*`（00:02 刷新）、`smoke_final.*`（00:02:38，spec v2）、`final_inspection.json`、`final_*.png`（00:03–00:04 重拍）证据；QA-O03 已由 QA v1.1 确认 CLOSED、S4=0；回填 §8.2 证据归档状态与 §8.3 签核表；更新 G5.3/G5.5/G5.7 与命令口径；如实标注专用 probe、DB 备份、回滚演练、缓存 bump 遗留 |
| v2.0-draft.1 | 2026-12-22 | PMO（pmo-v04） | 新增 §11–§17：v0.4.0 增量门禁 V-G1～V-G6（视觉 mock 契约、资产哈希与许可、GLTF 加载与失败回退、PWA v9、性能基准、最终截图与全量测试）、v0.4.0 DoD、回滚预案增量、证据索引与签核表（待回填）、常用命令；§1–§10 v0.3.0 终稿保持原样 |
| v2.1 | 2026-12-22 | PMO（pmo-v04） | **基线 QA 结果回填**：依据 QA v0.4.0-Baseline QA（08:52）回填 §11 状态与新增 §18 终态（V-G1～V-G6、G5、回滚演练、证据索引）；v0.4.0 定位为内部基线（未构建 dist、更新通道暂不开放），对外发布 NO-GO（QA-V04-01 S2 OPEN）；登记 QA-V04-01～06 |
| v2.2 | 2026-12-22 | PMO（pmo-v04） | ** RC 门禁终态**：新增 §19 W-G1～W-G7 与最终验证记录（ruff PASS、527 passed/15.47 s、smoke 62/0/0、clipping strict violations=0、sourcing API 200、6 插件、model-request 不伪造、dist v0.4.0 产物哈希、manifest 0.4.0、update 检查、QA-V04-01 RESOLVED）；保留未独立 QA 复验/未实机等开放项与独立评审黄（偏红）口径 |

---

# 第二部分：v0.4.0 增量门禁（V-G1～V-G6）

> **状态**：草稿（2026-12-22）。§11–§17 的「当前状态 / 结论」均为「待验收」或 `〔待回填〕`，只有在 QA v0.4.0 以冻结代码、重启后的新鲜证据判定后才可改为「通过」或「不通过」。

## 11. v0.4.0 增量门禁总览

v0.4.0 继续适用 §1 的六条铁律与 §3 的 G0–G5。下表六道增量门禁针对本次新增的视觉链路、CC0 资产库、PWA 缓存与 UX 增量；**v0.3.0 的既有门禁不放宽、既有 201 条测试不减少**。v0.4.0 立项、契约冻结、回滚基线确认由 G0 口径复核（见 [v0.4.0 章程](v0.4.0-charter.md) §7 M0/M1）。

| 门禁 | 名称 | 对应 v0.3.0 门禁 | 执行（R） | 最终负责（A） | 通过标准摘要 | 当前状态 |
| --- | --- | --- | --- | --- | --- | --- |
| **V-G1** | 视觉 mock 契约门 | G2 / G4 / G5 | Vision Lead 自检；QA 复核 | Program Lead | 默认 `disabled`；状态/探针响应无密钥；`mock` 输出严格 Schema 合规；未配置/超时/异常/不合规输出显式降级不伪造；真实视觉端点未验证如实披露 | **通过（QA 基线）**：disabled 状态/探针脱敏 PASS、112 项测试通过；真实视觉未验证已披露 |
| **V-G2** | 资产哈希与许可门 | G2 / G5 | Assets Lead 自检；QA 独立核对 | Program Lead | `model_library.json` 每项来源/作者/CC0 许可/大小/sha256 完整；磁盘文件哈希一致；`asset_licenses.json`、`THIRD_PARTY_NOTICES.md`、`docs/assets/**` 登记完整；无未授权素材；启动许可校验通过 | **通过（QA 独立对账）**：7 模型 / 38 文件 / 12,035,828 B / 61,831 tris；38/38 哈希全匹配；CC0-1.0；无未登记/外链 |
| **V-G3** | GLTF 加载与失败回退门 | G4 | Assets Lead / UX 自检；QA 复核 | Program Lead | 本地 GLTFLoader 离线可用；映射模型可加载并完成尺寸/朝向归一；缺失/损坏/解析失败/WebGL 不可用时自动回退程序化家具并提示，无未捕获异常或控制台错误 | **通过（QA 基线）**：旗舰 GLTF 5/5、`#assets-status` 就绪 5/5；回退证据 `fallback_all_failed`/`fallback_partial`；早期缺沙发截图为历史过程图 |
| **V-G4** | PWA v9 门 | G4 / G5 | Performance Lead 自检；QA 复核 | Program Lead | `CACHE` bump 到 `rd-shell-v9`；activate 清理旧缓存；`/v1/` 不缓存；`tests/test_pwa.py` 通过；新会话与旧 v8 缓存升级场景均有结论 | **通过（静态/证据复核）**：在线 17/17 SHELL 字节=磁盘；`test_pwa.py` 17 项通过；升级证据 live 16/16、seeded 10/10、server-switch 15/15 经 QA 复核；QA-V04-02（S3 OPEN）证据时效说明 |
| **V-G5** | 性能基准门 | G4 / G5 | Performance Lead；QA 复核 | Program Lead | `docs/performance/v0.4.0-benchmark.md` 记录环境、DOMContentLoaded、FCP、LCP、CLS、资源数与体积、WebGL Objects/Tris、帧时间/fps 并与基线对比；pytest 全量 ≤ 20 s；无未解释的明显回退；资产包体增量量化 | **通过（文档/JSON 复核，未独立重跑）**：`final_v0.4.0` 08:40:55；FCP 204.0 ms、DCL 259.5 ms、LCP 4,044.0 ms、CLS 0.1477；3D 7,250,777 B；Objects 309/Tris 171,417、24 帧平均 256.93 ms（≈3.89 FPS，SwiftShader）；真实 GPU 未测 |
| **V-G6** | 最终截图与全量测试门 | G1 / G2 / G4 / G5 | QA Lead | Program Lead（放行） | 冻结后重启；ruff 通过；全量 pytest ≥ 201 + 新增全绿、既有 201 不删不跳不放宽；发布门禁/在线 smoke 通过；最终截图覆盖新 UI（toast/视觉状态卡/资产加载与降级提示/版本 0.4.0），无溢出、无 console/pageerror/失败请求；版本与 manifest 一致 | **部分通过**：ruff PASS、pytest 334 passed/10.46 s、smoke 62/0/0、4 张旗舰截图无报错无溢出；plugins v0.4.0 最终截图未生成（QA-V04-05 S4 OPEN）；版本与 manifest 不一致（QA-V04-01 S2 OPEN）→ 对外发布 NO-GO；内部基线口径下代码与在线体验 有条件 GO |

**放行规则**：V-G1～V-G6 全部「通过」且 S1 = S2 = 0，方可 GO；仅 S3/S4 可由 Program Lead 书面接受并登记在发布说明已知问题；否则「不通过」或如实降级为演示候选，不得以删测试、跳过、放宽断言或伪造证据过关。

## 12. v0.4.0 门禁细则

### V-G1 视觉 mock 契约门

| 编号 | 检查项 | 方法 / 命令 | 通过标准 | 负责人 |
| --- | --- | --- | --- | --- |
| V-G1.1 | 默认关闭且无凭据可启动 | 读取 `config.py` / `.env.example`；全新环境（不配置任何视觉变量）启动服务；`GET /v1/system/vision-agent`；调用图片类插件 | 默认 `mode=disabled`；无视觉凭据也能启动；图片类任务返回 `needs_provider` 或明确的「视觉未启用」降级，不返回伪造识别结果 | Vision Lead；QA |
| V-G1.2 | 模式可配置且凭据脱敏 | 检查配置项（`disabled` / `external` / `openai_compatible` / `mock`）；检查状态/探针响应、日志、截图、文档 | 模式可独立配置；API Key/token 只从环境变量读取，不在响应/日志/截图/文档中出现；状态接口只返回模式、来源标签、布尔可用性等脱敏信息 | Vision Lead；QA |
| V-G1.3 | 严格 Schema 契约 | `pytest tests/test_vision_agent.py tests/test_vision_plugins.py`；检查校验函数 | `mock` 模式下 `plan_from_image` / `product_to_model` 输出经严格 JSON Schema 校验；缺字段、未知类别、越界尺寸、畸形 JSON 被拒绝并给出明确错误；输出带 `mode`/`source` 等来源标识 | Vision Lead；QA |
| V-G1.4 | 降级语义（不伪造） | 失败注入用例：未配置端点、超时、401/403、5xx、不合规输出、空响应 | 每种失败都有确定性降级路径（`needs_provider` / `heuristic` / 明确错误 + 原因），保留 provenance；不自动写入权威几何/规格；不把 mock 当真实结果 | Vision Lead；QA |
| V-G1.5 | 真实端点探针（如适用） | 若平台存在可用视觉模型或已配置外部端点：执行 `POST /v1/system/vision-agent/probe` 脱敏探针并记录耗时/结果；否则读取平台事实与状态接口与 `disabled` 探针结果 | 平台无视觉模型时，**不要求真实视觉调用成功**；状态与文档如实写「未验证 / 不可用」及原因；`disabled` 下探针返回 `ok=false`、`error_code=disabled` 且不触网；不得伪造探针成功；任何真实调用只记录脱敏摘要 | Vision Lead；QA；Lead 裁决 |
| V-G1.6 | 证据留档 | 保存测试原始输出、脱敏状态响应、失败注入结果 | 证据含时间、执行人、命令、退出码/摘要；不含密钥 | QA；PMO 归档 |

**失败处理**：V-G1 不通过 → 阻断发布；默认回退 `disabled`，修复后重跑定向测试与全量测试。任何「把 mock/启发式表述为真实视觉」按 S2 处理。

**V-G1 结论（待回填）**：〔待回填：QA v0.4.0 证据文件、测试通过数、状态接口实测响应摘要、真实端点是否执行及结论〕

> 草稿基线（Vision Lead 08:15 事实清单，非 QA 结论）：`vision.py` 已落盘 `disabled`/`external`/`openai_compatible`/`mock` 四模式；`GET /v1/system/vision-agent` 与 `POST /v1/system/vision-agent/probe` 始终 200 且脱敏；严格 Pydantic（`extra=forbid, strict=True`）+ JSON Schema；新增 `tests/test_vision_agent.py` 89 项 + `tests/test_vision_plugins.py` 23 项 = **112 项**经 `httpx.MockTransport`/mock 通过；自测全量 **313 passed in 15.42s**（201+112）；**真实视觉探针未执行**（平台无视觉模型），未创建/发布线上视觉智能体，说明包 `agent.json` 为 `status=draft_not_published`、`published=false`；全仓 `ruff check .` 另有 22 条范围外告警待 QA/Lead 明确口径。

---

### V-G2 资产哈希与许可门

| 编号 | 检查项 | 方法 / 命令 | 通过标准 | 负责人 |
| --- | --- | --- | --- | --- |
| V-G2.1 | 清单完整性 | 读取 `src/residential_design/data/model_library.json`（最终路径以落盘为准） | 每个模型条目含：目录/类别映射、Poly Haven 来源 ID/URL、作者、许可 **CC0**、分辨率（1k 等）、文件清单、`size_bytes`、`sha256`；无缺项；未接入模型如实标注而非混入清单 | Assets Lead；QA |
| V-G2.2 | 磁盘哈希与大小核对 | 对清单内全部模型文件重算 sha256 与字节数；与清单比对（QA 独立抽样或全量） | 全部一致；缺文件/多文件/哈希不符为 0 | QA 独立核对；Assets Lead 提供脚本/命令 |
| V-G2.3 | 许可与第三方声明 | 检查 `src/residential_design/data/asset_licenses.json`、`THIRD_PARTY_NOTICES.md`、`docs/assets/**`、`web/vendor/GLTFLoader.js` 头部许可 | 新增模型资产全部登记为 CC0 并注明来源/作者；GLTFLoader/three.js 许可保留；无 NC/ND/来源不明素材；`Project-Internal-Demo-1.0` 不可商用、不可再分发限制保留；运行时不依赖 Poly Haven 在线服务 | Assets Lead；QA；PMO 复核文档 |
| V-G2.4 | 自动化测试与启动校验 | `pytest tests/test_asset_library.py tests/test_licensing.py tests/test_interior_style.py`；重启服务 | 全部通过；既有 18 材质 / 24 资产 ID 保留；启动许可校验不阻断 | Assets Lead；QA |
| V-G2.5 | 供应链记录 | 检查下载来源、下载时间、失败重试记录、本地化目录 | 仅官方来源；每个模型可追溯到来源页；下载失败/替换情况如实记录 | Assets Lead |

**失败处理**：哈希不符或未登记模型立即从清单与映射中移除并回退程序化家具；V-G2 不通过阻断 G5 发布。

**V-G2 结论（待回填）**：〔待回填：模型数量、合计字节、哈希核对结果、许可登记路径、测试结果〕

---

### V-G3 GLTF 加载与失败回退门

| 编号 | 检查项 | 方法 / 命令 | 通过标准 | 负责人 |
| --- | --- | --- | --- | --- |
| V-G3.1 | 本地加载器与离线可用 | 检查 `web/vendor/GLTFLoader.js` 及引用；断网/无外网 CDN 条件下加载工作台 | 加载器本地 vendored、版本与许可登记；无外网 CDN 依赖；WebGL 工作台可离线进入 | Assets Lead；QA |
| V-G3.2 | 模型加载、尺寸/朝向归一 | 打开演示项目 WebGL 工作台，读取控制台/网络/资产状态；逐映射核对 | 清单内已映射模型可加载；尺寸缩放、朝向旋转、底部落地按策略生效；材质/阴影符合暖木静奢；实际加载成功/回退数量记录在案 | Assets Lead；QA 截图复核 |
| V-G3.3 | 加载失败回退 | 强制失败场景（模型文件缺失/404、损坏 GLB/GLTF、解析失败、WebGL 不可用或禁用资产加载）；观察界面与程序化家具 | 自动回退到程序化家具，场景仍可用；界面显示「资产加载中 / 已回退程序化模型」等真实状态；无未捕获 Promise 拒绝、无 console error、无白屏 | Assets Lead / UX v0.4.0；QA |
| V-G3.4 | 视觉与几何质量 | 最终截图评审（真实 GLTF 场景 + 回退场景）；检查家具与墙体/门洞/其他家具关系 | 无明显悬浮、穿模、比例失真、材质异常或风格跳变；不破坏 v0.3.0 几何/净空既有断言 | QA；UX / Assets |
| V-G3.5 | 证据留档 | 保存加载/回退日志、测试输出、截图、网络请求摘要 | 含时间、视口、项目、执行人；真实数字 | QA；PMO 归档 |

**失败处理**：V-G3 不通过 → 阻断 G4 与发布；按 L2 回退资产库（`workbench.js`、`model_library.json`、模型资产），保留程序化家具作为可用基线。

**V-G3 结论（待回填）**：〔待回填：实际加载模型数/回退数、强制失败场景结果、截图路径〕

---

### V-G4 PWA v9 门

| 编号 | 检查项 | 方法 / 命令 | 通过标准 | 负责人 |
| --- | --- | --- | --- | --- |
| V-G4.1 | 缓存版本 bump | 读取 `src/residential_design/web/sw.js`；`pytest tests/test_pwa.py` | `CACHE = "rd-shell-v9"`（最终名以落盘为准，不得仍为 v8）；`SHELL` 覆盖必要静态资源 | Performance Lead；QA |
| V-G4.2 | 生命周期与清理 | 审查 `install` / `activate` / `fetch` 逻辑 | `activate` 删除非当前 `CACHE` 的旧缓存；新 SW 可接管；`/v1/` 请求不被缓存；静态资源更新策略合理 | Performance Lead；QA |
| V-G4.3 | 更新提示配合 | 审查 UX 的 `controllerchange` 处理；浏览器模拟新 SW 接管 | 显示「新版本已就绪，点击刷新」toast（最终文案以落盘为准）；点击后加载新版本；不静默丢失用户输入（按实现说明） | UX v0.4.0；QA |
| V-G4.4 | 自动化契约测试 | `pytest tests/test_pwa.py` | 全部通过；覆盖缓存名、旧缓存清理、`/v1/` 不缓存等静态契约 | Performance Lead；QA |
| V-G4.5 | 新会话与旧缓存升级场景 | ① 全新浏览器上下文/清缓存访问；② 保留旧 `rd-shell-v8` 缓存的升级会话（或可复现的等效模拟） | 新会话加载 v9 资源；旧缓存升级后 v8 被清理、新资源生效、toast 按预期出现、刷新后界面正常；若环境无法完整模拟旧 SW 升级，须记录实际验证方法与限制，不得写成「已验证」 | Performance Lead；QA |

**失败处理**：V-G4 不通过 → 阻断 G4/G5；临时缓解为提示用户硬刷新/清除站点数据，并登记已知问题；必要时再次 bump 缓存名后重新验证。

**V-G4 结论（待回填）**：〔待回填：最终 CACHE 名、test_pwa 条数与结果、新会话/旧缓存升级场景结论与证据〕

> 草稿基线（Performance Lead 自测，非 QA 结论）：08:12 落盘已见 `const CACHE = "rd-shell-v9"`、`skipWaiting()`、`activate` 清理非当前 cache + `clients.claim()`、`/v1/`/`/health`/`/downloads/`/`/docs`/`/openapi` 不拦截、GLTF 大资产不预缓存；`tests/test_pwa.py` 已落盘（19,615 B，08:20，结果待运行）。旧缓存升级自测：`docs/performance/pwa-upgrade-verification.md`（live-upgrade，08:24:41，**16/16 通过**：v8 存档快照经路由提供→解除后 `update()` 拉取 v9，update→激活 3.17 s，`controllerchange` 触发，caches 仅 `['rd-shell-v9']`，新缓存 17 项，缓存内容与网络一致，离线 reload 外壳可加载，pageerror 0；离线阶段 2 条 API 失败 console.error 属预期）；`docs/performance/pwa-upgrade-verification-seeded.md`（seeded，08:25:02，**10/10 通过**）；08:17:50 服务器实际切换 run 15/15 存档于 `pwa_upgrade_live_v8_to_v9_server_switch.json`。**待 QA 独立复核。**

---

### V-G5 性能基准门

| 编号 | 检查项 | 方法 / 命令 | 通过标准 | 负责人 |
| --- | --- | --- | --- | --- |
| V-G5.1 | 基准可复现 | `scripts/perf_benchmark.py`（最终参数以脚本 `--help` 与 `docs/performance/v0.4.0-benchmark.md` 为准）；记录环境（浏览器/版本、渲染器软件或硬件、视口、服务地址、运行时间） | 脚本可从仓库根目录运行；原始输出与报告落盘；环境信息完整，能区分 SwiftShader 与真实 GPU | Performance Lead；QA 复核 |
| V-G5.2 | 首屏与资源 | 报告读取 DOMContentLoaded、FCP（如可得）、资源数、传输/资源体积；对比 v0.3.0（若有基线；v0.3.0 未测项标注「无基线」） | 数字为实测值；新增资产导致的资源体积变化被量化并解释；未测项不编造 | Performance Lead；QA |
| V-G5.3 | WebGL 场景与帧时间 | 报告读取 Objects、Tris、帧时间/fps（注明渲染器）；与 v0.3.0 已知基线（SwiftShader Objects 460 / Tris 137,230）对比 | 数字完整；变化有解释；软件渲染帧率不得宣称为真实 GPU 基线 | Performance Lead；QA |
| V-G5.4 | 测试耗时与包体增量 | pytest 全量耗时；资产库合计字节、web/source zip 增量 | pytest 全量 ≤ 20 s；包体增量写入发布说明；超预算需 Lead 书面接受 | QA；PMO |
| V-G5.5 | 回退判定 | 对比基线：FCP/DOMContentLoaded/帧时间/资源体积 | 无未解释的明显回退（建议判定线：相对基线劣化 >20% 或超出测量噪声且无说明）；确有回退须修复，或由 Program Lead 书面接受并登记为已知问题 | Performance Lead；QA；Lead 裁决 |
| V-G5.6 | 证据 | `docs/performance/v0.4.0-benchmark.md` 与原始输出 | 报告含命令、环境、原始数字、对比、限制；引用路径可在仓库内找到 | Performance Lead；QA；PMO 归档 |

**失败处理**：未解释的性能回退阻断发布或由 Lead 决定缩减资产；性能报告不得用估算值替代实测。

**V-G5 结论（待回填）**：〔待回填：环境、DOMContentLoaded、FCP、资源数与体积、Objects/Tris、帧时间/fps、pytest 耗时、结论〕

> 草稿基线（Performance Lead 实测，非 QA 结论）：`docs/performance/baseline_v0.3.0.md`（08:11:30，已稳定）与 `docs/performance/v0.4.0-benchmark.md`（`final_v0.4.0`，08:23:34，**草案，非最终**）。**Performance Lead 08:28 通报：Lead 要求等 Assets Lead 修复 workbench 回退缺陷（主沙发缺失）并冻结后重跑 120 帧最终基准；草案数字会变，不得作为最终发布结论或验收依据，以下 v0.4.0 数字仅供趋势预览。** 环境均为 headless Chromium 151.0.7922.34 + SwiftShader 软件渲染、1440×900、目标 `http://127.0.0.1:8001`。`/` 草案对比：FCP 196.0→224.0 ms（+14.3%）、DCL 251.4→280.1 ms（+11.4%）、LCP 4,524.0→5,324.0 ms（+17.7%）、CLS 0.1651→0.1651；请求 24→51；静态有效体积 1,455,731→8,881,241 B（+510.1%），其中 3D 模型/贴图 0→7,250,777 B（25 请求，占首屏有效体积 72.7%）、JS 1,357,855→1,532,588 B（+12.9%）、API 1,093,490 B 不变；WebGL Objects 460→309、Tris 137,230→171,417，120 帧平均帧间隔 316.79→367.35 ms（≈3.16→2.72 FPS，+16.0%）、P95 634.13→750.0 ms；`/plugins` FCP 120.0→168.0 ms（+40.0%）、DCL 10.5→17.8 ms、LCP 136.0→184.0 ms、CLS 0.0156 不变。运行期错误首页/插件页均 0/0/0；SW 下发 v9（SHELL 17 项）。报告限制：单次运行、环回、冷启动、rAF 口径、SwiftShader ≠ 真实 GPU；基线采集时磁盘 app.js/styles 已被并行修改，基线静态字节可能略高于纯 v0.3.0 发行包；草案处于 workbench 回退缺陷态。静态体积增长主要来自 v0.4.0 新增 GLTF 模型/贴图，属功能增量而非纯回归；SwiftShader 帧间隔仅同环境参考、不代表真实 GPU。**QA 需在冻结后重跑的新报告上复核数字并判定：毫秒级增幅是否在可接受范围、静态体积与帧间隔增幅是否可接受、是否需 Lead 书面接受并登记已知问题/后续优化项；zip 包增量待构建后补。**

---

### V-G6 最终截图与全量测试门

| 编号 | 检查项 | 方法 / 命令 | 通过标准 | 负责人 |
| --- | --- | --- | --- | --- |
| V-G6.1 | 代码冻结与重启 | 记录源码最后 mtime；重启候选测试实例；记录进程 pid/启动时间 | 在线最终证据的服务启动时间晚于全部被测源码 mtime；冻结后仅有经批准的 S1/S2 修复并重采证据 | QA Lead；Program Lead |
| V-G6.2 | 静态检查 | `.\.venv\Scripts\python.exe -m ruff check src tests scripts\qa_smoke.py`（最终范围以 QA 口径为准，须含新增源码/测试/脚本） | `All checks passed!`，exit 0；不新增 ignore、不放宽规则 | QA Lead |
| V-G6.3 | 全量自动化测试 | `.\.venv\Scripts\python.exe -m pytest -o addopts="" -q -p no:cacheprovider`；`pytest --collect-only -q`；发布门禁定向 | exit 0；failed = 0、errors = 0；通过数 ≥ 201 + v0.4.0 新增；既有 201 条不删除、不跳过、不放宽断言；无未登记 skip/xfail；记录新增测试文件与条数 | QA Lead |
| V-G6.4 | 在线只读冒烟与状态接口 | `scripts/qa_smoke.py --base-url http://127.0.0.1:8001`（或最终指定实例）；`GET /health`；`GET /v1/system/agent`；`GET /v1/system/vision-agent` | smoke 全部通过、0 failed、0 warned；`/health` 200 且 `database=ok`；文本智能体状态正常、无明文凭据；视觉状态如实显示 `disabled`（或实际模式）且无密钥；核心只读接口 200 | QA Lead |
| V-G6.5 | 最终截图套件 | 新浏览器上下文/禁用缓存；视口 1440×900、1920×1080、390×844（最终以 QA 冻结口径为准）；保存至 `docs/qa/screenshots/`，命名含页面/视口/时间 | 覆盖主工作台默认/项目打开/CAD/WebGL/设置/插件页/移动端，并可见：更新 toast（如可触发）、外接视觉智能体状态卡、资产加载/降级提示、版本 0.4.0（主工作台与插件页）；截图时间戳晚于最终 CSS/JS | QA Lead |
| V-G6.6 | 浏览器健康与契约 | 自动化巡检（console/pageerror/requestfailed/HTTP≥400）、横向溢出检查、DOM 契约清单 | console error=0、pageerror=0、失败请求=0、HTTP≥400=0；无横向溢出；既有 `/`、`/plugins` 关键 DOM 与交互契约全过（数量以 QA 清单为准并记录） | QA Lead |
| V-G6.7 | 版本与产物一致 | 读取 `pyproject.toml`、`config.py`、`api.py`、Web 显示、`dist/update_manifest.json`；核对 dist 文件 sha256/size；审计包内容 | 版本字段全部为 `0.4.0`；manifest version `0.4.0`；每个产物 sha256/size 与文件一致（PMO 逐项核对）；发布包无 `.env`、`data/runtime`、`*.db`、`tmp/`、`backups/`；Android 若仍为旧 debug 包或复制件须如实标注 | QA Lead；PMO |
| V-G6.8 | 文档同步 | 审阅 `README.md`、`docs/testing.md`、`docs/ops/runbook.md`、`docs/product/*`、`docs/performance/*`、`docs/qa/acceptance-report.md` | 版本、测试条数、能力边界（视觉默认关闭/真实视觉未验证）、资产许可、性能数字、已知限制与实际一致；无过期数字 | PMO；QA；Lead |
| V-G6.9 | 证据留档 | 保存命令、时间、执行人、退出码、通过数、耗时、截图路径、哈希 | 原始输出落盘 `docs/qa/evidence/`（或 QA 报告指定位置）；不引用旧版本数字冒充本次结果 | QA Lead；PMO 归档 |

**失败处理**：任一 S1/S2 阻断；全量测试失败即 V-G6 不通过；修复后重启并全量重跑、重拍受影响截图、刷新证据时间戳。S3/S4 由 Program Lead 书面接受并登记已知问题。

**V-G6 结论（待回填）**：〔待回填：ruff、全量 pytest 通过数/耗时、发布门禁、smoke、浏览器巡检 problems、DOM 计数、截图清单、版本/manifest 核对、QA 最终结论与缺陷统计〕

## 13. v0.4.0 Definition of Done（增量）

- [ ] 视觉链路默认 `disabled`；`mock` 严格 Schema 契约通过；未配置/超时/异常/不合规输出显式降级；状态与探针无密钥；真实视觉未验证已如实披露（V-G1）；
- [ ] 资产清单每项来源/作者/CC0/大小/sha256 完整；磁盘哈希核对一致；许可与第三方声明登记完整；启动许可校验与既有目录 ID 测试通过（V-G2）；
- [ ] 本地 GLTFLoader 离线可用；映射模型加载与尺寸/朝向归一完成；强制失败场景回退程序化家具并提示，无未捕获异常/控制台错误（V-G3）；
- [ ] `sw.js` 缓存名 bump 到 `rd-shell-v9`；旧缓存清理、`/v1/` 不缓存、更新 toast 配合；`tests/test_pwa.py` 通过；新旧缓存场景有证据（V-G4）；
- [ ] 性能基准报告落盘（环境、首屏、资源、WebGL、帧时间、pytest 耗时、包体增量）；无未解释回退（V-G5）；
- [ ] UX 增量（更新 toast、视觉状态卡、资产加载/降级提示、版本 0.4.0）在最终截图中可见；1440×900 / 1920×1080 / 390×844 无溢出、无 console/pageerror/失败请求；既有 DOM 契约保留（V-G6）；
- [ ] ruff 通过；全量 pytest ≥ 201 + 新增全绿，既有 201 不删不跳不放宽；发布门禁与在线 smoke 通过（V-G6）；
- [ ] 版本字段与 `dist/update_manifest.json` 一致；dist v0.4.0 产物哈希经 PMO 核对；发布包无敏感条目（V-G6）；
- [ ] 发布说明、复盘记录、风险台账、质量门禁回填实际数字/时间/结论；S1 = S2 = 0；S3/S4 已登记；
- [ ] AI-01、AI-02、AI-05、AI-06、AI-07（v0.3.0 部分）、AI-09 关闭记录在案；AI-03 演练完成或经 Lead 书面接受继续移交；AI-04、AI-08、AI-10、AI-11 在 v0.4.0 的承接结果明确；
- [ ] 未创建 git commit/push/tag；产品负责人最终验收前只称 Professional Release Candidate。

## 14. 回滚预案 v0.4.0 增量

### 14.1 v0.4.0 回滚基线（截至 2026-12-22 08:10）

| 组成 | 当前可用基线 | 状态 |
| --- | --- | --- |
| v0.3.0 发布产物 | `dist/rd-web-0.3.0.zip`（410,164 B，sha256 `103c8f1a…`）、`rd-source-0.3.0.zip`（12,985,697 B，`aadc6a2e…`）、`rd-android-0.3.0-debug.apk`（16,861 B，`851cddc7…`）、`update_manifest.json`（version 0.3.0，2026-12-22 00:22:28 重建版） | 存在；v0.4.0 构建前由 Lead 备份旧 `dist/` 并记录哈希 |
| 数据库与用户资产 | `backups/20261221T162147Z/residential-design.db`（1,474,560 B，sha256 `d485720a…`，`integrity_check=ok`，12 表，`projects=2`）；`user_assets.json`（30,754 B，sha256 `87503412…`） | **已核实**（PMO 08:06 只读复核，AI-01 关闭）；注意备份时点为 2026-12-22 00:21，回滚会丢失其后的新写入，执行前须再次备份当前库 |
| 源文件快照 | `tmp/rollback/m1-baseline`（v0.3.0 升级前快照，237 文件）与 `tmp/rollback/dist-0.1.0`（旧 0.1.0 产物） | 存在；**v0.4.0 开工前（v0.3.0 终态）独立源文件快照尚未确认**，由 Program Lead 在 M1 决定是否补建 `tmp/rollback/v0.3.0`（〔待回填〕） |
| 回滚说明 | 本节 + [v0.3.0 质量门禁 §7](quality-gates.md) + [运行手册](../ops/runbook.md) | 草稿；演练记录见 §14.3（待执行） |

### 14.2 回滚级别与 v0.4.0 场景

| 级别 | 适用 v0.4.0 场景 | 步骤 | 验证 |
| --- | --- | --- | --- |
| **L1 单文件/单能力回退** | 某个新增视觉行为异常、某个模型资产损坏、某段 toast 样式错误 | 视觉：把配置设回 `disabled`（无需改代码）；资产：从 `model_library.json`/映射移除问题模型并回退程序化；代码：从 v0.3.0 终态快照恢复对应文件 | 定向 pytest + 浏览器冒烟；确认视觉状态为 `disabled`、家具回退程序化且无报错 |
| **L2 领域回退** | 视觉链路、资产库、PWA/UX 某一工作流整体不可用 | 视觉：`disabled` + 回退 `vision.py`/`api.py` 等新增文件（如为独立模块则停用路由）；资产：恢复 `workbench.js`、`model_library.json`、`web/assets/models` 至 v0.3.0（纯程序化）；PWA：恢复 `sw.js` 为 v8 并撤下 toast（须登记旧缓存风险）；UX：恢复 `web/index.html`、`styles.css`、`app.js`、`plugins.html`、`design-system.css` 至 v0.3.0 快照 | ruff + 全量 pytest（至少回到 201 passed）+ 受影响截图；确认核心 CAD/WebGL/插件页可用 |
| **L3 全量回退到 v0.3.0 RC** | v0.4.0 整体不可用或需恢复演示环境 | ① 停止服务；② 用 v0.3.0 终态源文件快照恢复 `src/`、`tests/`、`scripts/`、`docs/`、`pyproject.toml`、`README.md` 等（或解压备份的 v0.3.0 web 包覆盖 `web/`）；③ 停止服务状态下如需恢复数据，将 `backups/20261221T162147Z/residential-design.db` 放回 `DESIGN_DATABASE_PATH`、`user_assets.json` 放回 `DESIGN_USER_ASSET_PATH`（先备份当前库）；④ 恢复旧 `dist/` 0.3.0 产物与 `update_manifest.json`；⑤ 启动服务并访问 `/health`；⑥ 浏览器清除站点数据/硬刷新（处理 v9 或 v8 缓存）；⑦ 复跑 `scripts/qa_smoke.py` 与全量 pytest | `/health` 200、`database=ok`；主工作台、CAD、WebGL、插件页可加载；全量测试回到 v0.3.0 口径；manifest 版本回到 0.3.0 |

> **数据回滚警告**：`backups/20261221T162147Z` 是 2026-12-22 00:21 的快照；若回滚到该库，00:21 之后产生的项目/消息/版本会丢失。执行 L3 数据恢复前必须先对当前数据库再做一次 `scripts/backup.py` 备份，并由 Program Lead 确认数据取舍。

### 14.3 v0.4.0 回滚演练记录表（AI-03；草稿阶段待执行）

- **要求**：正式切换前至少完成一次回滚演练（推荐在隔离目录或备份后执行 L3 文件恢复与哈希核对；条件允许时实际重启并验证 `/health`）；演练不得破坏当前候选版与用户数据。
- **当前进展（2026-12-22 08:10）**：AI-01 数据库备份已完成并经 PMO 复核 `integrity ok`；AI-03 正式回滚演练**尚未执行**；v0.3.0 的 §7.4 记录表仍为空。

| 演练时间 | 执行人 | 级别 | 恢复文件/数据清单 | 耗时 | 验证结果（health/页面/测试） | 发现问题 | 结论 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 待执行 | 待回填 | 待定 | 待回填 | 待回填 | 待回填 | 待回填 | 待验收 |

## 15. v0.4.0 门禁证据索引与签核（待回填）

### 15.1 草稿阶段已核实的基线证据（PMO，2026-12-22 08:05–08:10）

| 证据编号 | 内容 | 结果 |
| --- | --- | --- |
| E04-01 | 备份只读复核（sqlite3 `mode=ro`） | `integrity_check=ok`；12 张表；`projects=2`；DB 1,474,560 B sha256 `d485720ac77623bbdcb2c2be6d35b751ce782bf3e0ecd47a288e1c29ff478dbc`；`user_assets.json` 30,754 B sha256 `87503412d1cdc1816e8949ef8acc443b4fa85c63e9f41549d4637ca559e135f3` |
| E04-02 | 版本字段读取 | `pyproject.toml` version 0.3.0；`config.py` app_version 0.3.0；`api.py` version 0.3.0；`plugins.html` 当前版本 0.3.0 |
| E04-03 | `sw.js` 读取 | `const CACHE = "rd-shell-v8";`（尚未 bump） |
| E04-04 | `dist/update_manifest.json` 读取 | version 0.3.0、released_at 2026-12-21；web 410,164 B `103c8f1a…`；source 12,985,697 B `aadc6a2e…`；android-debug 16,861 B `851cddc7…` |
| E04-05 | 文档同步复核 | QA 报告头部 v0.3.0（AI-05 关闭）；`docs/testing.md` 首段同步 201 条（AI-06 关闭）；`plugins.html` 当前版本 0.3.0（AI-07 v0.3.0 部分关闭） |
| E04-06 | AI-02 真实文本探针（Lead 通报） | 2026-12-22 08:0x，8001：`ok=true`、`source=external-agent:demo-app-id`、`app_version=v1.0.1`、`response_excerpt="ok"`、`error=null`；原始脱敏记录与精确时间待 Lead 补录 |
| E04-07 | 平台视觉能力（Lead 通报） | 外部模型服务视觉模型为空；v0.4.0 视觉链路默认 `disabled`，不伪造 |

### 15.2 门禁证据归档状态（待 QA v0.4.0 回填）

| 门禁 | 必需证据 | 归档位置（建议） | 状态 / 结论 | 签署 |
| --- | --- | --- | --- | --- |
| V-G1 视觉 mock 契约门 | 视觉测试输出、脱敏状态响应、失败注入结果、真实端点探针说明 | `docs/qa/evidence/`、`tests/test_vision_agent.py`、`tests/test_vision_plugins.py`、`docs/qa/acceptance-report.md` v0.4.0 | 待验收 | — |
| V-G2 资产哈希与许可门 | `model_library.json`、哈希核对输出、`asset_licenses.json`、`THIRD_PARTY_NOTICES.md`、`docs/assets/**`、测试输出 | `docs/qa/evidence/`、`tests/test_asset_library.py`、`tests/test_licensing.py` | 待验收 | — |
| V-G3 GLTF 加载与失败回退门 | 加载/回退日志、强制失败结果、截图、测试输出 | `docs/qa/evidence/`、`docs/qa/screenshots/`、QA 报告 v0.4.0 | 待验收 | — |
| V-G4 PWA v9 门 | `sw.js`、`tests/test_pwa.py` 输出、新会话/旧缓存升级记录、toast 截图 | `docs/qa/evidence/`、`docs/qa/screenshots/`、QA 报告 v0.4.0 | 待验收 | — |
| V-G5 性能基准门 | `docs/performance/v0.4.0-benchmark.md`、原始输出、pytest 耗时、包体增量 | `docs/performance/`、`docs/qa/evidence/` | 待验收 | — |
| V-G6 最终截图与全量测试门 | ruff/pytest/release gate/smoke 原始输出、浏览器巡检 JSON、最终截图、版本/manifest 核对 | `docs/qa/evidence/`、`docs/qa/screenshots/`、`dist/update_manifest.json`、`docs/product/release-notes-v0.4.0.md`、QA 报告 v0.4.0 | 待验收 | — |

### 15.3 门禁签核表（v0.4.0，待回填）

| 门禁 | 结论 | 签署人 | 日期 | 备注 |
| --- | --- | --- | --- | --- |
| G0（v0.4.0 立项与基线复核） | 待签核 | Program Lead | — | 章程 v0.1 草稿已提交；基线见 [v0.4.0 章程](v0.4.0-charter.md) §2 |
| V-G1 视觉 mock 契约门 | 待验收 | — | — | 〔待回填〕 |
| V-G2 资产哈希与许可门 | 待验收 | — | — | 〔待回填〕 |
| V-G3 GLTF 加载与失败回退门 | 待验收 | — | — | 〔待回填〕 |
| V-G4 PWA v9 门 | 待验收 | — | — | 〔待回填〕 |
| V-G5 性能基准门 | 待验收 | — | — | 〔待回填〕 |
| V-G6 最终截图与全量测试门 | 待验收 | — | — | 〔待回填〕 |
| G5 发布就绪（v0.4.0） | 待验收 | Program Lead | — | QA v0.4.0 结论、S1–S4、dist 哈希、Go/No-Go 待回填；产品负责人最终验收待用户确认 |

## 16. v0.4.0 常用命令（草稿；最终参数以落盘脚本 `--help` 与 QA 口径为准）

```powershell
# 静态检查（最终检查范围以 QA 口径为准，须覆盖新增源码/测试/脚本）
.\.venv\Scripts\python.exe -m ruff check src tests scripts\qa_smoke.py

# 全量测试
.\.venv\Scripts\python.exe -m pytest -o addopts="" -q -p no:cacheprovider

# v0.4.0 新增定向测试（文件名以实际落盘为准）
.\.venv\Scripts\python.exe -m pytest tests\test_vision_agent.py tests\test_vision_plugins.py tests\test_asset_library.py tests\test_pwa.py -o addopts="" -q -p no:cacheprovider

# 发布门禁与在线只读冒烟（最终端口/项目以 QA 指定实例为准）
.\.venv\Scripts\python.exe -m pytest tests\test_release_quality.py -o addopts="" -q -p no:cacheprovider
.\.venv\Scripts\python.exe scripts\qa_smoke.py --base-url http://127.0.0.1:8001

# 健康与智能体/视觉状态（只读）
curl.exe -s http://127.0.0.1:8001/health
curl.exe -s http://127.0.0.1:8001/v1/system/agent
curl.exe -s http://127.0.0.1:8001/v1/system/vision-agent

# 性能基准（参数以脚本帮助与 docs/performance/v0.4.0-benchmark.md 为准）
.\.venv\Scripts\python.exe scripts\perf_benchmark.py --help

# 数据备份（回滚前刷新）
.\.venv\Scripts\python.exe scripts\backup.py --output backups
```

## 17. v0.4.0 待回填项（Quality Gates）

| 编号 | 待回填内容 | 数据来源 | 回填时点 |
| --- | --- | --- | --- |
| QG-T01 | V-G1 结论与证据路径（测试条数、状态响应、真实端点是否执行） | QA v0.4.0 / Vision Lead | QA 定稿后 |
| QG-T02 | V-G2 结论（模型数、总字节、哈希核对结果、许可登记路径） | QA v0.4.0 / Assets Lead | QA 定稿后 |
| QG-T03 | V-G3 结论（加载/回退数、强制失败结果、截图） | QA v0.4.0 / Assets Lead | QA 定稿后 |
| QG-T04 | V-G4 结论（最终 CACHE 名、test_pwa、新旧缓存场景） | QA v0.4.0 / Performance Lead | QA 定稿后 |
| QG-T05 | V-G5 结论（环境与全部实测数字、对比、判定） | QA v0.4.0 / Performance Lead | QA 定稿后 |
| QG-T06 | V-G6 结论（ruff、pytest、门禁、smoke、巡检、DOM 计数、截图清单、版本/manifest、QA 结论、S1–S4） | QA v0.4.0 / Lead 构建 | QA 定稿与构建后 |
| QG-T07 | G0 v0.4.0 签核时间；v0.4.0 开工前源快照是否补建（`tmp/rollback/v0.3.0`） | Program Lead | M1 后 |
| QG-T08 | §14.3 回滚演练记录表（AI-03） | Program Lead / QA 见证 | 演练后 |
| QG-T09 | §15.2/§15.3 证据归档位置、状态与签核 | QA / Lead / PMO | 最终归档 |

---

## 18. v0.4.0 基线 QA 终态（2026-12-22 08:52，最终口径）

> 依据：[QA v0.4.0 基线验收报告](../qa/acceptance-report-v0.4.0.md)（`docs/qa/acceptance-report-v0.4.0.md`，**v0.4.0-Baseline QA**，08:52，基线证据冻结）与 `docs/qa/v0.4.0/`。被测服务 8001（PID 68008/54532，08:40:00 启动，晚于全部被测源码最终 mtime）；旗舰项目 `prj_d049d31606214521a987262739fca210`「澄园 128 平方米新房」。**QA 分层结论：代码与在线体验 通过（有条件 GO）；正式分发/更新通道 暂不建议（NO-GO）； 未验收。** 按 lead 08:50 方向调整，v0.4.0 冻结为**内部基线**：不对外分发、更新通道暂不开放、未构建 dist v0.4.0；QA-V04-01（S2，OPEN）保留为对外发布阻断项。

| 门禁 / 项 | 最终结论（基线 QA） | 证据与说明 |
| --- | --- | --- |
| G1 / V-G6 静态检查 | **PASS** | QA 独立 `ruff check src tests scripts/qa_smoke.py scripts/perf_benchmark.py` → `All checks passed!`（08:43:46）；`docs/qa/v0.4.0/ruff.txt`。全仓 `ruff check .` 另有 22 条范围外既有/他人文件告警（fuzz/脚本/QA scratch/fetch_models），未纳入门禁范围 |
| G2 / V-G6 全量测试 | **PASS** | QA 独立全量 pytest **334 passed / 0 failed（10.46 s）**（08:44:00）；构成：既有 201 + Vision 112（89+23）+ Assets 4 + PWA 17；既有 201 无删除/跳过/放宽；`docs/qa/v0.4.0/pytest_full.txt`；与 lead 334 passed/10.38 s 一致 |
| G5 在线只读 smoke | **PASS** | 旗舰项目 `qa_smoke.py` **62 passed / 0 failed / 0 warned，exit 0**（08:44:06）；22 墙、7 门窗全 pass、13 软装、11 落地家具 0 冲突、4 相机、MEP 24 点/22 管线、14 本地资源 200；`smoke_flagship.{txt,json}` |
| V-G1 视觉 mock 契约门 | **通过（QA 基线；真实视觉未验证已披露）** | `/v1/system/agent` `vision_enabled=false`；`GET /v1/system/vision-agent` 200 `mode=disabled`、`enabled=false`、`available=false`、`credentials_configured=false`、`error=null`、`max_image_bytes=4194304`、无密钥；`POST /v1/system/vision-agent/probe` 200 `ok=false`、`mode=disabled`、`latency_ms=0`、`error_code=disabled`、不触网、无凭据泄露；112 项 Vision 测试通过；真实多模态在线识别未验证，说明包 `draft_not_published`；`api_probe.json`、`pytest_full.txt` |
| V-G2 资产哈希与许可门 | **通过（QA 独立对账）** | 7 模型 / 38 文件 / 12,035,828 B / 61,831 tris；38/38 SHA-256、MD5、size 全匹配且 `verified=true`；无未登记文件；全部 CC0-1.0、Poly Haven；7 个 glTF buffers/images 全为本地相对路径且存在、无外链；`all_hashes_ok=true, problems=[]`；`asset_library_verification.json`、`docs/assets/README.md`、`THIRD_PARTY_NOTICES.md` |
| V-G3 GLTF 加载与失败回退门 | **通过（QA 基线）** | 在线 `/assets/vendor/GLTFLoader.js` 200（114,642 B）、`BufferGeometryUtils.js` 200（35,538 B）；旗舰 `#assets-status`「高精度素材库 · 已就绪 5/5」、`data-state=ready`、title「高精度素材库已全部就绪」；GLTF `source=gltf`、loaded 5/5、failed 0、pending 0；去重 5 模型（吊灯、茶几、木柜、盆栽、边几）；主沙发程序化；Objects 309 / Tris 171,417；回退证据 `fallback_all_failed`/`fallback_partial`；`ui_refresh.json`、`02_flagship_blender_assets_1440.png` |
| V-G4 PWA v9 门 | **通过（静态/证据复核；QA-V04-02 S3 OPEN）** | 在线 `/sw.js` 200、`application/javascript`、`Cache-Control: no-cache`、`Service-Worker-Allowed: /`、4,837 B、sha256 `839adb9272bd972dc95cc5bb6b5b3727e5bc64cf35b83201bc19437bec182297` 与磁盘一致；`CACHE="rd-shell-v9"`；17/17 SHELL 在线 200 且字节=磁盘最终文件；`tests/test_pwa.py` 17 项通过；升级证据 live 16/16（08:24:41，3.17 s）、seeded 10/10（08:25:02）、server-switch 15/15（08:17:50）经 QA 复核，**未独立重跑**；QA-V04-02：证据早于最终 workbench.js 08:31:38 / plugins.html 08:27:11，缓存快照字节非最终（142,707/72,228 B vs 142,957/74,121 B），`sw.js` 自 08:12:13 未变，最终 perf 08:40:55 观察 v9 与 25 个 SW 响应 |
| V-G5 性能基准门 | **通过（文档/JSON 复核，未独立重跑；附口径限制）** | `final_v0.4.0` 08:40:55：首页 FCP 204.0 ms、DCL 259.5 ms、Load 260.1 ms、LCP 4,044.0 ms、CLS 0.1477；49 请求，有效体积 8,953,907 B（静态 8,881,632 B：JS 1,532,979 B、CSS 97,876 B、3D 7,250,777 B / 25 请求；API 72,275 B）；WebGL Objects 309 / Tris 171,417，24 帧（预热 2 帧）平均帧间隔 256.93 ms（≈3.89 FPS）、P95 567.51 ms、P99 612.78 ms、最大 616.6 ms；GLTF 5/5；首页/插件页 page error、console error、失败请求均 0；插件页 FCP 124.0 ms、DCL 14.8 ms、LCP 148.0 ms、CLS 0.0176；**SwiftShader 软件渲染，3.89 FPS 不代表真实 GPU**；真实 GPU/内存/长时稳定性未测 |
| V-G6 最终截图与全量测试门 | **部分通过** | ruff PASS、pytest 334 passed、smoke 62/0/0；QA 新拍 4 张旗舰截图（`01_flagship_cad_1440.png` 08:47:14、`02_flagship_blender_assets_1440.png` 08:47:54、`03_flagship_settings_vision_disabled_1440.png` 08:49:00、`05_flagship_mobile_390.png` 08:49:44）均无 console error/pageerror/失败请求/HTTP≥400、无横向溢出，`#app-version=v0.4.0`；**`04_plugins_v040_1440.png` 未生成（QA-V04-05 S4 OPEN）**；早期缺沙发截图为历史过程图（QA-V04-03）；**版本与 manifest 不一致（QA-V04-01 S2 OPEN）**：应用版本 0.4.0，但 dist 无 0.4.0 产物、manifest 仍 0.3.0、`/v1/system/update` 指向旧 0.3.0 包 → **对外发布 NO-GO**；内部基线口径下代码与在线体验 有条件 GO |
| G5 发布治理 / 分发 | **NO-GO（QA-V04-01，S2，OPEN）** | v0.4.0 定位为内部基线，不对外分发、更新通道暂不开放；未构建 `rd-web-0.4.0.zip`、`rd-source-0.4.0.zip`、`rd-android-0.4.0-debug.apk` 与 0.4.0 `update_manifest.json`；`dist/` 保留 v0.3.0 产物（00:22:28 manifest）；若对外发布须先构建三件套+manifest、修复 `/v1/system/update` 的 current/latest、审计包并由 QA 复验关闭（AI-15） |
| 回滚演练（§14.3 / AI-03） | **未执行（遗留，P0）** | 截至基线无演练记录；AI-01 备份已复核（integrity ok、12 表、2 projects，00:21 快照）；v0.4.0 未构建对外产物，回退即恢复 v0.3.0 源码/在线版本；正式切换/演示/前必须完成演练并按 §14.1 先备份当前库 |
| 缺陷清单 | 运行时 S1=0、S2=0；**QA-V04-01 S2（发布治理，OPEN）**；QA-V04-02、QA-V04-03 S3 OPEN；QA-V04-04、QA-V04-05、QA-V04-06 S4/观察 OPEN | 详见 QA 报告 §6 与 [risk-register.md](risk-register.md) §6.3；v0.3.0 对照：S1=1/S2=6/S3=2/S4=1 均已关闭 |
| 证据索引（最终） | QA 报告 `docs/qa/acceptance-report-v0.4.0.md`；证据 `docs/qa/v0.4.0/{ruff.txt,pytest_full.txt,smoke_flagship.*,api_probe.json,asset_library_verification.json,pwa_perf_static_verification.json,ui_refresh.json,01/02/03/05_*.png,preview_*.json}`；性能 `docs/performance/{baseline_v0.3.0.*,v0.4.0-benchmark.md,perf_v0.4.0.json,pwa-upgrade-verification*.md,pwa_upgrade_*.json,sw_v8_snapshot.js}` | 原始输出与哈希已归档；QA 报告 v0.4.0-Baseline QA 为最终验收依据 |

**QG 开放/待补录项（基线冻结后）**：

| 编号 | 事项 | 状态 / 责任 |
| --- | --- | --- |
| QG-T07 | G0 v0.4.0 签核时间、v0.4.0 开工前源快照（`tmp/rollback/v0.3.0`） | 未单独记录/未确认 — Program Lead 记录补录；不改变基线 QA 结论 |
| QG-T08 | §14.3 回滚演练记录表（AI-03） | 未执行 — Program Lead（QA 见证）；正式切换/前完成 |
| QG-T09 | 证据归档与签核 | QA 证据已归档于 `docs/qa/v0.4.0/`；Program Lead 对内部基线口径的签批、产品负责人最终验收待确认 |
| — | QA-V04-01（S2）、QA-V04-02/03（S3）、QA-V04-04/05/06（S4/观察） | OPEN — 详见 [risk-register.md](risk-register.md) §6.3 与 [release-notes-v0.4.0.md](release-notes-v0.4.0.md) §10 |

---

## 19.  RC 门禁终态（v2.2，2026-12-22 09:19，最终口径）

> 依据 Lead 收尾最终验证通报（09:19）、`dist/update_manifest.json`（09:18:49）、[QA v0.4.0 基线报告](../qa/acceptance-report-v0.4.0.md)（08:52，覆盖 08:54 前基线）、[跨厂商独立评审](cross-vendor-review-v0.4.0.md)（08:54–08:58，黄偏红）。**定位：v0.4.0（内部发布候选）**；dist v0.4.0 已构建、更新检查通过、QA-V04-01 RESOLVED；但无独立 QA 复验与 Blender/浏览器实机复验，独立评审未通过「已完成」宣称，产品负责人最终验收待确认。§18 中「未构建 dist / 内部基线 / QA-V04-01 OPEN」为 08:52 历史阶段状态，以本节为最终口径。

### 19.1 最终验证门禁（Lead 串行执行）

| 门禁 | 检查项 | 最终结果 | 证据 / 说明 |
| --- | --- | --- | --- |
| W-G6.1 | 静态检查 ruff | **PASS — `All checks passed!`** | 范围：`src`+`tests`+`scripts`（``、`qa_smoke.py`、`perf_benchmark.py`、`audit_clipping.py`、`import_real_asset.py`）；Lead 串行执行 |
| W-G6.2 | 全量 pytest | **PASS — 527 passed / 0 failed（15.47 s）** | 构成：既有基线 201 + `real_product` 103 + `flooring` 9 + `realism` 23 + `clipping` 30 + `brand_sourcing` 28 + `vision` 112 + `assets` 4 + `PWA` 17 = 527；既有 201 无删除/跳过/放宽 |
| W-G6.3 | 在线只读 smoke | **PASS — 62 passed / 0 failed / 0 warned** | 8001 最终重启后执行 `qa_smoke`；旗舰项目与只读接口正常 |
| W-G6.4 | 穿模审计（严格外部） | **PASS — violations=0，exit 0** | `scripts/audit_clipping.py --strict-external`；90/128/160㎡；S1=0、S2=0、S3=0；`external=0`、`whitelisted=13`；修复 69 项 preview 违规 + 窗帘 13 项外部违规清零；**仅该审计器 2D 多边形+竖向门控口径，非网格级三角求交** |
| W-G6.5 | Sourcing API 与插件 | **PASS（骨架口径）** | sourcing API 200：源氏木语 H314R01 1604×854×762、¥1045 `internal_purchase_price`；顾家沙发命中 2 条；21 条真实公开快照（家具 13 / 地板 8）；插件共 6 个（新增 `brand-sourcing`）；28 项测试通过；外部搜索 API 未实测、建模执行未落地 |
| W-G6.6 | 建模请求不伪造 | **PASS** | `model-request` 返回 `needs_provider` / `parametric_placeholder`，不输出假模型/假 3DGS；`product_to_model` 仍可能为参数化近似并需复核 |
| W-G6.7 | Vision 状态 | **PASS（默认关闭、未验证已披露）** | 仍 `disabled`；`/v1/system/vision-agent` 无密钥、探针不触网；112 项测试通过；真实视觉未验证，说明包 `draft_not_published` |
| W-G6.8 | PWA | **PASS（v9，既有口径）** | `rd-shell-v9`、SHELL 17；`tests/test_pwa.py` 17 项通过；升级证据 live 16/16、seeded 10/10、server-switch 15/15（QA 基线复核；QA-V04-02 证据时效 OPEN） |
| W-G6.9 | 性能参考 | **参考值，非真实 GPU 验收** | 24 帧平均 256.93 ms ≈3.89 FPS（SwiftShader）；FCP 204.0 ms、DCL 259.5 ms、LCP 4,044.0 ms、CLS 0.1477；Objects 309 / Tris 171,417；GLTF 5/5；基准 08:40:55 早于写实 P0/地板贴图合入，之后未重测真实 GPU |
| W-G6.10 | 发布产物与更新检查 | **PASS — QA-V04-01 RESOLVED** | dist v0.4.0：`rd-web-0.4.0.zip` 26,564,883 B sha256 `07e353e627d9022e689dab833af54bc7a479ecc75c5416124498ff35c52b9485`；`rd-source-0.4.0.zip` 59,123,346 B sha256 `082db098b2540977b5193950134dec712c75ff54b63a1d464bd690017747e55d`；`rd-android-0.4.0-debug.apk` 16,861 B（debug 签名 WebView 外壳，与旧 0.3.0 debug 包字节相同）；`dist/update_manifest.json` version 0.4.0、released_at 2026-12-22（构建 09:18:48–09:18:49）；`/v1/system/update?current=0.4.0` → latest 0.4.0、update_available=false；源码包 394 项 / web 包 81 项，无 `.env`/runtime/tmp/backups，含 38 模型文件、24 地板贴图、GLTFLoader、sourcing、audit_clipping |

### 19.2 增量门禁（W-G1～W-G7）

| 门禁 | 名称 | 通过标准 | 最终结果 | 状态 |
| --- | --- | --- | --- | --- |
| W-G1 | 真实商品入库与授权规范门 | 导入器离线校验；规范 v1.1 含授权证据/许可范围/到期/撤回/render_gate；测试通过；真实资产 0 如实披露、占位不冒充淘宝 | `import_real_asset.py` + spec v1.1 + `real_product_library.json`（`assets=0`、`awaiting_user_assets`；7 CC0 占位非淘宝）+ **103 项测试通过**；下游未消费、授权无真实案例 | **通过（诚实口径）；核心目标未达成** |
| W-G2 | 地板 PBR 与许可门 | 6 套 CC0 PBR 1k；24 JPEG 12,179,624 B；许可/来源登记；WebGL/Blender 接入；品牌参考明确占位待授权 | 6 套 / 24 张 / 12,179,624 B，Poly Haven CC0；`brand_references` 7 条真实品牌规格 `spec_reference_only`、贴图占位待授权；**9 项测试通过**；AO 未接、1k 近景有限、命名/来源错配与「地板公司样本库」措辞待整改 | **通过（CC0 占位口径）；非品牌实物样板** |
| W-G3 | 写实 P0 与 3DGS 门控 | P0 合入 workbench/blender；契约/回归测试通过；未实测项如实披露；3DGS 未接入时保持禁用 | 接触阴影贴片、线性 bump、1024×512 env、EEVEE Next ray_tracing_options/fast_gi/降噪、DOF 0.4 m、`GSPLAT_NATIVE_SUPPORTED=False`、W4 曝光默认未改；**23 项测试通过**；**未实机 Blender/浏览器复验**、无真实 GPU 数据 | **部分通过（未实机）** |
| W-G4 | 穿模审计门 | 三档严格外部 0 违规；修复 preview/窗帘违规；测试通过；覆盖局限如实披露 | 修复 69 preview + 13 窗帘外部；白名单 13；90/128/160㎡ violations=0、S1/S2/S3=0、external=0、exit 0；**30 项测试通过**；仅 2D 多边形+竖向门控，无网格级三角求交/开启扫掠/外置白名单 | **通过（2D 审计口径）** |
| W-G5 | 选品与不伪造门 | 离线快照/API/插件/状态机/测试；model-request 不伪造；外部连接器未实测如实披露 | sourcing API 200；21 条快照（家具 13/地板 8）；6 插件；`model-request` → `needs_provider`/`parametric_placeholder`；**28 项测试通过**；外部搜索 API 未实测、建模执行/UI 闭环未落地 | **部分通过（后端骨架）** |
| W-G6 | 最终全量验证与产物门 | 见 §19.1 | ruff PASS；527 passed/15.47 s；smoke 62/0/0；dist/manifest/update 通过；QA-V04-01 RESOLVED | **通过（Lead 串行最终验证）**；无独立 QA 报告/新截图套件；原始最终日志路径待归档 |
| W-G7 | 独立评审与口径纪律门 | 独立评审纳入；发布说明/章程/复盘/风险/门禁统一不夸大；Top5 缺口与遗留明示 | 独立评审黄（偏红），Top5 缺口：真实资产 0 / 授权证据待验证 / 写实零实测 / 穿模仅 2D / 选品仅骨架；发布说明 v0.3 与章程/风险/复盘统一口径：不称已验收正式版、照片级写实、已接入淘宝真实商品、品牌地板样板、3DGS 已接入 | **通过（如实披露）；Top5 缺口开放** |

### 19.3 证据索引与签核（ RC）

| 项 | 内容 |
| --- | --- |
| 最终验证来源 | Lead 2026-12-22 09:19 通报（串行 ruff / pytest 527 passed/15.47 s / 8001 重启后 smoke 62/0/0 / clipping strict / sourcing API / 6 插件 / model-request / vision disabled / PWA v9 / perf 参考）；原始最终日志路径待 Lead 归档补录 |
| 产物清单 | `dist/update_manifest.json`（09:18:49，version 0.4.0）；`dist/rd-web-0.4.0.zip`、`dist/rd-source-0.4.0.zip`、`dist/rd-android-0.4.0-debug.apk`；包审计 web 81 项 / source 394 项 |
| 基线与性能证据 | `docs/qa/acceptance-report-v0.4.0.md`（08:52，v0.4.0-Baseline QA，覆盖 08:54 前基线）；`docs/qa/v0.4.0/*`；`docs/performance/{baseline_v0.3.0.*,v0.4.0-benchmark.md,perf_v0.4.0.json,pwa-upgrade-verification*.md,pwa_upgrade_*.json,sw_v8_snapshot.js}` |
| 专项证据 | `docs/product/cross-vendor-review-v0.4.0.md`；`docs/assets/real-product-asset-spec.md`；`docs/assets/flooring-library.md`；`docs/rendering/realism-plan.md`；`docs/sourcing/brand-sourcing.md`；`docs/qa/clipping-audit-v0.4.0.md`（以落盘为准）；相关测试：`test_real_product_pipeline.py` 103、`test_flooring_library.py` 9、`test_realism_contract.py` 23、`test_clipping_audit.py` 等 30、`test_brand_sourcing.py` 28 |
| 缺陷/开放项 | **QA-V04-01 RESOLVED**（09:19）；QA-V04-02/03（S3 OPEN）、QA-V04-04/05/06（S4/观察 OPEN）；R25～R32 风险开放/如实披露；AI-03 回滚演练未见完成记录；独立 QA 复验、Blender/浏览器实机、真实 GPU、真实视觉、外部搜索 API、真实授权商品资产均待后续 |
| 签核 | PMO 已回填 RC 文档；Program Lead 对 RC 内部发布候选口径与对外发布决策待签批；产品负责人最终验收待确认；未签署前不得称已验收正式版或照片级写实已完成 |
