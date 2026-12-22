# Residential Design（Residential Design）v0.3.0 发布说明

| 项目 | 内容 |
| --- | --- |
| 产品 | Residential Design（Residential Design）住宅智能设计工作台 |
| 版本 | **v0.3.0（Professional Release Candidate）** |
| 版本日期 | 2026-12-21（`dist/update_manifest.json` 的 `released_at`）；发布产物构建于 2026-12-22 00:02:20（本机时间） |
| 发布状态 | QA 最终结论 **GO**；Program Lead 确认 GO；**产品负责人最终验收待用户确认**——未签署前本版本为发布候选，不得称为已验收正式版 |
| 适用对象 | 产品演示、设计评审、交付试用、内部部署与运维 |
| 回滚基线 | 旧 v0.1.0 产物 `tmp/rollback/dist-0.1.0`；升级前源文件快照 `tmp/rollback/m1-baseline` |
| 验收报告 | [QA 验收报告 v1.1](../qa/acceptance-report.md)（`docs/qa/acceptance-report.md`，44 KB；2026-12-22 00:05 证据刷新，结论不变 GO） |
| 治理文档 | [项目章程](project-charter.md) · [一日作战计划](one-day-execution-plan.md) · [风险台账](risk-register.md) · [质量门禁](quality-gates.md) · [复盘记录](retrospective-v0.3.0.md) |

---

## 1. 发布概览

v0.3.0 是一次**质量与专业度升级**：不扩展产品功能面，集中解决「墙体冲突、软装幼稚、界面不正式」三项 Demo 感问题，并把交付过程纳入可验证、可回滚的门禁治理。核心亮点：

- **几何可信**：生成式住宅预览的墙体拓扑完成归一化与分类，门窗宿主/净距校验进入生成链路，落地家具不嵌墙、不堵门，相机机位与标签语义一致。90㎡ / 128㎡ / 160㎡ 三档代表户型几何冲突全部为 0。
- **软装成熟**：建立 **Warm Quiet Luxury / 暖木静奢** 设计语言，18 项材质与 24 项资产全部保留原 ID；Blender 与 WebGL 材质管线 18/18 对齐，家具几何与灯光质感升级。
- **界面正式**：主工作台与插件工作台统一为浅暖、克制、低饱和的专业设计系统；桌面 1440×900 与移动 390×844 均无横向溢出、无控制台错误。
- **规则确定**：外接智能体仍只做语义理解；13 条内置规则 + `USER.*` 自定义规则继续由确定性引擎执行，缺失或部分输入以「待确认」提示而非误报失败。
- **交付可验证**：ruff 全过；全量 pytest **201 passed / 0 failed**；离线发布门禁 **17/17**；最终在线只读冒烟 **62 passed / 0 failed / 0 warned**；发布产物 sha256 与清单一致；旧版本产物与源文件回滚基线已保留。

> 本版本不改变「外接智能体只做语义理解，几何、规则与版本由确定性引擎生成」的产品边界；外接智能体仍为 v1.0.1 文本模型，视觉能力默认关闭。

## 2. 几何与空间质量

### 2.1 墙体拓扑

- **冲突归一化**：共线同类别墙段合并为连续墙段；T 形、L 形与四房间十字节点按墙体实体做端部裁剪（trim），消除角部挤出重叠。最终门禁三档结果：

| 代表户型 | 墙段（外/内） | 墙厚（外/内） | 零长度 / 重复 / 共线重叠 / 内部交叉 | 连通分量 / 悬空端点 | `renderable` |
| --- | --- | --- | --- | --- | --- |
| 90㎡ / 1 卫 | 19（9 / 10） | 240 / 120 mm | 0 / 0 / 0 / 0 | 1 / 0 | 全部可渲染 |
| 128㎡ / 2 卫 | 22（9 / 13） | 240 / 120 mm | 0 / 0 / 0 / 0 | 1 / 0 | 22 / 22 |
| 160㎡ / 3 卫 | 25（9 / 16） | 240 / 120 mm | 0 / 0 / 0 / 0 | 1 / 0 | 全部可渲染 |

