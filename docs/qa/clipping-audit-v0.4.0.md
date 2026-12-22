# Residential Design v0.4.0 · 全屋穿模与净空审计报告

- 任务：`task-14`（Clipping / Geometry QA Lead）
- 版本：v0.4.0（ GLTF 资产 + 程序化家具/软装）
- 审计对象：`build_preview()` 生成的 90㎡（1 卫）/ 128㎡（2 卫）/ 160㎡（3 卫）代表项目；以及任意保存的 `ProjectPreview` JSON
- 审计器：[scripts/audit_clipping.py](../../scripts/audit_clipping.py)（离线纯几何，不启动浏览器 / Blender）
- 测试：[tests/test_clipping_audit.py](../../tests/test_clipping_audit.py)（30 项，全部通过）
- 白名单登记表：[docs/qa/clipping-whitelist-v0.4.0.json](clipping-whitelist-v0.4.0.json)（外置、带 owner / reason / expires_at）
- 机器可读结果：[docs/qa/clipping-v0.4.0/clipping-90.json](clipping-v0.4.0/clipping-90.json)、[clipping-128.json](clipping-v0.4.0/clipping-128.json)、[clipping-160.json](clipping-v0.4.0/clipping-160.json)，以及同名 `.md` 逐房间报告

## 1. 结论摘要

| 指标 | 90㎡（1 卫） | 128㎡（2 卫） | 160㎡（3 卫） |
|---|---:|---:|---:|
| 审计墙 / 洞口 | 19 / 6 | 22 / 7 | 25 / 8 |
| 家具资产（落地 / 壁挂） | 11（9 / 2） | 13（11 / 2） | 15（13 / 2） |
| 派生软装与灯具（地毯、边几、多肉、窗帘件、灯具） | 27 | 29 | 29 |
| 吊顶 / 灯具 | 5 / 5 | 6 / 6 | 6 / 6 |
| **修复前** preview.py 责任违规（S1 / S2） | 27（25 / 2） | 20（19 / 1） | 22（21 / 1） |
| **修复后** preview.py 责任违规（S1 / S2 / S3） | **0 / 0 / 0** | **0 / 0 / 0** | **0 / 0 / 0** |
| 修复后 workbench.js/blender_worker.py 责任待修复（S1 / S2） | **0 / 0** | **0 / 0** | **0 / 0** |
| 设计性叠放白名单命中（已登记） | 13 | 13 | 13 |

- **preview.py 生成的硬装 / 软装 / 家具几何：90 / 128 / 160㎡ 均为 0 项 S1/S2 真穿模、0 项 S3。** 墙-墙、墙-洞、家具-墙、家具-门、家具-家具、壁挂电视/空调、吊顶、灯具、边几/多肉/地毯全部通过。
- 修复前 69 项 preview 责任违规（跨三个项目）已全部消除；同时顺带消除了 128/160㎡ 的 2 项 `curtain_furniture`（旧主卧床压窗且与窗帘相交）。
- **最终收口（2026-12-22 09:15）**：flooring-lead 已按宿主墙宽动态计算窗帘法向距离（240 墙 192mm、120 墙 132mm）、修正纱帘符号偏移、按窗到相邻洞口/墙角可用净宽裁剪杆/杆头/帘片/纱帘；`workbench.js` 与 `blender_worker.py` 同源修复。lead 复跑 `python scripts/audit_clipping.py --strict-external --out docs/qa/clipping-v0.4.0`：90/128/160㎡ 均 **violations=0（S1=0 S2=0 S3=0，external_S1S2=0，whitelisted=13），exit 0**。原 13 项/项目窗帘外部违规已全部关闭；`clipping-90/128/160.json/.md` 已覆盖为最终结果。
- 下照灯灯杯嵌入吊顶底面 6 mm 按嵌入式安装归为白名单 S3（记录不阻断）。

## 2. 审计范围与方法

### 2.1 几何口径

- 单位 mm；平面坐标为 `preview` 的 `x_mm / y_mm`（与 `workbench.js` 的 `x / z` 一一对应）。
- 墙体：`PreviewLine` 中心线 ± `width_mm/2`，按 `trim_start_mm / trim_end_mm` 修剪后的凸多边形（与 `preview._wall_render_polygon`、`qa_smoke.wall_solid_polygon` 同口径）。
- 洞口：宿主墙上的沿墙区间 × 墙厚；门竖向 0–`height_mm`，窗竖向 `sill_height_mm`（缺省 900）– 窗顶。
- 门净空：`preview._door_approach_zones` 同定义——门宽 × 一个门扇深度，自墙内面起算，墙两侧各一块方形。
- 家具：按目录 `width/depth/height/rotation_deg` 的旋转矩形（与 `test_preview_layout_clearance` 的足迹矩阵一致）；另叠加 workbench 程序化外伸件：
  - 餐椅 ×6：局部 `x ∈ {-0.30w, 0, +0.30w}`、`z = ±(depth/2 + 300)`，座面 440–500 宽 × 462.5 深，外沿 `depth/2 + 542.5`，高 900；
  - 厨房地柜 / 浴室柜岩板台面：`depth × 1.02`（前后各外伸 1%）；
  - 马桶水箱：`z = +0.40·depth`、水箱盖板深 230 → 比名义背面多伸 **43 mm**；
  - 沙发扶手搭毯（局部 +x 外伸至 `w/2 + 30`，高 227–588）、床尾搭毯（局部 ±x 外伸至 `0.512w + 13`，高 440–680）。
