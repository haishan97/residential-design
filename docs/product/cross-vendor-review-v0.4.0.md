# Residential Design v0.4.0「专业」跨厂商独立评审报告

| 项目 | 内容 |
| --- | --- |
| 评审人 | vendor-reviewer-fallback（备用路由 external/external text model；原定 ahei/gpt-6.3-astra 路由返回 400，未参与） |
| 评审日期 / 快照 | 2026-12-22 08:54–08:58（Asia/Shanghai）。主评审快照 08:57；08:57:01–08:58:18 新落盘文件见 §7 补记。其他 lead 仍在落盘，结论以各节标注时点为准 |
| 方法 | 只读静态审查（read/grep + 只读 JSON 统计）。未启动浏览器/Blender，未运行 pytest/构建/联网；未改代码与数据；未 git commit |
| 热约束 | 读 `%LOCALAPPDATA%\dsh-cpu-temp\latest.json`：`cpu.temps['Core (Tctl/Tdie)']` 47.5–57.3°C，全程 <65°C；GPU 35°C |
| 写入范围 | 仅 `docs/product/cross-vendor-review-v0.4.0.md` |

> **路径说明**：任务清单中的 `data/*.json`、`web/workbench.js`、`blender_worker.py`、`preview.py`、`vision.py`、`plugins/builtin/*` 实际位于 `src/residential_design/` 下；`release-notes-v0.4.0.md` 实际位于 `docs/product/`。下文一律用实际路径。行号是评审快照行号，合并时以函数名/唯一片段为准。

---

## 1. 执行摘要与红黄绿评级

### 1.1 一句话结论

**总体评级：黄（偏红）——方案层可信、工程态度诚实，交付层未闭合；六项用户要求目前没有一项可判「已满足」。** 写实渲染方案（`docs/rendering/realism-plan.md`）与真实商品导入器（`scripts/import_real_asset.py`）是两份高质量、可执行的工作；但前者零合并、零实测，后者入库真实商品数为 0 且下游渲染/方案不消费其清单；品牌搜索、穿模审计、3DGS 真实链路在快照时点均未落盘。当前唯一真正进入运行时的写实增量是「6 套 Poly Haven CC0 1k 贴图接入 WebGL 与 Blender 地板材质」。

评级口径：**绿**＝有运行时证据、可作验收依据；**黄**＝方向正确/部分证据成立但未闭合；**红**＝未交付或存在阻断缺口。

### 1.2 六项用户要求对照

| # | 用户要求 | 快照证据 | 判定 | 评级 |
| --- | --- | --- | --- | --- |
| ① | 房屋细节逐项查穿模 | `preview.py` L40-59 新增净空/挑出常量并用于放置；墙体重叠审计与 smoke「11 件落地家具 0 嵌墙」为基线能力。主快照时 `scripts/audit_clipping.py`、`tests/test_clipping_audit.py`、`docs/qa/clipping-audit-v0.4.0.md` 均未落盘；**补记**：脚本于 08:58:14 落盘，报告/测试仍未落盘、未运行（§7） | 部分交付（审计器刚落盘，无报告） | 黄（偏红） |
| ② | 家具/硬装/软装用淘宝等真实在售商品转 3D 资产 | `scripts/import_real_asset.py`（2200 行，离线校验/登记器）与 `src/residential_design/data/real_product_library.json` 已落盘；清单 `status=awaiting_user_assets`、`counts.assets=0`、14 项需求全部 `pending_user_supplied`；`cc0_placeholders` 7 项明确「不是淘宝商品」。workbench/Blender 均不读该清单 | 未满足（只有入库前校验器） | 黄（偏红） |
| ③ | 地板来自地板公司样本库 | 6 套真实 CC0 PBR 贴图（Poly Haven 1k JPEG，24 张 12,179,624 B）已在 `workbench.js`/`blender_worker.py` 接通；但 `brand/series/sku` 为示例占位、`sample_only=true`，7 条品牌参考 `asset_status=spec_reference_only`、`texture_source=CC0 placeholder`，零张品牌样板 | 未满足（实为 CC0 占位材质库） | 黄 |
| ④ | 整体像 3DGS 转 Blender 一样真实 | `docs/rendering/realism-plan.md` 诊断与 P0/P1/P2 方案扎实；但 W1–W4、B1–B3 补丁**均未合并**（workbench 无 `contactShadow`/AgX，blender_worker 仍是 legacy `use_gtao`、`focus_distance=max(1.5,…)`、f/6.3）；§7 实测记录全为「未执行」；无 HDRI、无 Cycles 分支 | 未满足（仅方案） | 黄（方案）/ 红（结果） |
| ⑤ | 客户说品牌，内置智能体去淘宝/京东/品牌官网搜索并建模 | 主快照时 `sourcing.py`/`brand_sourcing.py`/`brand_catalog.json` 均未落盘；**补记**：08:57 后端骨架落盘（离线 seed 21 条 + 可选通用搜索连接器 + API 路由），但 `docs/sourcing/brand-sourcing.md`、`tests/test_brand_sourcing.py` 未落盘、连接器未实测、UI 未接、建模仅排队为 `not_modeled`（§7）。`vision.py` 只是图像理解（默认 `disabled`）；`product_to_model.py` 只做参数化近似 | 部分满足（后端骨架，未闭环） | 黄（偏红） |
| ⑥ | CPU 温度敏感、重任务串行、>70°C 停 | QA 报告 §5/§6 QA-V04-06 记录截图期峰值 **74.1°C**，guard 在下一阶段前读到并冷却 15 s 至 52.4°C 后继续；`realism-plan.md` §4/§6 写入 >65 等待、Cycles 仅 GPU、串行约束。属脚本纪律，无全局任务锁/中途采样/自动终止 | 部分满足（事后检查） | 黄 |

### 1.3 分领域评级

| 领域 | 评级 | 一句话依据 |
| --- | --- | --- |
| 真实商品资产管线 | 黄（偏红） | 校验器工程量大且诚实；真实资产 0、转换能力 0、下游消费断链 |
| 授权合规 | 黄 | 入库门槛清晰（仅 `user_supplied_authorized`），但授权是自声明，无凭证/范围/期限/撤回 |
| 淘宝/京东搜索连接器与反爬 | 红 | 未落盘；平台 ToS/反爬/登录风控是硬约束，task-15 的通用搜索 API 方案不能等同于商品数据源 |
| 地板样本库与 PBR | 黄 | PBR 链路真实可用；样本是 CC0 占位而非地板公司实物样板，1k JPEG、AO 未接、命名易误导 |
| 写实渲染方案 | 黄 | 现状审计准确、补丁具体、边界诚实；零合并、零截图/耗时实测 |
| 3DGS 真实链路 | 红 | 0 个 splat 资产；provider 只登记 `glb_url+point_count` 元数据；不进 WebGL/Blender；5.2 未实测 |
| 穿模审计覆盖与白名单 | 黄（偏红） | 主快照时未交付；08:58:14 审计脚本落盘（2D 多边形+竖向门控+派生软装+硬编码白名单），报告/测试未落盘、未运行，无 GLTF 网格级求交（§7） |
| 内置智能体闭环 | 黄（偏红） | 主快照时全缺；08:57 sourcing 后端落盘（离线 seed/可选搜索/建模请求），但无实测连接器、无 UI、无实际建模、无入库/方案绑定（§7） |
| 发布/QA | 黄 | QA 基线报告严谨分层；证据冻结（08:44–08:52）早于代码落盘（08:54–08:55），未覆盖新增量 |
| 热管理 | 黄 | 有温度守卫脚本与文档；无强制串行锁/中途熔断；已出现一次 74.1°C |