- **审计可追溯**：在线 128㎡ 项目 `construction.wall_audit` 记录 `before 28 → after 22`，`duplicate_walls=0`、`zero_length_walls=0`、`collinear_overlap_pairs=0`、`overlap_conflicts=0`、`overlap_conflicts_after=0`、`overlap_area_mm2=0.0`、`exterior_walls=9`、`interior_walls=13`、`ok=true`；`render.wall_topology` 的 `ok=true`、门窗宿主缺失/冲突为空。`untrimmed_overlap_pairs=28` 是裁剪前角部挤出的信息项，不是冲突计数。
- **外墙 / 内墙分类**：按房间并集边界（elementary intervals）判定外墙与内墙，支持 L 形与部分共线房间；外墙 240 mm、内墙 120 mm。修复了旧预览「全部为 partition、统一 160 mm」的问题。
- **增量字段，不破坏旧契约**：`models.py` 以可选字段增量提供 `is_exterior / thickness_mm / trim_start_mm / trim_end_mm / run_id / wall_audit / wall_topology`，既有字段与消费语义保留；CAD 导入路径的源墙事实保持不变（`test_cad_import_walls_keep_source_facts_untouched`）。

### 2.2 门窗

- 生成式预览现在执行完整的洞口校验：宿主墙存在、沿墙中线对齐、轴线投影落在宿主墙裁剪后的 `[0, L]` 区间内、同墙洞口净距 ≥ 100 mm、冲突必须被标记。
- 修复 **QA-D01**：`door_entry` 与 `window_living` 曾在同一宿主墙重叠 150 mm（净距 −150 mm）却标记为通过；修复后客厅窗移至 x=4600，与入户门净距 **+150 mm**。
- 最终三档门窗 6 / 7 / 8 个（128㎡ 为门 5、窗 2）全部宿主有效、`validation_status=pass`、`eligible_for_blender=true`。

### 2.3 家具净空与布局

- **不嵌墙**：落地家具 footprint 与墙体实体（中线 ± 墙厚/2，考虑 trim 区间）最小穿透深度超过 25 mm 即判失败；壁挂电视与矮于 500 mm 的空调不计。
- **不堵门**：门洞两侧净空区（沿墙为洞宽，垂直墙面向外一个门扇宽）不得被落地家具阻挡。
- 最终三档受检落地家具 9 / 11 / 13 件：`wall_conflicts=0`、`wall_contacts=0`、`door_conflicts=0`、`door_minor=0`；在线 128㎡ 的 11 件落地家具零嵌墙、零堵门、零轻微侵入。
- 修复 **QA-D03**（电视柜、浴室柜、马桶嵌墙）与 **QA-D04**（厨房地柜、马桶、沙发、餐桌、浴室柜堵门）；同时修复 **QA-D09**：紧凑客厅仍可放置 2200×950 自定义大沙发（含 +300 mm 右移避让），`POST /v1/projects/{id}/furniture/custom` 回归通过。

### 2.4 相机

- 每套方案 4 个机位：3 个人眼视角（客厅 / 卧室 / 餐区，24 mm、fov 73.74°、视高 1550 mm）+ 1 个全屋鸟瞰（34 mm、fov 55.79°）。
- 人眼机位位于房间并集内、距最近墙 ≥ 100 mm、视线不穿墙，目标 120 mm 内锚定与标签语义一致的软装（客→客厅家具、餐→餐桌、卧→床）。
- 修复 **QA-D07**：餐区人眼视角曾误锚定茶几，现锚定 `dining_table_6`；4 个机位输出确定可复现。

## 3. 软装与材质：Warm Quiet Luxury / 暖木静奢