- 壁挂电视：按 workbench `addCatalogAsset(tv)` 的机身盒（`w+12 × h+12 × 34`，中心高 1150）与支架盒（`0.32w × 0.32h × 45`，中心 +40）；壁挂空调：背板（`0.82w × 0.78h × 30`，中心 +0.34d）、室内机（`w × h × 0.82d`，中心 −0.06d）、前面板含显示屏（最前 −0.535d−6，中心高 2050+0.06h）。
- 软装与灯具：**按 `workbench.js` 的实际公式镜像**（`addDecorations / addSideTableVignette / addCurtains / addLightFixture / addCeiling / ceilingUndersideAt`），常量集中在 `audit_clipping.py` 顶部 `WB_*`：
  - 地毯：仅沙发与 dining 餐桌（flooring-lead 修补后；`coffee_table_stone` 不再生成）；沙发毯 `max(1.9,1.28w) × max(1.4,1.9d)`，中心沿沙发局部 −z 偏 `0.62d`；餐桌毯 `max(1.7,1.35w) × max(1.7,2.3d)`，随桌旋转 90° 时宽深互换；厚 24 mm（边框）/34 mm（绒面）。
  - 边几：局部偏移 `(w/2+420, d/2−20)`、yaw = 沙发 −8°、550×450×550.7 mm；多肉：`potted_plant_04` 按高度 340 mm 等比缩放 → 平面 214×236 mm，底标高 550.7 mm，局部偏移 `(35,−30)`、yaw = 沙发 +28°。
  - 窗帘：`insideOffset` 沿墙法线 `rotatePlan(0,±1,angle)` 探入室内并内移 130 mm（flooring-lead 已修方向；距离未改）；杆长 `w+440`、半径 14；杆头半径 26、中心 ±(w/2+220)；帘片宽 `0.27w`、中心 ±(w/2+20)、褶皱 ±52；纱帘宽 `0.92w`、中心沿局部 +z +35、褶皱 ±18；杆高 `sill+height+85`，帘片 25 mm 至杆下 15 mm。
  - 灯具：下照灯半径 52 / 吊灯 85，透镜高 28；灯杯半径 +30、高 18、中心 +22；吊灯 GLB `modern_ceiling_lamp_01` 按高 820 mm 缩放 → 平面半径 186 mm，顶端锚在 `ceilingUndersideAt()`（吊顶底面或墙顶）。
- 吊顶：`RenderCeilingZone` 旋转矩形，竖向 `[elevation − drop, elevation]`。
- 相交量：Shapely 求交面积；穿透深度用分离轴（SAT）最小平移量；竖向区间不重叠的部件不做平面重叠判定（例如电视 724–1576 与电视柜 0–420、吊灯 1860–2680 与餐桌 0–760 不相交）。

### 2.2 违规类型与分级

| 级别 | 定义（摘要） |
|---|---|
| S1 阻断 | 墙-墙实体重叠；家具/软装实体穿入墙 ≥10 mm；门净空被阻挡面积 ≥0.02 m² 或侵入 ≥50 mm；家具间重叠 ≥2500 mm² 或 ≥10 mm；高于窗台的家具进入窗前 100 mm 揭示区 ≥50 mm（挡窗）；吊顶跨墙/互相重叠/超出房间；壁挂件与门窗立面重叠；灯具嵌入吊顶 >30 mm；窗帘嵌入墙 ≥10 mm |
| S2 严重 | 家具/软装穿墙 1–10 mm；门净空轻微侵入（面积 <0.02 m² 且 <50 mm）；家具间重叠 100–2500 mm²；壁挂件悬浮（离墙 >15 mm 为 S2，1–15 mm 为 S3）；窗帘与另一洞口或门扇净空重叠；盆栽投影越出台面 |
| S3 轻微 | 亚毫米级擦碰；壁挂安装面离墙 1–15 mm；地毯互相叠层（共面闪烁）；吊灯底距桌面 <700 mm；花盆底面与台面高差 >1 mm |
| 设计性叠放（白名单，不计违规） | 地毯在家具下 / 延伸入门净空、边几腿压地毯、多肉坐在边几台面、窗帘覆盖所属窗洞、电视支架锚入墙体 ≤25 mm、空调背板贴墙 ≤1 mm、筒灯灯杯嵌入式嵌入吊顶 ≤10 mm。每条都必须在外置登记表中登记，否则报告 `whitelist_unregistered` 非空且测试失败 |

