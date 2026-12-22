# 真实商品资产规范（Real Product Asset Spec）v0.4.0

> 适用范围：Residential Design v0.4.0 · `src/residential_design/data/real_product_library.json` · `scripts/import_real_asset.py` · `src/residential_design/web/assets/real_products/`
>
> 状态：正式规范（v1.2，新增 `cc_by_model` / `cc_by` 开放许可真实商品模型与需求覆盖同步）。当前仓库为 `user_assets_registered`：已批准 1 个 CC-BY-4.0 真实商品模型 `wayfair_mercer41_frankie_velvet_sofa`（Wayfair Mercer41 Frankie 沙发床，绑定 `sofa_3seat_modern`，`requirements.sofa_main=supplied`）；另有 7 个 Poly Haven CC0 占位引用。**仍没有任何淘宝/天猫商品数据**，其余 13 项需求待授权素材。

---

## 1. 目的与范围

用户要求：房屋里的家具、硬装、软装应当是**淘宝/天猫上真实在售的商品**转成 3D 资产后放进房屋，地板来自地板公司样本库，整体具有“相机高斯建模 → Blender”的真实感。仓库原有的 7 个 Poly Haven CC0 1k glTF（单椅、茶几、边柜、边几、吊灯、多肉盆栽）与程序化沙发/床/餐桌只是**写实占位**，不能冒充淘宝商品，也不得被标记为 approved 真实商品。

本管线交付“**真实商品资产入库能力**”，而不是伪造商品数据：

- 用户把自己有权使用的商品模型（商家提供的 GLB/glTF、自购商品的摄影测量/3D 扫描成果、自行建模的复刻模型等）连同元数据与**授权材料**交给导入器；
- 导入器离线解析模型文件，实测三角面、包围盒、贴图、材质槽、SHA-256，按本规范校验后复制到资产目录并登记到 `real_product_library.json`；
- 只有通过人工审核（`--approve`）且授权材料完整、许可范围允许、未过期、未撤回的条目，`render_gate.eligible` 才为 `true`，才允许进入工作台渲染；
- `workbench.js` 的 `MODEL_LIBRARY` 绑定由 lead 合入；`real-products-gate.js` 与 `blender_worker.py` 都消费清单中的 `web_url`、`dimensions_mm`、`workbench_hint`、`bind_catalog_ids` / `bind_categories` 与渲染门禁字段。

**当前版本不包含任何真实淘宝/天猫商品模型、SKU、链接、价格或授权凭证。** 已入库的 `wayfair_mercer41_frankie_velvet_sofa` 是 Wayfair 商品模型的 CC-BY-4.0 衍生版本，`is_taobao=false`，不得冒充淘宝/天猫来源。

---

## 2. 基本原则（硬规则）

1. **版权归商家**：淘宝/天猫店铺的商品图、详情页素材、商家提供的 3D 模型与摄影测量成果，版权归商家或权利人所有。**只有用户主动提供、并在元数据中确认有权使用的模型才可入库**（`authorization_status = user_supplied_authorized`）。
2. **授权不能只靠自声明**：所有入库资产必须提供 `authorization_evidence`（授权书/聊天记录/购买凭证的文件路径与 SHA-256，或说明）、`license_scope`（`allowed_commercial_use` / `allowed_derivative` / `allowed_redistribution` / `territory` / `expires_at`）、`authorized_by`。`approved` 还必须有 `reviewed_by` 与 `reviewed_at`。缺任一项：`--approve` 拒绝批准并把条目降级为 `pending`；已 approved 的条目在复核/刷新时被发现缺项也会被降级为 `pending`，`render_gate.eligible = false`。
3. **不自动抓取**：本管线不联网、不访问、不自动抓取淘宝/天猫或任何电商站点，不下载商品图、模型或详情页素材。`scripts/import_real_asset.py` 只依赖标准库（可选 Pillow），源码中没有任何网络请求代码。
4. **不得伪造**：不得伪造店铺名、商品标题、SKU、商品链接、价格、授权状态、授权证据、许可范围、到期日、采集日期或实测数据。技术字段（三角面、包围盒、贴图、哈希）一律由模型文件实测得出；描述字段缺失时，清单中只能保留 `pending_user_supplied` / `placeholder_scan`，不得编造具体商品。
5. **未提供时的唯一合法状态**：`requirements[]` 中各项为 `status: "pending_user_supplied"`；`assets` 为空；`cc0_placeholders` 中的 7 个 CC0 模型明确标记 `source_type: "cc0_scan"`、`role: "placeholder_scan"`、`is_taobao: false`、`is_real_product: false`。占位引用不是 `assets` 条目，**永远不能被 `--approve` 或渲染为 approved 真实商品**。
6. **实测优先**：`triangle_count`、`bbox`、`measured_dimensions_mm`、`texture_resolution`、`material_slots`、`sha256` 等以导入器实测为准；用户声明的 `dimensions_mm` 只用于一致性核对。
7. **可追溯与可撤回**：每个入库资产记录主文件 SHA-256、包内每个文件的 SHA-256/字节数、包摘要 `package_sha256`、导入器版本与导入时间。`--revoke <asset_id> --reason <...>` 把 `status` / `review_status` / `authorization_status` 置为 `revoked`，写入 `revocation` 审计记录（撤回人、时间、原因），保留原审核人与授权材料，`render_gate.eligible = false`，**撤回后不得进入 approved 渲染**。
8. **已审核不可覆盖**：`review_status: "approved"` 的条目，导入器在任何情况下（包括 `--force`）都拒绝覆盖；修订请使用新的 `asset_id`（如 `_v2`）。被撤回（`revoked`）或过期（`expired`）的条目不是 approved，可在提供新的授权材料后经 `--force` 重新导入并重新走 `--approve`。
9. **商品图片同样标注版权**：商品缩略图/详情图（`product_images`）版权归原权利人所有。每张图片必须标注 `copyright` 与 `license_scope`（至少 `allowed_commercial_use: true`），随资产复制到 `product_images/` 并记录 SHA-256；未提供时 `product_images` 为空数组，导入器不抓取任何商品图。

---

## 3. 来源、授权与审核状态

### 3.1 `source_type`

| 取值 | 含义 | 允许的 `authorization_status` | 说明 |
| --- | --- | --- | --- |
| `taobao_real_product` | 用户提供的淘宝/天猫在售真实商品模型（商家 GLB、商家委托建模、店铺随货模型等） | 仅 `user_supplied_authorized`（撤回后为 `revoked`） | 必须提供 `platform`、`shop_name`、`product_title`、`sku_code`、`product_url`、`license` 与完整授权材料包；`price_cny` 可选 |
| `measured_scan` | 用户对自有实物做的实测扫描/摄影测量 | 仅 `user_supplied_authorized`（撤回后为 `revoked`） | `platform` 默认 `self_captured`；商品字段可选；授权材料包同样必填 |
| `photogrammetry` | 用户提供的摄影测量成果（多视角照片 → 网格） | 仅 `user_supplied_authorized`（撤回后为 `revoked`） | 同上 |
| `cc0_scan` | CC0 公有领域扫描（如 Poly Haven、Khronos CC0 资产，非占位） | 仅 `cc0`（撤回后为 `revoked`） | `license` 必须明确写出 CC0；`is_taobao=false`；`license_scope` 三项用途必须全为 `true`；仍需 `authorization_evidence` 与 `authorized_by` |
| `cc_by_model` | CC-BY-4.0 许可的真实商品模型（如 Khronos `GlamVelvetSofa` 对应 Wayfair 在售商品） | 仅 `cc_by`（撤回后为 `revoked`） | `license` 必须明确写出 CC-BY / Creative Commons Attribution；`is_taobao=false`；必须提供真实 `platform`、`shop_name`、`product_title`、`sku_code`、`product_url`；`license_scope` 三项用途全为 `true`；保留署名、许可全文与来源哈希；不得标记为淘宝/天猫 |
| `procedural` | 程序化几何（`workbench.js` 内生成） | — | 仅用于 schema 枚举完整性；**导入器拒绝** procedural 进入真实商品库 |

