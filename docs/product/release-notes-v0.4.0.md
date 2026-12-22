# Residential Design（Residential Design）v0.4.0 发布说明（ RC · 内部发布候选）

| 项目 | 内容 |
| --- | --- |
| 文档编号 | RD-PMO-RN-009 |
| 文档状态 | **v0.3  RC 终稿（2026-12-22 09:25 同步 QA v1.1 最终验收与 09:24:39 重建后的 dist manifest；依据 Lead 最终验证、QA RC 验收与独立评审）** |
| 产品 | Residential Design（Residential Design）住宅智能设计工作台 |
| 版本 | **v0.4.0（内部发布候选 / Release Candidate）** |
| 版本日期 | manifest `version 0.4.0`、`released_at 2026-12-22`；产物构建于 2026-12-22 09:18:48–09:18:49 |
| 发布状态 | **内部发布候选（RC）**：dist v0.4.0 三件套 + manifest 已构建；`/v1/system/update?current=0.4.0` 返回 `latest=0.4.0`、`update_available=false`；**QA-V04-01（S2）已 RESOLVED / CLOSED**。Lead 串行最终验证 ruff PASS、**527 passed / 0 failed / 15.47 s**、smoke **62/0/0**、clipping strict **violations=0**。**QA 报告 v1.1 最终（09:22， RC 验收）结论：可发布内部 RC；写实生产级仍需用户资产/授权/3DGS provider**（基于 Lead 最终证据 + QA 轻量文件复核；QA 未独立重跑写实增量测试/clipping/最终截图/原生 Blender，独立重跑列为下一阶段验证项）。原生 Blender P0/窗帘/地板节点未实机复跑；**产品负责人最终验收待确认**，不得称「已验收正式版」「照片级写实已完成」 |
| 适用对象 | 内部评审、受控内测、下一阶段迭代基线；对外公开分发须由 Program Lead/产品负责人另行决定 |
| 回滚基线 | v0.3.0 RC 产物（`dist/` 00:22:28 重建版，哈希见 §5）；数据库备份 `backups/20261221T162147Z`（integrity ok、2 projects）；`tmp/rollback/m1-baseline`；v0.4.0 开工前独立源快照未见记录（遗留） |
| 验证依据 | Lead 最终验证通报（2026-12-22 09:19）；[QA v0.4.0 验收报告 v1.1 最终](../qa/acceptance-report-v0.4.0.md)（09:22，取代 08:52 的 v0.4.0-Baseline QA；含 lead 09:19 证据 + QA 轻量文件复核 + 最终 WebGL 截图 `final_realism_blender_1440.png`）；[跨厂商独立评审](cross-vendor-review-v0.4.0.md)（08:54–08:58 快照，总体黄偏红）；`docs/performance/`、`docs/qa/v0.4.0/`、`dist/update_manifest.json`（09:24:39） |
| 治理文档 | [v0.4.0 章程](v0.4.0-charter.md) · [复盘记录 v0.4.0](retrospective-v0.4.0.md) · [风险台账](risk-register.md) · [质量门禁](quality-gates.md) · [v0.3.0 发布说明](release-notes-v0.3.0.md) |

> **定位声明（务必先读）**：本文 v0.3 取代 v0.2「内部基线版」。按 Lead 收尾指令，v0.4.0 以** RC（内部发布候选）**交付：在基线之上新增真实商品入库管线与规范 v1.1、6 套 CC0 PBR 地板材质、写实渲染 P0 补丁、独立穿模审计与修复、品牌选品/建模请求骨架、第 6 个插件 `brand-sourcing`，并已构建 dist v0.4.0。**QA v1.1 最终（09:22）结论：工程/功能/几何/发布门禁 PASS；可发布内部 RC；写实生产级仍需用户资产/授权/3DGS provider。** 核心目标仍未全部闭合：真实淘宝/京东商品 3D 资产仍为 **0**、3DGS 未接入（`GSPLAT_NATIVE_SUPPORTED=False`）、地板品牌实物贴图待授权（现为 CC0 占位）、写实 P0 已合入且最终 WebGL 截图确认 GLTF 5/5、Objects 308 / Tris 170,817、0 pageerror，但**原生 Blender P0/窗帘/地板节点未实机复跑、浏览器 A/B 未做**、外部搜索连接器未实测、真实视觉仍 `disabled`、性能仅 SwiftShader 软件渲染参考值。独立评审总体评级**黄（偏红）**，**未通过「已完成」验收**；本 RC 是内部候选与下一阶段起点，不对外宣称照片级写实已实现。

---

## 1. 发布概览

v0.4.0 在 08:52 基线（Vision 独立可配置默认关闭、7 个 Poly Haven CC0 家具模型 + 程序化回退、PWA v9、性能基准、UX 增量）之上，按用户「」方向新增：

- **真实商品资产入库管线**：`scripts/import_real_asset.py` + `real-product-asset-spec v1.1`，把授权证据、许可范围、到期/撤回、`render_gate` 纳入规范与校验；`real_product_library.json` 当前 `assets=0`、`status=awaiting_user_assets`，7 个 CC0 占位明确**不冒充淘宝商品**；新增 103 项测试。
- **地板样本库（CC0 PBR 1k）**：6 套 / 24 张 JPEG / **12,179,624 B**，Poly Haven CC0，接入 WebGL 与 Blender 地板材质；`brand_references` 登记 7 条真实品牌规格，但**贴图为占位、待授权**；9 项测试。它是可用的 CC0 材质库，**不是地板公司实物样板扫描**。
- **写实渲染 P0**：已合入 `workbench.js` / `blender_worker.py` —— 接触阴影贴片、线性 bump、1024×512 环境贴图、EEVEE Next `ray_tracing_options` / `fast_gi` / 降噪、DOF 对焦 0.4 m、`GSPLAT_NATIVE_SUPPORTED=False`（W4 曝光默认未改）；23 项测试。**未实机 Blender/浏览器复验**。
- **全屋穿模审计与修复**：`scripts/audit_clipping.py` 离线审计；修复 **69 项 preview 违规 + 窗帘 13 项外部违规清零**，白名单 13 项；`--strict-external` 在 90/128/160㎡ 三档 **violations=0（S1=0、S2=0、S3=0、external=0、whitelisted=13），exit 0**。
- **品牌选品与建模请求骨架**：`sourcing.py` / `brand_sourcing.py` / `brand_catalog.json`（21 条真实公开快照：家具 13、地板 8）、API/插件/状态机/证据哈希、`docs/sourcing/brand-sourcing.md`；插件总数 6（新增 `brand-sourcing`）。`model-request` 返回 `needs_provider` / `parametric_placeholder`，不伪造模型；**外部搜索 API 未实测**，建模执行未落地。
- **最终验证（Lead 串行）**：ruff 指定范围 `All checks passed`；全量 pytest **527 passed / 0 failed（15.47 s）**；8001 最终重启后 `qa_smoke` **62 / 0 / 0**；sourcing API 200（源氏木语 H314R01 1604×854×762，¥1045 `internal_purchase_price`；顾家沙发命中 2 条）；vision 仍 `disabled`；PWA v9；性能参考 24 帧 ≈3.89 FPS（SwiftShader）。
- **发布产物**：`dist/rd-web-0.4.0.zip` **26,564,883 B**、`dist/rd-source-0.4.0.zip` **59,123,346 B**、`rd-android-0.4.0-debug.apk` 16,861 B、`dist/update_manifest.json` version **0.4.0**；`/v1/system/update?current=0.4.0` → `latest=0.4.0`、`update_available=false`；**QA-V04-01 RESOLVED**。
- **独立评审（如实纳入）**：[跨厂商独立评审 v0.4.0](cross-vendor-review-v0.4.0.md)（08:54–08:58 快照）总体 **黄（偏红）**，Top5 缺口：真实商品资产仍为 0 / 授权证据仍待真实案例验证 / 写实零实测 / 穿模仅 2D / 选品仅骨架。其快照后的落盘与最终验证见 §2、§3，但 Top5 缺口在最终 RC 中仍未全部闭合。

> **能力边界不变**：外接文本智能体仍为外部语义服务智能体 v1.0.1、文本模型；视觉链路独立且默认 `disabled`，真实视觉未验证；`model-request` 未生成真实模型，`product_to_model` 仍可能为参数化近似；不得把 CC0 占位、参数化近似或骨架能力表述为「真实淘宝商品 3D」「品牌地板样板」「3DGS 已接入」「照片级写实」。

---

## 2. 最终验证结果（Lead 串行执行，2026-12-22 09:18–09:19 通报）

