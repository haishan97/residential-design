# Residential Design 产品升级项目风险台账

| 项目 | 内容 |
| --- | --- |
| 文档编号 | RD-PMO-RR-004 |
| 版本 | **v2.2（v0.3.0 终稿归档 + v0.4.0 基线终态 +  RC 风险增量，2026-12-22 09:19）** |
| 编制 | PMO（pmo-lead，v1.0–v1.2）；PMO（pmo-v04，v2.0 增量、v2.1 基线终态、v2.2  RC 增量） |
| 批准 | Program Lead（lead）— **已批准，2026-12-21**（v0.3.0 口径）；v0.4.0 增量/终态与风险待签批 |
| 日期 | 2026-12-21（初版）；2026-12-22 终态归档；v0.4.0 基线 QA 终态 08:52； RC 增量 09:19 |
| 关联文档 | [项目章程](project-charter.md) · [RACI](raci.md) · [一日作战计划](one-day-execution-plan.md) · [质量门禁](quality-gates.md) · [发布说明 v0.3.0](release-notes-v0.3.0.md) · [复盘记录](retrospective-v0.3.0.md) · [v0.4.0 章程](v0.4.0-charter.md) · [发布说明 v0.4.0](release-notes-v0.4.0.md) · [复盘记录 v0.4.0](retrospective-v0.4.0.md) |

> **阅读说明**：§1–§5 为 v0.3.0 风险台账终稿（历史基线，保持原样）；§6.1–§6.3 为 v0.4.0 基线阶段记录（08:52 冻结）；**§6.4 为 RC 终态（09:19 最终口径，新增 R25～R32、更新 QA-V04-01 为 RESOLVED、列出遗留）**；§7–§8 为更新记录。v0.4.0 现定位为** RC（内部发布候选）**：dist v0.4.0 已构建、manifest 0.4.0、更新检查通过；未独立 QA 复验/未实机复验，独立评审黄（偏红），产品负责人最终验收待确认。

---

## 1. 评估口径

| 维度 | 高 | 中 | 低 |
| --- | --- | --- | --- |
| 概率 P | 很可能发生（>50%） | 可能发生（20%–50%） | 较少发生（<20%） |
| 影响 I | 阻塞发布／核心演示失败／数据或密钥安全／几何或契约错误 | 局部返工、体验降级、需偏离说明 | 轻微不便、可在后续迭代处理 |

**等级**：红 = 极高（高概率 × 高影响）；橙 = 高（高 × 中，或中 × 高）；黄 = 中（中 × 中，或单维高、另一维低）；蓝 = 低（低 × 中及以下）。

**管理规则**

- **责任人**为风险的第一应对人（非 PMO）；PMO 负责登记、跟踪与升级提醒。
- 每个门禁（G0–G5）评审一次台账：更新概率/影响/状态，新增风险追加编号，不删除历史记录。
- **状态**：`开放`（尚未采取足够措施）／`监控中`（措施已执行，持续观察触发信号）／`已缓解`（触发信号消失且经门禁验证）／`已发生`（转为问题，按缺陷分级处理并记录应急结果）／`已关闭`。
- 任一「红」或「橙」风险触发信号出现，责任人须在 15 分钟内报告 Program Lead，并在门禁记录中写明处置结果；不得静默接受。
- **终态（2026-12-22 M6 归档）**：16 条风险中 **10 条已关闭（已缓解）**：R01、R02、R03、R04、R10、R11、R12、R13、R14、R16；**1 条已缓解（持续监控）**：R06；**5 条遗留（非阻断）**：R05、R07、R08、R09、R15。每条终态均附证据；遗留项全部对应 [复盘记录](retrospective-v0.3.0.md) §6 行动项与 §7 移交清单。无「开放」或「已发生未处置」项。
- 历史过程状态（2026-12-21 23:20 巡检）：7 条监控中、9 条开放、0 条关闭；终态变更见 §4.2 与 §5。

## 2. 风险台账