### 3.2 `authorization_status`

| 取值 | 含义 | 能否入库 / 渲染 |
| --- | --- | --- |
| `user_supplied_authorized` | 用户主动提供并声明有权使用，且已提交授权材料包 | 可入库为 `auto_validated`；经 `--approve` 后 `approved` 且 `render_gate.eligible=true` 才可渲染 |
| `pending` | 授权待确认 | 不可入库；自动模式只生成草稿模板 |
| `unknown` | 来源/授权不明 | 不可入库 |
| `cc0` | 公有领域（仅 `cc0_scan`） | 可入库，但不得标记为淘宝来源；审核后同样受 `render_gate` 约束 |
| `cc_by` | CC-BY-4.0 开放许可（仅 `cc_by_model`） | 可入库，必须保留署名与许可说明，不得标记为淘宝来源；审核后同样受 `render_gate` 约束 |
| `revoked` | 已撤回（`--revoke`） | 保留在清单中供审计；`review_status=revoked`、`status=revoked`、`render_gate.eligible=false`，不得渲染，不得再次 `--approve` |

### 3.3 审核状态 `review_status`（条目 `status` 与其同步）

| 状态 | 含义 | `render_gate.eligible` |
| --- | --- | --- |
| `auto_validated` | 导入时自动校验通过（含授权材料包完整性、文件哈希、几何、尺寸、pivot） | `false`（未人工审核） |
| `pending` | 授权材料不完整/许可范围不足被降级，或待补全待复核 | `false` |
| `approved` | 人工审核通过，且授权材料完整、许可范围允许、未过期、未撤回 | `true` |
| `expired` | `license_scope.expires_at` 已到期（`--refresh-status` 或 `--approve` 时降级） | `false` |
| `revoked` | `--revoke` 撤回授权，保留审计记录 | `false` |

`render_gate` 是导入器计算并写入每个条目的门禁对象：`{"eligible": bool, "state": "approved|unapproved|pending|expired|revoked", "reasons": [...]}`。**只有 `status == "approved"` 且 `render_gate.eligible == true` 且 `authorization_status != "revoked"` 且许可未过期的条目才允许进入工作台渲染**；其余一律回退程序化几何。`--validate-only` 会校验 `render_gate` 与当前状态是否一致。

---

## 4. 元数据字段规范

元数据是一个 JSON 对象，可通过 `--meta <file.json | 内联 JSON>` 提供，或在自动模式下放在模型同目录的 `<模型文件名>.meta.json`，或内嵌在 glTF 的 `asset.extras.residential_design` 中。优先级（低 → 高）：CLI `--meta` 默认值 < `asset.extras.residential_design` < sidecar `<stem>.meta.json`（显式模式以 CLI `--meta` 为准，extras 仅补缺）。`authorization_evidence[].path` 与 `product_images[].file` 的相对路径按 sidecar / `--meta` 文件所在目录解析（内联 JSON 按模型目录解析）。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `asset_id` | string | 是（自动模式可由文件名派生 `user_<slug>`） | 3–64 位小写字母/数字/下划线，字母开头，如 `taobao_sofa_cloud_01`；作为资产目录名与清单键，禁止路径分隔符 |
| `source_type` | enum | 是 | `taobao_real_product` / `measured_scan` / `photogrammetry` / `cc0_scan` / `cc_by_model` / `procedural`（导入器拒绝 procedural）；自动模式不猜测来源 |
| `platform` | string | 淘宝/天猫与 CC-BY 真实商品必填；其他可选 | 淘宝商品仅接受 `taobao` 或 `tmall`（兼容“淘宝/天猫”中文别名）；`cc_by_model` 填真实销售/来源平台（不得填 taobao/tmall）；其他来源默认 `self_captured` / `other_cc0` |
| `shop_name` | string | 淘宝/天猫与 CC-BY 真实商品必填 | 店铺/品牌名，必须来自真实信息，不得编造 |
| `product_title` | string | 淘宝/天猫与 CC-BY 真实商品必填 | 商品标题，与真实商品页一致 |
| `sku_code` | string | 淘宝/天猫与 CC-BY 真实商品必填 | 商家 SKU 编码/规格标识（颜色、尺寸、型号组合），不得编造 |
| `product_url` | string | 淘宝/天猫与 CC-BY 真实商品必填；其他可选 | 淘宝/天猫商品链接（`item.taobao.com`、`detail.tmall.com`、`world.taobao.com`、`m.tb.cn` 等 taobao.com / tmall.com / tmall.hk / tb.cn 域名），必须是 http(s)；CC-BY 真实商品填真实商品页 http(s) 链接；其他来源若填写必须是合法 http(s) 链接。导入器不访问该链接 |
| `price_cny` | number \| null | 可选 | 人民币价格，非负数；仅记录用户提供值；非淘宝来源统一为 `null` |
| `authorization_status` | enum | 是 | `user_supplied_authorized` / `pending` / `unknown` / `cc0` / `cc_by`（清单中撤回后为 `revoked`），规则见 §3.2；自动模式不会代替用户确认授权 |
| `authorization_note` | string \| null | 可选 | 授权背景补充说明 |
| `authorization_evidence` | array（字符串或对象） | **是** | 授权证据列表，至少一条。字符串=文字说明；对象可含 `path`（授权书/聊天记录导出/购买凭证文件路径；相对元数据目录或绝对路径）、`sha256`（64 位十六进制，可选；文件存在时导入器会重算并比对，不符即拒绝；文件不在本机时必须提供 `sha256` 作为离线归档指纹，记录 `file_available=false`）、`description`、`reference`（凭证编号/邮件编号等）。规范化后每项为 `{"type":"file"|"text","description","path","sha256","bytes","reference","file_available"}`。**证据文件不会被复制进 web 静态目录**，避免授权书被公开到 `/assets` |
| `license_scope` | object | **是** | 许可范围：`allowed_commercial_use`、`allowed_derivative`、`allowed_redistribution` 三个布尔开关（必须显式 true/false；也接受别名写法 `allowed: ["commercial_use","derivative",...]`，规范化后仍输出三个布尔键）、`territory`（非空字符串，如 `CN` / `mainland_china` / `worldwide`）、`expires_at`（`YYYY-MM-DD` 或 `null` 表示永久）。**入库/审核要求**：用户提供资产至少 `allowed_commercial_use=true` 且 `allowed_derivative=true`（渲染、缩放、组合属于商业使用与衍生使用）；`cc0_scan` 与 `cc_by_model` 三项全为 `true`；`expires_at < 当天` 视为过期，导入即拒绝，已入库条目降级 `expired`。`redistribution` 仅在随产品分发模型文件时需要 |
| `authorized_by` | string | **是** | 授权人/权利人（商家、店长、权利人姓名、CC0 来源作者或 CC-BY 版权方/作者），非空 |
| `authorized_at` | string \| null | 可选 | 授权日期 `YYYY-MM-DD` |
| `product_images` | array | 可选（默认 `[]`） | 商品缩略图/图片标注列表。每项：`{"file": "images/thumb.jpg", "role": "thumbnail|gallery|reference", "copyright": "© 2026 权利人名称", "credit": "可选署名", "license_scope": {allowed_* / territory / expires_at}}`。`file` 为元数据目录内相对路径（png/jpg/jpeg/webp/avif，单张 ≤ `max_texture_bytes`）；`copyright` 必填；图片 `license_scope` 至少 `allowed_commercial_use=true`、`territory` 非空、未过期。规范化条目中每项记录 `path`（`product_images/<相对路径>`）、`role`、`copyright`、`credit`、`license_scope`、`mime_type`、`bytes`、`sha256`、`width`、`height`，并作为 `files[]` 中 `kind: "image"` 的文件复制进资产目录、计入 `package_bytes`。未提供时为空数组，导入器不抓取任何商品图 |
| `capture_date` | string | 是（自动模式缺失时按入库日期记录并告警） | 商品实拍/模型获取日期，`YYYY-MM-DD`，必须为有效日期 |
| `conversion_method` | enum | 是 | `vendor_glb`（商家直接提供 GLB/glTF）/ `photogrammetry`（摄影测量重建）/ `3d_scan`（扫描仪/结构光/激光实测）/ `manual_model`（人工按实物建模） |
| `unit` | string | 是（自动模式默认 `mm`） | 入库统一为 `mm`（可写 `mm`/`millimeter`/`毫米`，规范化后为 `mm`）；其他单位必须先换算 |
| `up_axis` | enum | 是（自动模式默认 `+Y`） | 入库要求 `+Y`（glTF 规范）；`+Z` 等 Z-up 模型须先旋转归一 |
| `front_axis` | enum | 是（自动模式默认 `-Z` 并告警） | 模型“正面”朝向：`+Z` / `-Z` / `+X` / `-X`；工作台约定正面为本地 `-Z`、宽度沿 `+X`，导入器据此给出 `workbench_hint.rotation_offset_deg`（`-Z`→0，`+Z`→180，`+X`→90，`-X`→-90） |
| `dimensions_mm` | object 或 `[W,D,H]` | 是（自动模式缺失时用实测值） | 商品标称/实测尺寸（宽 W × 深 D × 高 H，单位 mm，正数）；`{"width":2800,"depth":1000,"height":820}` 或 `[2800,1000,820]`。与实测包围盒偏差超过 `max(50 mm, 声明值×15%)` 即拒绝 |
| `pivot` | string 或 object | 是（自动模式默认 `authored` 并告警） | 原点约定：`{"mode":"bottom_center","x_mm":0,"y_mm":0,"z_mm":0}`；`mode` ∈ `bottom_center`（包围盒底面中心在原点、落地）/ `center`（包围盒几何中心在原点）/ `authored`（保留源模型原点，由绑定设置 `y_offset_m`）。`declared_mm` 记录声明值 |
| `bbox` | object（**实测输出**） | 导入器生成，元数据不提供 | `{"min_mm":[x,y,z],"max_mm":[x,y,z],"size_mm":[x,y,z],"space":"default scene world space (+Y up); glTF meters × 1000 = mm"}`；按默认场景节点世界变换（含矩阵/TRS/四元数）汇总全部网格实例 |
| `lod_levels` | array（**部分实测**） | 可选，默认仅 LOD0 | 主输入文件即 LOD0；额外 LOD 用 `[{"level":1,"file":"sofa_lod1.glb","label":"LOD1"}]` 声明，文件必须位于主模型同目录内，导入器逐个解析并实测 `triangles`/`bytes`/`sha256`。也接受字符串标签数组 |
| `triangle_count` | integer（**实测输出**） | 导入器生成 | 默认场景按节点实例累加的三角面数（TRIANGLES `count//3`；TRIANGLE_STRIP/FAN 为 `max(count-2,0)`）；另记录 `unique_mesh_triangles`、`mesh_count`、`node_instances` |
| `texture_resolution` | `[w,h]` \| null（**实测输出**） | 导入器生成 | 全部模型贴图中最大宽高 `[max_w, max_h]`；`texture_resolutions` 为去重后的分辨率列表；Pillow 无法解析的贴图只告警不计入。元数据中声明的值不会覆盖实测值。商品图片分辨率另记录在 `product_images[]` |
| `material_slots` | array（**实测输出**） | 导入器生成 | 来自 glTF `materials`：`{"index","name","double_sided","alpha_mode","extensions","textures":{槽位: texture索引}}`；递归收集所有以 `Texture` 结尾的引用（含 sheen/specular/clearcoat 等扩展槽位） |
| `license` | string | 是 | 许可/授权范围文字说明，非空；淘宝商品示例：“商家书面授权，仅限本项目使用”；`cc0_scan` 必须包含 `CC0`；`cc_by_model` 必须包含 `CC-BY` 或 `Creative Commons Attribution`，并保留署名与衍生变更说明。结构化范围以 `license_scope` 为准 |
| `notes` | string | 可选（默认空串） | 备注：面料/颜色/批次、LOD 说明、外观 QC 记录等；不得写虚假信息 |