| 验证项 | 最终结果 | 说明 / 证据 |
| --- | --- | --- |
| 静态检查 ruff | **PASS — `All checks passed!`** | 范围：`src` + `tests` + `scripts` 下 ``、`qa_smoke.py`、`perf_benchmark.py`、`audit_clipping.py`、`import_real_asset.py`；Lead 串行执行 |
| 全量 pytest | **PASS — 527 passed / 0 failed（15.47 s）** | 含 `real_product` 103、`flooring` 9、`realism` 23、`clipping` 30、`brand_sourcing` 28、`vision` 112、`assets` 4、`PWA` 17 等；与既有基线 201 合计 527（201 + 103 + 9 + 23 + 30 + 28 + 112 + 4 + 17 = 527） |
| 在线只读 smoke | **PASS — 62 passed / 0 failed / 0 warned** | 8001 最终重启后执行 `qa_smoke`；旗舰项目与只读接口正常 |
| 穿模审计（严格外部） | **PASS — violations=0，exit 0** | `scripts/audit_clipping.py --strict-external`；90/128/160㎡ 三档；S1=0、S2=0、S3=0；`external=0`、`whitelisted=13`；修复 69 项 preview 违规 + 窗帘 13 项外部违规清零 |
| Sourcing API | **200** | 源氏木语 **H314R01**：1604×854×762，**¥1045**（`internal_purchase_price`，内购价口径，不是公开标价）；顾家沙发命中 **2 条**；21 条真实公开快照（家具 13 / 地板 8） |
| 插件清单 | **6 个插件** | 新增 `brand-sourcing`（品牌选品）；其余 5 个保持；`/v1/plugins` 在线可用 |
| 建模请求（model-request） | **`needs_provider` / `parametric_placeholder`** | 不伪造真实模型：无 provider 或未支持时明确返回需要提供方/参数化占位，不输出假 GLB/假 3DGS |
| Vision | **仍 `disabled`** | `GET /v1/system/vision-agent` 默认关闭、不触网、无凭据；112 项测试通过；真实视觉未验证 |
| PWA | **v9** | `rd-shell-v9`、SHELL 17；静态契约 17/17；升级证据 live 16/16、seeded 10/10、server-switch 15/15（QA 基线复核；证据时效 QA-V04-02 见 §7） |
| 性能参考 | **24 帧平均 256.93 ms ≈ 3.89 FPS（SwiftShader 软件渲染）** | 来自 `final_v0.4.0` 基准（08:40:55）：FCP 204.0 ms、DCL 259.5 ms、LCP 4,044.0 ms、CLS 0.1477；Objects 309 / Tris 171,417；GLTF 5/5；**不代表真实 GPU**；写实 P0/地板贴图合入后的 08:54 之后未重跑真实 GPU 或独立基准复验 |
| 发布产物与更新检查 | **dist v0.4.0 已构建；update 检查通过** | 见 §5；`/v1/system/update?current=0.4.0` → `latest=0.4.0`、`update_available=false`；**QA-V04-01 RESOLVED** |

> **证据口径（QA v1.1 最终，2026-12-22 09:22）**：最终验证数字来自 Lead 2026-12-22 09:19 通报（串行 ruff / pytest / 重启后 smoke / clipping strict / sourcing API / 6 插件 / model-request / vision / PWA / perf 参考）。QA 报告 `docs/qa/acceptance-report-v0.4.0.md` 已更新为 **v1.1 最终（ RC 验收，09:22）**，取代 08:52 的 v0.4.0-Baseline QA：**工程/功能/几何/发布门禁 PASS；写实目标部分达成；结论「可发布内部 RC；写实生产级仍需用户资产/授权/3DGS provider」**。该报告为**基于 Lead 最终证据 + QA 轻量文件复核**（dist 两 zip 大小/SHA-256、manifest、release notes、clipping 报告摘要、最终 WebGL 截图存在性）的 RC 验收结论；QA 未独立重跑 527 项、clipping、最终浏览器截图、原生 Blender，独立复验仅覆盖 08:52 基线阶段（ruff、334 passed、旗舰 smoke 62/0/0、vision/assets/PWA/perf 文档、4 张旗舰截图），**独立重跑列为下一阶段验证项**。最终 WebGL 截图 `docs/qa/v0.4.0/final_realism_blender_1440.png`（09:21:23，542,614 B）：旗舰澄园 v1、assets 5/5、**Objects 308 / Tris 170,817**、0 pageerror；采集期间 CPU 47→67.4°C 后回落。**产物时效说明**：源码包于 09:24:38 重建为 **59,123,346 B**（sha256 `082db098…5077b13f`），manifest 于 09:24:39 更新；QA v1.1（09:22）及 09:19 首次构建引用的是 09:18:49 的旧源码包（50,589,871 B，`cad28829…608d4`）；web 包哈希未变，**以当前 dist manifest（09:24:39）为准**，建议 QA 记录刷新。性能、PWA 升级证据与真实 GPU 的既有口径限制继续适用。

---

## 3. 增量（最终事实与边界）

### 3.1 真实商品资产入库管线与规范 v1.1

- **交付**：`scripts/import_real_asset.py`（离线校验/登记器，不联网、不抓取淘宝/京东/品牌页、不下载商品素材）+ `docs/assets/real-product-asset-spec.md` **v1.1** + `src/residential_design/data/real_product_library.json` + `tests/test_real_product_pipeline.py`（**103 项**）。
- **规范 v1.1 要点**：授权证据（`authorization_evidence`）、许可范围（是否允许修改/转 3D 衍生/商业使用/随方案分发/再分发、期限、地域、署名）、到期与撤回流程、`render_gate`；仅接受用户已提供且声明授权的 `.glb/.gltf`，自动模式缺来源/授权只写草稿；校验格式/扩展/尺寸/包围盒/pivot/三角面/贴图等并登记哈希。
- **当前事实**：`real_product_library.json` **`counts.assets=0`、`status=awaiting_user_assets`**，14 项需求全部 `pending_user_supplied`；现有 7 个 CC0 占位模型明确标注**不是淘宝商品**、不冒充真实在售商品。**真实淘宝/京东商品 3D 资产仍为 0**。
- **边界**：导入器是「守门员/入库闸门」，不是「淘宝商品→3D」生产线：不下载、不做摄影测量/3DGS→网格→PBR 烘焙、不生成 LOD；下游 `workbench.js`/`blender_worker.py` 尚未消费真实商品清单（评审 08:57 快照指出断链，最终 RC 未宣称已打通端到端）。授权证据/范围/到期/撤回/render_gate 已在规范 v1.1 定义，但**尚无真实授权案例验证**；任何对外表述不得称「已接入淘宝真实商品资产」。

### 3.2 地板样本库（CC0 PBR 1k，6 套）

- **交付**：`src/residential_design/data/flooring_library.json`、`src/residential_design/web/assets/flooring/**`、`docs/assets/flooring-library.md`；WebGL `workbench.js` 以 `MeshPhysicalMaterial` 接入 diff/nor/rough，米制平铺，加载中/失败保留程序化 `plankTexture` 回退并派发 `rd:flooring-status`；`blender_worker.py` 用 Object 坐标接 diff/nor/rough 到 Principled 并打包贴图；`tests/test_flooring_library.py` **9 项**。
- **规模**：6 套（`floor_oak_natural_wide`、`floor_herringbone_oak_smoked`、`floor_walnut_dark`、`floor_limestone_cream`、`floor_terrazzo_warm`、`floor_tile_microcement`），每套 diff/nor/rough/arm 4 张 1024² JPEG，共 **24 张、12,179,624 B**，来源 **Poly Haven CC0**（低于 20 MiB 预算）。
- **品牌参考与边界**：`brand_references` 登记 **7 条真实品牌规格**，但 `sample_only=true`、`asset_status=spec_reference_only`、`texture_source=CC0 placeholder`——**品牌实物贴图待授权，当前零张品牌样板**。6 套是 CC0 艺术近似材质，不是地板公司实物扫描；评审指出部分贴图来源与命名物种/工艺存在错配（如 limestone←marble_01、walnut←wood_floor_worn），AO（arm 的 AO 通道）尚未接入，1k JPEG 近景写实有限；代码/注释中「地板公司样本库」措辞应统一为「CC0 占位材质库」的整改建议仍待落实。**不得称「地板来自品牌样本库」**。

### 3.3 写实渲染 P0（已合入，未实机复验）