| ID | 风险（原因 → 事件 → 后果） | 类别 | P | I | 等级 | 触发信号 | 缓解措施（预防） | 应急措施（发生） | 责任人 | 关联门禁 | 状态 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| R01 | 墙体拓扑改动改变几何语义或墙段数量 → CAD 图层、Blender 场景与前端 Three.js 消费不一致 → 图纸/渲染出现错墙、丢墙、穿模 | 几何/集成 | 高 | 高 | **红** | 拓扑改动后 CAD/Blender 输出墙体数量、坐标或厚度与预览不符；下游报错；`test_preview_*`/`test_blender`/`test_autocad` 失败 | M1 冻结 Scene IR 墙体字段语义（内外墙、墙厚、`renderable`、交点关系）；优先在生成阶段去重合并、保持下游消费字段不变；新增 `tests/test_wall_topology.py` 并补 CAD/Blender 消费一致性断言；同一演示项目预览→CAD→Blender/WebGL 对拍 | 回退 `preview.py`（必要时 `cad_ingest.py`）到回滚快照；以兼容字段输出旧结构；窗口内无法保证一致性则阻断 G3 与发布，不发布几何改动 | Geometry Lead（Lead 监督） | G2 / G3 / G4 | **已关闭（已缓解）** — 2026-12-21 最终门禁通过：90/128/160㎡ 零长度/重复/共线重叠/内部交叉=0、连通=1、悬空=0；门窗 6/7/8 全部 pass；`test_wall_topology.py` 9 项 + `test_preview_cameras.py` 4 项 + `test_preview_layout_clearance.py` 5 项全绿；QA 报告 §5、`final2_pytest_full.txt`、`smoke_final.txt` |
| R02 | 材质/资产目录重命名或删除 ID → 测试锚定 ID 失效、案例库与智能体输出 `catalog_id` 无法解析、许可校验阻止启动 | 软装/契约 | 高 | 高 | **红** | `test_agents.py:47`（`sofa_3seat_modern`）、`test_furniture_studio.py:80`、`test_preview_scene_commands.py:82,163,170`（`mat_oak`、`sofa_3seat_modern`、`mat_linen_green`）、`test_catalog.py`、`test_licensing.py` 任一失败（行号为 2026-12-21 盘点快照）；启动日志提示许可校验失败 | M1 冻结既有 ID 集合：只改显示名、配色、材质参数、几何表现，或追加新 ID；不删不改被引用 ID；新增/改名须走 CR 同步 `asset_licenses.json`（不在 Interior Lead 写入边界内）；启动自检 + `test_licensing` 必须全绿 | 恢复旧 ID 或提供别名映射；回滚 `asset_catalog.json` 与许可文件到快照；未完成登记的素材先从目录移除 | Interior Lead（Lead 负责许可 CR） | G1 / G2 / G3 | **已关闭（已缓解；期间触发 S1 缺陷 QA-D06 已闭环）** — 18 材质 / 24 资产 ID 全部保留（`test_interior_style.py::test_catalog_keeps_every_material_and_asset_id` 通过）；目录新增顶层 `design_language` 致 `/v1/catalog/assets` 响应校验 500（D06），Lead 于 23:31:51 修复 `api.py`/`catalog.py` 返回注解后离线与在线均通过（QA 报告 §6）；`asset_licenses.json` 覆盖 18/24，`test_licensing` 通过 |
| R03 | 前端大幅重构改动 DOM ID、事件或文案锚点 → `test_web_shell.py` 或 `app.js`/`workbench.js` 交互失效、功能入口丢失、控制台报错 | 前端/契约 | 中 | 高 | **橙** | `test_web_shell.py` 失败（「插件工作台」「plan-from-description」、`rd-shell`、`/v1/`、manifest 等）；浏览器控制台 JS 报错；按钮/面板无响应；插件页或远程家具入口丢失 | M1 由 UX 与 Interior 对齐并冻结 DOM/事件契约清单；保留既有 ID、`data-*` 属性与接口调用，优先「换皮不换骨」、增量修改而非整体重写 `app.js`；每轮改动后跑定向 pytest + 浏览器冒烟 | 回退 `app.js`/`styles.css`/`index.html`/`plugins.html` 到快照；必要时以旧结构套新样式保证可用；S1/S2 未清零阻断 G4 | UX Lead | G1 / G2 / G4 | **已关闭（已缓解）** — `test_web_shell.py` 与 `test_release_quality.py` 的 DOM/静态资源/导入契约全部通过；在线 `/` DOM 27/27、`/plugins` DOM 16/16、14 个本地资源 200；`final_inspection.json` `problems=[]`、console/pageerror/失败请求=0；D05（插件页旧主题）已关闭（QA 报告 §5） |
| R04 | 多角色共享同一工作区并行写入 → 工具整文件重写或格式化覆盖他人改动、相邻文件（`web/`、`tests/`）越界 → 返工或功能丢失 | 并发/协作 | 高 | 高 | **红** | 同一文件出现非本人改动；`git status` 出现写入边界外文件；测试因他人半成品失败；文件被整体重写或行尾批量变化 | 任务板声明 write scope 并互不重叠：`workbench.js` 归 Interior、`app.js`/`styles.css`/`index.html`/`plugins.html` 归 UX、`preview.py` 归 Geometry、QA 只写自己的测试与脚本、PMO 只写 `docs/product/`；写前读取最新内容、优先定点 edit；不跑全仓格式化；关键文件改动前后记录哈希；集成由 Lead 统一审查 | 以快照/哈希对比定位丢失改动并人工合并；冲突文件由归属方在最新版本上重做；无法合并时由 Lead 裁决以基线 + 必要改动重建，并记入 CR | 全体（Lead 审查，PMO 记录） | G1 / G3 | **已关闭（未发生已记录的覆盖事故）** — 并行期间由门禁捕获的 D06/D08/D09 均定位责任方并修复复测（QA 报告 §7）；最终工作区 30 个修改/删除 + 46 个未跟踪条目，全量 201 passed、ruff 全过；无因文件覆盖导致的回滚记录 |
| R05 | 外接智能体不可用或异常（平台限流、401/403、超时、版本漂移）→ 真实语义链路演示失败、探针不通过；超时 180 s、重试 1 次，单次探针最坏约 360 s 量级 | 外部依赖 | 中 | 高 | **橙** | `/v1/system/agent/probe` 非 ok；`app_version` ≠ v1.0.1；401/403 `NotEnabled`；请求超时；日志出现「外接智能体回复生成失败」并回退确定性摘要 | M0 登记 v1.0.1 基线；探针前先 `GET /v1/system/agent` 查状态；每窗口真实探针 ≤3 次；确认 `.env` 密钥有效（不打印、不入库）；准备 `DESIGN_AGENT_MODE=mock` 仅作离线 UI 演示兜底；演示前避开平台高峰 | 不在门禁中反复重试；区分平台故障与本服务故障并如实记录；发布说明标注外部依赖可用性；离线演示可切 mock，但必须声明结果非真实语义 | QA Lead（执行）/ Lead（裁决） | G5 | **遗留（外部依赖，非阻断）** — 最终只读门禁未调用专用 `POST /v1/system/agent/probe`（QA 报告 v1.1 §1.2）；已验证 `GET /v1/system/agent` 200、`mode=external`、`credentials_available=true`、`vision_enabled=false`、无明文凭据，智能体包 v1.0.1 签名/提示词/dist 副本完整性，以及 23:58:49–23:59:03 真实外接智能体专业总结消息链路（返回模型「住宅设计语义服务智能体@v1.0.1」，项目升至 spec v2 / messages=4，QA 报告 v1.1 §2、§7）；专用探针列发布后验证（AI-02） |
| R06 | 视觉能力缺失被误表述为已交付 → 用户/评审方期望落空，可信度受损 | 能力边界/沟通 | 中 | 高 | **橙** | 界面、文档或演示出现「识图」「照片直出平面图」「1:1 建模」等表述；插件返回 `needs_provider` 被隐藏或当故障处理；家具定制未标注 `heuristic` | 章程列为范围外；保持 `DESIGN_SEMANTIC_AGENT_VISION_ENABLED=false`；界面与文档如实标注 `heuristic`、需复核、`needs_provider`；发布说明单列能力边界 | 立即更正文案与演示口径；QA 记为 S2 误导性表述；不通过改配置或伪造结果「补齐」能力 | Lead / UX Lead | G4 / G5 | **已缓解（持续监控口径）** — `/v1/system/agent` 返回 `vision_enabled=false`；README 与 QA 报告均如实说明文本模型、图片任务启发式/`needs_provider`；发布说明「已知限制」再次披露；未出现「已具备视觉识别」表述 |
| R07 | 性能回退：拓扑计算、WebGL 材质灯光、Blender 渲染或新增测试变重 → 首屏卡顿、渲染超时、pytest 超出计划阈值 20 s | 性能 | 中 | 中 | **黄** | pytest 全量耗时明显高于基线约 5.5 s 或 >20 s；预览/首屏卡顿；Blender 渲染超时或内存异常；浏览器出现长任务 | 拓扑算法保持近线性并避免重复计算；WebGL 不引入高开销实时阴影/超大纹理；Blender 在质感与耗时间取平衡；QA 记录各门禁耗时并与基线对比 | 降级材质/阴影或回退高开销改动；非阻塞性能问题记 S3 并登记待办；阻塞演示则按 S2 处理 | Interior Lead / Geometry Lead / QA Lead | G2 / G4 / G5 | **遗留（部分缓解，非阻断）** — pytest 全量 12.71 s（首跑）/ 10.48 s（QA 00:02 刷新）/ 12.68 s（PMO）≤20 s 阈值；WebGL SwiftShader 场景 Objects 460 · Tris 137,230，最终截图成功，但帧率未量化、过程曾出现 30 s 截图等待超时（QA 报告 v1.1 §9）；低端/无硬件加速设备性能待建基线（AI-08） |
| R08 | 浏览器/PWA 缓存导致发布后仍显示旧界面或新旧资源混杂（`sw.js` 缓存名 `rd-shell-v8`，静态资源 cache-first + 后台更新） | 缓存/发布 | 高 | 中 | **橙** | 同地址出现新旧 UI 混杂；静态资源 404 或加载旧文件；截图与当前源码不一致；离线壳仍为旧样式 | 静态资源变更时评估 bump `CACHE` 版本（如 `rd-shell-v9`，`sw.js` 不属 UX/Interior 任一方边界，由 Lead 协调指派并走 CR）；保持 `/v1/` 不缓存；验收与截图使用全新浏览器上下文或禁用缓存；发布说明提示刷新 | 指导清除站点数据/硬刷新复验；必要时更新 `sw.js` 缓存名重新发布；验收结论只认清新会话截图 | UX Lead（Lead 协调 `sw.js`） | G4 / G5 | **遗留（未关闭，非阻断）** — 截至归档 `sw.js` 的 `CACHE` 仍为 `rd-shell-v8`，CR-待01 未提出；QA 以新会话完成最终截图（00:03–00:04 重拍）与在线验收，但旧缓存客户端升级后可能短暂加载旧静态资源，需硬刷新/清除站点数据；建议下一补丁 bump 缓存版本（AI-04） |
| R09 | 回滚失败或基线丢失：本次不创建 git 提交、工作区已有 27 个修改/删除与 40 个未跟踪条目；`build_release.py` 以 0.1.0 固定文件名覆盖 `dist/`；`backups/` 尚不存在 | 发布/回滚 | 中 | 高 | **橙** | 未备份旧 `dist/` 即执行发布构建；回滚时找不到旧 zip 或旧 manifest；无数据库备份；回滚后 `/health` 失败 | M1 建立回滚快照：源文件 + 旧 `dist/` 产物 + `scripts/backup.py` 在线备份，记录路径与 sha256；M5 构建前再次备份 `dist/` 并登记旧哈希；版本号策略由 Lead 决策；G5 前完成回滚演练 | 立即停止发布；按回滚预案恢复旧 `dist/` 与备份数据库（SQLite Online Backup，不直接拷贝 WAL）；无法恢复则如实上报并阻断发布 | Lead | G0 / G5 | **遗留（部分缓解，非阻断）** — 回滚快照 `tmp/rollback/m1-baseline`（237 文件）与旧产物 `tmp/rollback/dist-0.1.0`（6 文件）已建立并经 PMO 复核 sha256 一致；v0.3.0 产物以新文件名生成（00:02:20），未覆盖旧 0.1.0；但截至 2026-12-22 00:05 `backups/` 数据库备份仍不存在、正式回滚演练未执行；正式切换前必须按 runbook 备份与演练（AI-01、AI-03） |
| R10 | 范围蔓延与时间盒击穿：压缩窗口内三线并行，临时需求或顺手重构挤占 QA 与发布预算 | 进度/范围 | 中 | 中 | **黄** | 阶段超时 20%；出现范围外文件改动；任务板新增未批准事项；token 达阶段配额 80% 而退出条件未满足 | 章程列明范围外清单；M1 冻结后一律走 CR；PMO 按阶段配额预警；优先保障 S1/S2 与核心演示链路；S3/S4 与非关键优化移入待办 | Lead 立即缩范围、冻结非必要改动；必要时降级为「演示候选」并如实记录未完成项，不降低门禁标准 | Lead / PMO | 全门禁 | **已关闭（已缓解）** — 实际压缩窗口 2026-12-21 22:53 启动至 2026-12-22 00:02:20 发布构建完成（约 69 分钟）；范围收敛为 v0.3.0 发布候选，未关闭项（真实探针、DB 备份/回滚演练、缓存 bump、WebGL 帧率基线等）全部登记为遗留/待办，未临时扩范围 |
| R11 | 视觉评审主观或截图不可复现：缺少客观检查项，视口、字体、数据不同导致结论争议 | 验收/视觉 | 中 | 中 | **黄** | 评审意见无检查项依据；截图无法复现；不同视口布局崩坏；仅单人主观认可 | M1 固定演示项目、视口矩阵（沿用历史回归视口：桌面 1440×900、1024×768，移动 390×844）与截图命名/时间戳；评审清单覆盖层级、对比度、溢出、空状态、状态徽标、跨页一致性；保留改前/改后对照；邀请产品负责人参与关键评审 | 争议项由 Lead 裁决并记入已知问题；不通过项按 S3 处理，影响核心演示的按 S2 阻断 G4 | UX Lead（Lead 裁决，QA 记录） | G4 | **已关闭（已缓解）** — QA 最终截图 8 张 `docs/qa/screenshots/final_01…08*.png` 于 2026-12-22 00:03:24–00:04:57 以最终 CSS（`styles.css` 23:58:10）+ spec v2 重拍；`final_inspection.json`（00:04:57）`problems=[]`；1440×900 与 390×844 无横向溢出；**QA 报告 v1.1（00:05 证据刷新）确认 QA-O03 CLOSED、S4=0**（00:04:19 重拍 `final_07_plugins.png` 单行徽标，PMO 目检一致） |
| R12 | 许可与素材合规：新增/改名素材未在 `asset_licenses.json` 登记阻止启动；内置素材 `Project-Internal-Demo-1.0` 不可商用；CC BY 需署名 | 合规/许可 | 中 | 高 | **橙** | 启动许可校验失败；`test_licensing.py` 失败；新增材质/资产无许可条目；发布说明暗示可商用 | 尽量在既有 18 项材质、24 项资产范围内重构；新增或改名一律 CR 并由 Lead 指派同步登记；`test_licensing` 全绿；发布说明保留许可边界 | 移除未登记条目或补登记；许可不明素材一律回退到快照 | Interior Lead / Lead | G1 / G2 / G5 | **已关闭（已缓解）** — `asset_licenses.json` 覆盖目录 18 材质 / 24 资产、无未登记项；`test_licensing.py` 在全量 201 项中通过；发布说明保留 `Project-Internal-Demo-1.0` 不可商用、不可再分发及在线资产署名限制 |
| R13 | 验收证据失真或环境不一致：8000/8001 可能是未加载新代码的旧进程；`docs/testing.md` 为迁移前历史记录（150 条）；并发编辑中结果漂移 | 证据/环境 | 中 | 高 | **橙** | 服务响应与当前源码不符；证据无时间戳/执行人；引用历史文档数字；门禁前后 pytest 结果不一致 | 门禁前冻结代码并重启测试实例；证据记录命令、时间、执行人、退出码与摘要；只引用当次输出；PMO 审核证据索引；8001 发现/演示项目仅作只读验证；不使用历史文档作验收依据 | 判定证据无效并重跑，以重跑结果为准；不接受口头「已完成」；关键门禁在代码冻结后一次性采集 | QA Lead / PMO | G0–G5 | **已关闭（已缓解）** — 最终 8001 进程 pid 72680 启动于 23:51:44，晚于全部被测源码 mtime（最晚 `styles.css` 23:49:56；其后 23:58:10 为最终微调并已重拍截图）；QA 报告 v1.1（00:05 证据刷新，结论不变 GO）+ `final3_*`（00:02 刷新）/`final2_*`（首跑）+ `smoke_final.*`（00:02:38，spec v2）归档；PMO 2026-12-22 00:03 独立复跑 ruff 通过、pytest 201 passed（12.68 s）、`/health` 200（pid 72680）；文档同步遗留：`docs/testing.md` 历史条数、QA 报告头部「被测产品 v0.1.0」字样待同步（AI-05、AI-06） |
| R14 | 演示数据或运行库污染/丢失：测试写入运行数据库、误操作真实项目、演示初始状态不可复现 | 数据安全 | 低 | 高 | **黄** | 测试使用 `data/runtime` 运行库；演示项目版本号异常跳变；SQLite `database is locked` | 测试使用临时库或隔离 `project_id`；演示前用 `scripts/backup.py` 备份数据库与 `user_assets.json`；不直接拷贝 WAL 文件；固定演示脚本与初始版本 | 停止服务 → 恢复备份 → `health.ps1` 检查 → 重建演示项目；记录为 S1 数据事件 | QA Lead / Lead | G4 / G5 | **已关闭（已缓解）** — QA 仅在 8001 隔离发现项目（`prj_9f752736e5e24a74ac7bf25fb2e179e7`，tmp discovery 库）只读验证，8000 真实运行库全程未访问、未修改（QA 报告证据口径 4 与 §9）；正式切换前备份要求并入 R09 与运维 runbook |
| R15 | 原生渲染工具链不可用：Blender 5.2 / AutoCAD 2013 仅 README 记载本机检测，演示环境缺失导致 `.blend`/PNG 或 DWG/PDF 无法现场生成 | 环境/依赖 | 低 | 中 | **蓝** | 渲染或导出接口报可执行文件未找到、COM 不可用、超时 | M1 实测路径与版本并记录；ezdxf 可独立生成 DXF/PDF；演示前预热并缓存渲染产物；WebGL 作为交互兜底 | 如实标注原生渲染「未验证/不可用」；演示切换 WebGL 与既有导出物；不伪造渲染结果 | Interior Lead（Blender）/ Lead（AutoCAD）/ QA | G3 / G4 / G5 | **遗留（部分验证，非阻断）** — 原生 Blender 4 视图 `docs/release/v0.3.0-rc/visuals/native_{living,bedroom,dining,overview}.png` 已产出（interior-lead 自测 exit 0、约 14 s，QA 未独立复跑）；QA 对材质预设做静态校验并实测 WebGL；AutoCAD/ODA 真实导出未纳入最终门禁（QA 报告 §1.2、§9）；建议设计团队抽检成图并补独立验证（AI-08） |
| R16 | 密钥或敏感信息泄露：文档、截图、日志或发布包误带 `.env`、API Key、令牌 | 安全 | 低 | 高 | **黄** | 截图或文档出现密钥；发布包包含 `.env` 或 `data/runtime`；日志打印 token | 发布脚本排除 `.env`、数据库、缓存；文档只写变量名与占位符；截图脱敏；发布包抽检文件清单 | 立即撤回产物/文档并轮换密钥（由用户/Lead 执行）；按 S1 安全事件记录与复盘 | Lead / PMO | G5 | **已关闭（已缓解）** — PMO 复核回滚快照不含 `.env`/`data`/`dist`/`tmp`；QA `/v1/system/agent` 响应无明文凭据；PMO 审计发布包：`rd-web-0.3.0.zip` 17 项、`rd-source-0.3.0.zip` 227 项，均无 `.env`、`data/runtime`、`*.db`、`tmp/`、`backups/` 等敏感条目；文档与截图未发现密钥 |