导入器额外写入的实测/审计字段：`schema`、`is_taobao`、`authorization_note`、`authorized_at`、`product_images`、`measured_dimensions_mm`、`dimension_delta_mm`、`dimensions_source`（`declared` | `measured`）、`pivot_check`、`bbox`、`unique_mesh_triangles`、`texture_resolutions`、`textures[]`（每张模型贴图的 `index/name/kind(external|embedded|data_uri)/path/mime_type/bytes/sha256/width/height/used_by`）、`status`、`review_status`、`reviewed_by` / `reviewed_at`（`--approve` 写入）、`render_gate`、`pending_reason` / `status_reason`（降级时）、`revocation`（撤回审计：`revoked_at` / `revoked_by` / `reason`）、`format`、`entry`、`web_url`、`source_filename`、`sha256`、`bytes`、`package_sha256`、`package_bytes`、`file_count`、`files[]`（`path/kind(model|buffer|texture|image)/lod_level/bytes/sha256`）、`mesh_count`、`node_instances`、`primitive_count`、`extensions_used`、`extensions_required`、`generator`、`workbench_hint`、`warnings`、`importer_version`、`imported_at`。

### 4.1 元数据示例（模板，尖括号与中文说明需替换为真实信息）

```json
{
  "asset_id": "taobao_sofa_example_01",
  "source_type": "taobao_real_product",
  "platform": "taobao",
  "shop_name": "<店铺名称>",
  "product_title": "<商品标题>",
  "sku_code": "<商家 SKU 编码/规格>",
  "product_url": "https://item.taobao.com/item.htm?id=<商品ID>",
  "price_cny": 0,
  "authorization_status": "user_supplied_authorized",
  "authorization_note": "<授权背景补充>",
  "authorization_evidence": [
    {"path": "evidence/authorization_letter.pdf", "description": "<商家盖章授权书>", "sha256": "<可选：64 位十六进制，文件存在时导入器会重算比对>"},
    {"reference": "<店铺聊天记录/购买订单号等凭证线索>"}
  ],
  "license_scope": {
    "allowed_commercial_use": true,
    "allowed_derivative": true,
    "allowed_redistribution": false,
    "territory": "CN",
    "expires_at": "2027-12-31"
  },
  "authorized_by": "<授权人/权利人名称>",
  "authorized_at": "2026-12-20",
  "product_images": [
    {
      "file": "images/thumb.jpg",
      "role": "thumbnail",
      "copyright": "© 2026 <图片权利人>",
      "credit": "<可选署名>",
      "license_scope": {"allowed_commercial_use": true, "allowed_derivative": true, "allowed_redistribution": false, "territory": "CN", "expires_at": null}
    }
  ],
  "capture_date": "2026-12-20",
  "conversion_method": "vendor_glb",
  "unit": "mm",
  "up_axis": "+Y",
  "front_axis": "-Z",
  "dimensions_mm": {"width": 2800, "depth": 1000, "height": 820},
  "pivot": {"mode": "bottom_center", "x_mm": 0, "y_mm": 0, "z_mm": 0},
  "lod_levels": [{"level": 1, "file": "sofa_lod1.glb"}],
  "license": "<授权范围文字说明，如：商家书面授权仅限本项目使用>",
  "notes": "<备注>"
}
```

> 上例中 `<...>` 均为占位符，**不是真实店铺、SKU、链接、价格、授权凭证或图片**；`price_cny: 0` 也只是占位，实际请填用户提供的数值或删除该键。

---

## 5. 坐标、单位与 pivot 约定

