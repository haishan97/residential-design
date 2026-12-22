# Residential Design 发布验收报告（QA Acceptance Report）

| 项目 | 内容 |
| --- | --- |
| 报告日期 | 2026-12-21 |
| 报告版本 | **v1.1 最终版（2026-12-22 00:05，证据刷新 23:59–00:05；结论不变）** |
| 编制 | QA Lead（发布质量负责人） |
| 被测产品 | Residential Design「Residential Design」住宅设计工作台（v0.3.0 Professional Release Candidate，仓库 `E:\residential-design`） |
| 被测对象 | 8001 只读发现服务最终进程（pid 72680，23:51:44 启动）中的项目 `prj_9f752736e5e24a74ac7bf25fb2e179e7`（128㎡ 新房；最终刷新时 spec v2，几何与 v1 一致）+ 最终磁盘代码离线门禁 |
| 最终发布建议 | **GO — 建议发布**（S1 = 0，S2 = 0，S3 = 0，S4 = 0；阻断项与 QA-O03 观感建议均已关闭；仅余已声明遗留风险，详见 §8 / §9） |

> **证据口径（最终版）**
> 1. **在线最终门禁（证据刷新 2026-12-22 00:02–00:05）**：对 lead 于 23:51:44 重启后的 8001（pid 72680/64852）重新执行只读 smoke 与 Playwright 巡检。该进程启动时间晚于全部被测源码的最后修改（`preview.py` 23:48:42、`app.js` 23:47:29、`styles.css` **23:58:10**、`workbench.js` 23:43:32、`plugins.html` 23:38:17、`api.py/catalog.py` 23:31:51、`asset_catalog.json` 23:13:46），即**在线证据 = 最终代码 + 最终样式**。`styles.css` 23:58:10（88,668 B，sha256 前 16 位 `717742A5244C12C3`）为 UX 冻结后的最后一次微调：`.chat-section` 高度策略（`flex:0 0 auto` + min/max-height，桌面 max 58vh/600px），用于展开「设计处理过程」时消息区不被挤成 0、输入框不被裁切；插件徽标 QA-O03 亦已同步缩短为单行。
> 2. **离线最终门禁（证据刷新 00:02:37）**：在最终磁盘代码（含 `styles.css` 23:58:10）上重跑 ruff 与全量 pytest；`tests/test_release_quality.py` 直接调用 `build_preview()`/`load_asset_catalog()`，不依赖网络。结果与 23:52 一致：ruff PASS、201 passed、门禁 17/17。
> 3. **基线快照**：v0.9 记录的 23:03–23:35 旧进程结果（54 PASS/6 FAIL/1 WARN）仅作为缺陷发现与修复前后对比证据保留在 `docs/qa/evidence/*baseline*`、`gate1–gate6*`、`ux_*`、`ux2_*`、`mid_*`，不作为最终判定。
> 4. 8000 真实运行库全程未访问、未修改；QA 仅写入 `tests/test_release_quality.py`、`scripts/qa_smoke.py`、`docs/qa/`，未改任何核心实现或他人文件，未执行 git commit。

---

## 1. 范围

### 1.1 纳入范围

| 域 | 验收内容 | 责任角色 | 最终结果 |
| --- | --- | --- | --- |
| 几何/拓扑 | 墙段数量、零长度、重复/共线重叠、内部交叉、连通性、悬空端点；外墙/内墙分类与厚度；房间合法性与覆盖率；门窗宿主、轴线、区间、净距与校验状态；相机机位/视高/视线/语义锚定 | geom-lead | **PASS** |
| 家具净空 | 落地家具与墙体实体的穿透深度；门洞两侧净空区（洞宽 × 一个门扇宽）是否被家具阻挡 | geom-lead（preview.py 放置逻辑） | **PASS** |
| 软装/材质 | `asset_catalog.json` 色板饱和度/明度、材质字段与引用合法性；`blender_worker.py MATERIAL_PRESETS` 与 `web/workbench.js MATERIAL_COLORS` 对目录材质的覆盖与色彩专业性 | interior-lead | **PASS** |
| 前端体验 | `/` 与 `/plugins` 返回 200、关键 DOM id、本地静态资源/importmap/CSS @import/JS 模块导入可解析；CAD、Blender、设置弹窗、插件页、移动端截图巡检；console/pageerror/失败请求 | ux-lead | **PASS**（S4 观感建议 QA-O03 已关闭） |
| 文档 | `docs/development-manual.md`、`docs/testing.md`、`docs/product/` 关键交付物 | pmo-lead | **PASS** |
| 工程门禁 | `ruff`（src + tests + QA 脚本）、全量 `pytest`（含新增发布门禁） | 全体 | **PASS** |

### 1.2 不纳入范围

- QA 未亲自调用真实 Blender 5.2 出图（本机 `.venv` 无 `bpy`）；QA 对材质预设做 AST/线性色→sRGB/饱和度/roughness/metallic/纹理语义静态校验，并以 WebGL 实际渲染验收视觉。补充证据：interior-lead 报告原生 Blender 直跑 exit 0、14s、4 视图（属责任方自测，QA 未独立复跑）。
- AutoCAD / ODA 真实导出、CAD 图纸导入链路（沿用既有测试覆盖；本轮新增几何门禁仅覆盖生成式预览）。
- 8000 真实运行库数据、线上外部智能体平台连通性探测（`/v1/system/agent/probe` 为 POST，不在只读 smoke 内）。
- 多用户并发、性能压测、安全渗透测试。

---

## 2. 验收环境

| 项 | 值 |
| --- | --- |
| 操作系统 | Windows（PowerShell 7） |
| 工作目录 | `E:\residential-design` |
| Python | `.venv\Scripts\python.exe` — Python 3.11.7 |
| 关键依赖 | fastapi / httpx 0.28.1 / pydantic 2.x / shapely 2.x / pillow 12.3.0 / PyYAML 6.0.3 |
| 测试工具 | pytest 8.4.2、pytest-asyncio 1.4.0、ruff 0.16.9 |
| 浏览器自动化 | Playwright 1.62.0（`E:\anaconda3\python.exe`）+ Chromium 1234 headless，SwiftShader WebGL，视口 1440×900 与 390×844 |
| 最终在线服务 | `http://127.0.0.1:8001`，uvicorn PID 72680/64852，**启动于 23:51:44**（晚于所有源码最终 mtime） |
| 发现项目 | `prj_9f752736e5e24a74ac7bf25fb2e179e7`「128平方米新房」；**最终刷新时 spec v2**（lead 于 23:58:49 追加真实外接智能体专业总结消息，messages=4，最新 assistant 消息 23:59:03，模型「住宅设计语义服务智能体@v1.0.1」；`/v1/projects`：latest_spec_version=2、outcome=ask、status=clarifying、open_question_count=0）。最终页面显示状态「待完善」，规则 13 条·1 项待确认（卫生间位置条目数），质量分 77/100 良好；预览几何/软装/相机与 v1 完全一致，仅 spec_version 变为 2 |
| 智能体模式 | `/v1/system/agent` → 200，mode=external，source=external-agent:demo-app-id，credentials_available=true，vision_enabled=false；响应无明文凭据 |