- **设计语言**：目录顶层新增 `design_language` 元数据，定义为「克制的暖中性色：黑胡桃与烟熏橡木、燕麦与烟橄榄色亚麻、罗马洞石、头层牛皮、哑光黑古铜。高饱和色只允许出现在水电系统示意层，不进入软装。」
- **目录兼容**：`asset_catalog.json` 仍为 **18 项材质 / 24 项资产**，全部既有 ID 保留，包括被测试与案例库锚定的 `mat_oak`、`mat_walnut`、`mat_linen_green`、`mat_linen_warm`、`mat_stone_light`、`sofa_3seat_modern` 等；`test_catalog_keeps_every_material_and_asset_id` 通过。
- **色板专业性**：18 项材质覆盖木饰面（自然橡木、胡桃木、灰橡木、浅灰橡木人字拼）、织物（灰绿亚麻、暖灰织物、科技布岩灰、棉麻陶土橘）、皮革（头层牛皮黑 / 棕、纳帕皮奶白）、石材（浅灰石材）、墙漆（暖白、豆绿、陶土粉）、哑光暖白烤漆、黑色金属与清玻璃。目录最大 HSV 饱和度 **0.514**（`mat_leather_brown #6B4A34`），低于工程阈值 0.72。
- **Blender 与 WebGL 管线对齐**：修复 **QA-D02**（旧版 18 项材质仅 10 项有预设，缺项回落默认灰）。最终 `blender_worker.py` 的 `MATERIAL_PRESETS` 覆盖 **18/18**，并新增 `MATERIAL_FINISH` / `MATERIAL_SECONDARY`（clearcoat、sheen、次表面色等）；`web/workbench.js` 的 `MATERIAL_COLORS` 覆盖 **18/18**。新增 `tests/test_interior_style.py` 9 项逐项比对线性色、粗糙度、金属度与饰面语义。
- **家具几何与呈现**：Blender Worker 家具几何细节、圆角、软装层次与棚拍灯光升级；WebGL 工作台消费墙体 `trim/thickness/is_exterior/fov_deg`，最终场景 Objects 460 · Tris 137,230，呈现暖木静奢质感。
- **原生渲染样张**（4 视图，`docs/release/v0.3.0-rc/visuals/`）：[native_living.png](../release/v0.3.0-rc/visuals/native_living.png)、[native_bedroom.png](../release/v0.3.0-rc/visuals/native_bedroom.png)、[native_dining.png](../release/v0.3.0-rc/visuals/native_dining.png)、[native_overview.png](../release/v0.3.0-rc/visuals/native_overview.png)。说明：原生 Blender 由 Interior Lead 自测（exit 0、约 14 s、4 视图）；QA 未独立复跑真实 Blender，QA 对材质预设做静态校验并实测最终 WebGL 渲染（见 §8）。

## 4. 界面与体验：浅暖专业工作台

- **统一设计系统**：主工作台与插件工作台从旧暗色、青色强调的 Demo 风格切换为浅暖底色（`rgb(242,239,233)`）、克制棕/墨色强调、清晰字体层级与更紧凑的信息密度；插件页旧主题（**QA-D05**）已统一，现与主工作台一致。
- **信息架构**：左侧项目列表与「需求对话」；中部「规则审查提示」以状态徽标区分「待确认 / 已通过 / 待完善」；右侧 CAD / Blender 工作台可切换，保留图层、视图、场景树与属性面板；插件工作台呈现 5 个插件与 45 条许可摘要，徽标采用「可离线 / provider · 内部许可 / 用户提供 / CC0 / CC-BY」单行表达。
- **视觉证据**（2026-12-22 00:03:24–00:04:57 以最终 CSS 重拍）：[final_01_cad_workspace.png](../qa/screenshots/final_01_cad_workspace.png)、[final_02_cad_mep.png](../qa/screenshots/final_02_cad_mep.png)、[final_03_blender_workspace.png](../qa/screenshots/final_03_blender_workspace.png)、[final_04_blender_camera2.png](../qa/screenshots/final_04_blender_camera2.png)、[final_05_settings_dialog.png](../qa/screenshots/final_05_settings_dialog.png)、[final_06_settings_rules.png](../qa/screenshots/final_06_settings_rules.png)、[final_07_plugins.png](../qa/screenshots/final_07_plugins.png)、[final_08_mobile_main.png](../qa/screenshots/final_08_mobile_main.png)。
- **巡检结果**：`final_inspection.json` 的 `problems=[]`；console error、pageerror、失败请求、HTTP ≥ 400 均为 0；桌面 1440×900 与移动 390×844 无横向溢出；`/` 关键 DOM 27/27、`/plugins` 关键 DOM 16/16、14 个本地静态资源全部 200。
- **S4 观感项 QA-O03**：插件页侧栏徽标换行问题已由 UX 修复为单行（内部许可 / 用户提供 / CC0 / CC-BY）；QA 报告 v1.1（2026-12-22 00:05 证据刷新）已确认 **QA-O03 CLOSED、S4 清零**，依据为 00:04:19 重拍的 `final_07_plugins.png`；PMO 已目检该截图，结果一致。