### 1.4 落盘快照（评审时点）

| 状态 | 文件（实际路径） |
| --- | --- |
| 已落盘 | `docs/qa/acceptance-report-v0.4.0.md`（08:51:56，基线版）、`docs/product/v0.4.0-charter.md`（08:56:07，v0.2 基线回填）、`docs/product/release-notes-v0.4.0.md`（08:54:45，内部基线版）、`docs/assets/README.md`（08:37）、`docs/assets/flooring-library.md`（08:55:16，首次检查时缺失，后落盘）、`docs/rendering/realism-plan.md`（08:55:51）、`scripts/import_real_asset.py`（08:54:16）、`src/residential_design/data/flooring_library.json`（08:55:28）、`src/residential_design/data/real_product_library.json`（08:54:33）、`src/residential_design/web/assets/flooring/**`、`workbench.js`（08:54:14）、`blender_worker.py`（08:54:14）、`preview.py`（08:55:27）、`tests/test_flooring_library.py`、`tests/test_realism_contract.py` |
| 主快照未落盘、08:57–08:58 补记时已落盘（详见 §7） | `docs/assets/real-product-asset-spec.md`（08:57:16）、`tests/test_real_product_pipeline.py`（08:57:55）、`src/residential_design/sourcing.py`（08:57:01）、`src/residential_design/data/brand_catalog.json`（08:57:29）、`src/residential_design/plugins/builtin/brand_sourcing.py`（08:57:52）、`api.py` 的 sourcing 路由（08:58:02）、`scripts/audit_clipping.py`（08:58:14） |
| 截至 08:58:18 仍未落盘 | `docs/qa/clipping-audit-v0.4.0.md`、`docs/sourcing/brand-sourcing.md`（`docs/sourcing/` 目录不存在）、`tests/test_clipping_audit.py`、`tests/test_brand_sourcing.py`、`src/residential_design/web/assets/real_products/`（不存在） |

---

## 2. 逐项评审

> **时点提示**：§2.3、§2.6、§2.7 的「未落盘」描述对应 08:57 主快照；sourcing 后端、真实商品规范/测试、`audit_clipping.py` 在 08:57–08:58 陆续落盘，初评与评级修正见 §7。其余各节结论不变。

### 2.1 真实商品资产管线：导入器可信，但「真实商品 → 3D → 方案」只建了第一道门

**做得好的**：`scripts/import_real_asset.py` 是离线工具（仅标准库 + 可选 Pillow，无 `requests/httpx/urllib.request`），docstring 明确「不联网、不访问淘宝/天猫、不下载任何商品素材」；自解析 GLB/glTF（chunk、buffer、accessor、POSITION 包围盒、节点矩阵），三角面/包围盒/贴图尺寸由文件实测；拒绝 workbench 不支持的 Draco/Meshopt/KTX2 扩展（L65-69）；有单模型 64 MB、资产包 128 MB、主模型 500k 三角（>150k 警告）、单轴 1–6000 mm、pivot 容差 25/50 mm、尺寸容差 15%/50 mm 等上限（L72-85）；自动模式缺来源/授权只写草稿不入库；`--approve` 后条目不可被覆盖。这些设计比多数「AI 生成资产库」诚实得多。

**缺口**：
1. **真实资产为零**。`real_product_library.json` 的 `counts.assets=0`、`status=awaiting_user_assets`、`requirements_pending_user_supplied=14/14`（必选 10 项：主沙发、双人床、餐桌、餐椅、电视柜、衣柜/厨柜、地毯、窗帘、灯具、饰品）。现有可渲染的仍只是 7 个 Poly Haven CC0 模型（其中旗舰只加载 5 类，主沙发/床/餐桌为程序化），`docs/assets/README.md` 自述「Blender 原生渲染仍使用程序化材质与几何」。
2. **上游供给假设不成立**。导入器只接受已经做好的 `.glb/.gltf`；而淘宝/天猫在售家具绝大多数不提供 3D 模型。没有「商品多视图 → 摄影测量/3DGS → 网格简化 + UV + 烘焙 PBR → glTF」的转换管线、没有尺度标定规程（标定物/实测尺寸）、没有 LOD 生成（只校验声明的 `lod_levels`）、没有材质槽标准化。task-11 写的是「支持用户提供的模型」，这只能算人工投料口，不是用户要求的「真实在售商品转 3D 资产」。
3. **下游断链**。全仓检索 `real_product_library`/`real_products` 仅命中导入器自身与 `real_product_library.json`；`workbench.js` 无 `real_product` 引用，`MODEL_LIBRARY` 仍是静态 12 绑定/7 模型；`api.py` 无资产查询路由；`asset_catalog.json`/`catalog.py` 未扩展。清单自己的 `web_binding.workbench_note` 也承认「绑定由 lead 合入」。即导入成功也不会出现在方案里。
4. **预算与现有性能不匹配**。导入器允许单件 150k–500k 三角，而基线 7 个模型合计 61,831 三角；QA 记录 SwiftShader 下 Objects 309 / Tris 171,417 已只有 3.89 FPS。若按上限导入多件，WebGL/8 GB 显存成图都会吃紧。需要按品类设 LOD0 预算、贴图分辨率上限、整屋三角/显存预算，并要求提供 LOD1/2。
5. **元数据可验证性不足**。`price_cny` 可为 null、无币种/快照时间/价格类型；`product_url` 只校验 host 后缀（`taobao.com/tmall.com/tmall.hk/tb.cn`，L809-813），不校验 item id 格式、不验证链接存活；`shop_name/product_title/sku_code` 是自由文本；`--approve --reviewer` 只校验非空字符串（L2081-2098），无身份、无凭证、无审核清单。对「模型幻觉/假链接」没有结构性防线。
6. **校验深度**：未看到贴图像素上限、总显存估算、法线/切线/UV 通道完整性、退化三角形/非流形、负缩放/镜像、动画/脚本剥离、`KHR_materials_*` 白名单等检查；15% 的尺寸容差对 900 mm 深沙发是 135 mm，足以造成可见穿墙或悬空，碰撞必须用实测包围盒而不是声明尺寸。

### 2.2 授权合规：入库闸门方向正确，但「自声明」不等于「已授权」

- 导入器要求淘宝来源 `authorization_status=user_supplied_authorized`，否则拒绝入库（L869-879、L1092-1106）；清单 `policy` 写明商品图/详情页素材/3D 模型/摄影测量成果版权归商家或权利人，不抓取、不伪造。这是正确起点。
- 但 `authorization_status` 只是一个自填枚举，没有 `authorization_evidence`（授权书/聊天记录/邮件/合同截图的哈希与类型）、没有授权范围字段（是否允许：修改/转 3D 衍生/商业使用/随方案分发/再分发/期限/地域/署名要求）、没有到期与撤回流程。**用户「买了这件商品」或「商家给了模型链接」通常不包含转模型、商用、再分发权**；「有权使用」必须逐项落成可审计的许可范围。
- 缩略图同样有版权：`product_to_model.py` L437 把用户上传的商品图 `thumbnail_data_url` 存进用户资产库，`capture_to_asset.py` 把第一张照片压成 320px 缩略图入库。这些是第三方作品，应明确「仅本机、随资产不对外分发」，或在导出/打包时剥离。
- 品牌名/型号/价格的目录式引用属名义性参考，但不得暗示官方授权、代言或「1:1 官方模型」。品牌型号若由 AI 或人工录入而无快照证据，存在错配/过时风险。