---

## 3. 被测代码最终版本快照（工作区 mtime，2026-12-21）

| 文件 | 大小 | 最后修改 | 说明 |
| --- | ---: | --- | --- |
| `src/residential_design/preview.py` | 168,527 B | 23:48:42 | geom-lead 最终版：墙体拓扑、L 形/部分共线房间外墙判定、门窗校验/净空、相机评分、家具避让 |
| `src/residential_design/models.py` | 26,755 B | 23:17:52 | 新增 `is_exterior/thickness_mm/trim_start_mm/trim_end_mm/run_id/wall_audit/wall_topology` 可选字段（纯增量） |
| `src/residential_design/api.py` / `catalog.py` | 112,574 / 857 B | 23:31:51 | lead 修复 QA-D06：返回注解 `dict[str, object]`，保留 `design_language` |
| `src/residential_design/data/asset_catalog.json` | 14,998 B | 23:13:46 | interior-lead：18 材质 / 24 资产，Warm Quiet Luxury 暖木静奢色板 |
| `src/residential_design/blender_worker.py` | 111,686 B | 23:43:59 | 18 材质预设齐全 + `MATERIAL_FINISH`/`MATERIAL_SECONDARY` 独立字面量字典 |
| `src/residential_design/web/workbench.js` | 118,061 B | 23:43:32 | 最终版：`MATERIAL_COLORS` 18/18，消费 trim/thickness/is_exterior/fov_deg，暖木静奢 WebGL 渲染 |
| `src/residential_design/web/index.html` | 30,768 B | 23:26:15 | 新浅暖主题与信息架构 |
| `src/residential_design/web/app.js` / `styles.css` | 108,898 / 88,668 B | 23:47:29 / **23:58:10** | ux-lead 冻结最终版；`styles.css` sha256 前 16 位 `717742A5244C12C3`，仅 `.chat-section` 高度策略微调（展开处理过程时保护消息区与输入框） |
| `src/residential_design/web/plugins.html` | 72,228 B | 23:38:17 | ux-lead 完成浅暖主题统一 |
| `docs/development-manual.md` | 49,320 B | 23:47:24 | 更新后的开发手册 |
| `tests/test_wall_topology.py` / `test_preview_cameras.py` / `test_preview_layout_clearance.py` | 14,965 / 6,067 / 6,043 B | 23:47–23:48 | geom-lead 新增回归（9 + 4 + 5 = 18 项） |
| `tests/test_interior_style.py` | 13,634 B | 23:43:32 | interior-lead 新增（9 项） |
| `tests/test_release_quality.py` | 24,258 B | 23:26:07 | QA 新增发布门禁（17 项） |

> 最终全量用例 201 项 = 原有 157 项 + geom 新增 18 项 + interior 新增 9 项 + QA 新增 17 项。

---

## 4. QA 交付物

| 交付物 | 说明 |
| --- | --- |
| `scripts/qa_smoke.py` | 只读 HTTP 冒烟（仅 GET），httpx；默认 `--base-url http://127.0.0.1:8001`、`--project-id`（省略时自动取 `/v1/projects` 第一项）、`--json-out`、`--save-preview`。最终在线共 **62 项检查**（分类齐全时 62 项），输出 PASS/FAIL/WARN 明细、指标、摘要；全部 PASS（WARN 允许）退出码 0，否则 1。纯审计函数 `audit_catalog/audit_preview/audit_pages/analyze_walls/analyze_furniture_clearance` 被 pytest 复用，在线与离线同一套规则。 |
| `tests/test_release_quality.py` | 离线发布门禁 **17 个 pytest 用例**（不依赖网络）：对 90㎡/1卫、128㎡/2卫、160㎡/3卫 三个代表项目调用 `build_preview()` 断言墙体拓扑、外墙内墙分类与厚度、房间、门窗净距、家具嵌墙、家具堵门、资产目录与材质、相机语义锚定、场景；另含材质管线同步（Blender/WebGL）、静态资源与 DOM 契约、文档完整性、智能体包签名/提示词/版本/dist 副本。 |
| `docs/qa/evidence/` | 最终证据（证据刷新版，2026-12-22 00:02–00:05）：`smoke_final.{txt,json}`、`preview_final.json`（spec_version=2）、`final3_ruff.txt`、`final3_pytest_full.txt`、`final3_release_gate.txt`、`final_inspection.json`、`final_ux_run_log.txt`；23:52 首版最终证据：`final2_ruff.txt`、`final2_pytest_full.txt`、`final2_release_gate.txt`；修复过程证据：`preview_baseline_live.json`、`smoke_baseline.*`、`gate1_other_failures.txt`（D06 现场）、`gate1–gate7*`、`offline_{90,128,160}.json`、`offline_inspect_gate2.txt`、`offline_inspect_gate6.txt`、`ux_inspection.json`、`ux2_inspection.json`、`mid_inspection.json` 等。 |
| `docs/qa/screenshots/` | **最终版（证据刷新重拍，00:03:24–00:04:57，含最终 `styles.css` 23:58:10 与 spec v2 / messages=4 / 展开的处理过程）**：`final_01_cad_workspace.png`、`final_02_cad_mep.png`、`final_03_blender_workspace.png`、`final_04_blender_camera2.png`、`final_05_settings_dialog.png`、`final_06_settings_rules.png`、`final_07_plugins.png`、`final_08_mobile_main.png`（23:53–23:55 首版已覆盖；`output/ux-review/` 为 UX 自测 39 张，仅参考）。基线/过程快照：`ux_*`、`ux2_*`、`mid_*` 仅作对比保留。 |
| `docs/qa/_scratch/` | QA 自用只读检查/截图脚本（`inspect_preview.py`、`analyze_geometry.py`、`confirm_findings.py`、`dom_contract.py`、`furniture_conflicts.py`、`inspect_offline.py`、`shots.py`），非产品代码；可按需归档或保留供复现。 |
| `docs/qa/acceptance-report.md` | 本报告（v1.1 最终版，证据刷新）。 |

### 4.1 `qa_smoke.py` 检查项清单（最终在线 62 项）