## 3. 重点风险摘要（供 Program Lead 决策）

| 优先级 | 风险 ID | 一句话 | 必须拿到的缓解证据 |
| --- | --- | --- | --- |
| 1 | R01 | 墙体拓扑改动必须对 CAD/Blender/前端三端同时成立 | 同一演示项目的预览、CAD、Blender/WebGL 一致性记录 + 拓扑回归测试 |
| 2 | R02 / R12 | 目录可以变美，但不能改坏被引用的 ID 与许可登记 | 锚定 ID 用例全绿 + 启动许可校验通过 |
| 3 | R04 | 并行写入是本次最高概率的工程风险 | `git status` 对照写入边界无越界；集成 diff 经 Lead 审查 |
| 4 | R09 / R08 | 没有 git 提交兜底，回滚与缓存必须靠预案 | 回滚包、旧产物哈希、回滚演练记录；清缓存后的新会话截图 |
| 5 | R05 / R06 | 外部智能体可用性不由我们控制，能力边界必须如实说 | 探针响应原文（脱敏）+ 发布说明能力边界条款 |

## 4. 本次盘点观察到的既存信号（事实，非预测）

| 观察 | 来源 | 对应风险 |
| --- | --- | --- |
| 工作区非干净：27 个已跟踪文件修改/删除，40 个未跟踪条目；本次不提交 | `git status --porcelain`（2026-12-21 盘点） | R04、R09 |
| `backups/`、`tmp/rollback/` 尚不存在，尚无回滚包 | 文件系统检查 | R09、R14 |
| `dist/` 旧产物为 0.1.0（2026-11-25），与 `pyproject.toml` 同版本，发布构建将同名覆盖 | `dist/update_manifest.json`、`scripts/build_release.py` | R09 |
| `sw.js` 缓存名为 `rd-shell-v8`，静态资源采用 cache-first + 后台更新 | `src/residential_design/web/sw.js` | R08 |
| 测试硬编码锚定 `sofa_3seat_modern`、`mat_oak`、`mat_linen_green` 等目录 ID | `tests/test_agents.py:47`、`test_furniture_studio.py:80`、`test_preview_scene_commands.py:82,163,170` | R02 |
| 启动时校验目录条目均已在 `asset_licenses.json` 登记，未登记阻止启动 | `docs/ops/runbook.md` §7 | R02、R12 |
| 外接智能体为文本模型 `external text model`，视觉默认关闭；超时 180 s、重试 1 次 | `agent.json`、README、`.env` 配置说明 | R05、R06 |
| 8000 与 8001 两个实例在盘点时均返回 `/health` 200；若门禁前不重启，可能仍加载旧代码 | HTTP 探测（2026-12-21） | R13 |

### 4.1 阶段进展更新（2026-12-21 23:19–23:20 巡检，非门禁结论）

| 观察 | 来源 | 对风险状态的影响 |
| --- | --- | --- |
| Program Lead 于 2026-12-21 批准 `project-charter.md`、`raci.md`、`quality-gates.md` 并签核 G0；CR-03 批准目标版本 v0.3.0（Professional Release Candidate） | Lead 通知；`docs/product/` 签批记录 | 治理基线生效；R09 的版本覆盖风险受控 |
| 回滚快照 `tmp/rollback/m1-baseline`（237 个文件）与旧产物备份 `tmp/rollback/dist-0.1.0`（6 个文件）已建立；旧 web/source/apk/manifest 的 sha256 与 `dist/` 原件一致；快照不含 `.env`、`data/`、`dist/`、`tmp/` 等 | PMO 23:20 文件系统与哈希核对 | R09 → 监控中；R16 → 监控中 |
| `backups/` 仍不存在；回滚演练尚未执行 | 文件系统检查 | R09 缓解未完成，保持监控 |
| `asset_catalog.json` 仍为 18 项材质 / 24 项资产；锚定 ID `mat_oak`、`mat_linen_green`、`sofa_3seat_modern` 均在；`asset_licenses.json` 登记 18 项材质 / 24 项资产，与目录差集为空 | PMO 23:19 只读脚本核对 | R02、R12 → 监控中（最终以 G2 为准） |
| `preview.py`、`blender_worker.py`、`asset_catalog.json`、`web/index.html`、`web/styles.css`、`web/app.js`、`web/workbench.js` 在 `git diff --stat` 中有改动；`tests/test_wall_topology.py`、`tests/test_interior_style.py`、`tests/test_release_quality.py` 尚未落盘 | `git diff --stat`、文件存在性检查（23:19–23:20） | R01、R03 → 监控中；R04 保持开放 |
| `scripts/qa_smoke.py` 已落盘；`docs/qa/evidence/` 已有 `baseline_pytest.txt`、`baseline_ruff.txt`、`preview_baseline.json`、`preview_baseline_live.json`、`smoke_baseline.json`、`smoke_baseline.txt`；`docs/qa/acceptance-report.md` 尚未落盘 | 文件清单 | R13 → 监控中 |
| `sw.js` 缓存名仍为 `rd-shell-v8`；CR-待01 尚未提出 | 只读检查 | R08 保持开放 |
| `pyproject.toml` 与 `config.py` 的 `app_version`：23:20 巡检时仍为 0.1.0 / 0.2.0；**23:25 复核已由 Lead 更新为 0.3.0（CR-03 生效）** | 只读检查 | 版本一致性风险下降；正式发布构建尚未执行，产物命名与 manifest 仍由 G5 核对 |