### 2.3 淘宝/京东搜索连接器与反爬：未落盘，且方案要先把「合规数据源」定清楚

- 快照时点 `sourcing.py`/`brand_sourcing.py`/`brand_catalog.json` 均不存在；`vision.py` 只有 `DisabledVisionAgent`/`MockVisionAgent`/`ExternalVisionAgent`/`OpenAICompatibleVisionAgent`，全部是图像理解；`config.py` 只有 `vision_agent_mode`（L68）与 `gaussian_provider_*`（L91-92），没有搜索/选品配置。task-15 描述的「离线 seed + 可配置 Serper/Tavily/SearXNG」仍是计划。
- **反爬与平台规则是设计约束，不是可绕过项**：淘宝/天猫/京东商品页有登录墙、滑块/验证码、频控与风控，平台用户协议通常禁止未经许可的自动化抓取；用登录 Cookie、验证码打码、代理池、指纹伪装去抓取属于不可接受方案。通用搜索 API（Serper/Tavily/SearXNG）返回的是索引摘要，**不是**实时商品库：可能缺失、过期、指向聚合页/失效页，价格与库存不可信。
- 合规可落地的数据源优先级：① 平台官方开放接口（淘宝开放平台/京东联盟/京东开放平台，凭正式应用与授权范围，按协议频控）；② 品牌官网/官方旗舰店公开页面，在 robots 与条款允许范围内低频读取并留存快照；③ 用户主动粘贴商品链接或上传截图（人在环，系统只解析用户给的内容并标注来源）；④ 离线 seed 目录（人工核验、带快照时间）。所有来源都应是「连接器返回什么就记什么」，**绝不由模型生成 URL、SKU、价格或库存**。
- 品牌消歧：同一品牌在淘宝有大量专营/非旗舰店与同名商品，必须维护官方旗舰店白名单/品牌实体表，对非白名单来源降置信度并要求用户确认；同一型号的尺寸/颜色/材质 SKU 变体要能映射到不同资产或参数，而不是一个品牌词直接触发建模。

### 2.4 地板样本库与 PBR：链路是真的，样本不是「地板公司的」

**已落地且可复用**：`src/residential_design/data/flooring_library.json` 登记 6 套样本（`floor_oak_natural_wide`、`floor_herringbone_oak_smoked`、`floor_walnut_dark`、`floor_limestone_cream`、`floor_terrazzo_warm`、`floor_tile_microcement`），每套 `diff/nor_gl/rough/arm` 4 张 1024² JPEG，磁盘合计 12,179,624 B 与清单一致，低于 20 MiB 预算。`workbench.js` L550-748 用 `MeshPhysicalMaterial`，`map` sRGB、`normalMap/roughnessMap` NoColorSpace，`roughnessMap` 加载后 `roughness=1.0`（Poly Haven Rough 为绝对值，处理正确），按 `repeatM`（1.5–3.4 m）米制平铺，`normalScale`/`clearcoat`/`envMapIntensity` 可调；贴图加载中或失败时保留程序化 `plankTexture` 回退并派发 `rd:flooring-status`。`blender_worker.py` L257-454 用 Object 坐标 `1/repeat_m` 接 diff/nor/rough 到 Principled 并 `image.pack()`。`docs/assets/flooring-library.md` §1 如实写明 CC0、1k、未下载 2k/4k。`realism-plan.md` §1.4 已补记并明确「不等于已获得地板公司授权的实物样板扫描」。

**批评**：
1. **名实不符的措辞仍留在代码与文件名**：`blender_worker.py` L257 注释「CC0 flooring company sample library」、`workbench.js` L551「Flooring company sample library」、清单 `library` 字段含「地板公司样本库（示例版）」。建议统一改名「地板材质库（CC0 占位）」，避免 UI/销售材料把它当品牌样板库。
2. **物种/工艺与贴图来源错配**：清单里 `floor_limestone_cream` 名为「石灰石/莱姆石质感砖」，实际 `source_url` 是 Poly Haven `marble_01`；`floor_walnut_dark` 用 `wood_floor_worn`；`floor_tile_microcement` 用 `concrete_floor_worn_02`；`floor_terrazzo_warm` 用 `terrazzo_tiles` 却归 `porcelain`。`plank_size_mm`（如 1800×190×15）是描述值，贴图本身并非按该板宽/拼法扫描。只能称「艺术近似」，不能称该品牌/该型号的真实纹理。
3. **1k JPEG 不够写实**：1.5–3.4 m 铺一块 1024² 贴图，约 300–680 px/m，1 m 近景必糊；JPEG 有损压缩对 normal/roughness 不友好。至少 hero 地板应上 2k（成品 4k），并评估 PNG/无损或高质量 WebP 的体积。
4. **AO/height 未用**：`arm.jpg` 已下载并哈希，但 `FLOORING_TEXTURE_KINDS=["map","normalMap","roughnessMap"]`，两端都不接 AO；`height`/位移也没有。`arm` 占 1/4 体积与下载成本却零收益。
5. **调色是手调乘色**：`mat_gray_oak` 乘 `#c4d8ec`、`floor_walnut_dark` 乘 `#93abf4`（偏蓝）等，可能偏离真实产品色；需用色卡/ΔE 或实拍对照验证，并在 UI 说明「示例色号」。
6. **无验收证据**：flooring 代码 08:54–08:55 落盘，晚于 QA 基线测试（08:44）与截图（08:47–08:49）；新增 ~12 MB 贴图对首屏、显存、帧时间的影响未测；`floor_herringbone_oak_smoked` 的 `roughness=0.098` 极亮，是否出现塑料高光需截图判定。
7. 清单/代码/测试三处硬编码镜像（JS `FLOORING_LIBRARY`、Python `FLOORING_LIBRARY`、JSON），靠静态 parity 测试维持；任何真实品牌样本批量导入都应改为运行时读 manifest，而不是继续手工镜像。

### 2.5 写实渲染与 3DGS 真实链路：方案是本轮最佳文档，但「像 3DGS 转 Blender」目前只是路线图

**方案优点**：`docs/rendering/realism-plan.md` §1 逐项给出文件/行号级现状；§1.2 指出 `configure_scene` 用 `setattr` 设置旧 EEVEE 属性（`use_gtao/use_ssr/use_ssr_refraction/use_raytraced_shadows`）被 `except AttributeError: pass` 静默吞掉，而真正的 `eevee.ray_tracing_options`、`fast_gi_*`、`shadow_ray_count` 未设——「代码里写了 AO/SSR 不等于运行时有」；§2 指出 260 W 假反弹点光、追相机面光、ACES 0.78 与 AgX −0.15 两套管线的结构性差距；§3 给 W1–W12、B1–B11 的具体参数；§3.3 明确路径 A（照片/视频→摄影测量或 3DGS→PBR glTF→WebGL 与 Blender 同一资产）为主，路径 B 原生 splat 仅只读参考；§6 给出 Blender 5.2 RNA 探针协议；§0/§2 写明「仅靠程序化无法达到照片级」「不得用『照片级』描述纯程序化结果」。这是负责任的工程方案。