- **单位**：glTF 缓冲按规范以米存储；导入器读取 POSITION 后 ×1000 换算为毫米写入清单。`dimensions_mm` 一律毫米。把毫米数直接写进 glTF 顶点（导致宽 2800 m）会被 `max_axis_mm = 6000 mm` 拒绝；小于 `min_axis_mm = 1 mm` 也会被拒绝。
- **轴**：`+Y` 朝上，`width = X`、`height = Y`、`depth = Z`。`measured_dimensions_mm = {width: size_x, depth: size_z, height: size_y}`。
- **朝向**：`front_axis` 声明模型正面；`workbench_hint.rotation_offset_deg` 给出对齐工作台“正面 = 本地 -Z”的 Y 轴旋转角。
- **pivot 校验**（实测包围盒，容差 `pivot_ground_tolerance_mm = 25 mm`、`pivot_center_tolerance_mm = 50 mm`）：
  - `bottom_center`：要求 `|min_y| ≤ 25 mm` 且 `|center_x| ≤ 50 mm`、`|center_z| ≤ 50 mm`，否则拒绝并提示先把原点移到包围盒底面中心并落地；
  - `center`：要求三轴包围盒中心均在原点 50 mm 内；
  - `authored`：不强制，但 `pivot_check` 记录 `min_y_mm/center_*`，未落地时 `warnings` 告警且 `workbench_hint.anchor = "authored"`，绑定需设置 `y_offset_m`。
- **包围盒算法**：从默认场景根节点递归（防环、实例上限 100000），对每个节点组合 `matrix` 或 TRS（T·R·S，四元数归一化），把每个网格各 primitive 的 POSITION 包围盒 8 个角点变换到世界空间取并集。POSITION 优先直接读取 FLOAT VEC3 缓冲（含 `byteStride`），量化/稀疏/非浮点回退到 `accessor.min/max`。**不接受**：无网格、无三角面、默认场景为空、任一轴尺寸为 0（零厚度单面片，例如未加厚的地毯）、含 NaN/Inf。
- **额外 LOD**：每个 LOD 文件同样解析；`lod_levels[0]` 必须描述主模型（`level=0`、`file=主文件名`、`triangles=triangle_count`）。三角面预算只对 LOD0 强制。

---

## 6. 转换流程（商品实拍/扫描 → 工作台）

```
商品实拍 / 扫描 / 商家模型
        │
        ▼
[1] 采集：多视角实拍 / 3D 扫描 / 商家导出 GLB / 人工建模
        │
        ▼
[2] 重建：摄影测量（SfM/MVS）或 3DGS（高斯泼溅）或手工建模
        │
        ▼
[3] 转网格：glTF / GLB（未压缩，2.0；+Y up，单位米）
        │
        ▼
[4] 尺寸归一：按实物标称尺寸缩放，写入 dimensions_mm
        │
        ▼
[5] pivot 落地：原点移到包围盒底面中心（bottom_center）
        │
        ▼
[6] LOD：减面生成 LOD1/LOD2，控制 LOD0 三角面与贴图预算
        │
        ▼
[7] 导入脚本校验：scripts/import_real_asset.py（实测三角面/包围盒/贴图/哈希 + 元数据 + 授权材料包）
        │
        ▼
[8] 入库：复制到 web/assets/real_products/<asset_id>/，登记 real_product_library.json（auto_validated，render_gate.eligible=false）
        │
        ▼
[9] 人工审核：核对授权证据/许可范围/有效期与外观 → --approve 写入 reviewed_by/reviewed_at → approved 且 render_gate.eligible=true
        │
        ▼
[10] workbench 绑定：仅绑定 render_gate.eligible=true 的条目，按 web_url / dimensions_mm / rotation_offset_deg 绑定，失败回退程序化
```

### 6.1 采集与重建要点

- **实拍**：均匀柔光、避免镜面高光；围绕物体 360°、多高度、相邻视角重叠 ≥ 70%；记录真实尺寸（卷尺/标定板）；地面与背景尽量无纹理干扰。商品图本身版权归商家，**不得**把商家详情页图片当作自有素材抓取；只有用户自拍或已获授权的照片才可用于摄影测量。
- **摄影测量**：SfM/MVS 生成稠密点云 → 网格化 → 减面 → 烘焙漫反射/法线/粗糙度贴图 → 导出 glTF/GLB（+Y up，单位米）。
- **3DGS（相机高斯建模）**：3DGS 产出的是高斯泼溅（`.ply`/`.splat`），**不是三角网格**，不能直接作为 glTF 给当前 workbench 加载。可选路径：
  1. 作为 Blender 写实预览/参考层：3DGS 渲染图或导入 Blender 的泼溅插件用于对光、对材质，最终交付仍是 glTF 网格；
  2. 把 3DGS 训练出的点云/深度约束转为网格（如 2DGS/SuGaR 类方法或常规 MVS 网格），再走 [3]–[7] 入库；
  3. 在仓库中**不得**伪造 splat 资产或声称已接入真实 3DGS 数据；无真实 splat 时只写规范与适配说明（与 realism 任务一致）。
- **硬装/定制柜体**：可按单件门板/柜体建模导出；柜体内部空腔可省略以省面数，但外轮廓尺寸必须与实物一致。

### 6.2 导出 glTF/GLB 要求

- glTF 2.0，`.glb`（推荐，自包含）或 `.gltf` + 本地 `.bin` + 贴图（相对路径，随模型一起提供）。
- 顶点属性至少含 `POSITION`；三角面 primitive `mode=4`（默认）。索引数量必须为 3 的倍数。
- 贴图建议 PNG/JPEG/WebP；单张 ≤ 24 MiB，数量 ≤ 32；`baseColor` 使用 sRGB，法线/ORM 使用线性空间（glTF 规范）。
- **不支持作为必需扩展**：`KHR_draco_mesh_compression`、`EXT_meshopt_compression`、`KHR_texture_basisu`（workbench 仅内置 `GLTFLoader` + `BufferGeometryUtils`，没有 Draco/Meshopt/KTX2 解码器）。请导出未压缩 glTF/GLB。`KHR_texture_transform`、`KHR_materials_sheen/specular/clearcoat` 等由 three r179 的 GLTFLoader 原生支持。
- **禁止**外部 http(s) URI、绝对路径、`../` 越界路径、缺文件；所有资源必须与模型一起本地提供。`data:` URI 内嵌缓冲/贴图可用。
- **贴图/法线 QC**：导入器校验文件存在、大小、SHA-256、像素尺寸（Pillow）；法线贴图方向（OpenGL +Y）、是否缺失、材质槽命名由人工在审核阶段目检（见 §9.1 检查表）。

### 6.3 真实资产入库的工程字段：尺寸标定 / LOD / 碰撞代理

真实商品要能放进住宅平面并参与净空审计，仅有“外观 GLB”不够。当前导入器已强制/记录的部分与建议后续纳入 schema 的扩展字段如下：

| 工程项 | 当前状态（v0.4.0 导入器） | 字段 / 建议 |
| --- | --- | --- |
| 尺寸标定 | 已校验：`dimensions_mm`（声明）vs `measured_dimensions_mm`（实测），偏差超过 `max(50 mm, 15%)` 拒绝；`dimension_delta_mm`、`dimensions_source`、`pivot_check` 记录在案 | 建议元数据增加 `calibration`（暂为建议字段，导入器尚未强制）：`{"method": "vendor_spec|manual_measure|scale_bar|structured_light|scanner", "reference_dimension_mm": 2800, "tolerance_mm": 10, "calibrated_at": "YYYY-MM-DD", "calibrated_by": "..."}`。仅有商品页标称尺寸时应标 `vendor_spec` 并在审核时注明公差；用卷尺/标定板实测应记录实测基准与公差 |
| LOD | **已实现**：`lod_levels[]`（LOD0 为主输入；额外 LOD 文件逐个解析、实测三角面/哈希、随包复制、计入 `package_bytes`）；LOD0 ≤ 500,000 面（>150,000 告警） | 建议提供 LOD1/LOD2（约 LOD0 的 50% / 15% 面数）；可在 `notes` 或后续 `lod_levels[].switch_distance_m` 记录切换距离；LOD 文件必须位于主模型同目录，不得含 Draco/Meshopt 压缩 |
| 碰撞代理 | **尚未生成/校验**（建议后续 schema 扩展）。当前 workbench/净空审计使用包围盒尺寸与摆放规则；导入器提供 `bbox`、`pivot_check`、`dimensions_mm` 作为代理参考 | 建议元数据增加 `collision_proxy`（暂为建议字段）：`{"type": "box|convex_hull|mesh", "file": "collision/sofa_hull.glb", "triangles": 64, "margin_mm": 10, "generated_from": "visual_mesh"}`。代理网格应显著低于渲染 LOD（例如 ≤ 500 面）、不含贴图、与 `dimensions_mm` 同坐标系、pivot 一致；软装（沙发、床、窗帘）可用简化盒/凸包，椅子、桌腿等需要更细的凸包以避免净空误报。代理文件若提供，应随资产复制并登记 SHA-256（与 `product_images`/`lod_levels` 同一审计方式） |