## 5. 规则语义与确定性引擎

- **职责边界不变**：外接智能体只输出受严格 Schema 约束的意图 JSON 与协调建筑师回复，不生成坐标、不改规格；澄清、默认值、几何、规则与版本由确定性 Python 引擎生成。
- **规则集**：13 条内置规则覆盖输入完整性、卫生间数量与位置一致性、房间几何与比例、门洞宿主、净高/门窗/入户门候选校核、旧房改造原图、地面构造分层、开放式厨房燃气报警、冰箱独立回路；另支持 `USER.*` 声明式自定义规则与提示。阈值来自 `data/design_knowledge.json`，保留 `verification_status`。
- **ASK 与 FAIL 语义**：缺失必答项或部分信息（例如已识别 2 个卫生间、仅记录 1 个位置）返回「待确认」并继续澄清，不误判为失败；明确违反规则（如门宽大于宿主墙、自交房间、入户门候选尺寸不足）才判失败并给出规则 ID、严重级别与规范说明。
- **演示项目状态说明**：最终在线发现项目「128平方米新房」显示「待完善」、规则 13 条 · 1 项待确认（卫生间数量与位置条目一致性）、质量分 77/100「良好」。这是规则引擎对不完整语义输入的**预期提示**，不是代码缺陷。
- **守卫与版本**：越界值、承重墙/燃气/封阳台等高风险操作、提示注入与冲突值继续被 `guard.py` 拦截；被拒绝的一轮不创建新规格版本，可执行的其余参数仍会编译。最终全量测试中规则、守卫、澄清与版本相关用例全部通过。

## 6. 兼容性与升级说明

| 兼容项 | v0.3.0 状态 |
| --- | --- |
| 产品版本 | `pyproject.toml` 的 `version` 与 `config.py` 的 `app_version` 均为 **0.3.0**（CR-03 批准并执行；PMO 23:25 复核） |
| HTTP API | 既有路由与字段语义不变；`GET /v1/catalog/assets` 正常返回（修复 D06 后返回注解为 `dict[str, object]`，保留新增 `design_language`） |
| 目录 ID | 18 项材质 / 24 项资产 ID 全部保留；`asset_licenses.json` 登记覆盖完整，`test_licensing.py` 通过 |
| 几何 Scene IR | 既有字段保留；新增 `is_exterior / thickness_mm / trim_start_mm / trim_end_mm / run_id / wall_audit / wall_topology` 为可选增量字段 |
| 外接智能体 | 仍为外部智能体平台「住宅设计语义服务智能体」v1.0.1、契约 1.0、文本模型 `external text model`、`vision_enabled=false`；智能体包签名、提示词、版本与 dist 副本一致性测试通过 |
| 数据与配置 | 未变更数据库 schema，无需数据迁移；`.env` 配置项不变；升级前仍建议按运维手册备份数据库与 `user_assets.json` |
| 前端与 PWA | 既有 DOM 契约保留（`/` 27 项、`/plugins` 16 项关键 ID）；`sw.js` 缓存名仍为 `rd-shell-v8`（见 §8 遗留项，旧缓存客户端建议硬刷新或清除站点数据） |
| 历史版本 | 旧 v0.1.0 的 web / source / android-debug 产物与 `update_manifest.json` 原样保留，未被 v0.3.0 构建覆盖 |

### 发布产物（`dist/`，2026-12-22 00:02:20 生成；PMO 逐项核对 sha256 与大小一致）