### 2.3 覆盖矩阵

| 类别 | 检查项 | 审计类型 |
|---|---|---|
| 硬装 | 墙-墙实体重叠、零长度墙 | `wall_wall_overlap` / `wall_zero_length` |
| 硬装 | 洞口宿主缺失、超出墙修剪范围、超出墙高、同墙重叠/净距 <100 mm | `opening_*` |
| 硬装 | 吊顶跨墙、出房间、高于墙顶、净高 <2100、吊顶互相重叠 | `ceiling_*` |
| 家具 | 主体/餐椅/台面/水箱/搭毯穿墙 | `furniture_wall` |
| 家具 | 主体/餐椅/台面/水箱阻挡门扇净空（两侧） | `furniture_door` |
| 家具 | 高出窗台的部件挡窗（100 mm 揭示区） | `furniture_blocks_window` |
| 家具 | 家具间旋转多边形重叠（竖向区间重叠才计） | `furniture_furniture` |
| 家具 | 出房间轮廓 | `furniture_outside_room` |
| 壁挂 | 电视机身/空调背板·机身·前面板 vs 墙、门窗（前 300 mm 揭示区）、家具、窗帘 | `wall_mounted_*` |
| 装饰 | 边几 vs 墙/门/家具/壁挂/地毯/其他边几；多肉 vs 台面/墙/家具/壁挂 | `decor_*` |
| 软装 | 地毯 vs 墙/房间/门净空/家具/地毯/壁挂 | `rug_*` |
| 软装 | 窗帘杆/杆头/帘片/纱帘 vs 墙/各洞口/门扇净空/家具/壁挂 | `curtain_*` |
| 灯具 | 透镜/灯杯/吊灯 GLB vs 墙/吊顶/家具/其他灯具/桌面净高 | `fixture_*` / `pendant_low_clearance` |

## 3. 修复项（仅 `src/residential_design/preview.py`）