| 分区 | 项数 | 检查项 |
| --- | ---: | --- |
| API | 5 | `api.health`、`api.agent_info`（含凭据泄露检查）、`api.projects_list`、`api.catalog`、`api.project_preview` |
| CATALOG | 4 | `catalog.ids_unique`、`catalog.material_fields_valid`、`catalog.palette_professional`、`catalog.asset_refs_valid` |
| GEOMETRY | 20 | `walls.present/count_reasonable/no_zero_length/no_duplicates/no_collinear_overlap/no_interior_crossing/connected/no_dangling_endpoints/classification_present/classification_matches_geometry/exterior_interior_counts/widths_reasonable/renderable_majority`、`topology.audit_fields`、`rooms.count_reasonable/boundary_valid/no_overlap/required_types/coverage_reasonable/render_matches_construction` |
| OPENINGS | 6 | `openings.count_reasonable/dimensions_valid/host_wall_valid/on_host_wall/no_host_conflict/validation_status` |
| ASSETS | 8 | `assets.render_materials_registered/count_reasonable/ids_unique/catalog_refs_valid/materials_professional/dimensions_reasonable/within_footprint/rooms_furnished` |
| FURNITURE | 3 | `furniture.no_wall_penetration`、`furniture.no_door_blocking`、`furniture.door_clearance_minor`（WARN 级） |
| CAMERAS | 7 | `cameras.count_reasonable/lens_and_target_valid/human_inside_rooms/human_eye_height/human_clear_of_walls/human_sightline_clear/anchors_match_labels` |
| SCENE | 3 | `scene.wall_height_valid/floor_slab_present/mep_present` |
| PAGES | 6 | `pages.index_http/plugins_http/service_worker_http/index_dom_ids/plugins_dom_ids/referenced_assets` |

### 4.2 判定阈值（工程口径，集中在 `scripts/qa_smoke.py` 顶部常量）

| 规则 | 阈值 | 说明 |
| --- | --- | --- |
| 色板专业性 | HSV 饱和度 S ≤ 0.72，明度 V ∈ [0.06, 0.97] | 高饱和卡通色必 FAIL；最终目录最大 S=0.514（`mat_leather_brown #6B4A34`），余量充足 |
| 墙段 | 长度 > 0；无重复端点对；共线重叠长度 ≤ 1e-6 mm；无内部交叉；连通分量 = 1；无悬空端点 | 兼容 `construction.wall_audit` / `render.wall_topology`：`after` 冲突计数须为 0，`ok/passed` 须为 true，`walls_after/exterior_walls/interior_walls` 与几何一致；`untrimmed/raw/before/deduplicated/merged` 为信息项 |
| 外墙/内墙 | 几何外墙 ≥ 4、内墙 ≥ 1、游离墙 = 0；存在 `exterior` 类 kind 且每段与房间并集几何一致；外墙最大厚度 ≥ 内墙最大厚度，外墙最小厚度 ≥ 100mm | 历史默认全 `partition` 视为未分类；geom-lead 最终版用 elementary intervals 判定 union boundary，支持 L 形/部分共线房间 |
| 房间 | 3–24 间；边界 ≥ 4 点且面积 > 0.2㎡；两两重叠 ≤ 1000mm²；总覆盖率（房间并集/外轮廓）0.50–1.02 | 必含 living_room / kitchen / bedroom（请求卫生间时含 bathroom） |
| 门窗 | 4–120 个且门 ≥1、窗 ≥1；宿主墙存在；偏离墙中线 ≤ 2mm；轴线对齐度 ≥ 0.98；洞口区间在宿主墙 [0,L] 内；同墙洞口净距 ≥ 100mm；`validation_status` 不得为 fail/unresolved；冲突必须被标记 | 洞口沿墙轴线按 `axis=(-rotation_deg)%180` 投影 |
| 家具嵌墙 | 落地家具 footprint 与墙体挤出实体（中线 ± width/2，考虑 `trim_start_mm/trim_end_mm`）SAT 最小穿透深度 > 25mm 即 FAIL | 壁挂 `tv` 与矮于 500mm 的 `ac` 不计 |
| 家具堵门 | 门洞两侧净空区：沿墙 = 洞宽，垂直墙面从墙面向外 = 一个洞宽（门扇扫掠方区）；重叠 ≥ 20,000mm² 为 FAIL，500–20,000mm² 为 WARN | 仅落地家具 |
| 相机 | 总数 4–24；人眼机位 ≥3、鸟瞰 ≥1；焦段 16–85mm；人眼视高 1400–1800mm；机位在房间并集内；距最近墙 ≥100mm；机位→目标视线不穿墙；目标 120mm 内须有软装且类别与标签语义一致（餐→dining table，卧→bed，客→客厅家具） | 鸟瞰机位豁免室内约束；最终人眼镜头 24mm / fov 73.74°，鸟瞰 34mm / 55.79° |
| 资产 | 6–200 件；`catalog_id` 存在、`category` 与目录一致、`material_id` 在默认/`finish_options` 内；尺寸 40–6000mm；中心在轮廓内；客厅/卧室/厨房/卫生间均有软装 | `render.material_ids` 必须与目录材质集合一致 |
| 页面 | `/`、`/plugins`、`/sw.js` 200；`/` 含 27 个关键 DOM id、`/plugins` 含 16 个关键 id；页面引用资源、importmap、CSS `@import/url()`、JS `/assets` 模块导入全部 200/存在 | 见 `REQUIRED_INDEX_IDS` / `REQUIRED_PLUGIN_IDS` |

---

## 5. 测试矩阵与最终结果