**缺口**：
1. **零合并、零实测**：grep `workbench.js` 无 `contactShadow`/`AgXToneMapping`/`EffectComposer`/`GTAOPass`；`blender_worker.py` 仍见 L2034-2036 legacy 循环、L2339-2340 `max(1.5, …)` 与 `aperture_fstop = 6.3`，无 `fast_gi`/`ray_tracing_options`/`use_denoise`/`GSPLAT_NATIVE_SUPPORTED`。§7 实测记录三项全「未执行/待测」。用户要的观感提升目前为 0。
2. **测试是文档契约，不是写实验收**：`tests/test_realism_contract.py` 大量 `assert "接触阴影" in plan`、`assert "addContactShadow" in plan`、`assert "仅靠程序化无法达到照片级" in plan`，对源码只断言 token 存在或条件回退到文档。这类测试全绿只能说明「文档写了」，不能证明 EEVEE 属性生效、阴影真的出现、观感变好。应改名/分层为 doc-contract，并另建运行时机检（RNA 属性存在性、渲染前后像素/直方图、耗时/温度）。
3. **3DGS 是元数据类型名，不是资产**：`capture_to_asset.py` 未配置 provider 时存 `placeholder-capture`；配置后只 `POST {photos,name,width_mm,depth_mm,height_mm}` 并要求响应 `glb_url`，只登记 `spec={kind:"gaussian-splat", glb_url, point_count, provider}`，**不下载、不校验哈希/格式、不核对是否真是高斯资产**；`point_count` 是外部自报；`glb_url` 本身是网格/场景 GLB 而不是 PLY/SPZ splat。`workbench.js`/`preview.py`/`blender_worker.py` 无任何引用；仓库 0 个 `.ply/.spz/.splat/.ksplat/.glb/.hdr/.exr` 真实 splat/HDRI。`plugins.html` 若仍写「配置公网 provider 后可生成真实高斯模型」属过度承诺（方案已建议改为「登记重建结果元数据」，需确认已改）。
4. **Blender 5.2 原生 splat 未实测且很可能不支持**：方案依据官方博客指向 5.3+，本机 5.2 未跑探针。在实测通过前只能保持禁用；第三方 splat 扩展需单独许可/安全评审。
5. **预览≠成图**：WebGL 用 7 个 CC0 扫描 glTF，Blender 成图完全不用（无 `import_scene.gltf`），仍是程序化家具；同一场景两端资产、色彩、光源都不同，WebGL 预览无法预测 Blender 成图，也无法把 Blender 的真实感「带回」工作台。B6（Blender 导入同一 glTF）是 P1，尚未做。
6. **硬件与热现实**：本机 GPU 为 GTX 1070 8 GB（`latest.json`），无硬件光追；EEVEE 只能屏幕空间光追，Cycles GPU 2000×1280、256–512 采样、多张 2k–4k 贴图有 OOM/超时风险；方案 B5 已写「仅 GPU、默认 eevee、CPU 温度敏感时保持 EEVEE」，但缺少 8 GB 显存下的实测 VRAM/耗时/温度预算。
7. **缺少可对外承诺的分层口径**：建议明确「WebGL＝实时预览（PBR 贴图 + 近似光照）；Blender EEVEE＝可信建筑可视化；Blender Cycles GPU＝成图档；3DGS＝只读参考/校准」。不要用「3DGS 级真实感」描述 WebGL。

### 2.6 穿模审计覆盖与白名单：脚本/报告未落盘，现有能力是「放置避让」而非「逐项审计」

- **已有基础**：`preview.py` L40-59 把 WC 水箱后挑 28 mm、离墙 40 mm、橱柜台面外挑 1%、餐椅前沿 +80/后沿 +542.5/半宽 220、餐桌组合净空 20 mm、边几 550×450 旋转 −8° 与相对沙发偏移、窗台 900/窗边 100 mm 阻挡、吊顶分区 ≥600 mm 等写成契约常量，放置时使用；墙体重叠/共线审计与 `overlap_conflicts=0` 已在基线；QA smoke 记「11 落地家具 0 嵌墙/0 堵门/0 轻微侵入」。这些是**避免新穿模的生成约束**。
- **缺口**：
  1. `scripts/audit_clipping.py`、`tests/test_clipping_audit.py`、`docs/qa/clipping-audit-v0.4.0.md` 均未落盘（`preview.py` L43 注释仍指向未来脚本）。没有独立于放置逻辑的「事后审计」，也没有逐房间违规清单（room、objects、penetration_mm/area、severity、建议）。
  2. **覆盖以 2D 平面 footprint 为主**：无法发现竖向/悬挑冲突，如吊灯底部与餐桌台面距离、窗帘堆叠与窗边边几/空调、壁挂电视与电视柜/挂画、台灯与床头柜、沙发靠背抱枕与墙、绿植叶片越墙、地毯与落地家具/边几脚、柜门/抽屉/房门开启扫掠。用户要求的是「房屋细节逐项」，必须做 3D 体积/分部件检查。
  3. **GLTF 真实商品没有碰撞代理**：导入器已能算出整体 POSITION 包围盒，但未把 OBB/分节点 AABB/分部件盒（座、靠背、扶手、腿）写入清单供审计；真实商品的「声明尺寸 vs 实测几何」偏差（15% 容差）会直接变成嵌墙或悬空。
  4. **无白名单/例外机制**：当前仓库未发现白名单文件（这是好事，说明还没有靠豁免刷绿）。但家具必然有「有意接触」：地毯在家具脚下、花盆在边几台面、吊灯杆穿吊顶玫瑰座、壁挂电视贴墙。需要把「允许接触」与「允许穿透」分开建模。
- **白名单规范建议**：数据驱动（如 `data/clipping_whitelist.json`），每条含 `id/scope(project|room|asset_pair)/reason/max_penetration_mm(默认 0，接触类 ≤2 mm)/reviewer/created_at/expires_at`；只允许几何上可解释的有意接触，不允许「整类家具忽略」；无 `expires_at` 或过期的条目视为失效；每次审计报告列出命中白名单的条数及原因；白名单条目新增需人工评审。

### 2.7 内置智能体「搜索→建模→入库→方案」闭环：全链缺失，先把状态机与防幻觉定死

- 现状：客户说品牌后，系统没有品牌实体识别、没有商品搜索、没有候选确认、没有建模请求、没有入库绑定。`vision.py` 默认 `disabled` 且只是识图；`product_to_model.py` 只接受 `image_data_url`，有视觉则走 `vision-parametric`，否则确定性参数化近似，产物是「程序化近似家具」而非真实商品模型；`capture_to_asset.py` 只登记元数据。三者互不相连，也不进入方案。
- 建议的最小闭环状态机：`客户话语 → 槽位抽取(品牌/品类/型号/预算/尺寸约束) → 选品检索(离线 seed 或已配置连接器) → 候选列表(来源、快照时间、置信度、待核实字段) → 用户确认(官方店/变体/SKU) → 资产解析：A 已有授权 glb/gltf→导入器校验→approved→入库；B 无模型→生成 modeling_request(pending_provider)，可附用户自采照片→外部摄影测量/3DGS provider→网格+PBR glTF→导入；C 不可得→如实告知并建议替代 → 资产绑定(catalog 类别/尺寸/材质槽) → 放置与穿模审计 → 方案/spec/渲染`。每一步落库可追溯（project → asset_id → product_url 快照 → 授权证据 → provider 任务号）。
- 缺失的工程件：动态用户资产绑定（`MODEL_LIBRARY` 是 JS 常量，需运行时清单/用户绑定表）；任意品类进入 `asset_catalog` 的机制（尺寸、朝向、碰撞盒、材质槽、渲染提示）；建模请求队列与 provider 适配器（提交/轮询/失败/超时/配额/成本/温度守卫）；API 与 UI（候选卡片、来源徽标、确认、待建模状态、降级提示）；价格/库存快照与失效策略；模型供应商质量评估（点云完整性、尺度、PBR 烘焙质量、人工抽检）。
- **防幻觉硬规则**：URL/SKU/价格只能来自连接器或用户输入，并携带 `source_url + retrieved_at + connector + evidence_hash`；模型只做抽取、归一、排序与解释；拿不到的字段写 `null` 并显示「待核实」，不得补全；任何「已找到/已建模」必须对应真实记录与文件哈希；对用户明确区分「参考价（快照）」「待建模」「程序化近似」「真实商品模型」。