| # | 问题（修复前实测） | 根因 | 修复 | 修复后实测 |
|---|---|---|---|---|
| 1 | 沙发旁橡木边几（yaw = 沙发 −8°）西侧角点侵入 `wall_6` 内面：**3.64 mm / 48 mm²**，三个项目都有（S2） | `living_x = min_x + round(0.34w) = 2040`，未给 workbench 边几留位：边几中心 = 沙发 x − 1620，旋转后 AABB 半宽 303.6 → x_min = 116.4 | `living_x = max(min_x + round(0.34w), ceil(left + gap + 沙发半宽 + 420 + 303.64))` → **2064**；沙发候选循环新增"边几投影必须避墙/避门净空"判定 | 沙发 x = 2064；边几 x_min = 140.4，距墙面 **20.4 mm**，0 违规 |
| 2 | 90㎡ 餐桌程序化餐椅（`chair6`）侵入 `door_kitchen` 净空：**215 mm 深 / 99,438 mm²**（S1）；128/160㎡ 餐桌本体距厨房门净空仅 10 mm、餐椅余 129 mm | 放置只检查桌子名义矩形，未检查 workbench 在桌两侧渲染的 6 把椅子（外伸到 `depth/2 + 542.5`） | 新增 `dining_chair_boxes()` 与 `_dining_set_is_clear()`：桌体 + 6 椅整体对墙实体/门净空留 **20 mm** 余量；主搜索与 `first_free_placement` 回退均使用 | 90㎡ 餐桌 (4650,2475)→**(4650,2725)**：餐椅距门净空 35 mm，距右墙内面 297.5 mm；128/160㎡ (4800,3350)→**(4800,3400)**：餐桌距门净空 60 mm、餐椅 200 mm、餐椅距右墙 147.5 mm；0 违规 |
| 3 | 128/160㎡ 主卧床 rot 0 位于 (7500,10805)，床头高 1050 > 窗台 900，完全压住 `window_bed`（宽 1800）：**100 mm / 180,000 mm²**（S1），并使 2 个窗帘件与床头相交（S1） | 卧室仅按"进深≥面宽→rot 0"决定床头墙，未避让窗洞 | 新增 `asset_blocks_window()`（高于窗台且进入窗前 100 mm 揭示区）与 `_bed_candidate()`（rot 0/90/180/270 四向）；按偏好朝向优先、其余依次回退，跳过挡窗/碰墙/占门净空的朝向 | 128/160㎡ 主卧改 **rot 90 @ (8805,9300)** 靠东墙；窗墙无遮挡；90㎡ 与次卧布局保持原样（rot 90 @ 3805/8805,6975；次卧 rot 0/90）；0 违规 |
| 4 | 朝向反置：厨房地柜、浴室柜、马桶在 y 最小/最大墙上的旋转与 workbench `front = local −Z / back = +Z` 相反 → 柜门、洗手台正面、马桶正面朝墙（90㎡ 3 处、128㎡ 4 处、160㎡ 5 处） | `_wall_slot_positions` 中 `"north"`=y 最小墙、`"south"`=y 最大墙，但调用方配了 `("north", rot 0)` / `("south", rot 180)`；厨房 `west` 槽误用 rot 90 | 厨房：`north→180, east→90, south→0, west→270`；浴室柜：`north→180, south→0, east→90, west→270`；马桶：`south→0, east→90, west→270, north→180`；三处兜底位置的朝向同步修正 | 测试 `test_generated_upholstered_and_joinery_pieces_face_into_the_room`：沙发/床/厨柜/浴柜/马桶/电视/空调的背面（+Z）均朝向并贴近墙面，正面朝室内 |
| 5 | 马桶水箱盖板实际比名义 depth 多伸 **43 mm**（水箱本体 28 mm + 盖板 230 深），沿用 20 mm 墙缝会在朝墙后嵌入墙内 23 mm | 放置只按名义 720×380 计 | 马桶墙缝单独用 `WC_WALL_GAP_MM = 60`；审计器按 `wc_tank` 实际盖板盒校验 | 各马桶水箱盖板距墙内面 **17 mm**（17–25 mm 区间断言通过）；90㎡ 马桶 (9630,4470) rot 0；128㎡ 公卫 (8240,6120) rot 0、主卫 (9460,5340) rot 90；160㎡ 公卫 (7757,6120) rot 0、次卫2 (8553,5340) rot 90、主卫 (9460,5340) rot 90；0 违规 |
| 6 | 壁挂空调背板离墙 **38.6 mm**（workbench 背板外沿只在局部 +z 86.4 mm，名义深度 210 的半深 105 留了 20 mm 缝 → 视觉悬浮） | AC 按名义 depth/2 + gap 定位 | AC y = `bottom + 0.34·depth + 15` = 206.4 → **206**（背板外沿与墙内面齐平） | 背板压入 **0.4 mm**（≤1 mm 安装公差，白名单 `ac_backplate_flush`）；室内机/前面板距墙 ≥12 mm；0 违规 |
| 7 | 吊顶未按房间裁剪：90㎡ 客厅沙发区吊顶越过西外墙/北外墙（最大穿透 **240 mm**）、各卫浴/厨房/卧室吊顶跨墙或出楼板；客厅沙发区与餐区吊顶互相重叠（90㎡ 1.69 m 深、5.93 m²；128/160㎡ 1.54 m、4.31 m²），餐区吊顶还与厨柜/公卫吊顶重叠；90㎡ 餐区吊灯灯杯跨在两块重叠吊顶边界上（6 mm 嵌入被判 S2） | `_render_ceiling_zones` 只按固定尺寸居中，不看墙、不看彼此 | 新增 `_fit_ceiling_zone()`（按 `_room_clear_faces` 等比缩小、保持锚点居中、最小 600 mm，过小则取消该吊顶）、`_resolve_ceiling_overlap()`（餐区吊顶保持居中优先，裁剪非餐区或后到者，留 1 mm 缝并吸收整数取整误差）；`build_preview` 传入 `rooms, construction_walls`；CAD 导入分支不传，保持旧行为 | `ceiling_wall` 22/15/17 → **0**；`ceiling_ceiling` 2/3/3 → **0**；`fixture_ceiling`（90）1 → **0**。吊顶数 90㎡ 5 块（浴室净宽不足取消）/ 128㎡ 6 块 / 160㎡ 6 块；全部完整位于所属房间内净面内且两两不相交；餐区吊灯仍位于餐桌正上方 (4650,2725)/(4800,3400)，底标高 1860 mm、距桌面 1100 mm |

其余保持不变的契约：墙拓扑归一化（22 墙 / 10 连续中线 / 接头修剪 / 洞口宿主与间距）、相机（3 个人眼 + 鸟瞰；主卧机位随床重新求解后仍满足同房间、距墙 ≥500 mm、视线不穿墙、视距 2400–5200）、`test_furniture_studio` 的沙发初始朝向 180 与拖拽校验、`test_quality_and_variants` 的床头贴墙与通道修复、`test_preview_scene_commands` 的场景指令。