- **已合入** `workbench.js` / `blender_worker.py`：接触阴影贴片（contact shadow decal）、线性 bump、1024×512 环境贴图、Blender EEVEE Next `ray_tracing_options` / `fast_gi` / 降噪、DOF 对焦 **0.4 m**、**`GSPLAT_NATIVE_SUPPORTED=False`**；W4 曝光默认未改；`tests/test_realism_contract.py` **23 项**通过（计入 527）。
- **未完成**：**未实机 Blender 5.2 渲染复验、未做浏览器 A/B 截图复验**；无真实 GPU 帧率/耗时/温度记录；测试包含文档契约/token 级断言，不能替代运行时像素/观感验收。独立评审 08:54–08:58 主快照时 P0 尚未合入、评级「写实零实测」；最终 RC 已合入补丁，但「未实机复验」的缺口仍成立。
- **3DGS**：`GSPLAT_NATIVE_SUPPORTED=False`；`capture_to_asset.py` 仅登记重建结果元数据（`glb_url+point_count` 等），仓库无真实 splat 资产，3DGS 未进入 WebGL/Blender；**不得称「3DGS 已接入」或「像 3DGS 转 Blender 一样真实」已实现**。

### 3.4 全屋穿模审计与修复

- **交付**：`scripts/audit_clipping.py`（离线纯几何审计，支持 90/128/160㎡ 自建或读 preview JSON；输出每条含 room/objects/type/penetration_mm/overlap_area_mm2/severity/owner/suggestion 并可渲染 Markdown）；`tests/test_clipping_audit.py` 等 **30 项**测试；`preview.py` 生成约束同步修复。
- **修复结果**：**69 项 preview 违规修复 + 窗帘 13 项外部违规清零**；`--strict-external` 三档 **violations=0（S1=0、S2=0、S3=0、external=0、whitelisted=13），exit 0**。
- **边界（评审指出，仍成立）**：审计器为 **2D 有向多边形 + 竖向区间门控**，不含 trimesh/BVH/三角求交与 GLTF 网格级解析；对真实商品网格自身超声明盒、曲面/软包/叶片细节互穿、门扇/抽屉/柜门开启扫掠覆盖有限；窗帘/边几/多肉等由审计器按 workbench 规则重新推导，渲染端规则漂移可能漏报；白名单 13 项硬编码在脚本内，缺外部数据文件/owner/expires_at。**「0 违规」仅指该审计器在 90/128/160㎡ 三档严格外部口径下的结果，不等于逐三角网格物理穿模已全部排除。**

### 3.5 品牌选品与建模请求骨架（Sourcing）

- **交付**：`src/residential_design/sourcing.py`、`plugins/builtin/brand_sourcing.py`（插件 id `brand-sourcing`，插件总数 **6**）、`src/residential_design/data/brand_catalog.json`、API 路由（`GET /v1/sourcing/catalog`、`POST /v1/sourcing/search`、建模请求创建/列表等，最终以落盘为准）、状态机/证据哈希、`docs/sourcing/brand-sourcing.md`、`tests/test_brand_sourcing.py` **28 项**。
- **数据**：21 条真实公开快照（**家具 13 / 地板 8**），`snapshot_date=2026-12-22`，均 `authorization_status=public_reference_only`、`provenance=public_search_snapshot`；含源氏木语 H314R01（1604×854×762，¥1045 `internal_purchase_price`）与顾家沙发命中 2 条。价格/库存/链接为公开快照参考，非交易级实时数据；内购价不是公开标价，不得作为对外参考售价展示。
- **建模请求**：`model-request` 返回 `needs_provider` / `parametric_placeholder`，**不伪造真实模型**；实际建模执行/供应商结果回收未落地，仅请求/占位/状态机。
- **边界**：默认离线 seed / 合规开关；**外部搜索 API（Serper/Tavily/SearXNG/generic 等）未实测**；不直接抓取淘宝/京东/品牌页，不绕过登录/验证码/风控；UI 消费与「客户说品牌→自动选品→建模→入库→方案」闭环未打通；评审指出淘宝/京东覆盖极薄、链接/价格可核验性弱、酷家乐 6 条仅为参考模型页而非可下载授权资产。**仅可称「品牌选品与建模请求后端骨架 + 离线快照」，不得称已实现自动搜索建模。**

### 3.6 独立评审结论（必须与发布说明同时阅读）

- 报告：[docs/product/cross-vendor-review-v0.4.0.md](cross-vendor-review-v0.4.0.md)（vendor-reviewer-fallback，08:54–08:58 只读静态审查；主评审 08:57，补记至 08:58:18）。
- **总体评级：黄（偏红）**——方案层可信、工程态度诚实、交付层未闭合；六项用户要求快照时点无一项可判「已满足」；建议判定「未通过验收（No-Go for 已完成宣称）」，可「有条件继续」。
- **Top5 缺口（最终 RC 仍成立或仅部分推进）**：
  1. **真实商品资产仍为 0**：仅有入库校验器/规范 v1.1，无真实淘宝/京东商品 3D 资产，无商品多视图→3D 转换生产线，下游渲染未消费；
  2. **授权证据**：规范已定义证据/范围/到期/撤回/render_gate，但尚无真实授权案例与凭证审核验证，自声明不等于已授权；
  3. **写实零实测**：P0 补丁在评审快照后已合入，但未实机 Blender/浏览器 A/B、无真实 GPU 帧率/耗时/温度；3DGS 未接入；
  4. **穿模仅 2D**：审计器为 2D 多边形+竖向门控，无网格级三角求交/门扇抽屉扫掠/外置白名单；
  5. **选品仅骨架**：21 条离线公开快照 + 可选连接器骨架，外部搜索 API 未实测、建模执行未落地、UI/端到端未闭环。
- 评审快照后的变化：08:57–09:18 落盘的 sourcing 后端/文档/测试、real-product 规范/测试、clipping 审计器/报告/测试、realism P0 合入及最终验证已在本文 §2–§3 如实纳入；评审中「未落盘」项以最终状态为准，但**总体黄（偏红）与 Top5 缺口结论不变**。

---

## 4. 基线增量（Vision / CC0 家具 / PWA / 性能 / UX）

- **Vision**：独立外接视觉链路 `disabled`（默认）/`external`/`openai_compatible`/`mock`；`GET /v1/system/vision-agent` 与 `POST /v1/system/vision-agent/probe` 始终 200 且脱敏；严格 Pydantic/JSON Schema、显式降级不伪造；**112 项测试通过**；真实多模态在线识别未验证，说明包 `draft_not_published`；最终状态仍 `disabled`。配置项（`DESIGN_VISION_AGENT_*`）与启用步骤同 v0.2，`.env.example` 已同步。
- **CC0 家具资产**：7 个 Poly Haven CC0 模型 / 38 文件 / 12,035,828 B / 61,831 tris；QA 基线独立对账 38/38 SHA-256/MD5/size 全匹配、`verified=true`、全部 CC0-1.0、无外链；`tests/test_asset_library.py` 4 项通过；旗舰 QA 基线时 GLTF **5/5 就绪**（茶几、木柜、吊灯、盆栽、边几；主沙发程序化）；`#assets-status`「高精度素材库 · 已就绪 5/5」；失败回退程序化并提示（`fallback_all_failed`/`fallback_partial`）。真实商品库不替代这 7 个 CC0 占位。
- **PWA v9**：`sw.js` `rd-shell-v9`（4,837 B，sha256 `839adb9272bd972dc95cc5bb6b5b3727e5bc64cf35b83201bc19437bec182297`，SHELL 17）；`skipWaiting`/旧缓存清理/`clients.claim`/`/v1/` 等不缓存；`tests/test_pwa.py` 17 项通过；升级证据 live 16/16、seeded 10/10、server-switch 15/15；QA-V04-02 证据时效说明见 §7。
- **性能参考**：`final_v0.4.0`（08:40:55）24 帧平均帧间隔 **256.93 ms（≈3.89 FPS）**、P95 567.51 ms；Objects 309 / Tris 171,417；首页 FCP 204.0 ms、DCL 259.5 ms、Load 260.1 ms、LCP 4,044.0 ms、CLS 0.1477；静态有效体积 8,881,632 B（含 3D 7,250,777 B）；GLTF 5/5；错误 0；**SwiftShader 软件渲染，不代表真实 GPU**；该基准早于写实 P0/地板贴图合入，之后未重跑。
- **UX 增量**：更新 toast「新版本已就绪 · 点击刷新」、外接视觉智能体状态卡（5 行字段/状态 pill/脱敏探针）、资产徽标；版本 0.4.0；QA 基线 4 张旗舰截图无 console/pageerror/失败请求/溢出；plugins v0.4.0 最终截图缺口 QA-V04-05 仍开放。

---

## 5. 发布产物（dist v0.4.0；首次构建 09:18:48–09:18:49，源码包 09:24:38 重建、manifest 09:24:39 更新；QA-V04-01 RESOLVED / CLOSED）