### 4.2 终态归档证据（2026-12-22 00:02–00:08，PMO 独立复核 + QA 报告 v1.1（00:05 证据刷新）+ Lead M6 通报）

| 证据 | 结果 | 影响的风险终态 |
| --- | --- | --- |
| PMO 独立复跑 ruff / pytest | `ruff check src tests scripts/qa_smoke.py` → `All checks passed!`；全量 `201 passed in 12.68s`（QA 首跑 `final2_pytest_full.txt` 为 201 passed / 12.71 s；00:02:37 刷新 `final3_pytest_full.txt` 为 201 passed / 10.48 s；`final2_release_gate.txt` 17 passed / 1.03 s、`final3_release_gate.txt` 17 passed / 1.05 s） | R01、R02、R03、R04、R10、R11、R13 → 已关闭 |
| QA 报告 v1.1（`docs/qa/acceptance-report.md`，44,496 B，00:07:50 落盘） | 最终结论 **GO（证据刷新后结论不变）**；**S1/S2/S3/S4=0**；D01–D09 全 CLOSED、QA-O03 CLOSED；在线 smoke `smoke_final.txt` 62 passed / 0 failed / 0 warned（8001 pid 72680，00:02:38 刷新，spec v2 / messages=4；首跑 23:52:20 同为 62/0/0）；几何/家具/相机/材质/页面全 PASS | R01、R02、R03、R07、R11、R13 → 关闭或按遗留口径 |
| QA 报告 §2、§5 与 `final_inspection.json` | `GET /v1/system/agent` 200：`mode=external`、`credentials_available=true`、`vision_enabled=false`、无明文凭据；`final_inspection.json` `problems=[]`；console/pageerror/失败请求/HTTP≥400 全为 0；`/` DOM 27/27、`/plugins` 16/16；1440×900 与 390×844 无横向溢出 | R06 已缓解；R11 已关闭；R13 已关闭 |
| 最终截图重拍（2026-12-22 00:03:24–00:04:57） | 8 张 `docs/qa/screenshots/final_*.png` 以最终 CSS（`styles.css` 23:58:10）+ spec v2 / 4 条消息 / 展开的处理过程重拍；`final_07_plugins.png`（00:04:19）徽标单行（内部许可 / 用户提供 / CC0 / CC-BY）；QA 报告 v1.1 已确认 QA-O03 CLOSED、S4=0，PMO 目检一致 | R11 已关闭 |
| 发布产物与 manifest（`dist/`，00:02:20） | version 0.3.0；`rd-web-0.3.0.zip` 410,163 B `0c5f7eae…`、`rd-source-0.3.0.zip` 12,934,902 B `1f4f172b…`、`rd-android-0.3.0-debug.apk` 16,861 B `851cddc7…`；PMO 逐项核对 sha256 与 size 全部一致 | R09 部分缓解；R16 已关闭 |
| 发布包内容审计 | web 包 17 项、source 包 227 项；均无 `.env`、`data/runtime`、`*.db`、`tmp/`、`backups/` 等敏感条目；旧 0.1.0 产物未被覆盖 | R16 已关闭；R09 部分缓解 |
| 回滚与备份核对 | `tmp/rollback/m1-baseline`（237 文件）与 `tmp/rollback/dist-0.1.0`（6 文件）存在且哈希一致；**`backups/` 仍不存在**；无正式回滚演练记录 | R09 遗留（部分缓解）；R14 已缓解（8000 未触碰，切换前备份并入 R09） |
| 8001 进程与健康 | `Get-NetTCPConnection` 显示 127.0.0.1:8001 由 pid 72680 监听；`GET /health` 200 `database=ok`（PMO 00:03）；QA 报告：pid 72680 启动 23:51:44，晚于全部被测源码 mtime | R13 已关闭 |
| 目录与许可 | `asset_catalog.json` 18 材质 / 24 资产，锚定 ID 全保留；`asset_licenses.json` 覆盖 18/24，无未登记项；`test_licensing` 在 201 项中通过 | R02、R12 已关闭 |
| 遗留项核对 | 专用 `POST /v1/system/agent/probe` 未在最终只读门禁执行（真实外接智能体消息链路 23:58:49–23:59:03 已验证，模型@v1.0.1，spec v2）；`sw.js` `CACHE` 仍为 `rd-shell-v8`；WebGL SwiftShader 帧率未量化、过程曾 30 s 截图等待超时；原生 Blender 4 视图为 interior 自测、QA 未独立复跑；AutoCAD/ODA 真实导出未纳入最终门禁 | R05、R07、R08、R15 遗留；R09 部分遗留 |

## 5. 风险状态更新记录

| 日期 / 门禁 | 更新人 | 变更摘要 |
| --- | --- | --- |
| 2026-12-21 / G0 前 | PMO（pmo-lead） | 初稿建立，登记 R01–R16，共 16 条：红 3、橙 7、黄 5、蓝 1；全部为开放状态，待各门禁验证缓解措施 |
| 2026-12-21 / G0 签核、M1 完成、M2 进行中（23:20 巡检） | PMO（pmo-lead） | Program Lead 签批治理文档并签核 G0；CR-03 批准版本 v0.3.0；M1 回滚快照 `tmp/rollback/m1-baseline` 与旧 `dist/` 备份 `tmp/rollback/dist-0.1.0` 已建立并经 PMO 复核；R01、R02、R03、R09、R12、R13、R16 更新为「监控中」（附证据），其余 9 条保持「开放」，无「已缓解/已关闭」；概率/影响等级暂不调整，待门禁复评 |
| 2026-12-21 / M3–M4（23:26–23:56；证据刷新至 2026-12-22 00:05） | PMO（pmo-lead） | QA 报告 v1.0 首版定稿：GO；S1/S2/S3=0、仅余 S4 QA-O03；D01–D09 全 CLOSED。UX 修复 QA-O03 后，QA 于 00:02–00:05 刷新证据并发布 v1.1：S1/S2/S3/S4=0、QA-O03 CLOSED，结论不变 GO。R02 对应风险以 QA-D06（S1）形式发生，23:31:51 修复并复测关闭；R01/R03/R11/R12/R13 经最终门禁验证；R07/R08/R09/R15 仍见缺口 |
| 2026-12-22 / M5–M6 终态归档（00:02–00:08） | PMO（pmo-lead） | v0.3.0 产物 00:02:20 构建并经 PMO 核对 manifest 全部 sha256/size 一致；发布包无敏感条目；截图 00:03–00:04 以最终 CSS 重拍；QA 报告 v1.1 确认 QA-O03 CLOSED、S4=0；终态：**已关闭 10 条**（R01、R02、R03、R04、R10、R11、R12、R13、R14、R16）、**已缓解持续监控 1 条**（R06）、**遗留 5 条**（R05、R07、R08、R09、R15）；遗留项全部登记行动项 AI-01～AI-11 与移交清单；概率/影响等级保持原评估不变 |

---

## 6. v0.4.0 风险增量（R17–R24）

**登记时间**：2026-12-22（PMO pmo-v04 初稿）；**评估口径**沿用 §1（P：高 >50%／中 20%–50%／低 <20%；I：高／中／低；等级：红＝高×高，橙＝高×中或中×高，黄＝中×中或单维高另一维低，蓝＝低×中及以下）。**状态**：`开放`／`监控中`／`已缓解`／`已发生`／`已关闭`。以下 8 条在草稿阶段均为**监控中**（措施已设计或正在实施，尚无最终门禁证据）；终态待 QA v0.4.0 回填。每条新风险至少对应 [quality-gates.md](quality-gates.md) 第二部分 V-G1～V-G6 中的一道门禁。