### 2.8 发布 / QA / 热管理

- **QA 优点**：`docs/qa/acceptance-report-v0.4.0.md` 分层结论清晰（代码有条件 GO / 正式分发 NO-GO / 未验收），缺陷 QA-V04-01..06 有证据、有责任、有状态；温度序列完整披露；`§7.2-4` 已列出验收应覆盖项。
- **QA 缺口**：报告冻结于 08:51:56，`pytest 334 passed` 采于 08:44，而代码/测试在 08:54–08:55 落盘（workbench.js 142,957→152,977 B、blender_worker、preview、flooring、real_product manifest、`test_flooring_library.py`、`test_realism_contract.py`）。因此 **QA 证据不覆盖任何增量**；其引用的 PWA SHELL 字节、性能数字、截图均对应旧 workbench。`release-notes-v0.4.0.md` §7 仍写 334 passed，不能代表当前工作树。QA-V04-01（dist/manifest 仍 0.3.0、更新接口引导旧包）仍 OPEN，内部基线可接受，对外发布是阻断项。
- **治理缺口**：`docs/product/v0.4.0-charter.md` v0.2 仍是基线章程——§3 目标 O1–O5、§6.2 CR 仅 CR-04-01..04、§9 风险仅 R17–R24、§5.2 甚至写「仅接受 Poly Haven CC0 模型」的非目标；对只有页眉一句「未验收」。六项新要求没有进入目标、指标、范围、风险与门禁，属于治理悬空。`release-notes-v0.4.0.md` 同样只有基线内容（「」22 处均为「未验收/不满足/待下发」口径）。
- **热管理**：现有守卫是各脚本在「阶段前」读一次温度并 sleep；QA 已出现 Blender 重负载后 74.1°C 才在下一阶段被发现。对即将到来的 3DGS/摄影测量（若本地）、Cycles、GLB 解析/烘焙、多房间 BVH 审计，需要：全局单飞锁（同一时刻仅一个重任务）、任务前检查 + 运行中每 2–5 s 采样、>65°C 暂停/降并发、>70°C 立即终止当前重任务并冷却、每个重任务记录温度曲线与峰值、默认 Cycles 仅 GPU 且先测 VRAM/耗时；外部 provider 优先于本机训练。本评审自身遵守只读轻量，快照期间温度 47.5–57.3°C。

---

## 3. 风险与合规

| 编号 | 类别 | 风险描述 | 可能性 × 影响 | 建议缓解 |
| --- | --- | --- | --- | --- |
| CR-01 | 商品模型版权 | 商家 GLB、扫描/摄影测量衍生模型、商品详情图均受版权/邻接权保护；「用户提供」不当然等于「可商用/可转模型/可再分发」 | 高 × 高 | 逐资产授权证据与范围字段；默认仅本机内部使用；对外分发白名单；撤回/下架流程 |
| CR-02 | 平台 ToS 与反爬 | 自动抓取淘宝/天猫/京东商品页违反平台协议与风控；绕过验证码/登录墙不可接受 | 高 × 高 | 官方开放 API（授权范围/频控）；品牌官网低频合规读取；用户粘贴链接/截图；通用搜索 API 仅作线索并标注未核实 |
| CR-03 | 价格/库存时效 | seed 价（如任务板所列 ¥1045、¥11324）与库存会变；促销价/到手价/划线价混淆会误导报价 | 高 × 中 | `price_snapshot_at/currency/price_type/stock_status`；UI 标「参考价，以商品页为准」；TTL 过期显示「需刷新」；不接入交易承诺 |
| CR-04 | 链接/字段幻觉 | 模型可能编造商品链接、SKU、尺寸、材质；通用搜索摘要可能张冠李戴 | 高 × 高 | 工具结果唯一来源；字段级 provenance；未核实为 null；链接存活与标题一致性校验；人工抽检 |
| CR-05 | provider 质量与交付 | 外部摄影测量/3DGS 可能尺度错、缺面、贴图糊、颜色偏、交付延迟或失败；`point_count` 自报不可信 | 中 × 高 | 明确 SLA 与验收（包围盒/三角/贴图/哈希/人工目检）；失败保留 placeholder/待建模状态；不预付全量；多家备选 |
| CR-06 | 品牌与商标 | 目录展示品牌名/型号可能被理解为官方合作或「官方 1:1 模型」；误用官方 Logo/旗舰店图 | 中 × 高 | 名义性引用声明；不内置品牌 Logo/官网图；非白名单店铺降置信；文案避免「官方/授权」除非有证据 |
| CR-07 | 地板样板版权 | 地板公司样本册/色卡翻拍受版权保护；当前 CC0 占位若被宣传为品牌样板构成虚假宣传 | 中 × 高 | 与品牌签样本数据使用授权；每套登记许可/范围；未授权前统一称「CC0 占位材质」 |
| CR-08 | 隐私与凭据 | 搜索连接器/视觉 provider 的 API Key、用户上传的商品截图/户型图外发 | 中 × 高 | 默认离线；凭据仅本机 `.env` 且状态脱敏；外发前告知 provider 与数据范围；图片最小化/可剥离 |
| CR-09 | 性能与显存 | 12 MB 地板 + 多件真实 GLB/2k–4k 贴图叠加，WebGL 帧率与 8 GB 显存成图可能崩 | 高 × 中 | 按品类预算、LOD、KTX2（需先 vendored KTX2Loader）、懒加载、真实 GPU 基准 |
| CR-10 | 热失控 | 3DGS 训练/Cycles/批量导入并行或长时运行导致 CPU 持续 >70°C | 中 × 中 | 全局单飞锁 + 中途采样 + 自动熔断 + 温度日志；默认外部 provider/GPU-only |
| CR-11 | 误导性宣称 | 把 CC0 占位叫「地板公司样本库」、把元数据叫「3DGS 已接入」、把文档契约测试全绿叫「验收通过」 | 中 × 高 | 发布口径分层（已交付/占位/计划）；验收只认运行时证据；QA 对误导性表述按 S2 处理 |

---

## 4. P0 / P1 / P2 缺口清单与可量化验收标准

> 阈值为建议起点，需 lead/QA 确认后写入质量门禁；原则是每条都能被脚本或截图客观判定。

### P0（对外宣称或演示前必须闭合）