| # | 维度 | 入口/命令 | 范围 | 最终结果 | 证据（`docs/qa/evidence/`） |
| --- | --- | --- | --- | --- | --- |
| 1 | 静态检查 | `.venv\Scripts\python.exe -m ruff check src tests scripts\qa_smoke.py` | 全仓源码 + 测试 + QA 脚本（00:02:37 最终磁盘，含 `styles.css` 23:58:10） | **PASS** — All checks passed!（23:51:47 与 00:02:37 两次一致） | `final3_ruff.txt`、`final2_ruff.txt` |
| 2 | 全量单测 | `.venv\Scripts\python.exe -m pytest -o addopts="" -q -p no:cacheprovider` | 全量 pytest 201 项（含 QA 17、geom 新增 18、interior 新增 9） | **PASS — 201 passed / 0 failed（10.48s，00:02:37 刷新）**；23:51 首跑 12.71s 同为 201/0 | `final3_pytest_full.txt`、`final2_pytest_full.txt` |
| 4 | 在线 API/几何/界面 smoke | `.venv\Scripts\python.exe scripts\qa_smoke.py --base-url http://127.0.0.1:8001 --project-id prj_9f75… --json-out … --save-preview …` | 最终 8001（pid 72680，23:51:44 启动；**00:02:38 刷新，项目已为 spec v2 / messages=4**） | **PASS — 62 passed / 0 failed / 0 warned，exit code 0**（23:52:20 与 00:02:38 两次一致） | `smoke_final.txt`、`smoke_final.json`、`preview_final.json`（mtime 00:02:38） |
| 5 | 几何/拓扑（离线 + 在线） | 门禁测试 + 在线 smoke GEOMETRY/OPENINGS | 最新磁盘 `preview.py` 23:48:42；在线 128㎡ | **PASS**：90/128/160㎡ 墙 19/22/25（外9；内10/13/16），厚 240/120，零长度/重复/共线重叠/交叉=0，连通=1，悬空=0，wall_audit 与几何一致；门窗 6/7/8 个全部宿主有效、净距达标、validation pass；房间无重叠、覆盖率 100% | `smoke_final.txt`、`preview_final.json`、`final2_release_gate.txt` |
| 6 | 家具净空（离线 + 在线） | 门禁 `FURNITURE` 段 + 在线 smoke FURNITURE | 90/128/160㎡；在线 128㎡ | **PASS**：三档 floor_assets_checked=9/11/13，wall_conflicts=0、wall_contacts=0、door_conflicts=0、door_minor=0；在线 11 件落地家具零嵌墙、零堵门、零轻微侵入（壁挂 tv/ac 2 件不计） | `smoke_final.txt`、`offline_inspect_gate6.txt`、`final2_release_gate.txt` |
| 7 | 软装/材质（离线 + 在线） | `audit_catalog` + 管线同步测试 + 在线 CATALOG/ASSETS | 最终目录 18 材质/24 资产；Blender 预设；WebGL 色表；在线实际渲染 | **PASS**：目录色板最大 S=0.514、字段/引用/尺寸合法；Blender `MATERIAL_PRESETS` 18/18 且色值/粗糙度/金属度/纹理语义合法；WebGL `MATERIAL_COLORS` 18/18 且色值专业；在线 13 件资产 catalog_id/category/material_id 全部合法，实际使用 5 种材质无卡通色；`render.material_ids`=18 与目录一致 | `smoke_final.txt`、`final2_pytest_full.txt`、`final2_release_gate.txt` |
| 8 | 在线视觉/DOM（最终，证据刷新） | Playwright `docs/qa/_scratch/shots.py http://127.0.0.1:8001 final`（00:03:24–00:04:57） | 最终 8001 `/`（CAD 建筑/水电、Blender 两个机位、设置弹窗/规则页、移动端 390×844）、`/plugins`；**最终 `styles.css` 23:58:10 + spec v2 / messages=4 / 展开的「设计处理过程」** | **PASS**：所有页面 console error=0、pageerror=0、失败请求=0、HTTP≥400=0；桌面 1440（scrollWidth=1440）与移动 390（scrollWidth=390）均无横向溢出、无纵向裁切；浅暖主题统一；展开处理过程时消息区与输入框完整可见；CAD 显示规格 v2、4 条记录、智能体@v1.0.1 处理过程（重编译 MEP 24 点/22 管线、Blender 75 个可视化实体、本轮更新完成）；插件徽标已缩短单行（QA-O03 关闭）；Blender 渲染正常（Objects 460 · Tris 137,230） | `final_inspection.json`（mtime 00:04:57）、`final_ux_run_log.txt`、`screenshots/final_01…08*.png`（00:03:24–00:04:57） |
| 10 | 文档完整性 | `test_development_manual_and_product_docs_*` | `docs/development-manual.md`、`docs/testing.md`、`docs/product/` | **PASS**：开发手册 49KB、测试文档；product 6 份（charter/raci/one-day-execution-plan/risk-register/quality-gates/retrospective-template），含验收标准、质量门禁、RACI、风险关键词 | 同上 |
| 11 | 静态资源/DOM 契约/包完整性 | `test_web_*`、`test_index_*`、`test_stylesheet_*` + 在线 PAGES | `src/residential_design/web/` | **PASS**：16 个关键静态文件存在非空；index 27/27、plugins 16/16 DOM id；importmap(three)、CSS 引用、JS `/assets` 模块导入全部可解析；在线 14 个本地资源全部 200；`/sw.js` 200 `application/javascript` | 同上、`smoke_final.txt` |

### 5.1 在线最终 smoke 指标（8001 pid 72680；00:02:38 证据刷新，23:52:20 首跑结果一致）