> 说明：`calibration` 与 `collision_proxy` 目前仅在本规范中定义，导入器 v0.4.0 **不会**因缺失它们而拒绝，也尚未校验其文件；`lod_levels`、`dimensions_mm`、`pivot`、`bbox` 已强制校验。接入真实商品资产时建议在元数据 `notes` 中说明尺寸来源，待 schema 升级后再强制。

---

## 7. 校验规则与预算

默认上限（写入清单 `limits`，也是 `--validate-only` 的复核基线；CLI 参数只能临时收紧本次导入）：

| 项 | 默认值 | 超限行为 |
| --- | ---: | --- |
| 单个 glb/gltf 文件 `max_model_bytes` | 64 MiB（67,108,864 B） | 拒绝 |
| 资产包（主模型 + 外部缓冲 + 贴图 + 额外 LOD + 商品图片）`max_package_bytes` | 128 MiB（134,217,728 B） | 拒绝 |
| 单张贴图/商品图片 `max_texture_bytes` | 24 MiB | 拒绝 |
| 模型贴图数量 `max_images` | 32 | 拒绝 |
| LOD0 三角面 `max_triangles` | 500,000 | 拒绝 |
| 建议三角面 `warn_triangles` | 150,000 | 告警，建议补 LOD |
| 包围盒单轴最小 `min_axis_mm` | 1 mm | 拒绝（含 0 退化） |
| 包围盒单轴最大 `max_axis_mm` | 6000 mm | 拒绝 |
| `pivot_ground_tolerance_mm` / `pivot_center_tolerance_mm` | 25 mm / 50 mm | `bottom_center`/`center` 不满足即拒绝 |
| 声明尺寸容差 | `max(50 mm, 声明值 × 15%)` | 拒绝 |

导入时拒绝的情况（非穷举）：文件不存在/非 `.glb`/`.gltf`/0 字节；GLB 魔数错误、版本非 2、头声明长度与实际不符、块头截断、块长度越界、首个块非 JSON、JSON 非法；glTF 版本非 2.x；无网格、无场景、场景未引用网格、三角面为 0、索引数量非 3 的倍数、accessor/bufferView/buffer 越界、buffer 实际长度小于 `byteLength`、POSITION 含 NaN/Inf、节点层级成环、节点/网格/贴图索引越界、贴图或缓冲文件缺失、远程/绝对/越界 URI、不支持的必需扩展；包围盒任一轴为 0、过小或过大；声明尺寸与实测不一致；pivot 不符；元数据/来源/授权材料包不完整（缺 `authorization_evidence`、`license_scope` 任一键或未允许 `allowed_commercial_use`/`allowed_derivative`、缺 `authorized_by`、许可已过期、证据哈希不符）；商品图片缺 `copyright`/`license_scope`、文件缺失或越界；超出预算；与已审核条目冲突。

`--validate-only` 额外复核：条目 `status == review_status`；approved 必须有合法 `reviewed_by`/`reviewed_at` 且授权材料完整、未过期、许可范围允许；`render_gate` 必须与当前授权状态一致（过期/缺项未刷新的清单会失败并提示 `--refresh-status`）；`revoked` 条目必须有完整 `revocation` 审计记录且 `render_gate.eligible=false`；`product_images` 每张都必须有 `copyright` 与有效 `license_scope` 并在 `files` 中登记为 `kind=image`；`cc0_placeholders` 不得带 `approved` 状态、不得与 `assets` 重名。

导入成功只代表**自动校验通过**（`review_status: "auto_validated"`，`render_gate.eligible=false`），不等于版权或外观已验收。

---

## 8. CLI 用法：`scripts/import_real_asset.py`

仅标准库 + 可选 Pillow；无网络代码。默认清单 `src/residential_design/data/real_product_library.json`，默认资产目录 `src/residential_design/web/assets/real_products/`。所有模式向 stdout 输出 UTF-8 JSON，失败时 stderr 追加中文错误说明；退出码 `0` 成功 / `1` 校验或用法失败。

```powershell
# 1) 初始化清单（仅当清单不存在；已存在则拒绝覆盖）
.venv\Scripts\python.exe scripts\import_real_asset.py --init-manifest

# 2) 显式导入：单个文件或只含一个模型的目录 + 元数据（文件路径或内联 JSON）
.venv\Scripts\python.exe scripts\import_real_asset.py --input D:\products\sofa.glb --meta D:\products\sofa.meta.json --dry-run
.venv\Scripts\python.exe scripts\import_real_asset.py --input D:\products\sofa.glb --meta D:\products\sofa.meta.json

# 3) 自动模式：批量扫描目录，读取 <文件名>.meta.json（或 .json / glTF asset.extras.residential_design）
.venv\Scripts\python.exe scripts\import_real_asset.py --auto --input D:\products\incoming
#    不给 --input 时默认扫描 <library-dir>/_incoming；缺来源/授权确认/授权材料包的模型只生成草稿模板，不入库
.venv\Scripts\python.exe scripts\import_real_asset.py --auto

# 4) 复核现有清单：重算文件哈希/字节数、重新解析模型、复核授权材料包/许可范围/有效期/render_gate/商品图片/计数
.venv\Scripts\python.exe scripts\import_real_asset.py --validate-only

# 5) 人工审核：强制校验授权证据/许可范围/授权人/有效期/文件哈希后标记 approved（需 --reviewer）
.venv\Scripts\python.exe scripts\import_real_asset.py --approve taobao_sofa_cloud_01 --reviewer "设计负责人"

# 6) 刷新授权状态：按当前日期重算有效期与 render_gate；到期 approved → expired，材料缺失 → pending
.venv\Scripts\python.exe scripts\import_real_asset.py --refresh-status

# 7) 撤回授权：status/review_status/authorization_status → revoked，保留审计记录，render_gate.eligible=false
.venv\Scripts\python.exe scripts\import_real_asset.py --revoke taobao_sofa_cloud_01 --reason "商家撤回授权" --reviewer "设计负责人"
```

常用选项：`--manifest PATH`、`--library-dir PATH`、`--drafts-dir PATH`、`--force`（仅允许覆盖 `auto_validated`/`pending`/`expired`/`revoked` 等未审核同名条目；`approved` 永不被覆盖）、`--max-model-bytes`、`--max-package-bytes`、`--max-texture-bytes`、`--max-triangles`、`--max-axis-mm`。

### 8.1 行为说明