| ID | 风险（原因 → 事件 → 后果） | 类别 | P | I | 等级 | 触发信号 | 缓解措施（预防） | 应急措施（发生） | 责任人 | 关联门禁 | 状态 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| R17 | 视觉端点不可用：外部模型服务当前视觉模型为空，或外部视觉端点 401/403、限流、超时、模型下线 → 独立视觉链路无法工作或被用户误认为产品故障 → 视觉功能不可用、演示口径受质疑 | 外部依赖/能力边界 | 高 | 中 | **橙** | 平台视觉模型列表为空（**已成立**）；`GET /v1/system/vision-agent` 显示 `disabled`/不可用；`POST /v1/system/vision-agent/probe` 返回错误、超时或 401/403；界面出现「视觉不可用」但无解释 | 默认 `disabled`，不进入默认调用路径；提供 `disabled`/`external`/`openai_compatible`/`mock` 可配置模式（CR-04-02）；状态卡与发布说明如实说明「平台无视觉模型、默认关闭」；外部调用设有限超时与明确错误；探针脱敏；核心链路（文本语义、规则、几何、WebGL）不依赖视觉端点 | 保持 `disabled` 或回退 `needs_provider`/`heuristic` 并明确告知用户；不伪造、不反复重试；记为外部依赖偏差，不阻断核心链路；平台具备视觉模型后再按启用步骤验证 | Vision Lead（Lead 裁决） | V-G1 / V-G4 / V-G5 | **监控中**（端点不可用为既成事实，已按默认关闭处置；Vision Lead 08:15：真实视觉探针未执行、未创建/发布线上视觉智能体、说明包 `draft_not_published`；112 项测试经 MockTransport/mock 通过；待 QA 复核状态接口与降级语义） |
| R18 | 视觉误报/幻觉/越权：视觉模型输出错误房间、错误尺寸、错误家具类别或不合规 JSON，且结果被自动应用 → 错误平面图/参数进入设计，误导用户决策或造成返工 | 视觉/正确性 | 中 | 高 | **橙** | Schema 校验失败；置信度低或来源不明；视觉建议与确定性规则/几何冲突；界面出现未经用户确认的自动写入；mock 结果未标识 | 严格 JSON Schema 校验；输出保留 `mode`/`source`/置信度/降级原因，区分真实识别、mock 与启发式；视觉结果只作建议，需用户确认；不直接写权威几何或规格；确定性规则引擎继续校验；`mock` 仅用于契约测试并在界面/文档明示；QA 复核失败与畸形输出用例 | 拒绝不合规输出并显式降级（`needs_provider`/`heuristic`/明确错误）；撤回错误建议；QA 按 S2 处理任何误导性表述；必要时默认保持 `disabled` | Vision Lead / QA Lead | V-G1 / V-G3 / V-G6 | **监控中**（Vision Lead 08:15：Pydantic `extra=forbid, strict=True`；畸形/夹带/多余缺失字段/枚举越界 → `invalid_output` 不修补；`FurnitureVisionResult` 不产生毫米尺寸；`ImagePlanExtraction` 约束范围/一致性；`product_to_model` 始终 `needs_verification=true` 并带 provenance；112 项测试通过；真实端点未验证） |
| R19 | GLTF 模型风格/尺寸/朝向/性能不一致：Poly Haven 模型来源异构，尺度、pivot、朝向、面数、贴图与「暖木静奢」风格不统一 → 家具悬浮、穿模、比例失真、风格跳变，或对象/三角形/帧时间超预算 | 资产/渲染/性能 | 高 | 中 | **橙** | 模型尺寸与目录尺寸偏差明显；包围盒底部不在地面或轴向错误；截图出现风格/材质不协调；WebGL Objects/Tris/帧时间明显高于基线；GLTF 加载失败或回退频繁 | 低多边形优先 + 1k 贴图；按 catalog/category 白名单映射；尺寸归一、底部贴地、朝向校正；材质与阴影统一到现有设计语言；逐模型加载预算与异步加载；强制失败回退测试；最终截图评审 + 性能基准（CR-04-03） | 单个模型回退程序化家具并在界面提示；禁用超预算/风格不符模型；记录已知限制并移交后续优化；不得为接入模型而降低性能/体验门禁 | Assets Lead / Performance Lead / UX v0.4.0 | V-G2 / V-G3 / V-G5 / V-G6 | **监控中（部分已发生）** — 08:17 快照：`workbench.js` `MODEL_LIBRARY` 9 个绑定键映射 7 个模型，含 `stretch`/`contain`/`width`/`height`/`native` 拟合与 0°/90°/180° 朝向、吊灯自发光；`rd:assets-status` 事件。Performance Lead 08:28 通报：**workbench 存在回退缺陷（主沙发缺失）**，Assets Lead 正在修复，修复冻结后重跑最终基准；08:23:34 草案（回退缺陷态，数字会变）：WebGL Objects 309（基线 460）、Tris 171,417（基线 137,230）、SwiftShader 平均帧间隔 316.79→367.35 ms（+16.0%）；待修复复测、QA 截图评审与基准复核 |
| R20 | Poly Haven 许可/供应链：误用非 CC0 素材、下载文件被篡改、来源/作者不可追溯，或站点限流/不可达 → 合规瑕疵、发布包含来源不明资产、交付延期 | 合规/供应链 | 低 | 高 | **黄** | `model_library.json` 条目缺来源 ID/URL/作者/许可/哈希；磁盘文件 sha256 与清单不符；来源非官方站点；许可说明与 CC0 不符；下载失败/限流 | 仅从 Poly Haven 官方来源下载并本地化；逐模型登记来源 ID/URL、作者、许可（CC0）、分辨率、文件清单、字节数、sha256；`THIRD_PARTY_NOTICES.md` 与 `asset_licenses.json` 同步登记；运行时不依赖在线资产库；`tests/test_asset_library.py` 校验哈希/许可/清单完整性 | 移除未登记或哈希不符模型并回退程序化家具；补登记或更换为可核实的 CC0 来源；无法核实则不带入发布包 | Assets Lead / Lead | V-G2 / G5 | **监控中** |
| R21 | SW 旧缓存残留：`rd-shell-v8` 旧缓存未被清理、新 SW 未接管或新旧静态资源混杂 → 旧客户端仍显示旧 UI/旧样式、静态资源 404、截图与源码不一致、用户误以为更新失败 | 缓存/发布 | 中 | 中 | **黄** | 旧客户端仍命中 v8 缓存；`activate` 未删除非当前 cache；`controllerchange` 未触发更新 toast；同地址出现新旧 UI 混杂或资源 404；`test_pwa.py` 失败 | CR-04-01：`CACHE` bump 到 `rd-shell-v9`；`install` 以 `cache:"reload"` 预缓存并 `skipWaiting()`；`activate` 删除非当前缓存并 `clients.claim()`；`/v1/` 等 API 永不拦截/缓存；新 SW 接管时由 UX 显示「新版本已就绪 · 点击刷新」toast；`tests/test_pwa.py` 锁定静态契约；新会话与旧 v8 缓存升级场景分别验证 | 提示用户硬刷新/清除站点数据；必要时再次 bump 缓存名并重新发布；验收结论只认新会话/升级后的新鲜截图与证据；旧缓存问题记入已知限制 | Performance Lead / UX v0.4.0 / QA Lead | V-G4 / V-G6 | **监控中**（08:12 快照已见 `rd-shell-v9` 与旧缓存清理/claim 实现；UX toast 已落盘；`tests/test_pwa.py` **17 条全部通过、ruff 通过**（Performance Lead 08:28 通报）；旧缓存升级自测：08:24:41 live-upgrade **16/16**（v8 存档快照经路由提供→update 拉取 v9；update→激活 3.17 s、`controllerchange` 触发、caches 仅 v9、新缓存 17 项、离线外壳可加载；08:17:50 服务器切换 run 15/15 存档）、08:25:02 seeded **10/10**，报告 `docs/performance/pwa-upgrade-verification.md`、`pwa-upgrade-verification-seeded.md`；待 QA 独立复核） |
| R22 | 资产包体膨胀：GLTF/`.bin`/1k 贴图本地化后，web/source 包与首屏资源显著变大 → 加载变慢、内存升高、低端设备卡顿、发布包体积超预期 | 包体/性能 | 中 | 中 | **黄** | 资产库总字节或 web zip 明显增长；首屏资源数/传输字节/FCP 相对基线回退；低端或软件渲染环境加载/交互卡顿；内存异常 | 低多边形 + 1k 贴图；仅映射实际需要的模型；异步/按需加载；量化资产总大小、单模型大小与 web/source zip 增量；性能基准对比；超预算由 Lead 书面接受并在发布说明披露；发布包排除缓存与无关文件 | 裁剪未使用贴图/降低分辨率/停用超重模型并回退程序化家具；记录已知限制与后续优化项；必要时由 Lead 决定缩减资产清单 | Assets Lead / Performance Lead | V-G2 / V-G5 / V-G6 | **监控中**（资产库原始 12,035,828 B / 7 模型 / 38 文件；v0.4.0 基准草案 08:23:34，处于主沙发回退缺陷态、冻结后重跑、数字会变：首屏静态有效体积 1,455,731→**8,881,241 B（+510.1%）**，其中 3D 模型/贴图 **7,250,777 B（25 请求，占首屏有效体积 72.7%）**；请求数 24→51；FCP +14.3%、DCL +11.4%、LCP +17.7%；WebGL 软件渲染平均帧间隔 +16.0%（316.79→367.35 ms）。静态体积增长主要来自新增 GLTF 模型/贴图，属功能增量而非纯回归；web/source zip 增量待构建后回填；待最终重跑、QA 复核与 Lead 是否书面接受） |
| R23 | 测试契约变化：新增路由/字段/配置项/资产登记/SW/前端节点/版本号 → 既有 201 条测试失败或被放宽、启动许可校验阻断、旧客户端或智能体输出不兼容 | 契约/回归 | 中 | 高 | **橙** | `test_web_shell.py`、`test_release_quality.py`、`test_licensing.py`、`test_agents.py`、`test_interior_style.py`、`test_preview_*` 等任一失败；收集用例数 < 201；出现未登记 skip/xfail；启动日志许可校验失败；版本字段不一致 | §6.3 契约冻结清单（[v0.4.0 章程](v0.4.0-charter.md)）；新增项一律增量/可选，不改既有路由、字段语义与目录 ID；新增资产走 CR-04-03 同步许可登记；每轮改动后定向 pytest + ruff，冻结后全量回归；QA 核对 diff 与收集数；禁止删除/跳过/放宽既有断言 | 回退越界改动（L1/L2）或补 CR；修复后全量重跑；S1/S2 未清零阻断发布；不降低门禁标准 | Program Lead / QA Lead / 各 Lead | V-G1～V-G6 / G1 / G2 | **监控中**（Vision Lead 08:15 自测：全量 **313 passed in 15.42s** = 既有 201 + 视觉新增 112，无回归；旧 `/v1/system/agent`、`/v1/plugins` 5 个插件语义保留；全仓 `ruff check .` 另有 22 条范围外既有/他人文件告警，最终口径待 QA/Lead 确认） |
| R24 | 真实视觉未验证却被表述为已交付：把 `mock` 截图、启发式结果或占位输出当作真实识别，或把「可配置」写成「已支持识图」→ 用户/评审期望落空、产品可信度受损 | 能力边界/沟通 | 中 | 高 | **橙** | 界面、文档、演示或提交说明出现「已支持识图」「照片直出平面图」「真实视觉已接入」等表述；mock 结果无标识；真实视觉探针未执行却写成成功；平台无视觉模型的事实未披露 | 全渠道统一口径：平台无视觉模型、默认 `disabled`、真实视觉端点未验证、`mock` 仅用于契约测试；状态卡显示真实模式与原因；发布说明与复盘「已知限制」明示；QA 按 S2 审查误导性表述；探针证据只写实际执行结果 | 立即更正文案与演示口径；QA 记为 S2 误导性表述；不通过改配置或伪造结果「补齐」能力；未验证前保持默认关闭 | PMO / UX v0.4.0 / Program Lead | V-G1 / V-G6 / G5 | **监控中**（Vision Lead 08:15：真实视觉探针未执行；未创建/发布线上视觉智能体；说明包 `agent.json` 标注 `status=draft_not_published`、`published=false`、`published_app_id=null`；发布说明/状态卡口径待 QA 复核） |