## 4. 逐房间审计结果（修复后）

> 表中"资产 / 软装灯具 / 吊顶"为该房间参与审计的对象数；`preview` 列为 preview.py 责任违规；`workbench.js` 列为外部待修复（全部是窗帘件，见 §5）。完整清单见 `docs/qa/clipping-v0.4.0/clipping-{90,128,160}.md`。

### 4.1 90㎡（1 卫，1 客厅+餐厅、厨房、天井、卫生间、次卧、主卧）

| 房间 | 资产 | 软装/灯具 | 吊顶 | preview 违规 S1/S2/S3 | workbench.js 待修复 S1/S2 | 白名单 | 结论 |
|---|---:|---:|---:|---|---|---:|---|
| 客餐厅 | 6 | 15 | 2 | **0 / 0 / 0** | 4 / 3 | 12 | preview 几何 0 违规；窗帘件见 §5 |
| 厨房 | 1 | 2 | 1 | **0 / 0 / 0** | 0 / 0 | 1 | **0 违规** |
| 天井 | 0 | 0 | 0 | **0 / 0 / 0** | 0 / 0 | 0 | **0 违规** |
| 卫生间 | 2 | 0 | 0 | **0 / 0 / 0** | 0 / 0 | 0 | **0 违规** |
| 次卧 | 1 | 2 | 1 | **0 / 0 / 0** | 0 / 0 | 1 | **0 违规** |
| 主卧 | 1 | 8 | 1 | **0 / 0 / 0** | 5 / 1 | 4 | preview 几何 0 违规；窗帘件见 §5 |
| **合计** | 11 | 27 | 5 | **0 / 0 / 0** | 9 / 4 | 18 | |

### 4.2 128㎡（2 卫，客餐厅、厨房、天井、公卫、主卫、次卧、主卧）

| 房间 | 资产 | 软装/灯具 | 吊顶 | preview 违规 S1/S2/S3 | workbench.js 待修复 S1/S2 | 白名单 | 结论 |
|---|---:|---:|---:|---|---|---:|---|
| 客餐厅 | 6 | 15 | 2 | **0 / 0 / 0** | 4 / 3 | 11 | preview 几何 0 违规；窗帘件见 §5 |
| 厨房 | 1 | 2 | 1 | **0 / 0 / 0** | 0 / 0 | 1 | **0 违规** |
| 天井 | 0 | 0 | 0 | **0 / 0 / 0** | 0 / 0 | 0 | **0 违规** |
| 公卫 | 2 | 0 | 0 | **0 / 0 / 0** | 0 / 0 | 0 | **0 违规** |
| 主卫 | 2 | 2 | 1 | **0 / 0 / 0** | 0 / 0 | 1 | **0 违规** |
| 次卧 | 1 | 2 | 1 | **0 / 0 / 0** | 0 / 0 | 1 | **0 违规** |
| 主卧 | 1 | 8 | 1 | **0 / 0 / 0** | 5 / 1 | 4 | preview 几何 0 违规；窗帘件见 §5 |
| **合计** | 13 | 29 | 6 | **0 / 0 / 0** | 9 / 4 | 18 | |

### 4.3 160㎡（3 卫，客餐厅、厨房、天井、公卫、次卫2、主卫、次卧、主卧）

| 房间 | 资产 | 软装/灯具 | 吊顶 | preview 违规 S1/S2/S3 | workbench.js 待修复 S1/S2 | 白名单 | 结论 |
|---|---:|---:|---:|---|---|---:|---|
| 客餐厅 | 6 | 15 | 2 | **0 / 0 / 0** | 4 / 3 | 11 | preview 几何 0 违规；窗帘件见 §5 |
| 厨房 | 1 | 2 | 1 | **0 / 0 / 0** | 0 / 0 | 1 | **0 违规** |
| 天井 | 0 | 0 | 0 | **0 / 0 / 0** | 0 / 0 | 0 | **0 违规** |
| 公卫 | 2 | 0 | 0 | **0 / 0 / 0** | 0 / 0 | 0 | **0 违规** |
| 次卫2 | 2 | 2 | 1 | **0 / 0 / 0** | 0 / 0 | 1 | **0 违规** |
| 主卫 | 2 | 0 | 0 | **0 / 0 / 0** | 0 / 0 | 0 | **0 违规** |
| 次卧 | 1 | 2 | 1 | **0 / 0 / 0** | 0 / 0 | 1 | **0 违规** |
| 主卧 | 1 | 8 | 1 | **0 / 0 / 0** | 5 / 1 | 4 | preview 几何 0 违规；窗帘件见 §5 |
| **合计** | 15 | 29 | 6 | **0 / 0 / 0** | 9 / 4 | 18 | |