- **显式模式**（`--input` + `--meta`，不带 `--auto`）：元数据或授权材料包不合规立即失败，不写清单、不复制文件。`--input` 为目录时仅允许其中恰好一个模型；多模型请用 `--auto`。
- **自动模式**（`--auto`）：对每个 `.glb`/`.gltf`（跳过 `_`/`.` 开头的文件与目录，以及被同目录 sidecar 的 `lod_levels[].file` 引用的 LOD 文件）：
  1. 实测技术字段；
  2. 合并元数据（CLI `--meta` 默认 < `asset.extras.residential_design` < `<stem>.meta.json`）；
  3. 元数据完整且授权材料包完整（证据/许可范围/授权人/未过期）→ 正常校验入库；
  4. 缺少来源、授权未确认（`pending`/`unknown`）、缺少授权证据/许可范围/授权人或已过期 → **不入库、不复制文件**，在 `<drafts-dir>/<stem>.meta.template.json` 写草稿模板（含 `_issues` 与 `_measured` 实测值），用户补全后另存为 `<stem>.meta.json` 再运行；
  5. 模型本身非法 → 记 `rejected`，继续处理其它文件；整批 `ok=false`，退出码 1。
- **`--dry-run`**：配合 `--input/--meta/--auto` 时完整校验并输出规范化条目与 `copy_count`，但不复制文件、不写草稿、不写清单；不带任何导入参数单独运行时等价于只读复核现有清单（输出 `mode: "dry_run_validate"`，不写任何文件）。
- **`--approve <asset_id> --reviewer <name>`**：先检查不是 `cc0_placeholders`、不是 `revoked`；再检查授权材料包：`authorization_evidence` 非空且合法、`license_scope` 三项布尔键完整且 `allowed_commercial_use=true`、`allowed_derivative=true`、`territory` 非空、`expires_at` 未过期、`authorized_by` 非空；**缺任一项**：拒绝批准，把条目 `status`/`review_status` 置为 `pending`（若已过期则为 `expired`）、清空 `reviewed_by`/`reviewed_at`、写入 `pending_reason`/`status_reason`、`render_gate.eligible=false`，返回 1。全部通过后重新执行完整条目复核（哈希、三角面、包围盒、pivot、LOD、商品图片标注等），通过才写入 `reviewed_by`/`reviewed_at`、`status=approved`、`render_gate={"eligible": true, "state": "approved", "reasons": []}`。
- **`--revoke <asset_id> --reason <原因> [--reviewer <人>]`**：`--reason` 必填；`--reviewer` 可选（默认 `operator`）。把 `status`、`review_status`、`authorization_status` 置为 `revoked`，写入 `revocation = {revoked_at, revoked_by, reason}`，保留 `reviewed_by`/`reviewed_at` 与授权材料作为审计记录；`render_gate = {"eligible": false, "state": "revoked", ...}`。重复撤回幂等返回 `unchanged`；撤回后 `--approve` 一律拒绝；相同内容重导默认拒绝覆盖，`--force` 可在提供新授权材料后重新入库为 `auto_validated`，必须重新审核。占位 id 不可撤回。
- **`--refresh-status`**：按当前日期重算所有条目：已到期的 approved/auto_validated → `expired`；缺授权材料的 approved → `pending`（清空审核签署）；重写 `render_gate` 与计数；无变化时 `changed=false` 不写清单。建议在每次加载工作台前或每日任务中执行，防止许可到期后仍被渲染。
- **`--force`**：只对已存在且 `review_status != "approved"` 的同名条目生效（内容或元数据变化时更新，审核状态回到 `auto_validated`）；`approved` 条目永远拒绝覆盖，包括模型内容变化。
- **幂等**：相同模型 + 相同元数据重复导入返回 `action: "unchanged"`，不重写清单（字节级不变，除非加载时发现需降级的授权状态）、不重新复制文件。
- **`--validate-only`**：不能与导入/审核/撤回/刷新参数混用；发现任何哈希、字节数、三角面、包围盒、贴图、材质、尺寸、pivot、LOD、商品图片标注、授权材料、`render_gate`、状态/计数不一致均列出错误并返回 1。

### 8.2 自动模式 sidecar 约定

```
incoming/
  sofa.glb
  sofa.meta.json          ← 与模型同名（也接受 sofa.json）
  evidence/authorization_letter.pdf   ← 被 sofa.meta.json 的 authorization_evidence[].path 引用（按 sidecar 目录解析，不复制进 web 目录）
  images/thumb.jpg        ← 被 product_images[].file 引用，随资产复制到 product_images/images/thumb.jpg
  sofa_lod1.glb           ← 被 sofa.meta.json 的 lod_levels 引用 → 随主模型导入，不单独当商品
  lamp.glb                ← 没有 sidecar → 生成 _drafts/lamp.meta.template.json，不入库
```

`sofa.meta.json` 内容即 §4.1 的元数据对象。`glTF asset.extras.residential_design` 可内嵌同一对象（适合商家/转换工具直接写入 GLB）。

---

## 9. 清单结构：`src/residential_design/data/real_product_library.json`

| 键 | 说明 |
| --- | --- |
| `schema` | `residential-design.real-product-library/1` |
| `status` | `awaiting_user_assets`（`assets` 为空）→ `user_assets_registered`（至少一个资产入库）；由导入器自动维护。单个资产的撤回状态写在条目的 `status`/`review_status`（`revoked`），不改变清单级 `status` |
| `policy` | 版权/准入/不抓取/不伪造/授权材料/审核/缩略图/占位声明 |
| `limits` | 默认预算基线（见 §7） |
| `counts` | `assets`、`approved`、`auto_validated`、`pending`、`expired`、`revoked`、`render_eligible`、`by_source_type`、`cc0_placeholders`、`requirements_total`、`requirements_required`、`requirements_pending_user_supplied` |
| `web_binding` | 资产目录、Web 基路径、`workbench` 绑定说明、`render_rule`（仅 `status == "approved"` 且 `render_gate.eligible == true` 且未撤回未过期才渲染；`cc0_placeholders` 永不视为 approved 真实商品） |
| `assets` | 已入库真实/用户提供资产，键为 `asset_id`，值为规范化条目（含授权材料、`status`、`render_gate`、可选 `revocation`） |
| `cc0_placeholders` | 7 个 Poly Haven CC0 模型的只读引用：`source_type: "cc0_scan"`、`role: "placeholder_scan"`、`is_taobao: false`、`is_real_product: false`、`license: "CC0-1.0"`、`asset_ref: "model_library.json#models.<id>"`、`sha256`（glTF 文件）。不是 `assets` 条目，不能 `--approve` |
| `requirements` | 品类覆盖清单：主沙发 `sofa_main`、双人床 `bed_double`、餐桌 `dining_table`、餐椅 `dining_chair`、电视柜 `tv_cabinet`、衣柜/厨柜 `wardrobe_or_kitchen_cabinet`、地毯 `rug`、窗帘 `curtain`、灯具 `lighting`、饰品 `decor_accessories`（以上 `required: true`，共 10 项），以及可选补充 茶几 `coffee_table`、休闲椅 `lounge_chair`、边几 `side_table`、绿植盆栽 `potted_plant`。每项含 `status`（`pending_user_supplied` / `supplied`）、`covered_by`（已覆盖时为 approved 且 eligible 的资产 id 列表）、`current_coverage`、`placeholder_refs`、`needed_metadata`、`expected_envelope_mm`。导入/批准/撤回/刷新时由 `_sync_requirements()` 自动同步；**不含任何具体商品、店铺、SKU 或链接** |

当前仓库清单状态：`status: "user_assets_registered"`，`assets`: 1（`wayfair_mercer41_frankie_velvet_sofa`，`source_type: "cc_by_model"`、`authorization_status: "cc_by"`、`review_status: "approved"`、`render_gate.eligible=true`），`counts.assets=1`、`approved=1`、`render_eligible=1`、`by_source_type={"cc_by_model": 1}`、`requirements_pending_user_supplied=13`（`sofa_main` 为 `supplied`，`covered_by=["wayfair_mercer41_frankie_velvet_sofa"]`）；`cc0_placeholders`: 7。`--validate-only` 通过。

### 9.1 授权与审核状态机