`dist/update_manifest.json`：**version `0.4.0`**、`released_at 2026-12-22`；notes：「v0.4.0：视觉智能体链路、CC0 家具与地板 PBR、PWA v9、写实光照与全屋穿模审计、品牌选品与真实商品资产入库管线」。

| 平台 / 产物 | 文件 | 大小 | sha256 |
| --- | --- | ---: | --- |
| Web / PWA | `dist/rd-web-0.4.0.zip` | **26,564,883 B** | `07e353e627d9022e689dab833af54bc7a479ecc75c5416124498ff35c52b9485` |
| 源码包（Windows / macOS / Linux / iOS / HarmonyOS 清单条目指向源码包占位） | `dist/rd-source-0.4.0.zip` | **59,123,346 B** | `082db098b2540977b5193950134dec712c75ff54b63a1d464bd690017747e55d` |
| Android WebView 外壳（**debug keystore 签名**，非正式 Android 发布包） | `dist/rd-android-0.4.0-debug.apk` | 16,861 B | `851cddc70d396fe7c0ebbd615863f4a5176c16768350d348235803d13ceb7c02`（与旧 0.3.0 debug 包字节相同，为 debug WebView 外壳沿用/复制件） |
| 更新清单 | `dist/update_manifest.json` | 2,274 B | version `0.4.0`，released_at `2026-12-22` |

- **包内容审计（Lead 通报）**：源码包 **394 项**、web 包 **81 项**；均不含 `.env`、`data/runtime`、`tmp/`、`backups/` 等敏感/运行条目；包含 **38 个模型文件**、**24 张地板贴图**、`GLTFLoader`、`sourcing`、`audit_clipping` 等增量。
- **重建说明**：源码包于 2026-12-22 09:24:38 重建（59,123,346 B，sha256 `082db098b2540977b5193950134dec712c75ff54b63a1d464bd690017747e55d`），`dist/update_manifest.json` 于 09:24:39 更新；web 包（26,564,883 B，`07e353e6…dc4d2`）与 android-debug 未变。本表为当前磁盘/manifest 实测值；QA v1.1（09:22）轻量复核时源码包为 09:18:49 版（50,589,871 B，`cad28829…608d4`），已被本次重建取代。
- **更新通道检查**：`GET /v1/system/update?current=0.4.0` 返回 `latest=0.4.0`、`update_available=false`；dist 三件套与 0.4.0 manifest 已就位，不再把 0.4.0 用户引导至旧 0.3.0 包。**QA-V04-01（S2，发布治理）→ RESOLVED**。
- **旧产物保留**：`dist/rd-web-0.3.0.zip`（410,164 B，`103c8f1a…`）、`rd-source-0.3.0.zip`（12,985,697 B，`aadc6a2e…`）、`rd-android-0.3.0-debug.apk`（16,861 B，`851cddc7…`）及 0.1.0 旧包均保留；v0.3.0 manifest 已被 0.4.0 覆盖，旧清单备份见 `tmp/rollback/dist-0.1.0`（0.1.0）与构建前备份（如有）。
- **如实标注**：桌面/移动清单条目仍为源码包占位，**不是可安装二进制**；Android 为 debug 签名 WebView 外壳，非正式发布包；原生端正式构建不在范围。

---

## 6. 兼容性、升级与回滚

### 6.1 兼容性

| 兼容项 | v0.4.0 状态 |
| --- | --- |
| 产品版本 | 应用/前端/配置/FastAPI/manifest 均为 **0.4.0**；`dist/update_manifest.json` version 0.4.0、released_at 2026-12-22 |
| HTTP API | 既有路由与字段语义保留；新增视觉状态/探针、sourcing 目录/搜索/建模请求等增量路由；`/v1/system/update` 已正确返回 0.4.0；`/v1/system/agent` 文本智能体语义不变 |
| 目录与资产 | 既有 18 材质 / 24 资产 ID 保留；新增 7 个 CC0 家具模型、6 套 CC0 地板材质（24 张贴图）、`brand_catalog.json` 21 条快照；真实商品库 `assets=0` 不替换任何现有资产 |
| 插件 | 6 个插件（新增 `brand-sourcing`）；原 5 个保持；`model-request` 返回 `needs_provider`/`parametric_placeholder` 不伪造 |
| 数据库与配置 | 未见数据库 schema 变更/数据迁移通报；新增视觉/选品配置为可选，默认安全（vision `disabled`、sourcing 离线 seed/合规开关）；升级前仍建议按运维手册备份 |
| 前端与 PWA | 既有 DOM/交互契约保留并新增 toast/视觉卡/资产徽标；`sw.js` v9；旧客户端由新 SW 接管并提示刷新 |
| 原生端 | Windows/macOS/Linux 安装包、iOS、HarmonyOS 未构建；Android 为 debug 签名 WebView 外壳；清单条目为源码包占位 |

### 6.2 升级步骤（内部受控环境）

1. **备份**：`.\.venv\Scripts\python.exe scripts\backup.py --output backups` 生成新时间戳备份（已有 `backups/20261221T162147Z` 为 00:21 快照，不含其后新数据，尤其不含期间新项目）。
2. **保留旧版本**：确认 `dist/rd-*-0.3.0*` 与旧 manifest 备份完好并记录哈希（见 §5 与回滚基线）。
3. **部署**：使用 v0.4.0 源码或解压 `dist/rd-web-0.4.0.zip` 覆盖 `src/residential_design/web/`；确认版本字段 0.4.0；如使用更新通道，确认客户端 `current=0.4.0` 时 `update_available=false`。
4. **配置（可选）**：视觉默认 `disabled`，无需配置；品牌选品默认离线 seed；外部搜索 API/真实视觉未实测，不建议在演示中启用未验证端点。
5. **重启并验证**：重启服务，访问 `/health`（200、`database=ok`）、`/v1/system/agent`（`vision_enabled=false`）、`/v1/system/vision-agent`（`mode=disabled`、无密钥）、`/v1/system/update?current=0.4.0`（latest 0.4.0、update_available=false）；运行只读冒烟 `.\.venv\Scripts\python.exe scripts\qa_smoke.py --base-url http://127.0.0.1:8001`（最终验证 62/0/0）。
6. **客户端刷新**：旧 PWA 客户端由 v9 接管并清理旧缓存；看到「新版本已就绪 · 点击刷新」后点击刷新；异常时硬刷新/清除站点数据。

### 6.3 回滚说明

- **回滚基线**：v0.3.0 产物哈希见 §5；数据库备份 `backups/20261221T162147Z/residential-design.db`（1,474,560 B，sha256 `d485720a…`，`integrity_check=ok`，12 表，2 projects）与 `user_assets.json`（30,754 B，sha256 `87503412…`）；源文件 `tmp/rollback/m1-baseline`（v0.3.0 升级前快照）与 `dist-0.1.0`。v0.4.0 未确认独立源文件快照。
- **触发条件**：S1（服务不可用、数据损坏、主界面白屏、几何大面积错误）且短时无法修复；或关键门禁不通过无法修复。
- **分级处置**（详见 [quality-gates.md](quality-gates.md) §14）：L1 单能力/单文件（视觉设回 `disabled`、停用问题模型/地板材质回退程序化、恢复单文件）；L2 领域回退（资产/地板/写实 P0/PWA/UX 分别回退到 v0.3.0 快照）；L3 全量回退 v0.3.0 RC（停止服务 → 恢复 v0.3.0 源文件/web → 必要时先备份当前库再恢复 `backups/20261221T162147Z` → 恢复旧 `dist/` 与 manifest → 启动检查 `/health`、页面、CAD/WebGL → 清站点数据/硬刷新 → 复跑 smoke 与测试）。
- **数据警告**：00:21 备份不含之后的新写入；恢复前必须再次备份当前库并由 Program Lead 确认取舍。
- **演练状态**：**AI-03 正式回滚演练仍未见完成记录（遗留，P0）**；正式切换/对外演示前应完成并填写质量门禁记录表。

---

## 7. 已知限制、开放缺口与遗留风险（如实披露）