| 平台 / 产物 | 文件 | 大小 | sha256 |
| --- | --- | ---: | --- |
| Web / PWA | `rd-web-0.3.0.zip` | 410,163 B | `0c5f7eae8709ea3ca50180b25e11085b44d564f2f6b36dfb88fe17c80817a28c` |
| 源码包（Windows / macOS / Linux / iOS / HarmonyOS 清单条目当前指向源码包占位） | `rd-source-0.3.0.zip` | 12,934,902 B | `1f4f172bb431f07bfa6bc3c0e175703e50dd60e397a6942582249ed81f0e6cd2` |
| Android WebView 外壳（**debug keystore 签名**，非正式发布包） | `rd-android-0.3.0-debug.apk` | 16,861 B | `851cddc70d396fe7c0ebbd615863f4a5176c16768350d348235803d13ceb7c02` |
| 更新清单 | `update_manifest.json` | 2,275 B | version `0.3.0`，released_at `2026-12-21` |

- 发布包审计：`rd-web-0.3.0.zip` 17 项、`rd-source-0.3.0.zip` 227 项，均不含 `.env`、`data/runtime`、`*.db`、`tmp/`、`backups/` 等敏感或运行条目。
- 桌面与移动端清单条目仍为源码包占位，**不是可安装二进制**；Android 产物为 debug 签名 WebView 外壳。原生端正式构建不在本次范围。
- 源码包构建于 00:02:20，早于 M6 新增的发布说明与复盘记录；包内 `docs/product/` 为 v1.1 的六份治理文档。是否重建源码包以纳入 M6 文档由 Program Lead 决定（非阻断）。

## 7. 升级步骤（建议）

1. **备份**：停止写入后执行 `.\.venv\Scripts\python.exe scripts\backup.py --output backups`，确认 `residential-design.db` 与 `user_assets.json` 已备份。**注意：本次发布准备阶段 `backups/` 目录尚未生成，正式切换前必须完成此步。**
2. **保留旧版本**：确认 `tmp/rollback/dist-0.1.0/` 与 `tmp/rollback/m1-baseline/` 完好；旧 `dist/` 0.1.0 产物未被覆盖。
3. **部署**：使用 v0.3.0 源码部署，或用 `dist/rd-web-0.3.0.zip` 覆盖 `src/residential_design/web/` 静态资源；确认 `pyproject.toml` 与 `config.py` 版本为 0.3.0。
4. **重启并验证**：重启服务，访问 `/health`（200、`database=ok`）、`/v1/system/agent`（`mode=external`、`vision_enabled=false`、无明文凭据）；运行只读冒烟 `.\.venv\Scripts\python.exe scripts\qa_smoke.py --base-url http://127.0.0.1:8001 --project-id <演示项目ID>`，期望 62 passed / 0 failed / 0 warned。
5. **客户端刷新**：旧浏览器/PWA 客户端请硬刷新或清除站点数据，避免 `rd-shell-v8` 旧缓存导致短时新旧资源混杂。

## 8. 验证结果与证据