```
（未入库）
   │ 导入：实测 + 规则校验 + 授权材料包完整（证据 + 许可范围含商业使用/衍生使用 + 授权人 + 未过期）
   ▼
auto_validated（render_gate.eligible=false）
   │
   ├── --approve 时发现缺证据/缺许可范围/缺授权人/范围不足 ──▶ pending（清空 reviewed_by/at，render_gate.eligible=false）
   ├── 许可到期（--refresh-status / --approve / 导入时刷新）──▶ expired（render_gate.eligible=false）
   │
   │ --approve <asset_id> --reviewer <name>：强制复核授权材料 + 文件哈希/几何/尺寸/pivot/LOD/图片标注
   ▼
approved（reviewed_by、reviewed_at 写入；render_gate={"eligible":true,"state":"approved","reasons":[]}）
   │
   ├── --force 重新导入且内容/元数据变化 ──▶ 拒绝（已审核资产不可覆盖；请用新 asset_id）
   ├── 授权到期 ──▶ expired（--refresh-status 或再次 --approve 时降级）
   ├── 清单被篡改缺授权材料 ──▶ --refresh-status / --approve 降级 pending；--validate-only 报错
   └── --revoke <asset_id> --reason <...> ──▶ revoked（status/review_status/authorization_status=revoked，
                                               revocation 审计记录写入，保留原 reviewed_by/at 与授权材料，
                                               render_gate.eligible=false，不得再 --approve；--force 重新导入新授权材料后可重新审核）
```

审核检查表（人工，`--approve` 前完成）：`authorization_evidence` 与真实授权凭证对应（文件证据核对哈希/内容）；`license_scope` 的 `allowed_commercial_use`/`allowed_derivative`（必要时 `allowed_redistribution`）、`territory`、`expires_at` 与授权书一致；`authorized_by` 为真实授权人；`shop_name`/`product_title`/`sku_code`/`product_url`/`price_cny` 与用户提供信息一致；外观（颜色、面料、木色、比例）与商品一致；法线贴图方向正确、无明显破面/悬浮；材质槽命名可读；`dimensions_mm`、`pivot_check`、`workbench_hint` 合理；`product_images` 每张图片的 `copyright` 与 `license_scope` 已核对。

---

## 10. 入库目录与 workbench 绑定（撤回后不渲染）

```
src/residential_design/web/assets/real_products/
  <asset_id>/
    <主模型>.glb | .gltf
    <主模型>.bin            （glTF 外部缓冲）
    textures/...             （外部贴图）
    product_images/...       （商品缩略图/图片，带版权与许可标注）
    <lod>.glb                （可选额外 LOD）
  _incoming/                 （可选：自动模式默认投放目录，不随资产登记）
  _drafts/                   （自动生成的草稿模板，不是资产）
```

`api.py` 将 `web/` 挂载到 `/assets`，因此资产 URL 为 `/assets/assets/real_products/<asset_id>/<file>`（条目中的 `web_url`）。`entry` 为相对 web 根的 `assets/real_products/<asset_id>/<file>`。`authorization_evidence` 引用的授权书/聊天记录**不在** web 目录下、不复制进资产目录，清单只记录路径与 SHA-256。

**workbench 渲染门禁（已由 lead 合入：`web/real-products-gate.js` + `workbench.js` 启动时读取 `GET /v1/assets/real-products`，本管线不直接修改）**：

```js
// 绑定与加载前必须同时满足；否则不加载 GLB、保留程序化几何
function isRenderEligible(entry) {
  const today = new Date().toISOString().slice(0, 10);
  const exp = entry.license_scope?.expires_at;
  return (
    entry.status === "approved" &&
    entry.review_status === "approved" &&
    entry.render_gate?.eligible === true &&
    entry.authorization_status !== "revoked" &&
    entry.revocation == null &&
    (exp == null || exp >= today)
  );
}
// 例：taobao_sofa_cloud_01
taobao_sofa_cloud_01: {
  model_id: "taobao_sofa_cloud_01",
  category: "sofa",
  url: "/assets/assets/real_products/taobao_sofa_cloud_01/sofa.glb", // = 条目 web_url
  fit: { mode: "contain", width_mm: 2800, depth_mm: 1000, height_mm: 820 }, // = 条目 dimensions_mm
  rotation_offset_deg: 0,   // = 条目 workbench_hint.rotation_offset_deg
  y_offset_m: 0,            // pivot_check.grounded=false 时按 min_y_mm/1000 设置
  material: { env_map_intensity: 1.0 },
}
```

> **v0.4.0 合入实现（2026-12-22 09:45；11:15 真实资产对齐增量）**：`web/real-products-gate.js` 实现 `isRealProductEligible(entry, today)` 与 `realProductBindings(manifest, today)`；绑定键来自条目可选字段 `bind_catalog_ids`（如 `["sofa_3seat_modern"]`）与 `bind_categories`（如 `["sofa"]`，生成 `category:sofa`），导入时在元数据中声明即可。`workbench.js` 模块加载时 `fetch("/v1/assets/real-products")`（仅返回脱敏后的门禁/绑定/尺寸字段），`resolveModelBinding` 先查真实商品绑定再查 CC0 `MODEL_LIBRARY`；真实商品用 `web_url` 加载、按 `dimensions_mm` stretch 适配、`workbench_hint.rotation_offset_deg` 对齐、未落地时 `y_offset_m = bbox.min_mm[1]/1000`，`model_license` 写入条目 `license`。**Blender worker 同步消费同一清单**：`real_product_bindings()` 只收 approved + eligible + 未撤回/未过期且 `web_url` 位于 `/assets/assets/real_products/` 的条目，按 `bind_catalog_ids`/`bind_categories` 优先于 CC0 `MODEL_GLTF_BINDINGS`，导入 GLB 后按 `dimensions_mm` stretch、`rotation_offset_deg` 对齐、`y_offset` 落地；读取/导入失败均回退 CC0/程序化。当前已绑定 `sofa_3seat_modern` 到 `wayfair_mercer41_frankie_velvet_sofa`；其余未命中项回退程序化/CC0。`--revoke`/过期后 WebGL 与 Blender 均不再渲染该资产。回归测试见 `tests/test_real_product_render_gate.py`、`tests/test_blender_gltf_import.py`。

- **撤回后不渲染**：`--revoke` 后条目 `status="revoked"`、`render_gate.eligible=false`、`authorization_status="revoked"`；workbench 必须按上述 `isRenderEligible` 判断并跳过该条目，回退程序化几何/不显示商品缩略图，同时保留清单中的审计记录。
- **到期/降级后不渲染**：`expired`、`pending`、`auto_validated` 的 `render_gate.eligible` 均为 `false`，同样不得加载；前端可据 `render_gate.reasons` 显示“授权待补全/已过期/已撤回”。
- 真实商品 GLB 的材质/贴图（PBR、法线、粗糙度）由 GLTFLoader 直接加载；加载失败保留程序化几何与 `rd:assets-status` 状态事件（见 `docs/assets/README.md`）。

---

## 11. 与现有 CC0 占位资产的关系