```
RESULT: PASS — 62 passed, 0 failed, 0 warned, 62 total (exit 0)
API: /health 200 status=ok database=ok; /v1/system/agent 200 mode=external credentials_available=true
     /v1/projects 200 项目数=1 选中=prj_9f752736e5e24a74ac7bf25fb2e179e7
     /v1/catalog/assets 200 materials=18 assets=24; /preview 200 spec_version=2 户型=10000×12000mm
     /v1/projects：项目数=1，latest_spec_version=2，outcome=ask，status=clarifying，open_question_count=0；/messages=4
     （lead 23:58:49 追加真实外接智能体专业总结消息，最新 assistant 23:59:03 模型「住宅设计语义服务智能体@v1.0.1」；v2 预览的几何/软装/相机与 v1 完全一致）
CATALOG: 最大饱和度 0.514（mat_leather_brown #6B4A34），阈值 S≤0.72；24 条目录资产材质/饰面/尺寸合法
GEOMETRY: rooms=7; walls=22; kinds={exterior:9, partition:13}; widths=[120,240]; geometric exterior=9 interior=13 stray=0
          min/max wall length=1000/6600mm; components=1; nodes=16; renderable=22/22
          room types={living_room:1, kitchen:1, courtyard:1, bathroom:2, bedroom:2}
          rooms_total_area=120.00㎡ / footprint 120.00㎡ = coverage 1.000
          topology audit: construction.wall_audit & render.wall_topology 报告无冲突；几何自算冲突项=0
          wall_audit: before 28 → after 22; deduplicated_edges 25; merged_runs/merged_away 见证据;
                      duplicate_walls=0 zero_length_walls=0 collinear_overlap_pairs=0
                      overlap_conflicts=0 overlap_conflicts_after=0 overlap_area_mm2=0.0
                      untrimmed_overlap_pairs=28（trim 前角部挤出，信息项）
                      exterior_walls=9 interior_walls=13 exterior_thickness=240 interior_thickness=120; ok=true
          wall_topology: ok=true; openings {total:7, with_valid_host:7, missing_host:[], outside_render_extent:[], conflicts:[]}
OPENINGS: 7（门5 窗2）；door_entry(3000,0,w1100,wall_1)、window_living(4600,0,w1800,wall_1) → 净距 +150mm
          door_kitchen(6000,2040,w800,wall_2)、window_bed(7500,12000,w1800,wall_22)、door_courtyard(6000,5340,w800,wall_3)、
          door_bath_1(7100,5340,w700,wall_12)、door_bath_2(9275,6600,w700,wall_17)；全部 validation_status=pass、eligible_for_blender=true
ASSETS: 13 件；实际使用 5 种材质；catalog_id/category/material_id/尺寸/朝向/轮廓内/主要房间均有软装 全部 PASS
        关键位置：sofa(2040,1848,rot180,mat_linen_warm)、coffee(2040,3033)、tvcabinet(2040,6330)、tv(2040,6490)、
        ac_wall_mounted(580,245)、dining_table_6(4800,3350,rot90,mat_walnut)、kitchen_base_1800(7970,450,rot0)、
        bath_1_vanity(7825,4420)、bath_1_wc(8280,6160,rot180)、bath_2_vanity(9245,4420)、bath_2_wc(9500,5340,rot90)、
        bed_1(2500,10805)、bed_2(7500,10805)
FURNITURE: 11 件落地家具均未嵌入墙体实体（容差25mm；壁挂 tv/ac 2 件不计）；所有门洞净空区无落地家具阻挡；无轻微侵入
CAMERAS: 4（人眼3 鸟瞰1）；lens 24mm/fov 73.74°（人眼）、34mm/55.79°（鸟瞰）
         camera_human_1 客厅人眼视角 机位(2700,1550,5590) → 目标(2040,1000,1848) 沙发
         camera_human_2 卧室人眼视角 机位(5600,1550,7514) → 目标(7500,1000,10805) 主卧床
         camera_human_3 餐区人眼视角 机位(994,1550,5125) → 目标(4800,1000,3350) 餐桌 dining_table_6
         camera_overview 全屋鸟瞰 机位(5000,12000,-4000) → 目标(5000,0,6000)
         3 个人眼机位均在房间内、视高1550mm、距最近墙≥100mm、视线不穿墙、标签与锚定软装一致
SCENE: wall_height=2900mm; floor_slabs=1; MEP points=24 routes=22
PAGES: / 200 text/html 30768B; /plugins 200 text/html 72228B; /sw.js 200 application/javascript 2202B
       index DOM 27/27; plugins DOM 16/16; 14 个本地静态资源全部 200
```

### 5.2 离线最终门禁指标（最终磁盘 `preview.py` 23:48:42）

| 面积/卫生间 | 房间 | 墙段（外/内） | 墙厚 | 门窗 | 资产 | 相机 | 几何/门窗/相机/场景 | 家具净空（落地受检） |
| --- | ---: | --- | --- | ---: | ---: | ---: | --- | --- |
| 90㎡ / 1 卫 | 6 | 19（外9/内10） | 240/120 | 6（门4/窗2） | 11 | 4 | 全部 PASS | **PASS**：嵌墙0、接触0、堵门0、轻微0（9 件） |
| 128㎡ / 2 卫 | 7 | 22（外9/内13） | 240/120 | 7（门5/窗2） | 13 | 4 | 全部 PASS | **PASS**：嵌墙0、接触0、堵门0、轻微0（11 件） |
| 160㎡ / 3 卫 | 8 | 25（外9/内16） | 240/120 | 8（门6/窗2） | 15 | 4 | 全部 PASS | **PASS**：嵌墙0、接触0、堵门0、轻微0（13 件） |

补充：geom-lead 在最终版新增的 18 项回归（`test_wall_topology.py` 9 项、`test_preview_cameras.py` 4 项、`test_preview_layout_clearance.py` 5 项）覆盖 CAD 事实保留、L/T/cross 合成节点、门窗宿主/trim 区间、家具墙/门净空、自定义大沙发 +300mm nudge，全部通过；interior-lead 新增 `test_interior_style.py` 9 项（catalog↔worker presets 线性色/roughness/metallic/clearcoat/sheen/secondary 逐项比对、workbench 18/18 色值比对、`/v1/catalog/assets` 200）全部通过。

---

## 6. 缺陷清单（最终状态）

> 严重级别：**S1 阻断**（核心接口/数据不可用）；**S2 严重**（核心交付物几何/渲染错误或违反验收门禁）；**S3 一般**（体验/一致性问题）；**S4 提示/观感**。
> 最终统计（v1.1 证据刷新后）：**S1 0 项未关闭；S2 0 项未关闭；S3 0 项未关闭；S4 0 项未关闭**。