| 编号 | 缺口 | 可量化验收标准 |
| --- | --- | --- |
| P0-1 | 无立项基线 | 发布章程 v0.3（或独立《章程》）：六项要求各对应 O 目标 + 指标 + 验收方法；CR 台账登记工作流；风险台账新增 CR-01..11；旧「仅 CC0」非目标明确修订为「仅 CC0 或已书面授权的真实商品素材」 |
| P0-2 | 真实商品资产为 0 | 至少完成 **1 条端到端纵切**并扩到 ≥3 个品类（主沙发/双人床/餐桌至少各 1）：`real_product_library.json` 中 `review_status=approved` 的真实商品资产 ≥3，且每个有 `authorization_evidence`（类型+文件哈希）、授权范围字段、`source_snapshot`；`counts.assets ≥3`；0 条 pending 资产被渲染成真实商品 |
| P0-3 | 导入后不进方案 | 导入器产物可在旗舰项目被引用：workbench 由清单/绑定表加载成功（`loaded=approved 数, failed=0`），Blender 导入同一 glTF；截图可见且无 console error；项目 spec 能追溯到 `asset_id` |
| P0-4 | 授权仅自声明 | 清单 schema 增加 `authorization_evidence[]`、`license_scope{derivative,commercial,redistribute,modify,territory,term,attribution}`；`approved` 前强制校验；抽检 100% 有证据；撤回资产在 1 次同步内从渲染/导出移除 |
| P0-5 | 写实渲染零合并 | 合并 W1–W3、B1–B2（W4 需截图对比）；Blender 5.2 RNA 探针结果写入 `realism-plan.md` §7；A/B 同机位截图：墙面中间调 sRGB 0.55–0.72、非窗/非发光体高光溢出 <1%、暗部 ≥0.06、家具接触处亮度 ≤ 周围地面 0.7×；EEVEE 渲染日志无属性异常；单帧耗时与 CPU 峰值温度入档 |
| P0-6 | 穿模审计未交付 | `scripts/audit_clipping.py` 对 ≥3 个户型（旗舰+2 个压力户型）× 全部房间 × 全部硬装/软装/GLTF 运行，输出 JSON+MD；**硬穿透 >2 mm 计数 = 0**；落地家具底部间隙 >3 mm 计数 = 0；100% 资产有碰撞代理（OBB 或分部件盒）；报告含每个被检对象的 room/objects/penetration_mm/severity；白名单条目均含 owner/reason/max_mm/expires_at |
| P0-7 | 地板样本库名实不符 | 代码注释/文档/UI 统一改为「地板材质库（CC0 占位）」除非取得品牌授权；清单每项 `texture_source_asset` 与展示名一致（不再把 marble_01 描述为石灰石实拍）；`arm` 接入或从下载/预算中移除；接入后 `aoMap` 在两端生效；近景 1 m 截图与基线并排评审通过 |
| P0-8 | QA 证据早于代码 | 代码冻结→重启→重跑：ruff 0 错；全量 pytest 全绿且含新增 flooring/realism/real-product/clipping/sourcing 测试；smoke 0 fail；性能/SHELL/截图全部对当前文件哈希；输出 `docs/qa/acceptance-report-v0.4.0-realism.md`；范围 S1/S2 = 0 或逐条列明 |
| P0-9 | 热管理无强制 | 实现全局单飞锁与任务包装器：同一时刻重任务并发数 ≤1；运行中采样间隔 ≤5 s；>65°C 暂停并等待，>70°C 终止当前重任务；每个重任务证据含温度曲线与峰值；验收期间重任务峰值 <70°C |
| P0-10 | 搜索/选品未落盘且易幻觉 | `sourcing.py` + `brand_sourcing.py` + `brand_catalog.json` + API + 测试落盘；默认离线可用；**0 个 URL/SKU/价格由模型生成**；100% 候选含 `source_url/retrieved_at/connector/confidence`；价格含 `price_type/snapshot_at`；未知字段为 null；连接器失败显式降级；不包含任何验证码/登录墙绕过代码 |

### P1（质量与规模化）

| 编号 | 缺口 | 可量化验收标准 |
| --- | --- | --- |
| P1-1 | 真实资产覆盖不足 | ≥10 个 required 品类各有 approved 真实商品资产（或明确「暂无授权，程序化回退」并标注）；主沙发/床/餐桌不再是程序化占位 |
| P1-2 | 无商品→3D 转换管线 | 至少 1 条自有摄影测量/3DGS→glTF 路径跑通：输入 ≥24 张标定照片，输出 glTF 三角 ≤80k、贴图 ≤2k、含 normal/roughness、尺度误差 ≤10 mm（对实测）、有哈希与人工目检记录 |
| P1-3 | 资产预算缺失 | 按品类 LOD0 预算（hero ≤80k、一般 ≤40k、装饰 ≤15k 三角）；整屋 ≤400k 三角；单件贴图总显存估算入档；真实 GPU 1080p ≥30 FPS、帧时间较基线回退 ≤25% |
| P1-4 | 地板 1k/无 AO | hero 地板 2k（成品 4k）；接 AO（`aoMap`/Principled AO 乘入）；与色卡/实拍 ΔE00 ≤3–5；无可见平铺接缝；包体与加载耗时记录 |
| P1-5 | 写实升级仅 P0 | 完成 W5–W10、B4–B9 中至少：真实 HDRI、窗光面光、Cycles GPU final 档（含 OIDN）、Blender 导入同一批 glTF、材质多层微表面；每项有 A/B 截图与耗时/温度；Cycles 默认关闭、仅 GPU |
| P1-6 | 搜索连接器与建模队列 | 官方 API/合规来源连接器 ≥1 可用（或明确仅离线+用户链接）；`modeling_requests` 有状态机（queued/running/succeeded/failed/cancelled）、重试/超时/配额、provider 验收规则；候选→确认→资产解析全链测试（mock）≥20 条 |
| P1-7 | 测试偏文档契约 | 文档契约测试与运行时验收分离；新增：Blender RNA 属性探针、EEVEE 渲染后像素统计、真实 GPU 帧率、audit_clipping 对已知穿透样例的召回率 100%、导入器对畸形 GLB 的拒绝用例 ≥15 个 |
| P1-8 | 治理/发布 |  QA 报告与发布说明独立成文；QA-V04-01 在对外发布前关闭；回滚演练 AI-03 完成并记录 |

### P2（进一步逼近「相机高斯→Blender」）

| 编号 | 缺口 | 可量化验收标准 |
| --- | --- | --- |
| P2-1 | 原生 3DGS 不可用 | Blender 5.2/5.3 实测探针 + 真实 PLY/SPZ 样例（许可/哈希登记）导入并出图成功后，才允许 `GSPLAT_NATIVE_SUPPORTED=True`；否则保持禁用与文案如实 |
| P2-2 | WebGL splat 查看器 | 若做：支持 PLY/SPZ、显存/帧率预算、移动端降级；仅作只读参考，不替代可编辑 PBR 资产 |
| P2-3 | 离线烘焙/WebGPU | lightmap 或 WebGPU 路径追踪预览有对比图与性能数据 |
| P2-4 | 交易级商品数据 | 仅当接入官方商品/联盟 API 且明确时效与合规后才讨论实时价格/库存；默认仍为参考快照 |

---

## 5. 对当前文档 / 代码的具体批评（引用路径与章节）