| 验证项 | 最终结果 | 证据 |
| --- | --- | --- |
| 静态检查 ruff | `All checks passed!`（最终磁盘 23:51:47；QA 00:02:24 证据刷新复跑通过；PMO 2026-12-22 00:03 独立复跑通过） | `docs/qa/evidence/final2_ruff.txt`、`final3_ruff.txt`；QA 报告 v1.1 §5 |
| 全量 pytest | **201 passed / 0 failed（12.71 s）**；QA 00:02:37 证据刷新复跑 **201 passed（10.48 s）**；PMO 00:03 独立复跑 **201 passed（12.68 s）** | `docs/qa/evidence/final2_pytest_full.txt`、`final3_pytest_full.txt` |
| 离线发布门禁 | `tests/test_release_quality.py` **17 passed / 0 failed（1.03 s）**；00:02:37 刷新复跑 **17 passed（1.05 s）** | `docs/qa/evidence/final2_release_gate.txt`、`final3_release_gate.txt` |
| 新增回归构成 | geom 18 项（`test_wall_topology.py` 9、`test_preview_cameras.py` 4、`test_preview_layout_clearance.py` 5）+ interior 9 项（`test_interior_style.py`）+ QA 17 项（`test_release_quality.py`）；QA 报告口径 201 = 原有 157 + 18 + 9 + 17 | QA 报告 §3、§5 |
| 在线只读冒烟 | **62 passed / 0 failed / 0 warned，exit 0**（00:02:38 证据刷新，8001 pid 72680，项目 spec v2 / messages=4；23:52:20 首跑同为 62/0/0） | `docs/qa/evidence/smoke_final.txt`、`smoke_final.json`、`preview_final.json` |
| 最终在线进程 | 8001 pid 72680 启动于 23:51:44，晚于全部被测源码 mtime；证据刷新 00:02–00:05；PMO 00:03 复核 `/health` 200 | QA 报告 v1.1 §2、§8；PMO 探测 |
| 浏览器最终巡检 | `final_inspection.json`（00:04:57）`problems=[]`；console/pageerror/失败请求/HTTP≥400 全为 0；8 张 `final_*.png` 于 00:03:24–00:04:57 以最终 CSS（`styles.css` 23:58:10）+ spec v2 / 4 条消息重拍 | `docs/qa/evidence/final_inspection.json`、`docs/qa/screenshots/final_*.png` |
| 缺陷状态 | **S1=0、S2=0、S3=0、S4=0 未关闭**；D01–D09 全部 CLOSED；QA-O03 已关闭（QA 报告 v1.1；00:04:19 重拍 `final_07_plugins.png` 单行徽标） | QA 报告 v1.1 §6、§8；[质量门禁](quality-gates.md) |
| 发布产物 | manifest 版本 0.3.0；全部条目 sha256 与 size 经 PMO 逐项核对一致 | `dist/update_manifest.json`、`dist/` |
| QA 最终建议 | **GO — 建议发布**（结论不变） | [QA 验收报告 v1.1](../qa/acceptance-report.md) §8.1 |

**说明**：QA 报告 v1.1（2026-12-22 00:05，证据刷新 23:59–00:05）已纳入最终 CSS 与重拍截图，确认 QA-O03 CLOSED、S4 清零，结论不变 GO。报告头部「被测产品」一栏仍写 v0.1.0，为文字未随版本更新同步，实际代码、重拍截图与构建版本分别为：徽标单行显示、v0.3.0。已登记为文档同步行动项 AI-05，不改变 QA 的 GO 结论。

## 9. 已知限制与遗留风险（非阻断，如实披露）