1. **真实淘宝/京东商品 3D 资产为 0**：`real_product_library.json` `assets=0`、`awaiting_user_assets`；入库管线仅接受用户已提供且声明授权的 GLB/glTF；无「商品多视图→摄影测量/3DGS→网格简化/UV/PBR 烘焙→glTF」生产线；下游渲染未消费真实商品清单。**不得称已接入淘宝真实商品资产。**
2. **授权证据待真实案例验证**：规范 v1.1 已定义授权证据/许可范围/到期/撤回/`render_gate`，但尚无真实授权案例与凭证审核记录；自声明不等于已授权；商品图/缩略图版权与再分发边界需继续落实。
3. **地板是 CC0 占位而非品牌实物样板**：6 套 Poly Haven CC0 1k JPEG（24 张、12,179,624 B）可用；`brand_references` 7 条真实品牌规格仅为参考，贴图待授权；存在命名/物种与来源错配、AO 未接、1k 近景写实有限、代码中「地板公司样本库」措辞待统一整改。**不得称地板来自品牌样本库。**
4. **写实 P0 未实机复验**：P0 已合入 `workbench.js`/`blender_worker.py`（接触阴影贴片、线性 bump、1024×512 env、EEVEE Next ray_tracing_options/fast_gi/降噪、DOF 0.4 m、`GSPLAT_NATIVE_SUPPORTED=False`、W4 曝光未改），但**未实机 Blender 5.2 渲染、未做浏览器 A/B 截图、无真实 GPU 帧率/耗时/温度记录**；23 项测试含文档契约/token 级断言，不能替代运行时观感验收。**不得称「照片级写实」已完成。**
5. **3DGS 未接入**：`GSPLAT_NATIVE_SUPPORTED=False`；无真实 splat 资产，`capture_to_asset.py` 仅登记元数据（`glb_url+point_count` 等），未进 WebGL/Blender；Blender 5.2 原生 splat 未实测且可能不支持；**不得称 3DGS 已接入**。
6. **穿模审计仅 2D**：`audit_clipping.py` 为 2D 有向多边形+竖向区间门控，无 trimesh/BVH/三角求交、无 GLTF 网格解析、无门扇/抽屉/柜门开启扫掠；窗帘/边几/多肉由审计器重推 workbench 规则；白名单 13 项硬编码缺外置 owner/expires_at；**violations=0 仅指该审计器在 90/128/160㎡ 三档 `--strict-external` 口径**，不等于逐三角网格物理穿模全部排除。
7. **品牌选品仅后端骨架，外部搜索 API 未实测**：21 条真实公开快照（家具 13 / 地板 8，`public_reference_only`、`public_search_snapshot`）；外部搜索连接器（Serper/Tavily/SearXNG/generic）未实测；不直接抓取淘宝/京东/品牌页；建模请求仅排队/占位（`needs_provider`/`parametric_placeholder`），无实际建模执行/结果回收；UI 消费与端到端闭环未打通；淘宝/京东覆盖极薄、链接/价格可核验性弱；源氏木语 ¥1045 为 `internal_purchase_price` 内购价口径，非公开参考售价；酷家乐 6 条仅为参考模型页，非可下载/可商用授权资产。**不得称已实现自动搜索建模。**
8. **真实视觉未验证**：平台模型广场视觉模型为空，`vision` 仍 `disabled`；112 项测试全为 MockTransport/mock；真实多模态识别质量未验证；未创建/发布线上视觉智能体（说明包 `draft_not_published`）。
9. **性能仅 SwiftShader 软件渲染参考值**：24 帧平均 256.93 ms（≈3.89 FPS，P95 567.51 ms）来自 `final_v0.4.0` 08:40:55，早于写实 P0/地板贴图合入；**不代表真实 GPU 或低端设备**；真实 GPU、内存、长时稳定性未测；地板贴图/新资产对首屏与显存的影响未重测；优化建议（按需渲染、压缩、代码分割、模型压缩、真实 GPU 复测）未实施。
10. **验收形态与独立重跑限制**：QA 报告 v1.1 最终（09:22）已完成** RC 验收**，结论「工程/功能/几何/发布门禁 PASS；可发布内部 RC；写实生产级仍需用户资产/授权/3DGS provider」；但该验收为**基于 Lead 最终证据 + QA 轻量文件复核**，QA **未独立重跑** 527 项测试、clipping 审计、最终浏览器截图、原生 Blender（受温度约束与 lead 只更新文档指令）；独立复验仅覆盖 08:52 基线阶段。新视觉证据为单张最终 WebGL 截图 `final_realism_blender_1440.png`（09:21:23，542,614 B，assets 5/5、Objects 308 / Tris 170,817、0 pageerror），无完整截图套件/多机位/plugins 截图；最终原始日志路径待归档。独立重跑列下一阶段验证项。
11. **独立评审总体黄（偏红）**：Top5 缺口（真实资产 0 / 授权证据 / 写实零实测 / 穿模仅 2D / 选品仅骨架）在最终 RC 中仍未全部闭合；评审明确「未通过验收（No-Go for 已完成宣称）」「可继续迭代」；对外表述纪律：P0 闭合前不得出现「已接入淘宝真实商品」「地板来自品牌样本库」「3DGS 已接入」「照片级写实」等已完成式表述。
12. **证据时效与既有 QA 开放项**：QA-V04-02（S3 OPEN，PWA 升级证据早于最终 `workbench.js`/`plugins.html`，缓存快照字节非最终）；QA-V04-03（S3 OPEN，UX `C_update_toast` Timeout 为 harness 时序误报，早期缺沙发截图为历史过程图）；QA-V04-04（S4 OPEN，两个同名澄园项目，演示前归档/重命名）；QA-V04-05（S4 OPEN，`04_plugins_v040_1440.png` 未生成、旗舰仅 1 个 Blender 机位）；QA-V04-06（观察项，Blender 重负载后 CPU 74.1°C，重任务须串行+温度守卫）。
13. **回滚与数据**：AI-03 正式回滚演练未见完成记录；v0.4.0 开工前独立源快照未确认；`backups/20261221T162147Z` 为 00:21 快照，晚于该时点的新数据不在其中；v0.4.0 旧 manifest 已被 0.4.0 覆盖，回滚 v0.3.0 需使用备份的旧 manifest。
14. **原生端与范围外**：Windows/macOS/Linux 安装包、iOS、HarmonyOS 未构建；Android 为 debug 签名 WebView 外壳（16,861 B，与旧 0.3.0 debug 包字节相同）；桌面/移动清单条目为源码包占位；3DGS 原生渲染、淘宝/京东实时抓取、交易级价格/库存等不在已交付范围。
15. **许可与素材**：Poly Haven 模型与地板贴图为 CC0 1.0（不要求署名，本产品保留来源/作者记录）；品牌名称/规格/价格为公开参考快照（`public_reference_only`），不暗示品牌授权或官方 1:1 模型；`Project-Internal-Demo-1.0` 内置演示素材不可商用、不可再分发；第三方组件许可见 `THIRD_PARTY_NOTICES.md`。
16. **温度约束**：含更多重资产与渲染补丁，后续实测必须继续串行重任务 + 温度守卫（>65°C 等待、>70°C 停止重负载），避免重演 74.1°C 峰值。

---

## 8. 交付物与签批

- **增量交付**：真实商品入库管线/规范 v1.1/103 测试；6 套 CC0 地板材质/9 测试；写实 P0/23 测试；穿模审计器/修复 69+13/30 测试；sourcing 后端/插件/21 条快照/28 测试/文档；独立评审报告。基线交付：Vision 链路/112 测试；7 CC0 家具模型/4 测试；PWA v9/17 测试；性能基线与最终参考；UX 增量。
- **发布产物**：`dist/rd-web-0.4.0.zip`（26,564,883 B，sha256 `07e353e627d9022e689dab833af54bc7a479ecc75c5416124498ff35c52b9485`）、`dist/rd-source-0.4.0.zip`（59,123,346 B，sha256 `082db098b2540977b5193950134dec712c75ff54b63a1d464bd690017747e55d`）、`dist/rd-android-0.4.0-debug.apk`（16,861 B，debug 外壳）、`dist/update_manifest.json`（version 0.4.0，2,274 B）；包审计 web 81 项 / source 394 项，无敏感条目。
- **验证证据**：Lead 最终验证通报（09:19）；[QA v0.4.0 验收报告 v1.1 最终](../qa/acceptance-report-v0.4.0.md)（09:22）与 `docs/qa/v0.4.0/`（含 `final_realism_blender_1440.png`、`clipping-audit-v0.4.0.md`、`clipping-v0.4.0/`、`clipping-whitelist-v0.4.0.json`）；`docs/performance/`；`docs/product/cross-vendor-review-v0.4.0.md`；`docs/sourcing/brand-sourcing.md`、`docs/assets/real-product-asset-spec.md`、`docs/assets/flooring-library.md`、`docs/rendering/realism-plan.md`。
- **治理归档**：`docs/product/v0.4.0-charter.md`、`release-notes-v0.4.0.md`（本文 v0.3）、`retrospective-v0.4.0.md`、`risk-register.md`、`quality-gates.md`（均含 RC 增量）。