1. **`docs/product/v0.4.0-charter.md`（v0.2，08:56:07）仍是基线章程**：§3 目标 O1–O5 只讲视觉/CC0 资产/PWA/UX/治理，§6.2 CR 仅 CR-04-01..04，§9 风险仅 R17–R24，§5.2 非目标仍写「仅接受 Poly Haven CC0 模型」。页眉加了「未验收」，但六项新需求没有进入目标、指标、范围、风险。→ 出 v0.3 或独立章程，登记 CR-04-05..09。
2. **`docs/product/release-notes-v0.4.0.md`（08:54:45）与 `docs/qa/acceptance-report-v0.4.0.md`（08:51:56）是基线产物**：§7/§4 的 334 passed、SwiftShader 3.89 FPS、SHELL 字节均对应 08:54 前的 workbench；不能引用为证据。→ QA 报告新增「增量未验证」声明并重跑。
3. **`docs/qa/acceptance-report-v0.4.0.md` §6 QA-V04-06 的温度处理是事后发现**：74.1°C 是在 Blender 重负载结束后的下一阶段才被 guard 读到。→ 把守卫从事前检查升级为运行中采样 + 自动熔断（见 P0-9）。
4. **`scripts/import_real_asset.py` 是「守门员」不是「生产线」**：L2-17 自述只校验用户已提供的 GLB/glTF；没有下载、没有转换、没有 LOD 生成；L72-85 的上限（500k 三角/150k 警告）与基线 61,831 三角/7 模型的体量不匹配。→ 明确它只是入库闸门；另立转换管线与按品类预算。
5. **`scripts/import_real_asset.py` 授权审核过轻**：L869-879/L1092-1106 只认自填 `authorization_status=user_supplied_authorized`；L2081-2098 `--approve` 只要非空 `--reviewer`。→ 增加授权证据哈希、许可范围、到期/撤回与审核清单；`approved` 前强制校验。
6. **`scripts/import_real_asset.py` 的价格/链接/文本不可核验**：L902-908 `price_cny` 可空且无时间戳；L809-813 仅 host 后缀；`shop_name/product_title/sku_code` 自由文本。→ 增加快照字段与一致性校验；区分「用户声明」与「连接器/页面核实」。
7. **`src/residential_design/data/real_product_library.json` 自证未交付**：`status=awaiting_user_assets`、`counts.assets=0`、`requirements_pending_user_supplied=14`、`web_binding.workbench_note` 写「绑定由 lead 合入」。→ 任何对外表述不得称「已接入淘宝真实商品资产」。
8. **`src/residential_design/data/flooring_library.json` + `docs/assets/flooring-library.md` §1 与代码注释口径不一致**：清单/文档如实写 CC0 1k 占位、品牌为示例，但 `blender_worker.py` L257 与 `workbench.js` L551 仍叫「flooring company sample library」，`library` 字段含「地板公司样本库（示例版）」。→ 统一改名为「地板材质库（CC0 占位）」，直到真实品牌样本获授权。
9. **`flooring_library.json` 的 `items[].display_name` 与 `textures.diff.source_url` 语义错配**：`floor_limestone_cream`←`marble_01`、`floor_walnut_dark`←`wood_floor_worn`、`floor_tile_microcement`←`concrete_floor_worn_02`、`floor_terrazzo_warm`（porcelain/terrazzo）←`terrazzo_tiles`。→ 增加 `texture_source_asset` 与「近似/非同物」标注；UI 不展示为某真实品牌型号的纹理。
10. **`workbench.js` L559 `FLOORING_TEXTURE_KINDS` 不含 `arm`、`blender_worker.py` L337-407 也只接 diff/nor/rough**：`arm.jpg` 占 24 张中 6 张、约 1/4 体积与下载成本却未使用，AO 缺失使地板缝隙与角落少一层真实遮蔽。→ P1 接 AO 或停止下载/预算 `arm`。
11. **`workbench.js` 仍是 ACES 0.78、无接触阴影/后处理；`blender_worker.py` L2034-2036 仍是旧 EEVEE 属性循环、L2339-2340 仍是 `max(1.5,…)`/f/6.3、无 glTF 导入/Cycles/降噪**：`docs/rendering/realism-plan.md` §5 的 W1–W4、B1–B3 一个都没进源码，§7 实测全空。→ 先合并 P0 补丁并做 A/B 截图，再谈 P1；不要在合并前更新「照片级」文案。
12. **`tests/test_realism_contract.py` 把文档措辞当验收**：大量断言 `realism-plan.md` 含「接触阴影」「addContactShadow」「仅靠程序化无法达到照片级」等，源码只查 token 或条件回退到文档；`tests/test_flooring_library.py` 同样以字符串 token 与硬编码 6 项/7 品牌参考为断言。→ 文档契约测试保留但改名；另建运行时探针/截图/像素/帧率/审计召回率测试；品牌参考断言改为从快照文件读取而非锁死「由 lead 提供」的规格。
13. **`src/residential_design/preview.py` L40-59 是「生成约束」，独立审计器 08:58:14 才落盘且未运行**：`scripts/audit_clipping.py`（§7）用 2D 有向多边形 + 竖向区间门控，不含 GLTF 网格解析/三角求交，白名单硬编码在脚本内；窗帘/边几/多肉等软装由 workbench 规则在审计器内重新推导，渲染端规则漂移会漏报。→ 独立读取最终场景 spec 与资产碰撞代理；真实 GLTF 用导入器产出的 OBB/分部件盒；白名单外置为带 owner/expires_at 的数据文件；补开启扫掠与报告/测试。
14. **`src/residential_design/plugins/builtin/capture_to_asset.py` 与 `plugins.html` 文案风险**：只登记 `glb_url+point_count`，不下载不校验，`glb_url` 并非 splat；若插件页仍称「生成真实高斯模型」应改为「登记重建结果元数据（尚未进入渲染）」（`realism-plan.md` §3.3 已建议，需核对页面实际文案）。
15. **`src/residential_design/plugins/builtin/product_to_model.py` 与用户期望错位**：它是对用户上传单张图片做视觉理解或确定性参数化近似（L363-397、L429-430），产物是近似家具而非真实商品模型，且把第三方商品图缩略图写入用户资产库。→ UI/文案明确「近似示意，不是该商品」；缩略图本地化/可剥离；不要把它当 requirement ⑤ 的实现。
16. **`src/residential_design/vision.py` 不是搜索智能体**：只有识图 provider 抽象与 disabled/mock/external/openai_compatible 实现，无搜索/抓取工具；`config.py` 无 sourcing 配置。→ 不要把「视觉智能体已落盘」算作品牌搜索能力的进展；搜索另立连接器与凭据/合规开关。
17. **`docs/assets/README.md` 与 `release-notes-v0.4.0.md` §8.4/§8.17 已如实写「Blender 成图仍程序化」「未验收」**，但营销/演示口径若忽略这些限制会造成期望落差。→ 演示脚本统一先讲「当前：CC0 占位 PBR 地板 + 7 个 CC0 模型；真实商品/品牌搜索/3DGS 为待交付」。
18. **地板文档与测试的耦合**：`tests/test_flooring_library.py::test_docs_explain_samples_licence_and_replacement` 要求 `docs/assets/flooring-library.md` 含一长串品牌型号/文件名 token；该文档 08:55:16 才落盘（评审首次检查时缺失）。这类「文档 token 锁」使文档更新滞后即测试红，但红了也不代表产品可用。→ 测试只锁关键事实（许可、占位、替换步骤），品牌型号清单从清单文件读取。

---

## 6. 评审结论与建议

1. **对当前交付的判定：未通过验收（No-Go for「已完成」宣称）**；可进入「有条件继续」：方案与部分基础设施质量高，方向正确，且团队对边界诚实（这是最值得保留的资产）。
2. **建议 lead 的合并顺序**：① 先冻结并重跑 QA 基线（含新落盘测试），消除「绿灯是旧代码的」；② 合并 realism P0（W1–W3、B1–B2）并做一次串行、带温度记录的 A/B 截图/成图；③ 打通 1 条真实商品端到端纵切（授权→导入→workbench/Blender→旗舰方案→穿模审计→截图），用真实案例暴露转换与绑定缺口；④ 落盘独立穿模审计器与报告，再谈白名单；⑤ 落盘 sourcing（离线优先、零幻觉规则），真实连接器只在合规数据源与用户确认路径上开放；⑥ 地板先改名与补 AO/2k，品牌真实样本以授权为前提；⑦ 章程/发布说明/风险台账补齐章节。
3. **对外表述纪律**：在 P0-2/P0-3/P0-5/P0-6/P0-10 闭合前，任何材料不得出现「已接入淘宝真实商品」「地板来自品牌样本库」「3DGS 已接入」「照片级写实」等已完成式表述；只能说「已建立导入校验/占位 PBR/写实方案，待真实授权资产与实测」。