### 6.1 v0.3.0 遗留风险在 v0.4.0 的承接状态（2026-12-22 08:10 基线）

| 风险 ID | v0.3.0 终态 | v0.4.0 承接变化（含证据） | v0.4.0 当前状态 |
| --- | --- | --- | --- |
| R05 | 遗留（外接文本智能体专用探针未执行） | **AI-02 已关闭**：Lead 于 2026-12-22 08:0x 在 8001 执行真实 `POST /v1/system/agent/probe`，`ok=true`、`source=external-agent:demo-app-id`、`app_version=v1.0.1`、`response_excerpt="ok"`、`error=null`（Lead 通报；原始脱敏记录与精确秒级时间待 Lead 补录）。视觉端点不可用另登记为 R17 | **已关闭**（待补录证据路径） |
| R06 | 已缓解（持续监控） | 能力边界口径延续到独立视觉链路；与 R24 联动，默认 `disabled`、不宣称真实视觉已交付 | 持续监控 |
| R07 | 遗留（WebGL 帧率未量化、真实 GPU/低端基线缺失） | **v0.3.0 基线已采集并稳定**（2026-12-22 08:11:30，`docs/performance/baseline_v0.3.0.md`）：`/` FCP 196.0 ms、DCL 251.4 ms、LCP 4,524.0 ms、24 请求 transfer 2,556,421 B；WebGL Objects 460 / Tris 137,230，SwiftShader 平均帧间隔 316.79 ms（≈3.16 FPS）。**v0.4.0 草案**（08:23:34，`final_v0.4.0`；处于主沙发回退缺陷态，**尚未定稿、冻结后重跑，数字会变**）：`/` FCP 224.0 ms（+14.3%）、DCL 280.1 ms（+11.4%）、LCP 5,324.0 ms（+17.7%）、CLS 0.1651；51 请求，静态有效体积 8,881,241 B（含 3D 7,250,777 B）；WebGL Objects 309 / Tris 171,417，平均帧间隔 367.35 ms（≈2.72 FPS，+16.0%），P95 750.0 ms；SwiftShader 软件渲染，真实 GPU/低端设备仍无基线 | 监控中（v0.4.0 最终基准待冻结后重跑与 QA 复核；真实 GPU/低端基线仍遗留） |
| R08 | 遗留（`rd-shell-v8` 未 bump、旧缓存未验证） | CR-04-01 批准；08:12 落盘已见 `rd-shell-v9`、`skipWaiting`/旧缓存清理/`clients.claim` 实现；UX 更新 toast 已落盘；`tests/test_pwa.py` 17 条全部通过、ruff 通过（Performance Lead 08:28 通报）；Performance Lead 自测：08:24:41 live-upgrade 16/16 通过（update→激活 3.17 s）、08:25:02 seeded 10/10 通过（`docs/performance/pwa-upgrade-verification.md`、`-seeded.md`）；与 R21 联动，待 QA 独立复核 | 监控中（待 QA 验证） |
| R09 | 遗留（DB 备份未执行、回滚演练未执行） | **AI-01 已关闭**：`backups/20261221T162147Z` 经 PMO 08:06 只读复核 `integrity_check=ok`、12 表、`projects=2`；DB 1,474,560 B sha256 `d485720a…`、`user_assets.json` 30,754 B sha256 `87503412…`。**AI-03 正式回滚演练仍未执行**；v0.4.0 开工前独立源文件快照待确认 | 部分缓解；演练待执行 |
| R15 | 遗留（原生 Blender/AutoCAD 未独立验证） | v0.4.0 未安排原生渲染独立抽检；QA 未运行原生 Blender，GLTF 在 Blender 中的导入/材质表现未独立验证，旗舰仅 1 个 Blender 机位（QA-V04-05）；真实 GPU/低端性能基线仍缺 | **遗留**（前/后续迭代补验证，见 §6.2） |

### 6.2 v0.4.0 基线 QA 终态（2026-12-22 08:52，依据 QA v0.4.0-Baseline QA；最终口径）

> 说明：§6 主表为立项/实施过程记录（含草案期数字，如 R19/R22 的 08:23 草案）；终态以下表为准。QA 分层结论：**代码与在线体验 通过（有条件 GO）；正式分发/更新通道 暂不建议（NO-GO）； 未验收**。v0.4.0 定位为**内部基线**，不对外分发、更新通道暂不开放。

| ID | 终态 | 依据 / 证据 |
| --- | --- | --- |
| R17 视觉端点不可用 | **已缓解（持续监控）** | 平台视觉模型为空；默认 `disabled`；QA 实测 `/v1/system/vision-agent` 200 `mode=disabled`、无密钥，探针 200 `ok=false`、`error_code=disabled`、不触网、无凭据泄露；112 项测试通过；真实视觉未验证已披露；平台具备视觉模型后再验证（AI-12） |
| R18 视觉误报/越权 | **已缓解（持续监控）** | 严格 Pydantic（`extra=forbid, strict=True`）+ JSON Schema；`invalid_output` 不修补；`FurnitureVisionResult` 不产生毫米尺寸；`product_to_model` 始终 `needs_verification=true` 并带 provenance；112 项测试经 MockTransport/mock 通过；真实端点未验证，默认关闭 |
| R19 GLTF 风格/尺寸/朝向/性能 | **已发生并修复 / 已缓解（持续监控）** | workbench 回退缺陷（主沙发缺失）在 08:23 草案基准与早期截图中暴露；Perf Lead 08:28 通报；Assets 修复后最终 `workbench.js` 08:31:38；QA 旗舰 `#assets-status`「高精度素材库 · 已就绪 5/5」、GLTF 5/5、Objects 309 / Tris 171,417、截图可见程序化主沙发 + GLTF 茶几/木柜/吊灯/盆栽/边几；回退证据 `fallback_all_failed`/`fallback_partial`；早期缺沙发截图标为历史过程图（QA-V04-03） |
| R20 Poly Haven 许可/供应链 | **已关闭** | QA `asset_library_verification.json`：7 模型 / 38 文件 / 12,035,828 B / 61,831 tris；38/38 SHA-256、MD5、size 全匹配、`verified=true`；无未登记文件；全部 `license=CC0-1.0`、`source=Poly Haven`；7 个 glTF buffers/images 全为本地相对路径且存在、无外链；`docs/assets/README.md`、`THIRD_PARTY_NOTICES.md` 登记 |
| R21 SW 旧缓存 | **已关闭（基线；附 QA-V04-02 证据时效说明）** | `rd-shell-v9`（4,837 B，sha256 `839adb…`，SHELL 17，08:12:13 未变）；QA 在线 `/sw.js` 与磁盘一致、17/17 SHELL 字节=磁盘最终文件；`tests/test_pwa.py` 17 项通过；升级证据 live 16/16（08:24:41，3.17 s）、seeded 10/10（08:25:02）、server-switch 15/15（08:17:50）经 QA 复核（未独立重跑）；最终 perf 08:40:55 观察 v9 与 25 个 SW 响应。QA-V04-02（S3 OPEN）：升级证据早于最终 workbench.js/plugins.html，缓存快照字节非最终；SWR 下次加载刷新，必要时前重跑 |
| R22 资产包体 | **已缓解 / 持续监控** | 最终基准（08:40:55）：首页静态有效体积 1,455,731→8,881,632 B（+510.1%），几乎全部来自新增 3D 模型/贴图 7,250,777 B（25 请求，占首屏有效体积 81.0%），属功能增量而非纯回归；FCP 196.0→204.0 ms（+4.1%）、DCL 251.4→259.5 ms（+3.2%）、LCP 4,524.0→4,044.0 ms（−10.6%）、CLS 0.1651→0.1477（−10.5%）；zip 未构建（无增量数据）；优化建议（压缩/懒加载/按需渲染/代码分割）转/后续（AI-14） |
| R23 测试契约变化 | **已关闭** | QA 独立 ruff PASS；全量 pytest **334 passed / 0 failed（10.46 s）** = 既有 201 + Vision 112（89+23）+ Assets 4 + PWA 17；既有 201 无删除/跳过/放宽；旗舰 smoke **62/0/0**；版本字段统一 0.4.0；`/`、`/plugins` 静态/DOM 契约通过；dist/manifest/update 仍 0.3.0 属发布治理 QA-V04-01，非测试契约回归 |
| R24 真实视觉未验证却被表述为已交付 | **已缓解（持续监控）** | 发布说明（内部基线版）、状态卡、QA 报告统一口径：平台无视觉模型、默认 `disabled`、真实端点未验证、mock 仅契约测试；说明包 `agent.json` `status=draft_not_published`、`published=false`、`published_app_id=null`；QA 截图状态卡显示「未配置 · 视觉能力默认关闭」、探针反馈「未配置外部多模态端点：视觉智能体未启用…」；未出现「已支持识图」表述 |