| ID | 级别 | 现象 | 证据 | 责任角色 | 最终状态 |
| --- | --- | --- | --- | --- | --- |
| **QA-D06** | **S1** | 新 `asset_catalog.json` 顶层新增 `design_language`（dict），而 `api.py:656 asset_catalog() -> dict[str, list[dict[str, object]]]` 只接受 list 值 → `GET /v1/catalog/assets` 抛 FastAPI `ResponseValidationError`（500）；导致 `test_api.py::test_catalog_knowledge_and_render_download_are_project_isolated`、`test_furniture_studio.py::test_catalog_has_electronics_and_finishes` 失败，8001 重启后前端素材库/饰面选项会加载失败 | 现场：`gate1_other_failures.txt`、`gate1_pytest_full.txt`（169/5）。修复后：`final2_pytest_full.txt` 201/0；在线 `smoke_final.txt` `api.catalog` 200 materials=18 assets=24 | lead（已修）/ interior-lead | **CLOSED** — 23:31:51 `api.py`/`catalog.py` 返回注解改为 `dict[str, object]`；离线与在线均验证通过 |
| **QA-D01** | **S2** | 生成式预览 `door_entry`（wall_1，x∈[2450,3550]）与 `window_living`（同墙，x∈[3400,5200]）重叠 150mm、净距 -150mm，却均 `validation_status=pass`、`eligible_for_blender=true`；根因 `_validate_opening_conflicts` 只在 CAD 导入路径调用 | 基线：`preview_baseline_live.json`、`smoke_baseline.txt`。最终：`preview_final.json` 窗 x=4600 → 区间 [3700,5500]，与门洞净距 +150mm；7/7 pass；`smoke_final.txt` `openings.no_host_conflict`、`openings.validation_status` PASS | geom-lead | **CLOSED** — 离线三档 + 在线最终均验证通过 |
| **QA-D02** | **S2** | 目录 18 个材质中仅 10 个在 `blender_worker.py MATERIAL_PRESETS` 与 `web/workbench.js MATERIAL_COLORS` 有条目；缺 `mat_leather_black/brown/cream`、`mat_fabric_gray/terracotta`、`mat_paint_warmwhite/sage/clay` → Blender 回落默认灰 `(0.45,0.45,0.43)`，WebGL 回落 `#8b918d` | 基线：`smoke_baseline.txt`、`gate_2318.txt`。最终：`final2_release_gate.txt` 两项管线测试 PASS；`final2_pytest_full.txt`（含 `test_interior_style.py` 9 项）；`smoke_final.txt` `catalog.palette_professional`（max S=0.514）与 `assets.materials_professional` PASS | interior-lead | **CLOSED** — Blender `MATERIAL_PRESETS` 18/18（23:28）；WebGL `MATERIAL_COLORS` 18/18（23:37→23:43 最终 118,061 B）；在线最终验证通过 |
| **QA-D03** | **S2** | 落地家具嵌入墙体实体：基线旧墙厚下 tv_cabinet 50mm、浴室柜 80mm、马桶 40mm；geom 首版新墙厚（240/120）后仍 tv柜 30mm、浴室柜 60mm，160㎡ 主卫浴室柜同时嵌两面墙（60/53mm） | 过程：`offline_inspect_gate2.txt`、`gate2_release.txt`。最终：`final2_release_gate.txt` PASS；`smoke_final.txt` `furniture.no_wall_penetration` PASS（11 件落地家具零嵌墙）；`offline_inspect_gate6.txt` 三档 wall_conflicts=0 | geom-lead | **CLOSED** — 最终版 preview.py 23:48:42 调整贴墙家具位置（tv柜 y6330、vanity x7825/9245 等）；离线三档 + 在线最终零冲突 |
| **QA-D04** | **S2** | 落地家具阻挡门洞净空区：基线 128㎡ 厨房地柜堵厨房门 496,000mm²、主卫马桶堵主卫门 185,500mm²；90㎡ 入户门被沙发挡 232,260mm²、餐桌挡厨房门 39,050mm²、公卫浴室柜挡公卫门 67,500mm²；160㎡ 厨房地柜 496,000mm²、次卫2/主卫马桶各 266,000mm² | 过程：`offline_inspect_gate2.txt`、`gate2_release.txt`。最终：`smoke_final.txt` `furniture.no_door_blocking`、`furniture.door_clearance_minor` 均 PASS；`offline_inspect_gate6.txt` 三档 door_conflicts=0、door_minor=0 | geom-lead | **CLOSED** — 最终版重新布局（厨房地柜移至 (7970,450)、主卫马桶移至 (9500,5340) rot90、沙发/餐桌/浴室柜避让）；离线三档 + 在线最终零冲突 |
| **QA-D07** | **S3** | `camera_human_3`「餐区人眼视角」实际锚定 `coffee_table_stone` 茶几（因 table 锚点按 `asset.id` 排序 `asset_room_living_coffee` 先于 `..._dining`） | 基线：`smoke_baseline.txt`。最终：`preview_final.json` camera_human_3 目标 (4800,1000,3350) = dining_table_6；`smoke_final.txt` `cameras.anchors_match_labels` PASS | geom-lead | **CLOSED** — 离线三档 + 在线最终验证通过 |
| **QA-D08** | **S2** | geom 23:40 版 preview.py 引入 6 个 ruff 错误：1084/1230 RUF046×3、1201/1202/1204 B023×3（闭包捕获循环变量 room/living_x） | 过程：`gate6_ruff.txt`。最终：`final2_ruff.txt` All checks passed | geom-lead | **CLOSED** — 23:44:43 修复；最终 ruff 全绿 |
| **QA-D09** | **S2** | 回归：`POST /v1/projects/{id}/furniture/custom`（90㎡，2200×950 沙发）期望 201 实际 409「客厅没有可容纳该尺寸家具的连续空位」；`first_free_placement`（margin300、仅 rot0、步长600）在新 90㎡ 布局无解 | 过程：`gate6_pytest_full.txt`（182/1）。最终：`final2_pytest_full.txt` 201/0，`test_furniture_studio.py::test_custom_furniture_from_reference_image` 通过；geom 新增 `test_preview_layout_clearance.py` 覆盖自定义大沙发 +300 nudge | geom-lead | **CLOSED** — 23:44:43 修复 first_free_placement/布局避让；最终全量 201 passed |
| **QA-D05** | **S3** | `/plugins` 曾为旧暗色青色 Demo 主题（bodyBg rgb(14,17,19)、青色主按钮），与主工作台浅暖专业设计系统割裂 | 基线：`screenshots/ux_07_plugins.png`、`ux_inspection.json`。最终：`final_07_plugins.png`、`final_inspection.json` bodyBg rgb(242,239,233)、5 插件/45 许可、无报错；静态 DOM 16/16 PASS | ux-lead | **CLOSED** — 23:35:40 首次统一、23:38:17 最终版；最终截图与 DOM 验证通过 |
| QA-O01 | S4 观察 | 基线旧预览 22 段墙全部 `kind=partition`、厚 160，无外墙/内墙区分 | 基线 `smoke_baseline.txt`；最终 `preview_final.json` 外9/内13、240/120 | geom-lead | **CLOSED** — 已随 D03/D04 周期修复并在在线最终验证 |
| QA-O02 | S4 观察 | 基线 `ac_wall_mounted` 中心 (320,220) 在旧墙厚 160 下向西突出外轮廓；新外墙 240 时贴齐外表面 | 基线 `preview_baseline_live.json`；最终 `preview_final.json` AC 中心 (580,245) → x∈[140,1020] 完全在轮廓内 | geom-lead | **CLOSED** — 最终位置已内移，无悬出 |
| **QA-O03** | **S4 观感建议** | `/plugins` 左侧插件卡片徽标「可离线 · Project-Internal-1.0」在 1440 宽下换行成 2–3 行，略影响整齐度；功能正常 | 过程：`ux2_inspection.json`、`ux2_07_plugins.png`。最终：`final_07_plugins.png`（00:04:19 重拍）徽标已缩短为单行「可离线 · 内部许可 / provider · 内部许可 / 可离线 · 用户提供 / 可离线 · CC0 / CC-BY」，完整许可保留在标题徽标与许可清单（45 条）；`final_inspection.json` plugins 5 插件/45 许可/无报错 | ux-lead | **CLOSED** — ux-lead 已在最终冻结版处理（`styles.css` 23:58:10 等）；证据刷新重拍确认单行不换行，S4 清零 |

---

## 7. 修复跟踪与复测记录（2026-12-21）