- 现有 7 个 Poly Haven 模型（`modern_arm_chair_01`、`mid_century_lounge_chair`、`modern_coffee_table_01`、`modern_wooden_cabinet`、`modern_ceiling_lamp_01`、`side_table_01`、`potted_plant_04`）仍由 `model_library.json` 管理，`tests/test_asset_library.py` 的校验不变。
- 在 `real_product_library.json` 中它们只以 `cc0_placeholders` 引用出现：`source_type: "cc0_scan"`、`role: "placeholder_scan"`、`is_taobao: false`、`is_real_product: false`，**不是淘宝/天猫商品，不代表任何在售 SKU，也不满足 `requirements` 中任何一项，更不得被当作 approved 真实商品**。`--approve` 对占位 id 直接拒绝；把占位复制进 `assets` 会被 `--validate-only` 发现（缺少真实条目字段、`placeholder_scan` 标记、与 `cc0_placeholders` 重名）；给占位写 `approved` 也会报错。
- 若用户后续提供 CC0 来源的新扫描并希望正式入库为 `assets` 条目，可用 `source_type: "cc0_scan"`、`authorization_status: "cc0"`、`license: "CC0-1.0"`，并提供 `authorization_evidence`（来源页/CC0 声明记录）、`license_scope`（三项用途全 true、territory、expires_at）、`authorized_by`，走同一导入与审核流程（与 `cc0_placeholders` 键名不得重复）。
- 若提供 CC-BY-4.0 许可的真实商品模型（如 Khronos `GlamVelvetSofa` 对应 Wayfair 在售商品），可用 `source_type: "cc_by_model"`、`authorization_status: "cc_by"`、`license: "CC-BY-4.0 ..."`，提供真实 `platform`、`shop_name`、`product_title`、`sku_code`、`product_url`、`authorization_evidence`（上游 README/许可全文/来源哈希）、`license_scope`（三项全 true、territory、expires_at）、`authorized_by`（版权方/作者），并在 `THIRD_PARTY_NOTICES.md` 保留署名与衍生变更说明。
- 当前 `wayfair_mercer41_frankie_velvet_sofa` 已通过 `bind_catalog_ids=["sofa_3seat_modern"]` 替换主沙发并覆盖 `sofa_main`；双人床、餐桌、衣柜/厨柜、地毯、窗帘等仍作为程序化/CC0 回退。

---

## 12. 写实主沙发候选：Khronos `GlamVelvetSofa`（已接入）

- **现有 Poly Haven**：已接入的 7 个模型中 `mid_century_lounge_chair`（干邑棕皮休闲椅）与 `modern_arm_chair_01`（黑皮+橡木餐椅/单椅）是单椅，不是主沙发；`docs/assets/fetch_models.py` 明确未纳入 Poly Haven 的古典拉扣沙发（`Sofa_01..03` 等），因为风格偏古典/复古，与暖木静奢语言冲突，且体积与贴图预算更大。
- **Khronos `GlamVelvetSofa`**：Khronos glTF-Sample-Assets 中的丝绒沙发床示例，官方 README 标注其为真实在售商品的模型（Wayfair “Mercer41 Frankie Velvet 86" Recessed Arm Sofa Bed”），版权 `© 2021 Wayfair, LLC`，许可为 **Creative Commons Attribution 4.0 International（CC-BY-4.0，需署名）**；约 4,319 三角面、3,204 顶点，2 张 1024×1024 PNG（AO + 法线），依赖 `KHR_texture_transform`（必需）以及 `KHR_materials_sheen`、`KHR_materials_specular`、`KHR_materials_variants`（5 种面料颜色）、`KHR_lights_punctual`。
- **结论（2026-12-22 对齐增量）**：已作为 **`cc_by_model` / `cc_by`** 正式接入，`asset_id=wayfair_mercer41_frankie_velvet_sofa`，绑定 `sofa_3seat_modern`。上游原始 GLB SHA-256 `67202c74…5266`（3,149,844 B）；本地衍生版默认选择 **Champagne** 面料，移除 `KHR_materials_variants`（Blender 5.2 导入器不兼容该扩展）与展示用 `Key Light`/`KHR_lights_punctual`，几何与两张 1024×1024 PNG 贴图未改，本地 SHA-256 `a3797acb…6501c9`（3,149,520 B）。入库实测 2,188.4×1,022.8×787.5 mm、4,196 三角面、3.15 MB；`THIRD_PARTY_NOTICES.md` 与 `incoming/H1/wayfair_mercer41_frankie_velvet_sofa/evidence/` 保留 © 2021 Wayfair, LLC / Eric Chadwick 署名、CC-BY-4.0 许可全文与衍生变更。WebGL 与 Blender 均实测加载；仍不改变“淘宝/天猫真实商品需用户提供授权”的准入规则。

---

## 13. 用户需要提供什么

1. **真实商品模型**（按优先级）：
   - 商家提供的 `.glb`（首选）或 `.gltf` + `.bin` + 贴图目录；
   - 或用户自购商品的摄影测量/3D 扫描/人工建模成果（转成 glTF/GLB）；
   - 优先品类：主沙发、双人床、餐桌、餐椅、电视柜、衣柜/厨柜、地毯、窗帘、灯具、饰品（完整清单见清单 `requirements`）。
2. **授权材料包**（缺任一项无法 `--approve`）：
   - `authorization_status: "user_supplied_authorized"`（淘宝/天猫商品必须；CC0 新资产为 `cc0`；CC-BY 真实商品模型为 `cc_by`）；
   - `authorization_evidence`：授权书/聊天记录导出/购买凭证的**文件路径**（建议同时提供 SHA-256，文件存在时导入器会重算校验）或**文字说明/凭证引用**；
   - `license_scope`：`allowed_commercial_use`、`allowed_derivative`（本项目渲染必需）、`allowed_redistribution`、`territory`、`expires_at`（`YYYY-MM-DD` 或 `null` 永久）；
   - `authorized_by`（授权人/权利人）与可选 `authorized_at`；`license` 文字说明授权范围。
3. **每个模型一份元数据**（按 §4.1 模板填写）：真实 `platform`、`shop_name`、`product_title`、`sku_code`、`product_url`、可选 `price_cny`、`capture_date`、`conversion_method`、`dimensions_mm`（W×D×H，mm）、`front_axis`、`pivot`、`license`、`notes`；可选 `lod_levels`、`product_images`（每张标注 `copyright` 与 `license_scope`）。
4. **模型技术规格**：glTF 2.0、+Y 朝上、未压缩（非 Draco/Meshopt/KTX2）、pivot 在底面中心并落地（或声明 `authored`）、LOD0 ≤ 50 万三角面（建议 ≤ 15 万并附 LOD1）、包 ≤ 128 MiB、单贴图 ≤ 24 MiB；地毯等薄件须加厚（高度 > 0）；建议记录尺寸标定来源（卷尺/标定板/商品页标称）与后续补充碰撞代理（见 §6.3）。
5. **交付方式**：把模型、`<模型文件名>.meta.json`、证据文件与商品图片放到 `incoming/H1/<asset_id>/`，先运行 `--dry-run` 预检，再导入（此时 `auto_validated`，不渲染）；审核人核对授权证据/许可范围/有效期与外观后执行 `--approve <asset_id> --reviewer <审核人>`；授权到期或商家撤回时立即执行 `--revoke <asset_id> --reason <原因>`（或 `--refresh-status` 处理到期），workbench/Blender 随即不再渲染该资产。绑定通过元数据 `bind_catalog_ids`/`bind_categories` 生效，WebGL 与 Blender 自动优先读取，无需再手改 `workbench.js`。

---

## 14. 版本与测试

- 规范版本：v1.2（随 `importer_version: "0.4.0"` 发布；v1.2 新增 `cc_by_model`/`cc_by`、需求覆盖同步与 Blender 真实资产消费；保留 v1.1 的授权证据、许可范围、有效期、撤回与商品图片版权标注）。
- 自动化测试：`tests/test_real_product_pipeline.py`（离线；合成最小 glTF/GLB 夹具，覆盖三角面/包围盒/SHA-256/尺寸与 pivot 校验/拒绝非法与空模型/拒绝超限/幂等/不覆盖已审核资产/拒绝未授权或伪造的淘宝元数据/授权证据文件哈希与离线指纹/许可范围规范化与过期/缺授权材料拒绝 approved 并降级 pending/撤回 revoked 后不 approved 且不可渲染/商品图片版权与许可标注/CC0 占位不可 approved/清单篡改检测/仓库清单不冒充淘宝来源/本文档包含授权与字段）。
- 运行：`.venv\Scripts\python.exe -m pytest tests\test_real_product_pipeline.py -q`；仅复检清单：`.venv\Scripts\python.exe scripts\import_real_asset.py --validate-only`；刷新授权状态：`.venv\Scripts\python.exe scripts\import_real_asset.py --refresh-status`。