**v0.3.0 遗留风险在 v0.4.0 的终态**：

| ID | v0.4.0 终态 | 依据 |
| --- | --- | --- |
| R05 | **已关闭** | AI-02：Lead 08:0x 在 8001 真实 `POST /v1/system/agent/probe` → `ok=true`、`source=external-agent:demo-app-id`、`app_version=v1.0.1`、`response_excerpt="ok"`、`error=null`（原始脱敏记录与精确秒级时间待 Lead 补录） |
| R06 | **持续监控** | 与 R24 联动；真实视觉未验证前不启用、不宣称 |
| R07 | **部分完成 / 遗留** | 基线与最终基准已落盘并经 QA 文档/JSON 复核；真实 GPU、低端设备、内存、长时稳定性无基线；QA 未独立重跑 `perf_benchmark.py`；SwiftShader 3.89 FPS 不代表真实 GPU |
| R08 | **已关闭（基线）** | v9 + 17 项测试 + 升级证据 16/16、10/10、15/15 经 QA 复核；QA-V04-02 证据时效说明保留 |
| R09 | **部分缓解** | AI-01 备份已复核（integrity ok、12 表、2 projects）；**AI-03 正式回滚演练未执行**；v0.4.0 未构建对外产物；v0.4.0 开工前独立源快照未确认 |
| R15 | **遗留** | QA 未运行原生 Blender；GLTF 在 Blender 中导入/材质表现未独立验证；旗舰仅 1 个 Blender 机位；前/后续迭代补验证 |

**统计**：v0.4.0 新增 R17–R24 共 8 条：已关闭 2（R20、R23）；已缓解/持续监控 6（R17、R18、R19、R21、R22、R24）；无「开放未处置」或「已发生未修复」。v0.3.0 承接 6 条：已关闭 2（R05、R08）；持续监控 1（R06）；部分 2（R07、R09）；遗留 1（R15）。

### 6.3 QA 基线缺陷/观察项（QA-V04-01～06，2026-12-22 08:52）

| ID | 级别 | 摘要 | 状态 / 处置 | 责任 |
| --- | --- | --- | --- | --- |
| QA-V04-01 | **S2（发布治理）** | v0.4.0 分发产物/更新清单/发布说明未完成：dist 无 0.4.0 产物；`dist/update_manifest.json` 仍 0.3.0（00:22:28）；`/v1/system/update` 返回 `current:"0.0.0"`、`latest:"0.3.0"`、`update_available:true`、artifact `/downloads/rd-web-0.3.0.zip`；原发布说明草稿含占位 | **OPEN** — 内部基线口径下不影响代码/在线体验 GO；对外发布/开放更新通道则阻断。PMO 已将发布说明改为内部基线版（不对外分发、更新通道暂不开放）；若对外发布须先构建 0.4.0 三件套+manifest、修复 update 接口、审计包并由 QA 复验关闭（AI-15） | lead / PMO / release |
| QA-V04-02 | S3（证据时效） | PWA 升级验证早于最终 `workbench.js` 08:31:38 / `plugins.html` 08:27:11；缓存快照字节为当时版本；`sw.js` 未变且在线一致 | **OPEN（低）** — 发布说明/章程/风险/复盘已加注；SWR 下次加载刷新；必要时前用最终字节重跑 `verify_sw_upgrade.py`（AI-16） | perf-lead / QA |
| QA-V04-03 | S3（证据工具/时效） | UX `review-report.json` 的 `C_update_toast` Timeout 为 `expect_navigation` 包裹 `location.reload()` 的 harness 时序误报，非产品缺陷；部分早期截图早于最终 workbench.js（主沙发缺失/8/8），不作最终证据 | **OPEN（低）** — UX 报告注明误报、早期截图归档为历史过程图；最终以 `docs/qa/v0.4.0/` + `after2_*` 为准（AI-16） | ux-v04 / QA |
| QA-V04-04 | S4（数据卫生） | 两个同名「澄园 128 平方米新房」项目（旗舰 `prj_d049…` 与早期 `prj_de7a…`），另有旧 128㎡ 回归项目 | **OPEN（非阻断）** — 正式演示前归档/重命名早期同名项目；QA 未改数据（AI-17） | lead / 运维 |
| QA-V04-05 | S4（证据缺口） | 计划 5 张 QA 新截图只完成 4 张：`04_plugins_v040_1440.png` 因 `Page.captureScreenshot: Unable to capture screenshot` 未生成；旗舰仅 1 个 Blender 机位 | **OPEN（非产品缺陷）** — 按停止重负载指令未重试；v0.4.0 插件页以静态/HTTP/SW/测试 + UX 文本为准；重新建立截图证据（AI-18） | QA / lead |
| QA-V04-06 | S4（观察） | Blender 重负载后 CPU 74.1°C（>70°C 停止线）；guard 等待 15 s 冷却至 52.4°C 后继续轻量页面；plugins 截图失败可能相关；perf 期间峰值 69.8°C 后降至 47°C | **观察项** — 后续高负载必须串行重任务 + 温度守卫，必要时降并发/分段采样 | 环境/运维 / 全体 |

### 6.4  RC 风险增量与终态（v2.2，2026-12-22 09:19，最终口径）

>  RC 交付事实：Lead 串行最终验证 ruff PASS、全量 pytest **527 passed / 0 failed（15.47 s）**、8001 重启后 `qa_smoke` **62/0/0**、clipping `--strict-external` 90/128/160㎡ **violations=0（S1/S2/S3=0，external=0，whitelisted=13）exit 0**、sourcing API 200、插件 6 个（新增 `brand-sourcing`）、`model-request` 返回 `needs_provider`/`parametric_placeholder` 不伪造、vision 仍 `disabled`、PWA v9、perf 24 帧 ≈3.89 FPS（SwiftShader）；dist v0.4.0 已构建（web 26,564,883 B `07e353e6…dc4d2`、source 59,123,346 B `082db098…608d4`、android-debug 16,861 B、manifest 0.4.0），update 检查通过。独立评审（08:54–08:58 快照）总体 **黄（偏红）**，Top5 缺口仍未全部闭合；未通过「已完成」验收，仅作为内部发布候选与下一阶段基线。