| 角色 | 签署 / 状态 | 日期 |
| --- | --- | --- |
| 编制（PMO pmo-v04） | v0.3  RC 终稿已编制，并同步 QA v1.1 最终与 09:24:39 重建后的 manifest（依据 Lead 09:19 最终验证与产物） | 2026-12-22 |
| QA（qa-lead） | **v1.1 最终（09:22）：工程/功能/几何/发布门禁 PASS；可发布内部 RC；写实生产级仍需用户资产/授权/3DGS provider**；QA-V04-01 RESOLVED / CLOSED；QA-V04-02/03/05 保留 S3/S4 非阻断；QA-V04-04/06 保留；独立重跑列下一阶段验证项 | 2026-12-22 09:22 |
| 独立评审（vendor-reviewer-fallback） | 黄（偏红）；未通过「已完成」验收；可继续迭代 | 2026-12-22 08:58 |
| 审核（Program Lead） |  RC 内部发布候选；对外发布/正式验收待签批 | — |
| 最终验收（产品负责人） | 待用户确认；未签署前不得称已验收正式版或照片级写实已完成 | — |

---

## 9. 开放事项与责任（ RC 后跟踪）

| 编号 | 事项 | 级别/性质 | 责任 | 建议处置 |
| --- | --- | --- | --- | --- |
| QA-V04-01 | v0.4.0 dist 三件套/manifest/update 接口未完成 | S2（发布治理） | lead / PMO / release | **RESOLVED / CLOSED（QA v1.1 最终 09:22 确认）**：dist v0.4.0 构建、manifest 0.4.0、`/v1/system/update?current=0.4.0` 返回 latest 0.4.0/update_available=false、包审计通过；源码包 09:24:38 重建后 manifest 09:24:39 更新 |
| QA-V04-02 | PWA 升级证据早于最终 workbench.js/plugins.html，缓存快照字节非最终 | S3（证据时效，保留，非阻断） | perf-lead / QA | 文档已加注；下一阶段用最终字节重跑 `verify_sw_upgrade.py` 或接受 SWR 下次刷新说明 |
| QA-V04-03 | UX `C_update_toast` Timeout 为 harness 时序误报；部分早期截图早于最终 workbench.js | S3（证据工具/时效，保留，非阻断） | ux-v04 / QA | UX 报告勘误、早期截图标历史过程图；最终以 `docs/qa/v0.4.0/` + `after2_*` + `final_realism_blender_1440.png` 为准 |
| QA-V04-04 | 两个同名「澄园 128 平方米新房」项目 | S4（数据卫生，保留，非阻断） | lead / 运维 | 正式演示前归档/重命名早期同名项目；QA 未改数据 |
| QA-V04-05 | `04_plugins_v040_1440.png` 未生成；旗舰仅 1 个 Blender 机位 | S4（证据缺口，保留，非阻断） | QA / lead | 最终 WebGL 截图已落盘 1 张；plugins/多机位/完整截图套件由下一阶段补建；v0.4.0 插件页以静态/HTTP/SW/测试 + UX 文本为准 |
| QA-V04-06 | Blender 重负载后 CPU 74.1°C（>70°C 停止线），guard 冷却后继续；plugins 截图失败可能相关；最终 WebGL 截图期间 CPU 47→67.4°C 后回落 | S4（观察，保留） | 环境/运维 / 全体 | 重任务串行 + 温度守卫；高负载降并发/分段采样，增加运行中采样与自动熔断；原生 Blender 最终 P0 后未复跑 |
| AI-03 | 正式回滚演练未执行；v0.4.0 独立源快照未确认 | P0（切换前必做） | Program Lead（QA 见证） | 正式切换/对外演示前完成演练并记录；回滚 v0.3.0 需旧 manifest 备份与当前库再备份 |
|  P0 实机复验 | Blender 5.2 渲染、浏览器 A/B 截图、真实 GPU 帧率/耗时/温度未实测 | 高（写实主张前置） | Interior/realism/Performance/QA | 串行 + 温度守卫下完成 A/B；未实测前不得称照片级写实 |
| 真实商品资产 | 入库真实淘宝/京东商品 3D 资产为 0；下游未消费；转换生产线缺失；授权证据待真实案例验证 | 高（核心用户目标） | real-assets-lead / lead | 打通 1 条授权→导入→workbench/Blender→旗舰方案→穿模审计→截图纵切；按品类设三角/贴图/显存预算 |
| 3DGS | 未接入（`GSPLAT_NATIVE_SUPPORTED=False`）；无真实 splat 资产；Blender 5.2 未实测 | 高（写实路线） | realism-lead / lead | 先以 3DGS→PBR glTF 路径打通真实样例；原生 splat 仅在实测通过后再启用 |
| 品牌地板贴图 | 7 条品牌规格为参考，实物贴图待授权；现为 6 套 CC0 占位 | 中（合规/写实） | flooring-lead / real-assets-lead / lead | 取得品牌授权样本后替换；统一「CC0 占位材质库」措辞；评估 2k、AO 接入、色卡/ΔE 校验 |
| 外部搜索 API 与选品闭环 | 外部连接器未实测；建模执行未落地；UI/端到端未打通；淘宝/京东覆盖极薄 | 中（核心用户目标） | sourcing-lead / lead | 合规数据源优先（官方 API/品牌官网/用户提供链接/离线快照）；不抓取、不绕过风控；先做离线+用户确认闭环与防幻觉规则 |
| 穿模审计升级 | 仅 2D 多边形+竖向门控；无网格级三角求交、门扇/抽屉扫掠、外置白名单 | 中（质量） | clipping-lead / QA | 接入 GLTF 网格/OBB 分部件盒、开启扫掠、白名单外置带 owner/expires_at、已知穿透样例召回率验收 |
| 真实视觉验证 | 平台无视觉模型；`vision` 仍 disabled；真实端点未验证 | 外部依赖，非阻断 | Vision Lead / Lead | 平台具备模型后按启用步骤验证；未验证前保持 disabled、不宣称 |
| 独立重跑复验与证据补齐 | QA v1.1 最终（09:22）已完成 RC 验收（基于 Lead 最终证据 + QA 轻量文件复核），结论「可发布内部 RC；写实生产级仍需用户资产/授权/3DGS provider」；QA 未独立重跑 527 项测试/clipping/最终浏览器截图/原生 Blender；最终原始日志路径待归档；截图仅 1 张最终 WebGL 截图 | 治理（证据）/下一阶段验证项 | QA Lead / Lead | 下一阶段独立重跑增量测试、clipping、最终浏览器/原生 Blender 复验；归档原始最终日志；补完整截图套件（plugins/多机位/真实商品样例/写实 A/B） |
| 性能真实 GPU 基线 | 仅 SwiftShader 24 帧 ≈3.89 FPS；写实 P0/地板后未重测 | 非阻断遗留 | Performance Lead / QA | 真实 GPU/低端设备复测；按需渲染、压缩、代码分割、模型压缩等优化 |

---

## 10. 修订记录

| 版本 | 日期 | 修订人 | 说明 |
| --- | --- | --- | --- |
| v0.1-draft | 2026-12-22 | PMO（pmo-v04） | 首次草稿 |
| v0.2 | 2026-12-22 | PMO（pmo-v04） | 基线回填版（内部基线，不对外分发；未构建 dist；QA-V04-01 OPEN） |
| v0.3 | 2026-12-22 | PMO（pmo-v04） | ** RC（内部发布候选）终稿**：并入 Lead 09:19 最终验证（ruff PASS、527 passed/15.47 s、smoke 62/0/0、clipping strict 0 违规、sourcing API 200、6 插件、model-request 不伪造、vision disabled、PWA v9、perf 3.89 FPS SwiftShader）；回填 dist v0.4.0 产物大小/sha256/manifest/包审计，**QA-V04-01 RESOLVED**；新增真实商品入库管线/规范 v1.1、6 套 CC0 地板材质、写实 P0、穿模审计、sourcing 骨架、独立评审黄偏红与 Top5 缺口、全部已知限制与开放事项 |
| v0.3.1 | 2026-12-22 | PMO（pmo-v04） | **同步 QA v1.1 最终（09:22）与重建后 manifest**：引用改为 QA  RC 验收报告 v1.1 最终；结论「可发布内部 RC；写实生产级仍需用户资产/授权/3DGS provider」；QA-V04-01 RESOLVED/CLOSED；QA-V04-02/03/05 保留 S3/S4 非阻断、QA-V04-04/06 保留；补充最终 WebGL 截图证据（`final_realism_blender_1440.png`，Objects 308 / Tris 170,817）；源码包 09:24:38 重建为 59,123,346 B sha256 `082db098…5077b13f`、manifest 09:24:39，注明 QA v1.1（09:22）引用旧源码包哈希的时效差异；独立重跑列下一阶段验证项 |

---