## 7. 评审后补记：08:57:01–08:58:18 落盘文件的初步静态评审

> §1–§6 主评审完成于 08:57 前。以下文件在主评审后数分钟内由 sourcing-lead / real-assets-lead / clipping-lead 落盘，**未运行任何测试或脚本**，仅做只读静态初评。它们把 ⑤ 与 ① 从「未交付」改为「骨架刚落盘、未验证」，不改变总体「黄（偏红）、未验收」的判定。

| 时间 | 落盘文件 | 初评 |
| --- | --- | --- |
| 08:57:01 | `src/residential_design/sourcing.py`（62.5 KB） | 有实质设计：`SourcingSettings` 默认 `sourcing_provider=disabled`（离线 seed）；适配器 `serper/tavily/searxng/generic`；`HttpSearchConnector` docstring 明确「只访问配置的搜索端点，从不直接抓淘宝/京东/品牌页」；搜索命中 → `candidate_from_search_hit` 生成低置信候选（上限 0.5，未核实）；`ModelingRequestStore` 提供建模请求排队；API key 在错误文本中脱敏。方向正确 |
| 08:57:16 | `docs/assets/real-product-asset-spec.md`（34 KB，§1–§14） | 补上真实商品规范：原则、来源/授权状态、字段、坐标/pivot、转换流程、校验预算、CLI、清单结构、workbench 绑定、与 CC0 占位关系、可选主沙发候选仅文档结论（未下载未接入）、用户需提供什么 |
| 08:57:29 | `src/residential_design/data/brand_catalog.json`（21 条） | `snapshot_date=2026-12-22`；全部 `authorization_status=public_reference_only`、`provenance=public_search_snapshot`；15 条 `not_modeled`、6 条 `reference_3d_model_page`（均为酷家乐页面，只登记为参考，不抓取模型文件）；`image_urls=[]`、`vendor_gltf_url/glb_url` 未提供。诚实，但见下方批评 |
| 08:57:52 | `src/residential_design/plugins/builtin/brand_sourcing.py`（12.7 KB） | 新插件 `id="brand-sourcing"`、`Capability.BRAND_SOURCING`、`provider_required=False`、`license="Project-Internal-1.0"`；可选 `DESIGN_SOURCING_PROVIDER=mock|http` |
| 08:57:55–08:58:01 | `tests/test_real_product_pipeline.py`（57 KB） | 已落盘未运行；从体量看覆盖导入器契约，需 QA 实跑确认是否只是静态/单元级 |
| 08:58:02 | `src/residential_design/api.py` | 新增 `GET /v1/sourcing/catalog`、`POST /v1/sourcing/search`、建模请求创建/列表路由；`config.py` 主 Settings 未加 sourcing 字段（由 `SourcingSettings` 自行读 `DESIGN_` 环境变量）；`workbench.js`/`app.js` 无 sourcing 引用，尚无 UI 消费 |
| 08:58:14 | `scripts/audit_clipping.py`（97.5 KB） | 离线纯几何审计器，可自建 90/128/160 m² 代表户型或读已存 preview JSON；输出每条含 room/objects/type/penetration_mm/overlap_area_mm2/severity/owner/suggestion，并可渲染 Markdown。见下方批评 |

**对 sourcing / brand_catalog 的批评**：
- 仍缺 `docs/sourcing/brand-sourcing.md` 与 `tests/test_brand_sourcing.py`；真实 HTTP 连接器未实测；`ModelingRequestStore` 只排队请求，**没有任何实际建模执行/供应商适配/结果回收**；无 UI 入口，客户说品牌后仍不会自动出现在方案里。⑤ 只能算「后端骨架」。
- **淘宝/京东覆盖极薄**：21 条中 `taobao` 仅 1 条、`jd` 仅 1 条，其余为品牌商城/官网 12 条、酷家乐 6 条、太平洋家居 1 条；且淘宝那条是 `taobao.com/list/item/...` 列表形态 URL、京东是移动端 item URL，均未验证存活。离「去淘宝/京东搜索在售商品」的用户原意差距很大。
- **价格与链接可核验性弱**：`ProductCandidate` 有 `retrieved_at/confidence/authorization_status/provenance/asset_status`，但无 `price_type`（标价/促销/到手/内购）、`stock_status`、`evidence_hash`；seed 的 `retrieved_at` 只有日期；`confidence` 0.55–0.92 为人工给定，无证据哈希支撑。抽检 `seed_yeswood_h314r01`：`source_url=https://mall.yeswood.com/item/H314R01` 呈规则拼接形态，`notes` 写「内购价 ¥1045」——内购价不是公开标价，不应以 `price_cny=1045` 对外展示为参考售价；品牌自营商城域名/链接模式是否真实存在，离线无法验证，需连接器/人工逐条核验并降置信。
- 酷家乐 6 条是第三方模型库页面，模型权利归平台/设计师/品牌，不等于可下载或可商用的授权资产；清单已标 `reference_3d_model_page`，但 UI/智能体不得把它说成「已找到可用 3D 模型」。
- `HttpSearchConnector` 只校验 scheme/host 与无内嵌凭据，未见复用 `plugins.net.validate_public_http_url` 的私网拦截；虽为运营者自配端点，仍建议加 SSRF 守卫与出站白名单。搜索摘要中的 `vendor_gltf_url/glb_url` 不可信，不得直接导入，必须经用户确认来源与授权。

**对 audit_clipping.py 的批评**：
- 覆盖比预期好：墙-墙/墙-洞口；落地家具（含程序化挑出件：餐椅、台面外挑、WC 水箱盖、沙发/床搭毯）对裁剪后墙实体与门洞净空；家具有向多边形+竖向区间；壁挂电视/空调对墙/洞口/窗帘/落地家具；吊顶分区对墙与彼此；灯具（筒灯/吊灯 GLB 包络）对顶/墙/下方家具；软装（地毯、边几+多肉、亚麻窗帘）按 workbench 规则推导；设计性重叠（地毯在家具下、花盆在边几上、电视挂板、筒灯压边）进白名单而非违规。每条带 owner 区分 `preview` 与 `workbench.js`/`blender_worker.py`。
- 局限：**纯 2D 有向多边形 + z 区间门控**，无 trimesh/BVH/三角求交（grep 计数均为 0），无 GLTF 网格解析；真实商品模型只按 preview/catalog 包络与手写 Part 规则，发现不了网格自身超出声明盒、曲面互穿、软包/叶片等细节穿模；无门扇/抽屉/柜门开启扫掠；窗帘/边几/多肉由审计器重新推导 workbench 规则，渲染端改动后会漏报；白名单硬编码在脚本内（27 处），缺外部数据文件、owner、`expires_at` 与最大允许穿透量。报告 `docs/qa/clipping-audit-v0.4.0.md` 与 `tests/test_clipping_audit.py` 仍未落盘，脚本未运行，不能引用为「0 穿模」证据。

**补记后的评级修正**：① 红 → 黄（偏红）；⑤ 红 → 黄（偏红）；②维持黄（偏红）；其余不变。**总体仍为黄（偏红）：未通过验收，可继续迭代。**

*本报告仅写 `docs/product/cross-vendor-review-v0.4.0.md`，未修改其他文件，未运行重负载，未提交 git。*