| ID | 风险（原因 → 事件 → 后果） | 类别 | P | I | 等级 | 状态（09:19） | 依据 / 缓解与后续 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| R25 | 真实商品资产仍为 0：入库管线只接受用户已提供的授权 GLB/glTF，无商品多视图→3D 转换生产线，下游 workbench/Blender 未消费 `real_product_library` → 用户「淘宝真实在售商品转 3D」核心目标未满足，若对外称已接入则构成误导 | 产品/交付 | 高 | 高 | **红** | **已发生 / 开放**（核心目标未达成，如实披露） | `real_product_library.json` `assets=0`、`awaiting_user_assets`；7 CC0 占位不冒充淘宝；规范 v1.1 + 导入器 + 103 测试已落盘。后续：打通 1 条授权→导入→渲染→旗舰方案→穿模审计→截图纵切；建转换/LOD/预算；对外不得称已接入淘宝真实商品 |
| R26 | 授权证据不足：授权状态为自声明，规范 v1.1 虽定义证据/许可范围/到期/撤回/`render_gate`，但无真实授权案例与凭证审核 → 误用未授权商品模型/图片/衍生作品，引发版权与再分发风险 | 合规/法务 | 中 | 高 | **橙** | **开放**（规范已定义，待真实案例验证） | 导入器仅接受 `user_supplied_authorized`、缺来源/授权只写草稿；规范 v1.1 增加授权证据哈希/范围/到期/撤回/render_gate；缩略图本地化/可剥离建议。后续：真实授权凭证审核清单、到期/撤回执行、法务复核；未证实授权不得入库/分发 |
| R27 | 地板品牌贴图待授权与写实度不足：6 套实为 Poly Haven CC0 1k 占位（非地板公司实物样板），7 条品牌参考 `spec_reference_only`、`texture_source=CC0 placeholder`；部分命名/物种与来源错配、AO 未接、1k 近景有限、代码仍称「地板公司样本库」→ 若对外称品牌样板库构成误导，观感未达照片级 | 合规/写实/沟通 | 高 | 中 | **橙** | **已发生 / 开放**（占位口径已披露） | 文档/清单如实写 CC0 占位、品牌待授权、`sample_only=true`；9 项测试。后续：取得品牌授权样本后替换；统一改名「CC0 占位材质库」；评估 2k/AO 接入/色卡 ΔE；UI 不展示为真实品牌型号纹理 |
| R28 | 写实渲染未实测与 3DGS 未接入：P0 补丁虽已合入 workbench/blender，但未实机 Blender 5.2 渲染、未做浏览器 A/B 截图、无真实 GPU 帧率/耗时/温度；3DGS 仅有元数据登记（`GSPLAT_NATIVE_SUPPORTED=False`）→ 观感提升未经证实，若宣称「照片级写实」「3DGS 已接入」则可信度受损 | 写实/验证/沟通 | 高 | 高 | **红** | **开放**（P0 已合入未实机；3DGS 未接入） | 23 项 realism 测试（含文档契约/token 断言）通过；`GSPLAT_NATIVE_SUPPORTED=False`；发布说明/章程/复盘明确不得称照片级写实/3DGS 已接入。后续：串行 + 温度守卫下做 Blender/浏览器 A/B 与真实 GPU 基准；3DGS→PBR glTF 真实样例纵切；原生 splat 实测通过前保持禁用 |
| R29 | 穿模审计仅 2D：`audit_clipping.py` 为 2D 有向多边形 + 竖向区间门控，无 trimesh/BVH/三角求交、无 GLTF 网格解析、无门扇/抽屉/柜门开启扫掠；窗帘/边几/多肉由审计器重推 workbench 规则；白名单 13 项硬编码 → 网格自身超声明盒、曲面/软包细节互穿或渲染规则漂移可能漏报 | 质量/几何 | 中 | 中 | **黄** | **已缓解（2D 口径 0 违规）/ 开放（覆盖局限）** | 修复 69 preview + 13 窗帘外部违规；`--strict-external` 三档 violations=0、S1/S2/S3=0、external=0、whitelisted=13、exit 0；30 项测试。后续：接 GLTF 网格/OBB 分部件盒、开启扫掠、白名单外置带 owner/expires_at、已知穿透样例召回率验收；表述限定「2D 严格外部口径」 |
| R30 | 品牌选品仅骨架、外部搜索 API 未实测：21 条离线公开快照（家具 13/地板 8，`public_reference_only`），外部连接器未实测、不直接抓淘宝/京东/品牌页、建模执行未落地（仅 `needs_provider`/`parametric_placeholder`）、UI/端到端未闭环；淘宝/京东覆盖极薄、链接/价格可核验性弱、内购价口径易误读 → 若称自动搜索建模已完成构成过度承诺 | 外部依赖/产品/合规 | 高 | 中 | **橙** | **已发生 / 开放**（骨架口径已披露） | sourcing API 200（源氏木语 H314R01 1604×854×762 ¥1045 `internal_purchase_price`；顾家沙发命中 2 条）；插件 6 个（`brand-sourcing`）；28 项测试；`model-request` 返回 needs_provider/parametric_placeholder 不伪造。后续：合规数据源优先（官方 API/品牌官网/用户提供链接/离线快照）、先做离线+用户确认闭环与防幻觉规则、连接器实测、建模 provider 验收；不得称已实现自动搜索建模 |
| R31 | 无独立 QA 复验与证据缺口：QA 报告为 08:52 基线版（早于 08:54 后写实增量）；最终验证为 Lead 串行通报、原始日志路径待归档；无新截图套件（plugins 截图/多机位缺口）；Blender 重负载后曾 74.1°C → 证据链与热管理仍不足 | 验证/治理/环境 | 中 | 高 | **橙** | **开放**（部分缓解：最终验证已做） | Lead 串行 ruff PASS、527 passed/15.47 s、smoke 62/0/0、clipping strict、sourcing API；QA 基线如实分层；发布说明/复盘如实标注无独立 QA 报告。后续：补独立 QA 复验报告与新截图证据；原始最终日志归档；重任务串行 + 温度守卫升级为运行中采样/自动熔断 |
| R32 | 性能仅 SwiftShader 参考且写实增量后未重测：24 帧 ≈3.89 FPS 来自 08:40:55 基准，早于写实 P0/地板贴图合入；不代表真实 GPU/低端设备；新增 12 MB 地板贴图与 P0 对首屏/显存/帧时间影响未测 → 真实用户体验可能低于/高于参考，若以软件渲染值作承诺会误导 | 性能/口径 | 中 | 中 | **黄** | **开放（口径已披露）** | 发布说明明确 SwiftShader 软件渲染、24 帧、不代表真实 GPU、写实后未重跑；最终验证仍引用 3.89 FPS 作参考。后续：真实 GPU 与低端设备复测；按需渲染、压缩、代码分割、贴图/模型压缩与懒加载；真实硬件指标另立 |

**QA 缺陷状态更新（ RC）**：

| ID | 基线状态（08:52） |  RC 状态（09:19） | 说明 |
| --- | --- | --- | --- |
| QA-V04-01（S2 发布治理） | OPEN | **RESOLVED** | dist v0.4.0 三件套已构建（web 26,564,883 B `07e353e6…dc4d2`、source 59,123,346 B `082db098…608d4`、android-debug 16,861 B）；manifest version 0.4.0、released_at 2026-12-22；`/v1/system/update?current=0.4.0` → latest 0.4.0、update_available=false；包审计 web 81 / source 394 项，无 `.env`/runtime/tmp/backups |
| QA-V04-02（S3 证据时效） | OPEN | OPEN（未变化） | PWA 升级证据早于最终 workbench.js/plugins.html；后仍以 SWR 下次刷新说明与 QA-V04-02 加注跟踪 |
| QA-V04-03（S3 证据工具/时效） | OPEN | OPEN（未变化） | `C_update_toast` Timeout 为 harness 时序误报；早期缺沙发截图为历史过程图 |
| QA-V04-04（S4 数据卫生） | OPEN | OPEN（未变化） | 两个同名「澄园 128 平方米新房」项目，演示前归档/重命名 |
| QA-V04-05（S4 证据缺口） | OPEN | OPEN（未变化） | `04_plugins_v040_1440.png` 未生成；旗舰仅 1 个 Blender 机位；验收需重建截图证据 |
| QA-V04-06（S4 观察） | 观察项 | 观察项（持续） | Blender 重负载后 CPU 74.1°C，>70°C 停止线；负载更高，须串行+温度守卫/运行中采样 |

**风险统计**：新增 R25～R32 共 8 条：红 2（R25、R28）、橙 4（R26、R27、R30、R31）、黄 2（R29、R32）；均处于开放/监控或已发生并如实披露状态，**无一条可标为已关闭**； RC 仅作为内部发布候选与下一阶段基线，不宣称写实目标已达成。

## 7. v0.4.0 风险状态更新记录

| 日期 / 门禁 | 更新人 | 变更摘要 |
| --- | --- | --- |
| 2026-12-22 08:10 / v0.4.0 M0 草稿 | PMO（pmo-v04） | 登记 v0.4.0 风险增量 R17–R24 共 8 条：橙 5（R17、R18、R19、R23、R24）、黄 3（R20、R21、R22）；均为「监控中」，待 V-G1～V-G6 验证。承接 v0.3.0 遗留：R05 随 AI-02 真实探针成功标为已关闭；R07/R08/R09/R15 继续跟踪，R06 持续监控。AI-01 备份经 PMO 只读复核（integrity ok、2 projects）。 |
| 2026-12-22 08:52 / v0.4.0 基线 QA 冻结 | QA Lead / PMO（pmo-v04） | QA v0.4.0-Baseline QA：代码与在线体验 有条件 GO、正式分发/更新通道 NO-GO、未验收；ruff PASS、pytest 334 passed/10.46 s、旗舰 smoke 62/0/0；R17–R24 终态见 §6.2（已关闭 2：R20、R23；已缓解/持续监控 6：R17、R18、R19、R21、R22、R24；R19 主沙发回退缺陷已发生并修复）；v0.3.0 承接：R05/R08 已关闭、R06 持续监控、R07/R09 部分、R15 遗留。登记 QA-V04-01（S2 OPEN，对外发布阻断）、QA-V04-02/03（S3 OPEN）、QA-V04-04/05/06（S4/观察）。按 lead 08:50 方向调整：v0.4.0 冻结为内部基线，不对外分发、更新通道暂不开放，未构建 dist v0.4.0。 |
| 2026-12-22 09:19 / v0.4.0 收尾 | PMO（pmo-v04） | 新增 §6.4：R25～R32 风险增量（红 2/橙 4/黄 2，均开放/如实披露）；**QA-V04-01 RESOLVED**（dist v0.4.0 三件套 + manifest 0.4.0 + update 检查通过）；QA-V04-02～06 保持 OPEN/观察；记录 Lead 最终验证（ruff PASS、527 passed/15.47 s、smoke 62/0/0、clipping strict 0 违规、sourcing API 200、6 插件、model-request 不伪造、vision disabled、PWA v9、perf 3.89 FPS SwiftShader）；独立评审黄（偏红），未通过「已完成」验收，RC 作为内部发布候选与下一阶段基线。 |

## 8. v0.4.0 风险增量修订记录

| 版本 | 日期 | 修订人 | 说明 |
| --- | --- | --- | --- |
| v2.0-draft.1 | 2026-12-22 | PMO（pmo-v04） | 新增 §6–§8：R17–R24 v0.4.0 风险增量、v0.3.0 遗留承接状态、更新记录；§1–§5 保持 v0.3.0 终稿原样 |
| v2.1 | 2026-12-22 | PMO（pmo-v04） | **基线 QA 终态回填**：新增 §6.2 终态表与 §6.3 QA-V04-01～06；更新 §7 记录与版本头；v0.4.0 内部基线（未构建 dist、更新通道暂不开放）；R17–R24 终态、v0.3.0 遗留终态与统计见 §6.2 |
| v2.2 | 2026-12-22 | PMO（pmo-v04） | ** RC 增量**：新增 §6.4 R25～R32、QA 缺陷状态更新（QA-V04-01 RESOLVED）、风险统计与 §7 记录；版本头更新；保留全部遗留（真实资产 0、授权待验证、地板待授权、P0 未实机/3DGS 未接入、穿模仅 2D、外部搜索未实测、无独立 QA 复验、性能仅 SwiftShader） |