1. **外接智能体仍为文本模型**：`external text model` 不读图，`vision_enabled=false`；家具参考图定制为确定性启发式（`heuristic`），「海报/手绘 → 平面图」返回 `needs_provider`，商品图转模型为参数化近似并标注需复核。本版本未启用或声称任何视觉识别能力。
2. **真实外接智能体探针未在最终只读门禁执行**：`POST /v1/system/agent/probe` 会真实调用外部平台，不在只读 smoke 范围；已通过 `GET /v1/system/agent` 状态、凭据不泄露检查与智能体包完整性测试间接验证。建议发布后执行一次真实探针并记录 `app_version=v1.0.1`。
3. **原生 Blender 渲染由责任方自测**：4 张 `native_*.png` 由 Interior Lead 直跑 Blender 产出（exit 0、约 14 s），QA 未独立复跑真实 Blender；QA 独立完成材质预设静态校验与最终 WebGL 实测。AutoCAD/ODA 真实导出未纳入最终门禁（沿用既有测试覆盖）。
4. **WebGL 性能未量化**：SwiftShader 软件渲染下 Objects 460 · Tris 137,230，最终截图成功；过程巡检曾出现 30 s 截图等待超时（非应用报错），最终脚本 90 s 超时内完成。真实 GPU 与低端设备帧率未建立基线。
5. **PWA 缓存版本未 bump**：`sw.js` 缓存名仍为 `rd-shell-v8`；新会话验收通过，但旧缓存客户端首次访问可能短时出现新旧静态资源混杂，需硬刷新/清除站点数据。建议下一补丁更新缓存名。
6. **数据库备份与回滚演练未完成**：`tmp/rollback/m1-baseline` 与 `tmp/rollback/dist-0.1.0` 已建立并复核；但 `backups/` 尚未生成、正式回滚演练记录未产生。正式切换前必须完成数据库备份并按 [质量门禁](quality-gates.md) §7 演练。
7. **8000 真实运行库未验证**：QA 全程仅只读访问隔离的 8001 发现项目，未触碰 8000 运行库；切换前由运维按运行手册备份、冒烟。
8. **新门禁覆盖范围**：几何/家具/相机新门禁覆盖 90 / 128 / 160㎡ 生成式预览；其他面积与卫数组合、CAD 导入路径、用户自定义 hex 材质未纳入新门禁（由既有 201 项测试部分覆盖）。
9. **历史文档与版本字段同步**：`docs/testing.md` 等历史记录中的测试条数未随最终 201 项更新；QA 报告 v1.1 头部「被测产品」仍写 v0.1.0，待下一修订同步为 v0.3.0（QA-O03 已在 v1.1 关闭）。
10. **归档观察（非阻断，待确认）**：重拍后的插件页截图右侧「当前版本」显示 `0.1.0`、「最新版本」显示 `0.3.0`（`final_07_plugins.png`，00:04:19 重拍版），与构建版本 0.3.0 不一致；不影响演示功能，建议核对更新检查接口的 `current_version` 来源并统一。该项为 PMO 归档时观察，未被 QA 列为缺陷（AI-07）。
11. **原生端未发布**：Windows/macOS/Linux 安装包、iOS、HarmonyOS 未构建；Android 为 debug 签名 WebView 外壳；清单中桌面/移动条目为源码包占位。

## 10. 回滚说明

- **回滚包**：`tmp/rollback/m1-baseline/`（升级前源文件、测试、脚本、文档快照，237 个文件；不含 `.env`、`data/`、`dist/`、`tmp/`）与 `tmp/rollback/dist-0.1.0/`（旧 web / source / android-debug / manifest，sha256 与原件一致）。
- **触发条件**：发布或演示出现 S1（服务不可用、数据损坏、主界面白屏、几何大面积错误）且短时无法定位修复；或关键门禁回退。
- **步骤**：停止服务 → 按 [质量门禁](quality-gates.md) §7.3 选择 L1 单文件 / L2 领域 / L3 全量回退（恢复旧 `web/` 与源文件、恢复 `dist/` 旧产物与 `update_manifest.json`、按备份恢复 `residential-design.db` 与 `user_assets.json`）→ 启动并运行 `scripts/health.ps1` 或访问 `/health` → 浏览器清除站点数据/硬刷新 → 复跑 `scripts/qa_smoke.py`。
- **注意**：数据库恢复依赖 `scripts/backup.py --output backups` 生成的备份，该备份在本次发布准备阶段尚未生成；正式切换前必须补齐，否则只能做代码级回退而无法恢复数据。

## 11. 交付物与签批

- 发布产物：`dist/rd-web-0.3.0.zip`、`dist/rd-source-0.3.0.zip`、`dist/rd-android-0.3.0-debug.apk`、`dist/update_manifest.json`。
- 视觉证据：`docs/qa/screenshots/final_*.png`（8 张，最终 CSS 重拍）、`docs/release/v0.3.0-rc/visuals/native_*.png`（4 张）。
- 验收证据：`docs/qa/acceptance-report.md` v1.1、`docs/qa/evidence/final3_*`（00:02 刷新）与 `final2_*`（23:52 首跑）、`smoke_final.*`、`preview_final.json`、`final_inspection.json`。
- 治理归档：`docs/product/` 下章程、RACI、一日作战计划、风险台账、质量门禁、发布说明、复盘记录（v0.3.0）。

| 角色 | 签署 | 日期 |
| --- | --- | --- |
| 编制（PMO） | 已编制 | 2026-12-22 |
| 审核（Program Lead） | 已签批：GO（2026-12-22；QA 独立门禁 201 passed / smoke 62-0-0） | — |
| 最终验收（产品负责人） | 待用户确认 | — |