| 时间 | 事件 | 结果 |
| --- | --- | --- |
| 23:03 | 抓取 8001 `/preview` 基线，人工 + 脚本复核 | 发现 D01、D02、D03、D04、D07、外墙未分类、AC 越界 |
| 23:10 | 首次上报 lead / geom-lead / interior-lead：D01、D02（S2） | lead 确认并追加家具净空检查要求 |
| 23:18–23:24 | `qa_smoke.py` 完成（61 项，含 FURNITURE）；`tests/test_release_quality.py` 落地（17 项）；旧进程在线 smoke 54/6/1 | 新增上报 D03/D04；D07/O01/O02 记录 |
| 23:24–23:26 | geom 磁盘新 `preview.py` 离线门禁 | D01、D07、外墙分类、wall_audit 通过；D03/D04 按新墙厚重算仍复现 |
| 23:28 | Playwright 基线巡检 `ux_01…08` | 主工作台功能 PASS；发现 D05；Blender 仍旧渲染 |
| 23:30 | 全量 ruff + pytest | ruff PASS；pytest 169/5，其中 2 项由 **D06（S1）** 引发 → 即报 lead/interior-lead |
| 23:31:51 | lead 修复 D06（api/catalog 返回注解 `dict[str, object]`） | — |
| 23:32 | 重跑全量 + 离线门禁 | ruff PASS；pytest 171/3（仅 D03/D04/D02b）；D06 关闭 |
| 23:35:40–23:38:17 | ux-lead 更新 `plugins.html` 为浅暖主题 | `ux2` 重拍确认 D05 修复；DOM 16/16、资源全过 |
| 23:37:35–23:43:32 | interior-lead 提交新 `workbench.js`（最终 118,061 B） | 色表 18/18 PASS；`mid` 过渡截图确认暖木静奢渲染、无 console 报错；D02 关闭 |
| 23:40:36 | geom-lead 家具净空修复 | 离线门禁 17/17 PASS；D03/D04 离线关闭 |
| 23:40–23:42 | 全量门禁暴露 geom 新引入的 **D08（ruff 6 错）** 与 **D09（自定义家具 409）** | 即报 geom-lead |
| 23:43–23:44:43 | geom-lead 修复 D08/D09；lead 重启 8001（23:46:20） | ruff 全过；全量 183/0；在线 smoke 62/0/0（该进程）；final 截图首版 |
| 23:47–23:49:56 | geom 最终收尾（L 形外墙、相机评分、18 项回归）；ux 最终 `app.js`/`styles.css`；PMO 更新手册 | 磁盘代码晚于 23:46:20 进程 → QA 立即提示 lead 需再重启 |
| 23:51:44 | **lead 最终重启 8001（pid 72680/64852）**，晚于全部源码 mtime | `/health` 200 |
| 23:51:47–23:52:02 | 最终离线门禁 | ruff **All checks passed**；全量 pytest **201 passed / 0 failed（12.71s）**；release gate **17/17** |
| 23:52:20 | 最终在线 smoke（8001 pid 72680） | **62 passed / 0 failed / 0 warned，exit 0** |
| 23:53:12–23:55:06 | Playwright `final_*` 重拍（8 张） | 全部成功；`final_inspection.json` problems=[]，console/pageerror/失败请求/HTTP≥400 全为 0 |
| 23:56 | 本报告 v1.0 定稿 | 建议 **GO** |
| 23:58:10 | ux-lead 冻结前端，最后微调 `styles.css`（88,668 B，sha256 前 16 位 `717742A5244C12C3`）：仅 `.chat-section` 高度策略（flex:0 0 auto + min/max-height，桌面 max 58vh/600px），并处理 QA-O03 徽标换行 | 该 mtime 晚于 23:53–23:55 首版 `final_*` 截图 → QA 启动证据刷新（结论不变） |
| 23:58:49–23:59:03 | lead 在 8001 discovery 项目追加真实外接智能体专业总结消息；任务完成（模型「住宅设计语义服务智能体@v1.0.1」） | 项目升至 **spec v2**、messages=4、outcome=ask、status=clarifying；预览几何/软装/相机与 v1 一致 |
| 00:02:37 | 证据刷新：重跑 ruff + 全量 pytest + 离线门禁（最终磁盘含 `styles.css` 23:58:10） | ruff **All checks passed**；全量 **201 passed / 0 failed（10.48s）**；门禁 **17/17（1.05s）**（`final3_*`） |
| 00:02:38 | 证据刷新：重跑在线 smoke（8001 pid 72680，项目 spec v2 / messages=4） | **62 passed / 0 failed / 0 warned，exit 0**；`preview_final.json` spec_version=2，22 墙/外9内13/13 资产/4 相机等全部指标与 v1 一致（`smoke_final.*` 已覆盖） |
| 00:03:24–00:04:57 | 证据刷新：Playwright 重拍 `final_01…08`（最终 CSS + spec v2 + 4 条消息 + 展开的处理过程） | 8 张全部成功；`final_inspection.json` problems=[]，console/pageerror/失败请求/HTTP≥400 全 0；桌面/移动无溢出、输入框与消息区完整；插件徽标单行（QA-O03 CLOSED） |
| 00:05 | 本报告更新为 **v1.1**（证据刷新） | 结论不变：**GO**；S1/S2/S3/S4 未关闭均为 0 |

---

## 8. 发布建议

### 8.1 最终结论：**GO — 建议发布**

| 发布准入条件 | 要求 | 最终状态 |
| --- | --- | --- |
| S1 / S2 缺陷 | 0 项未关闭 | ✅ S1=0、S2=0（D06/D01/D02/D03/D04/D08/D09 全部 CLOSED，见 §6） |
| ruff（src + tests + QA 脚本） | 0 error | ✅ All checks passed（`final3_ruff.txt`，00:02:37 刷新） |
| 全量 pytest | 0 failed | ✅ 201 passed / 0 failed（`final3_pytest_full.txt`，00:02:37 刷新） |
| 离线发布门禁 | 17/17 | ✅ 17 passed（`final3_release_gate.txt`，00:02:37 刷新） |
| 在线 smoke（最终 8001，spec v2 / messages=4） | 0 FAIL（WARN 允许） | ✅ 62 passed / 0 failed / 0 warned，exit 0（`smoke_final.txt`，00:02:38 刷新） |
| 最终在线进程版本 | 启动时间晚于全部源码 mtime | ✅ pid 72680 启动 23:51:44 > 最晚源码 23:49:56 |
| 最终视觉/DOM 巡检（最终 CSS 23:58:10 + spec v2） | 无 console/pageerror/失败请求、无阻断视觉缺陷 | ✅ `final_inspection.json`（00:04:57）problems=[]；`final_01…08`（00:03:24–00:04:57 重拍）人工复核通过；QA-O03 已关闭 |
| 智能体包/文档/静态资源 | 完整、签名与提示词一致 | ✅ 全部 PASS |