## 11. 后续增量：真实商品渲染门禁 + 最终实机复验（2026-12-22 09:45）

### 11.1 新增能力（Lead 直接合入）

- **真实商品渲染门禁下游闭环**：GET /v1/assets/real-products（catalog.public_real_product_manifest，审计字段不出后端）；新增 web/real-products-gate.js（isRealProductEligible / 
ealProductBindings，Node 真值表验证 approved/revoked/gateClosed/expired/notApproved/foreignUrl）；workbench.js 启动拉取清单，
esolveModelBinding 优先真实商品绑定（ind_catalog_ids / ind_categories），loadModelTemplate(modelId, sourceUrl) 支持条目 web_url，model_license 写入真实许可；清单为空时全部回退程序化/CC0。
- **导入器绑定提示**：scripts/import_real_asset.py 元数据支持可选 ind_catalog_ids、ind_categories（小写字母/数字/下划线数组校验，写入条目与清单）；非法值拒绝。
- **PWA v10**：sw.js 缓存名 rd-shell-v9 → rd-shell-v10，SHELL 17→18 项（新增 /assets/real-products-gate.js）；v9→v10 仅新增一项预缓存，升级机制与 v8→v9 实测一致（v9 升级证据仍有效，缓存名/哈希已更新为 v10）。
- **测试**：新增 	ests/test_real_product_render_gate.py 5 项 + 	ests/test_real_product_pipeline.py 绑定持久化/拒绝 1 项；全量 **533 passed / 0 failed（17.89 s）**；ruff（src+tests+scripts 含 import_real_asset/audit_clipping/perf/qa_smoke/）All checks passed。

### 11.2 最终实机复验（Lead 串行，温度守卫）

- **原生 Blender 5.2**：旗舰 prj_d049d31606214521a987262739fca210（澄园 128㎡ v1）POST /v1/projects/{id}/blender/render → ok=true，4 视图（客厅/卧室/餐区/鸟瞰）约 16 s 完成，无异常；CPU 44.3→54.3°C、GPU 31→38°C。成图已归档 docs/qa/v0.4.0/native/native_{living,bedroom,dining,overview}.png：PBR 木地板贴图、窗帘（杆/帘片/纱帘）、沙发旁边几+多肉、主卧床靠东墙均已生效，无橄榄树。→ **QA-V04-06 的“原生 Blender 未实机复跑”关闭**（P0 参数生效性/性能仍需真实 GPU 抽检，保留观察）。
- **WebGL 最终截图**：docs/qa/v0.4.0/final_realism_blender_render_gate_1440.png（澄园 v1、assets 5/5、Objects 308 / Tris 170,817、0 pageerror、0 失败请求、无横向溢出；CPU 49.6→68.5°C 后回落）。
- **插件页 v0.4.0 截图**：docs/qa/v0.4.0/04_plugins_v040_1440.png（版本 0.4.0、最新 0.4.0、6 个插件含「品牌选品与建模请求」、无报错、无溢出）→ **QA-V04-05 CLOSED**。
- 8000/8001 双服务已重启加载最终代码：/health 200、/v1/assets/real-products 200（waiting_user_assets、assets={}）、/sw.js 为 rd-shell-v10。

### 11.3 发布产物（重建后以 dist/update_manifest.json 为准）

- 源码包与 Web 包已重新构建纳入本节与门禁代码；最终大小/sha256 以 dist/update_manifest.json 为单一事实源（本文件随源码包一同打包，哈希值不在此自引用）。
- /v1/system/update?current=0.4.0 → latest=0.4.0, update_available=false。

### 11.4 仍开放（不因本节关闭）

真实淘宝/京东商品 3D 资产仍为 0（等待用户授权 GLB 与授权证据；门禁与下游消费已就绪）；地板品牌实物贴图待授权；3DGS 真实渲染未接入（GSPLAT_NATIVE_SUPPORTED=False）；外部搜索 API 未实测；真实视觉智能体未验证；性能仅 SwiftShader 参考值；AI-03 回滚演练未执行。

---

## 12. 3DGS 能力实测与写实对比证据（2026-12-22 09:50）

- 原生 Blender 5.2.0 LTS 实机渲染（4 视图约 16 s）与 .blend RNA 探针确认：P0 的 EEVEE Next use_raytracing、
ay_tracing_options（resolution_scale/quality/trace_max_roughness/denoise）、use_fast_gi（GLOBAL_ILLUMINATION/2.5m/2 rays/8 steps/quality .5）、shadow_ray_count/step_count、	aa_render_samples=48、DOF ocus_distance=15.62 m/f6.3 均真实写入并生效；旧 use_gtao/use_ssr 属性在 5.2 不存在。证据：docs/qa/v0.4.0/blender_5_2_probe.json。
- **本机 Blender 5.2 无原生 Gaussian Splat 导入/渲染**：import_scene 仅 gltf；wm.ply_import 为 mesh PLY；EEVEE 无 splat 属性；py.types 仅 GaussianBlurStrip。GSPLAT_NATIVE_SUPPORTED=False 门控正确；真正 3DGS 写实需外部 splat 渲染器/转 mesh glTF/升级 Blender 版本后重测，不在本 RC 宣称范围内。
- 写实对比图：docs/qa/v0.4.0/realism_compare_v0.3_vs_v0.4.png（改前 v0.3 原生 → 改后 v0.4 原生 → v0.4 WebGL 工作台）；原生成图归档 docs/qa/v0.4.0/native/。

---

## 13. 品牌选品插件 UI（2026-12-22 09:56）

- 插件工作台第 6 个插件「品牌选品与建模请求」此前只有后端/API，现已在 plugins.html 落地表单与结果卡片：品牌 / 型号 / 品类 / 关键词 / 预算 / 返回上限 / 建模请求开关；结果卡片显示价格与价格类型、尺寸、材质颜色、来源平台、置信度、3D 资产状态（未建模）与来源链接，并提示公开检索快照的价格/库存时效与版权授权要求。
- 端到端实测（Playwright，1440×900）：源氏木语 H314R01 → 1 候选（¥1,045 内购价、1604×854×762 mm、置信度 78%）；顾家 + 沙发 + 登记建模请求 → 3 候选、登记 3 条建模请求（仅入队，不生成真实 3D 模型）；0 console error / 0 失败请求 / 无横向溢出。截图 docs/qa/v0.4.0/06_plugins_brand_sourcing_1440.png。
- ruff PASS；全量 pytest **533 passed / 0 failed（15.62 s）**。

---

## 14. Blender 原生渲染接入 CC0 glTF（2026-12-22 10:02）

- lender_worker.py 新增 MODEL_GLTF_BINDINGS（lounge_chair / dining_chair_case / coffee_table_stone / tv_cabinet_1800）与 	ry_add_gltf_asset()：Blender 原生渲染优先导入与 WebGL 相同的 Poly Haven CC0 1k glTF（yaw 与 workbench 一致、先旋转后测量尺寸、贴图 pack、异常回退程序化）。实机 4 视图约 16 s、ok=true、CPU 49→59.5°C、GPU 27→35°C；客厅为真实 glTF 茶几、鸟瞰为 glTF 木格栅边柜；沙发/床/餐桌/窗帘仍程序化（餐椅为餐桌子件，无独立资产）。
- 新增 	ests/test_blender_gltf_import.py（3 项）；Blender 相关 40 passed。对比图 docs/qa/v0.4.0/realism_compare_v0.3_vs_v0.4.png 已更新。

---

## 15. 可选 Cycles GPU 路径追踪成图（2026-12-22 10:11）

- POST /v1/projects/{id}/blender/render 新增 engine（eevee 默认 / cycles）；Cycles 路径追踪优先 GPU（OPTIX/CUDA），64 采样 + 自适应 + OIDN 降噪，成图带 -cycles 后缀不覆盖 EEVEE。实机旗舰 4 视图 49.6 s、CPU 47.5→56°C、GPU 28→38°C、显存 1.3/8 GB；对比图 docs/qa/v0.4.0/realism_compare_eevee_vs_cycles.png，成图 docs/qa/v0.4.0/cycles/。目检：间接光、接触阴影与材质高光更接近照片。
- 新增 	ests/test_blender_cycles.py 4 项；全量 **540 passed**。

---

## 16. Cycles final 高质量成图与超时预算（2026-12-22 10:22）

- 修复 Cycles final 被默认 120 s 超时误判的问题：_render_timeout 对 Cycles 采用 standard ≥300 s / final ≥600 s 的下限。旗舰 {"engine":"cycles","quality":"final"} → ok=true、4 视图 158.5 s、CPU 48.8→55.3°C、GPU 38→54°C；1600×1024 成图 docs/qa/v0.4.0/cycles_final/cycles_final_*.png（README 写实主图）。测试 5 项，全量 541 passed。