> 说明：128/160㎡ 的"公卫"浴室柜因净宽不足以容纳 ≥600 mm 的吊顶而取消该房间吊顶与灯具；128㎡ 主卫与 160㎡ 次卫2 的吊顶落在马桶上方（1005×838 mm，rot 90），仍完整位于房间内净面内。128/160㎡ 客厅沙发区吊顶 3539×3138 mm @ (1891,1848)、餐区吊顶 2947×2277 mm @ (4800,3400)，两者留 1 mm 缝互不相交；90㎡ 分别为 3233×3129 mm @ (1743,1686) 与 3336×2578 mm @ (4650,2725)。

## 5. 外部渲染器待修复缺陷（复测 flooring-lead 的 A/B/D 补丁后）

flooring-lead 已完成三项最小修复：A 窗帘 `insideOffset` 候选改为法线 `rotatePlan(0,±1,angle)`（workbench 与 blender 同改）；B `addDecorations` 仅沙发与 dining 桌生成地毯、`coffee_table_stone` 跳过；D Blender 沙发旁由落地橄榄树改为边几 + 多肉（与 workbench 同位置/尺寸/角度）。审计器按**新规则**复测结果如下：

| 项 | 复测结论 | 证据 |
|---|---|---|
| B 咖啡桌地毯 | **已修复**：`rug_rug_overlap` 0；每个项目仅 2 张地毯（沙发毯 + 餐桌毯），沙发毯与餐桌毯不重叠（90㎡ 间隙 15 mm；128/160㎡ 间隙 165 mm） | `docs/qa/clipping-v0.4.0/clipping-*.json` → `whitelisted` 中 `rug_under_furniture` 3 条 |
| D Blender 边几+多肉 | 位置/尺寸/角度与 workbench 公式一致（静态核对）；审计器对 blender 侧为规则镜像，未启动 Blender 实测 | §8 残余风险 |
| C 筒灯灯杯嵌入 6 mm | 归白名单 S3（90㎡ 5 个 / 128㎡ 6 个 / 160㎡ 6 个灯杯），不阻断 | `downlight_trim_recessed` |
| **A 窗帘（仍有 13 项/项目）** | 见下表 | `pending_external` |

### 5.1 窗帘剩余违规（每个项目相同，owner = `workbench.js`）

| 类型 | 级别 | 对象 | 数量 | 侵入/穿透 | 面积/件 | 根因 |
|---|---|---|---:|---:|---:|---|
| `curtain_wall` | S1 | `curtain_panel_window_living_{L,R}` ↔ `wall_1`；`curtain_panel_window_bed_{L,R}` ↔ `wall_19/22/25` | 4 | 42.0 mm | 20,412 mm² | 帘片褶皱半径 52 mm；`insideOffset` 内移 130 mm，外墙半厚 120 mm → 仅越过墙内面 10 mm，褶皱再入墙 42 mm |
| `curtain_wall` | S1 | `curtain_finial_window_living_{L,R}`、`curtain_finial_window_bed_{L,R}` | 4 | 16.0 mm | 832 mm² | 杆头半径 26 mm，中心距墙内面仅 10 mm |
| `curtain_wall` | S1 | `curtain_sheer_window_bed`（仅顶墙窗） | 1 | 36.0 mm（整片厚 36 mm 全在墙体内） | 59,616 mm² | 纱帘局部 z 偏移 `localDz + 0.035` 固定朝局部 +z；顶墙窗室内方向是局部 −z，纱帘反而向墙内退 35 mm（中心距墙中心线 95 mm < 半厚 120 mm） |
| `curtain_wall` | S2 | `curtain_rod_window_living`、`curtain_rod_window_bed` | 2 | 4.0 mm | 8,960 mm² | 杆半径 14 mm，中心距墙内面 10 mm |
| `curtain_opening` | S2 | `curtain_panel_window_living_L` ↔ `door_entry` | 1 | 42.0 mm | 4,746 mm² | `window_living` 中心 x=4600（被 `test_generated_living_window_avoids_entry_door_and_conflict_check_is_enforced` 固定），距 `door_entry` 右边仅 **150 mm**；左帘片需 `w/2 + 20 + 0.27w/2 = 1163 mm` → 左缘 x=3437 < 门右边 3550，搭入门洞 113 mm |
| `curtain_door_clearance` | S2 | `curtain_panel_window_living_L` ↔ `door_entry` 净空区 | 1 | 62.0 mm | 7,006 mm² | 同上；帘片下摆垂入门扇开启/通行净空方形 |

**建议给 workbench.js / blender_worker.py 的最小后续补丁（flooring-lead 写权）：**