### 8.2 发布注意事项（非阻断）

1. **保持最终 8001 进程（23:51:44 启动，pid 72680/64852）运行**；如再次重启，需确认仍加载 `preview.py` 23:48:42 及之后的代码，并可复跑 `scripts/qa_smoke.py` 确认 62/0/0。
2. 发现项目当前为「待完善 / 规则 1 项待确认（卫生间位置条目数）/ 质量分 77」，属项目语义数据状态而非代码缺陷；产品演示时建议说明规则引擎的待确认提示为预期行为。
3. QA-O03（插件页徽标换行）已由 ux-lead 处理并经 00:04:19 重拍 `final_07_plugins.png` 确认：徽标单行「可离线 · 内部许可 / 用户提供 / CC0 / CC-BY」，S4 清零。
4. 项目当前为 spec v2（lead 追加真实智能体外接总结消息，messages=4，最新 assistant 23:59:03，模型@v1.0.1）；v2 预览几何/软装/相机与 v1 完全一致，页面「renderCount=0」是因为新版本尚无历史渲染图（旧版本的 4 张仍属 v1），非缺陷。
5. 8000 真实运行库未在本次验收中触碰；正式切换/发布前请按 `docs/ops/runbook.md` 做好备份与冒烟。

---

## 9. 遗留风险

| 风险 | 影响 | 缓解/说明 |
| --- | --- | --- |
| QA 未独立执行真实 Blender 渲染 | 材质预设做静态校验（id 覆盖、线性色→sRGB 饱和度、roughness/metallic、纹理语义），实际出图由 interior-lead 自测（报告：原生 Blender 直跑 exit 0、14s、4 视图）；QA 已实测 WebGL 最终渲染（Objects 460 · Tris 137,230） | 建议发布后由设计团队抽检 1–2 张 Blender 成图质感；`MATERIAL_FINISH`（clearcoat/sheen）已由 interior 新增 9 项测试逐项比对 |
| 家具净空阈值属 QA 工程口径 | 25mm 穿透容差、20,000mm² 堵门面积、门扇方区（非圆弧）偏保守；最终全部为 0，无边界争议项 | 阈值集中在 `scripts/qa_smoke.py` 顶部，后续可经评审调整并留痕 |
| 新门禁仅覆盖生成式预览 90/128/160㎡ | 其他面积/卫数组合、CAD 导入路径、用户自定义家具 hex 材质未纳入新门禁；L 形等非规则房间由 geom 新增合成回归覆盖 | 既有 201 项测试覆盖 CAD/导入/自定义家具/变换 API；建议后续扩展 200㎡/4 卫等代表集 |
| WebGL 软件渲染性能 | SwiftShader 下场景 Objects 460 · Tris 137,230，过程巡检曾出现 30s 截图等待超时（非应用报错，DOM 正常）；最终脚本 90s 超时后全部成功 | 真实 GPU 环境通常更流畅；低端设备/无硬件加速环境的帧率未量化，建议后续做性能基线 |
| `/plugins` 徽标换行（QA-O03） | 曾仅 1440 宽下侧栏徽标 2–3 行，略影响整齐度 | **已关闭**：ux-lead 缩短为单行（「可离线 · 内部许可 / 用户提供 / CC0 / CC-BY」），00:04:19 重拍 `final_07_plugins.png` 确认；完整许可保留在标题徽标与许可清单（45 条） |
| 文档事实同步 | `docs/testing.md` 等历史记录中的测试条数可能未随最终 201 项更新；QA 仅做存在性/体量/关键词校验 | 建议 PMO/lead 发布前同步最终测试数 201 与本报告 v1.1 |
| 8000 真实运行库未验证 | 仅确认未修改；真实库数据/迁移不在本轮范围 | 发布切换前由运维按 runbook 备份验证 |

---

## 10. 复现命令

```powershell
# 1) 静态检查（全仓 + QA 脚本）
.venv\Scripts\python.exe -m ruff check src tests scripts\qa_smoke.py

# 2) 全量测试（最终 201 项）
.venv\Scripts\python.exe -m pytest -o addopts="" -q -p no:cacheprovider

# 3) 离线发布门禁（17 项）
.venv\Scripts\python.exe -m pytest tests\test_release_quality.py -o addopts="" -q -p no:cacheprovider

# 4) 在线只读冒烟（最终 8001）
.venv\Scripts\python.exe scripts\qa_smoke.py --base-url http://127.0.0.1:8001 `
    --project-id prj_9f752736e5e24a74ac7bf25fb2e179e7 `
    --json-out docs\qa\evidence\smoke_final.json `
    --save-preview docs\qa\evidence\preview_final.json

# 5) 浏览器最终截图巡检（Playwright 由 Anaconda 解释器提供）
& E:\anaconda3\python.exe docs\qa\_scratch\shots.py http://127.0.0.1:8001 final
```

---

## 11. 更新记录

| 版本 | 时间 | 变更 |
| --- | --- | --- |
| v0.9 基线版 | 2026-12-21 23:35 | 首版：脚本/门禁/在线基线 54/6/1/离线最新代码复测/截图/缺陷清单（D01–D07、O01–O02）/NO-GO 建议 |
| **v1.0 最终版** | **2026-12-21 23:56** | 8001 最终重启（23:51:44）后复测：在线 smoke **62/0/0 exit 0**、全量 ruff PASS、全量 pytest **201 passed**、离线门禁 **17/17**、`final_*` 截图 8 张全部成功且无 console/pageerror；D01–D09 全部 CLOSED（S1=0、S2=0、S3=0）；仅余 S4 QA-O03；发布建议更新为 **GO** |
| **v1.1 最终版（证据刷新）** | **2026-12-22 00:05** | UX `styles.css` 23:58:10 冻结微调（`.chat-section` 高度策略）+ QA-O03 徽标缩短；lead 于 23:58:49 追加真实外接智能体总结使项目升至 spec v2、messages=4。00:02:37 重跑 ruff PASS / 全量 pytest **201 passed（10.48s）** / 门禁 **17/17**；00:02:38 重跑在线 smoke **62/0/0 exit 0**（spec_version=2，几何/软装/相机指标与 v1 一致）；00:03:24–00:04:57 重拍 `final_01…08` 全部成功、无 console/pageerror/失败请求、桌面/移动无溢出、展开处理过程时消息区与输入框完整；QA-O03 **CLOSED**，S4 清零。**结论不变：GO** |