---

## 17. 渲染引擎 UI 选择器与外部协作对接单（2026-12-22 10:35）

- **引擎 UI**：渲染环境弹层新增「引擎」下拉（EEVEE Next 实时 / Cycles 路径追踪）；请求体带 engine，状态栏显示当前引擎；Playwright 验证请求体 "engine":"cycles"、0 pageerror、截图 docs/qa/v0.4.0/07_render_engine_selector_1440.png；修复标签换行。
- **对接单**：handoff/assets/ 提供 8 页 Word/PDF/Markdown《v0.4.0 真实资产与外部接口对接单》（ZX-RD-HO-001 v1.0）+ 3 个填写模板（真实商品 meta JSON、地板 PBR 登记 CSV、交付清单 CSV）+ 生成脚本与目录说明；覆盖 H1 真实商品、H2 地板 PBR、H3 3DGS/摄影测量、H4 外部搜索、H5 视觉端点，含规格、授权、退回原因、流程与签字栏。
- 验证：ruff PASS；全量 **541 passed / 0 failed（15.08 s）**。

---

## 18. 对接单交付物自动化测试与 incoming 脚手架（2026-12-22 10:40）

- 新增 	ests/test_handoff_pack.py 4 项：三件套完整性与关键条款、CSV 模板表头/BOM、meta 模板替换占位符后可被 _normalize_meta 接受（auto_validated、无警告）、未替换占位符时被拒绝。
- 新增 incoming/（README.txt + H1–H5）回传目录脚手架；不随发布包分发。
- 验证：ruff PASS；全量 **545 passed / 0 failed（15.11 s）**。

---

## 19. Blender 软装边几 + 多肉接入 CC0 glTF（2026-12-22 10:45）

- lender_worker.py 新增 _place_gltf（stretch/width/height/native）与 	ry_add_gltf_vignette：边几 side_table_01（native）+ 多肉 potted_plant_04（340 mm）与 WebGL 同款，失败回退程序化。旗舰 EEVEE 12.6 s / Cycles standard 49.7 s / Cycles final 156.2 s 均 ok=true；
ative/、cycles/、cycles_final/ 成图与两张对比图已刷新。测试 546 passed。

---

## 20. PWA 缓存 v11 与证据索引（2026-12-22 10:52）

- sw.js 缓存名 rd-shell-v10 → v11（SHELL 18 项不变），原因是 v10 之后工作台脚本/样式/插件页更新，bump 以确保已安装 PWA 取到新界面；	ests/test_pwa.py 17 passed，全量 546 passed。
- 新增 docs/qa/v0.4.0/README.md 证据索引（截图、EEVEE/Cycles/Cycles final 成图、对比图、探针 JSON、相关文档）。

---

## 21. Blender 吊灯接入 CC0 glTF（2026-12-22 11:00）

- dd_ceiling_system 对 pendant 灯具使用 modern_ceiling_lamp_01（height 0.82 m、anchor top、球罩暖色自发光 2.4/0），失败回退程序化；7 个 CC0 模型全部进入 Blender。旗舰 EEVEE 16.2 s / Cycles standard 50.7 s / Cycles final 163.3 s 均 ok=true；三组成图与对比图已刷新；全量 547 passed。
- 热管理如实记录：Cycles final 后未冷却即跑 pytest，峰值 76.1°C 超阈值，已停止重任务冷却至 52.4°C。

---

## 22. 增量交付：双语毛玻璃界面 · 连续自动保存 · 程序化资产 · 云 3DGS 网关（2026-12-22 晚间）

- **HCI 双语 + 毛玻璃**：新增零依赖 i18n 运行时与 `zh-CN` / `en-US` 词典（各 1146 key），顶栏 / 设置 / 移动端三处切换入口；`styles.css` 落地四级玻璃材质、圆角令牌与同心规则、降级与可访问性规则；PWA 缓存 `rd-shell-v11 → v12`。验收截图归档 `docs/qa/hci-v1.0/`。
- **连续方案模型**：界面、对话与过程文案不再显示项目 `v4 / v5`；项目列表仅显示状态，项目记忆与预览显示“自动保存 / 已自动保存”，消息时间显示“HH:MM · 已自动保存”，渲染历史对比改为按时间的“快照”。底层修订序号仅作为不可见的并发检测与归档索引。
- **启动修复**：`start.bat` 不再强制 `-Mock`；`scripts/start.ps1` 在 `.env` 含有效 `DESIGN_SEMANTIC_AGENT_API_KEY` 时启用外接语义智能体，否则回退离线 mock。实测外接探针 `ok=True`（智能体版本 v1.0.1）。
- **DeepSeek 程序化建模**：`procedural_modeling.py` + `procedural_blender_worker.py` 实现“参考图 → 白名单参数 → Blender GLB + 预览 + 设计审计记录”；插件页与 API 下载接口打通；未配置 Key 时明确禁用，不伪造调用。**DeepSeek Flash 实测（2026-12-23）**：4 组参考图 4/4 成功，共 27,750 tokens、估算 ¥0.042156、总耗时约 34 s；资产写入本机运行库并标注 `provider=deepseek`、`deepseek_api_used=true`，记录见 `docs/qa/deepseek-flash-smoke-v0.4.0.md`（Key 仅用于建模，语义智能体仍用同济平台内置模型）。
- **运行时程序化资产接入**：资产部 4 件近似资产（KIVIK 沙发、SLATTUM 床、EKEDALEN 餐桌、BESTÅ 电视柜）仅存本机 `data/runtime/`；`GET /v1/assets/procedural` 暴露清单，WebGL 与 Blender 原生渲染均按“approved 真实商品 → 运行时程序化资产 → 随包 CC0 → 程序化几何”优先级加载。Playwright 实测 10/10 加载成功；EEVEE 原生渲染 5 机位约 50 s，`.blend` 中确认餐桌 2 个、床 3 个程序化网格。
- **云端 3DGS 网关**：`services/cloud_3dgs_gateway/` 交付 FastAPI 服务、AES-256-GCM 加密暂存、签名下载、限流/并发槽、KIRI / 通用厂商适配器与 Docker/systemd 部署模板；明确标注生产未部署、未采购厂商账号，冻结契约（3–8 张 / 120 s 同步）与厂商最低要求不兼容，待评审 v1.1。
- **发布打包**：`scripts/build_release.py` 源码包补齐 `tools/`、`services/`、双语 README、启动脚本与许可/社区文件；新增打包回归测试。本地重新构建 `dist/rd-source-0.4.0.zip`、`dist/rd-web-0.4.0.zip` 与 `dist/update_manifest.json`（`dist/` 不入公开仓库；GitHub Release 附件与受保护 tag `v0.4.0` 保持原样）。
- **验证**：`ruff check src tests scripts services` PASS；全量 **609 passed**；`public_release_audit.py` PASS；GitHub Actions（PR 与 main）绿灯。重任务串行执行，EEVEE 渲染后 CPU 峰值约 57.8°C，低于 70°C 阈值。

---

## 23. WebGL 交互性能优化（2026-12-23）

- `workbench.js` 在画布 `pointerdown` 期间暂停 `renderer.shadowMap.autoUpdate`，在 `pointerup` / `pointercancel` / `blur` 时恢复并刷新一次阴影；`destroy()` 移除监听。阴影只依赖静态灯光与几何，静止画质不变。
- 实测（Playwright + ANGLE D3D11，GTX 1070，1440×900）：同起点连续拖拽由 44.9 fps 提升到 60.1 fps；预热后连续三次 59.3 / 60.1 / 60.2 fps，达到 ≥50 fps 目标；首次拖拽预热期仍约 30 fps，待真实设备 QA 复核。静止 CAD / Blender 仍为 60.2 fps。
- 新增 `tests/test_workbench_interaction.py` 锁定暂停/恢复/销毁契约；`ruff` PASS、全量 **609 passed**、公开审计 PASS；记录见 `docs/qa/hci-v1.0/performance.md`。

---

## 24. DeepSeek Flash 资产 Cycles 渲染对比（2026-12-23）

- 使用新运行库资产对示例项目执行 Cycles standard 渲染：5 机位、97.9 s、`ok=true`；保存的 `.blend` 950 对象，含 DeepSeek 餐桌 2 网格、床 3 网格，与 EEVEE standard（50.6 s）资产组成一致。
- 成图仅本地留存 `handoff/assets/deepseek_flash_cycles_*.png`；程序化近似资产仍为低多边形（1,244–3,176 三角面），不宣称达到 3DGS/摄影测量写实等级。热管理：渲染后 CPU 56.3°C，串行执行。