1. `insideOffset(opening, distance)`：距离不要用常量 0.13，按宿主墙动态取 `wall.width_mm / 2000 + 0.072`（半厚 + 褶皱 52 mm + 杆/杆头余量 + 间隙；240 外墙 = 0.192 m，建议向上取 0.20 m）。这样帘片/杆头/杆/纱帘全部离墙内面 ≥28 mm。
2. 纱帘局部 z 偏移取向内符号：`localDz + Math.sign(localDz || 1) * 0.035`（workbench）；blender `bz + 0.035` 同理。修后顶墙窗纱帘中心在室内侧 235 mm 处，不再入墙。
3. 窗帘总成按可用墙段裁剪：以窗中心为基准，左右可用宽度 = 到最近相邻洞口边缘或墙内角的净距。`window_living` 左侧仅 1050 mm（至门边），而当前杆头外沿需 1146 mm、左帘片外沿需 1163 mm；应把 `rod length` 与帘片/杆头偏移限制在 `min(leftAvail, rightAvail)`（或相邻洞口 <250 mm 时改为单侧帘/缩短杆），使帘片与杆头不进入 `door_entry` 的门洞及净空区。blender `add_curtains` 的 rod/finial/panel 宽度同步。
4. 以上修完后重新运行 `python scripts/audit_clipping.py --out docs/qa/clipping-v0.4.0 --strict-external`，应得到 `external_owned_s1_s2 = 0`、退出码 0。

**窗帘 what-if 验证**：`python scripts/audit_clipping.py --curtain-rule clear`（假设距离 = 墙半厚 + 80 mm）→ 三个项目的 `curtain_wall` 全部归零；但 `curtain_door_clearance`（window_living_L ↔ door_entry，104 mm / 11,752 mm²）仍在，证明第 3 条（横向可用墙段裁剪）必须与距离修复一起做。`--curtain-rule clear` 仅用于验证建议值，默认 `workbench` 才是对当前 workbench.js 的镜像。

## 6. 设计性叠放白名单（外置登记表）

登记表：[docs/qa/clipping-whitelist-v0.4.0.json](clipping-whitelist-v0.4.0.json)，schema `clipping-whitelist/v1`，整表 `expires_at = v0.5.0`；每条含 `category / owner / reason / expires_at`。审计器每次运行都会读取；未登记类别 → `summary.whitelist_unregistered` 非空（测试 `test_whitelist_registry_is_external_and_auditable` 失败）。

| 类别 | 命中（90 / 128 / 160） | 判定理由 |
|---|---|---|
| `rug_under_furniture` | 3 / 3 / 3 | 沙发、茶几、餐桌压在地毯上（沙发毯 3.07×1.75 m 或餐桌毯 2.07×2.43 m，厚 24–34 mm 软质地面层）：设计性叠放。沙发毯↔沙发 1,832,640 mm²、↔茶几 701,280 mm²、餐桌毯↔餐桌 1,620,000 mm² |
| `rug_in_door_approach` | 2 / 1 / 1 | 平铺地毯延伸入门扇/通行净空方形（90㎡ 餐桌毯 ↔ door_kitchen 228,900 mm²、↔ door_courtyard 182,575 mm²；128/160㎡ ↔ door_kitchen 177,225 mm²）：可行走、不挡门扇 |
| `side_table_on_rug` | 1 / 1 / 1 | 边几落地腿压在沙发毯上（18,936.5 mm²） |
| `plant_on_side_table` | 1 / 1 / 1 | 多肉底面 550.7 mm = 边几台面顶 550.7 mm，投影完全位于台面内（接触面积 50,504 mm²） |
| `curtain_frames_own_opening` | 5 / 5 / 5 | 窗帘杆/帘片/纱帘覆盖所属窗洞边缘或窗面属正常悬挂（窗 living 两片各 9,366 mm²；窗 bed 两片 + 纱帘；与墙体的穿透另计，不在此白名单） |
| `tv_wall_bracket_anchor` | 1 / 1 / 1 | 电视壁挂支架按安装工艺锚入 `wall_4` 12.5 mm（5,800 mm²）；机身在墙外 29 mm |
| `ac_backplate_flush` | 1 / 1 / 1 | 空调背板贴墙压入 0.4 mm（≤1 mm 安装公差） |
| `downlight_trim_recessed` | 5 / 6 / 6 | 筒灯灯杯顶面嵌入吊顶底面 6.0 mm（≤10 mm 嵌入式安装，S3 记录不阻断） |

以下**不**在白名单、一律按违规处理：地毯进入墙体实体或铺出房间（`rug_wall`/`rug_outside_room`）；边几/多肉/窗帘/家具/吊顶与墙或彼此的实体重叠；多肉投影越出台面；壁挂件离墙 >1 mm 悬浮或压入 >1 mm；筒灯嵌入 >10 mm 或跨出吊顶边界。

## 7. 证据命令

```powershell
# 1) 生成三个代表项目的 JSON + Markdown 报告（CPU 轻量，约数秒）
.venv\Scripts\python.exe scripts\audit_clipping.py --out docs\qa\clipping-v0.4.0

# 2) 审计任意已保存预览（退出码：preview 责任 S1/S2 > 0 时为 1；--strict-external 把 workbench 待修复项也计入）
.venv\Scripts\python.exe scripts\audit_clipping.py --preview saved_preview.json --json audit.json --md audit.md --title "128㎡ 示例"
.venv\Scripts\python.exe scripts\audit_clipping.py --curtain-rule clear --areas 128   # 窗帘建议值 what-if

# 3) 新增审计测试（29 项：基线 0 违规 + 构造穿模样本可检出 + 白名单登记校验 + CLI）
.venv\Scripts\python.exe -m pytest -q tests\test_clipping_audit.py

# 4) 现有预览契约回归（轻量，52 项）
.venv\Scripts\python.exe -m pytest -q tests\test_preview_layout_clearance.py tests\test_wall_topology.py tests\test_preview_cameras.py tests\test_preview_cad_mep.py tests\test_quality_and_variants.py tests\test_preview_scene_commands.py tests\test_layout_rules.py tests\test_preview_cad_opening_validation.py tests\test_preview_cad_filter.py

# 5) ruff（preview.py 为原有未格式化文件，只做 lint；两个新文件 lint + format）
.venv\Scripts\python.exe -m ruff check src\residential_design\preview.py scripts\audit_clipping.py tests\test_clipping_audit.py
.venv\Scripts\python.exe -m ruff format --check scripts\audit_clipping.py tests\test_clipping_audit.py
```

本次实测结果：`tests/test_clipping_audit.py` **30 passed**；全量 `pytest`（lead 串行，含本文件）**527 passed**；ruff **All checks passed**；`audit_clipping.py --strict-external --out docs/qa/clipping-v0.4.0` 退出码 **0**（preview 与 workbench/blender 外部项 S1/S2 均为 0，白名单 13）。浏览器/Blender 目视复核见最终 QA 记录（本审计为离线纯几何）。

## 8. 剩余风险与未覆盖项

1. **窗帘总成（已关闭）**：flooring-lead 已完成动态法向距离、纱帘符号偏移、按可用净宽横向裁剪；`--strict-external` 三户型均 0 违规。Blender 侧为同源代码并做了 Node/stub 数值交叉验证，但本审计未启动 Blender 目视复核；实际画面由 lead/QA 在温度允许时串行目检。
2. **审计器对 workbench/blender 的镜像可能漂移**：`audit_clipping.py` 顶部 `WB_*` 常量与 `_workbench_decor()` 是 `workbench.js` 公式的 Python 镜像；渲染器后续再改装饰/灯具公式时必须同步更新常量并复跑，否则外部项检测可能失准（preview.py 自身几何的检查不受影响，它直接读 preview 数据）。
3. **160㎡ 三卫窄开间马桶净距**：三个卫浴开间净宽约 787–793 mm，马桶朝对面墙放置后实际碗前缘（局部 z = −324 mm）距对面墙面仅约 **43 mm（主卫）/ 102 mm（次卫2）**；公卫马桶为纵向放置（水箱靠上墙、朝 +y，前方净距 >1 m）。128㎡ 主卫约 526 mm、公卫纵向放置。这不是穿模，审计器未计为违规，但属于使用净距不足的设计风险，建议后续调整三卫布局或采用壁挂/短投影马桶。
4. **用户拖拽/自定义家具**：`api.py` 的拖拽校验与 `first_free_placement` 仍只按目录名义盒 + 固定 380 mm 餐椅余量判断，不模拟 workbench 的餐椅/边几/台面外伸；用户手动把家具拖到墙边时可能出现边几/椅背轻擦。本次只保证生成布局与审计器对任意快照的检出能力。
5. **CAD 导入分支**：`_render_ceiling_zones` 在 `rooms=[]` 时保持旧行为（不裁剪）；`_build_cad_import_preview` 的资产来自图纸识别，未纳入本次修复与代表项目审计。
6. **glTF 照片扫描模型的真实外形**：GLTF 模型（茶几、边柜、吊灯、边几、多肉）按 workbench 的 fit 参数换算成包络盒审计（吊灯 820 高 → 半径 186 mm；多肉 340 高 → 214×236 mm），未解析三角网格逐面求交；若某 GLB 的实际外形超出 fit 包络，需要重新量测。
7. **本次未运行浏览器/Blender 目视复核**：按热管理约束只做了离线代码/几何审计与单测；A/B/D 的视觉效果需在 lead 安排的轻量目检中确认。
