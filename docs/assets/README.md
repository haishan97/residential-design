# v0.4.0 家具资产库（Poly Haven CC0 · 1k glTF）

## 真实商品资产层（v0.4.0 对齐增量）

`src/residential_design/data/real_product_library.json` 已从 `awaiting_user_assets` 推进到 `user_assets_registered`：首个 **approved + render_gate.eligible** 的真实商品资产为 `wayfair_mercer41_frankie_velvet_sofa`。

- 商品：Wayfair「Mercer41 Frankie Velvet 86" Recessed Arm Sofa Bed」，SKU `MCRF6337`，上游 Khronos glTF Sample Assets `GlamVelvetSofa`（真实在售商品模型）。
- 许可：**CC-BY-4.0**，© 2021 Wayfair, LLC / Eric Chadwick；已保留署名、许可全文与来源哈希于 `incoming/H1/wayfair_mercer41_frankie_velvet_sofa/evidence/` 与 `THIRD_PARTY_NOTICES.md`。
- 文件：`src/residential_design/web/assets/real_products/wayfair_mercer41_frankie_velvet_sofa/model.glb`，衍生变更（默认 Champagne 变体、移除变体扩展与展示 Key Light）已记录；实测 2,188.4×1,022.8×787.5 mm、4,196 三角面、3.15 MB。
- 对齐：`bind_catalog_ids=["sofa_3seat_modern"]`，`requirements.sofa_main` 已为 `supplied`；WebGL 工作台与 Blender 原生渲染均优先加载该 GLB，失败/撤回/过期仍回退 CC0 或程序化几何。
- 边界：该资产是 **Wayfair 真实商品模型，不是淘宝/天猫商品**；其余 13 项需求仍待授权素材，不伪造任何品牌/店铺数据。

## 运行时程序化近似资产（`llm-procedural`，本地运行库）

除随仓库分发的 CC0 / 真实商品资产外，工作台还支持**运行时程序化近似资产**：由 DeepSeek 视觉或会话内视觉分析输出白名单参数，再经本机 Blender 程序化生成 GLB 与预览图，登记到本地家具库。它们与随包资产分层存放：

- 记录：`data/runtime/user_assets.json`；模型 / 预览 / 设计记录：`data/runtime/procedural_models/`。均属于运行时数据，不进入公开仓库与发布包。
- 接口：`GET /v1/assets/procedural`（WebGL 绑定清单）、`GET /v1/library/assets/{asset_id}/model`（GLB）、`/preview`（JPEG）、`/design`（参数与用量审计）。
- WebGL 绑定优先级：**approved 真实商品绑定 → 运行时程序化资产 → 随包 CC0 `MODEL_LIBRARY` → 程序化基础几何回退**。
- 当前目录绑定（按资产类别显式映射，避免误配到茶几/衣柜等）：`sofa_3seat_modern → KIVIK 三人沙发`、`bed_queen_soft → SLATTUM 双人床`、`dining_table_6 → EKEDALEN 餐桌`、`tv_cabinet_1800 → BESTÅ 电视柜`。采用 `contain` 等比适配，保持原始比例并落地。
- 边界：这些是**近似外观模型**（`approximate=true`、`needs_verification=true`、`license=User-Provided-1.0`、`commercial_use=false`、`redistributable=false`），不是 3DGS、摄影测量或生产级 CAD；加载失败自动保留原程序化几何，不影响场景可用性。
- **Blender 原生渲染同步接入**：`blender.py` 在渲染 payload 中传入运行时资产路径，`blender_worker.py` 读取 `llm-procedural` 记录并以 `contain` 等比方式导入 GLB；优先级同样是 approved 真实商品 → 运行时程序化资产 → 随包 CC0 → 程序化几何，任一读取/导入失败自动回退，不影响出图。
- **DeepSeek Flash 实测（2026-12-23）**：使用 `deepseek-flash` 对 4 组参考图实际调用建模（仅用于建模；语义智能体仍走同济平台内置模型），4/4 成功，共 27,750 tokens、估算费用 ¥0.042156、总耗时约 34 s；实测尺寸误差 0，部件 14–18 个、三角面 1,244–3,176。新资产已替换本机运行库中的会话视觉版：`user_801b514974d4`（沙发）、`user_80a39fe327f6`（床）、`user_c04acfdd3f8a`（餐桌）、`user_b7f4f0e6aedf`（电视柜）；记录 `provider=deepseek`、`deepseek_api_used=true`，详见 `docs/qa/deepseek-flash-smoke-v0.4.0.md`（参考图与预览仅本地）。
- 本地联调（2026-12-22）：示例项目 WebGL 10/10 模型加载成功、0 失败；床（3 处）与餐桌（2 处）实际由运行时程序化 GLB 渲染，主沙发按优先级由 CC-BY Wayfair 真实商品模型覆盖。Blender 原生渲染（EEVEE standard，5 机位，约 50 s）成功；保存的 `.blend` 中确认 `procedural:user_9dacb8588630`（餐桌）2 个网格、`procedural:user_13cdb09ebc5c`（床）3 个网格，全屋鸟瞰可见新餐桌。

## 定位

Residential Design v0.4.0 采用 **hybrid 渲染策略**：

- **真实 CC0 扫描模型**：用于单椅、茶几、边柜、边几、吊灯、多肉盆栽等 hero 资产，提供比纯程序化更真实的 PBR 贴图与轮廓。
- **真实商品资产（可选、门禁优先）**：`real_product_library.json` 中 approved 且 `render_gate.eligible=true` 的资产优先于 CC0 与程序化几何；当前主沙发 `sofa_3seat_modern` 已由 CC-BY Wayfair 真实商品模型替换。
- **程序化高精度几何**：床、餐桌、厨房柜、卫浴等未获授权真实模型的品类继续由 `workbench.js` 程序化生成，保持与暖木静奢设计语言一致，也避免古典/风格冲突的扫描模型破坏整体气质。
- **失败回退**：任何 GLTF 加载失败都保留对应程序化几何，不会出现空洞；状态徽标显示“程序化回退 / 部分回退 / 已就绪”。

WebGL 工作台使用本地 glTF；Blender 原生渲染（`blender_worker.py`）自 v0.4.0 起对 `lounge_chair`、`dining_chair_case`、`coffee_table_stone`、`tv_cabinet_1800` 四个目录绑定，以及沙发旁软装（`side_table_01` 原生尺寸 + `potted_plant_04` 340 mm）与餐桌吊灯（`modern_ceiling_lamp_01`，height 0.82 m、anchor top）直接导入本库的 CC0 1k glTF（yaw 与 workbench 一致、贴图打包进 .blend、失败回退程序化）。Blender worker 同时读取 `real_product_library.json`，对 approved + eligible 且命中 `bind_catalog_ids`/`bind_categories` 的真实商品资产优先导入 `web/assets/real_products/` 下的 GLB；当前主沙发 `sofa_3seat_modern` 已用 CC-BY Wayfair 真实模型替换，其余资产（床、餐桌、窗帘等）仍为程序化材质与几何。

## 清单（7 个模型 / 38 个文件 / 12,035,828 B ≈ 11.48 MiB / 61,831 场景三角面）

| model_id | 作者 | 三角面 | 字节 | 用途 |
| --- | --- | ---: | ---: | --- |
| `modern_arm_chair_01` | Vibrant Nordic | 8,916 | 2,698,032 | 餐椅/单椅（黑皮+橡木框） |
| `mid_century_lounge_chair` | Kuutti Siitonen | 6,148 | 2,087,019 | 休闲椅（干邑棕皮） |
| `modern_coffee_table_01` | Amin | 4,504 | 1,331,297 | 茶几（石面+橡木几何腿） |
| `modern_wooden_cabinet` | Patrik Pangerl | 24,976 | 2,855,522 | 电视柜/边柜（木格栅门） |
| `modern_ceiling_lamp_01` | James Ray Cock | 5,602 | 436,065 | 餐厅吊灯（暖色发光球） |
| `side_table_01` | James Ray Cock | 2,756 | 505,268 | 沙发旁橡木边几 |
| `potted_plant_04` | James Ray Cock | 8,929* | 2,122,625 | 边几上的多肉盆栽 |

\* 多肉为实例化叶片，API `polycount` 为 6,097，场景实测 8,929；`model_library.json` 两者均记录。

完整逐文件 URL、原始文件名、MD5、SHA-256、大小、三角面、贴图分辨率、作者与许可见：

- [model_library.json](../../src/residential_design/data/model_library.json)
- [fetch_models.py](fetch_models.py)（可复现下载 + `--verify` 校验）
- [THIRD_PARTY_NOTICES.md](../../THIRD_PARTY_NOTICES.md)

## 许可

全部模型来自 [Poly Haven](https://polyhaven.com)，许可 **CC0-1.0**（公有领域，允许商用/修改/再分发，无强制署名；本库仍记录作者与来源）。未下载 4k 贴图、古典沙发、石茶几或电视模型。

GLTFLoader 与 BufferGeometryUtils 来自 npm `three@0.179.1`（r179，MIT，Copyright 2010-2025 Three.js Authors），已本地 vendored 到 `src/residential_design/web/vendor/`，不引用运行时外网 CDN。本地 `three.module.js` / `three.core.min.js` 与 npm 同版字节一致。

## 运行时映射

`workbench.js` 中 `MODEL_LIBRARY` 共 9 个绑定键（6 类）：

| 绑定键 | 模型 | 适配 |
| --- | --- | --- |
| `lounge_chair` | `mid_century_lounge_chair` | stretch 760×820×850，rot 180° |
| `dining_chair_case` | `modern_arm_chair_01` | 490×490×870，rot 180° |
| `category:chair` | `modern_arm_chair_01` | contain 回退 |
| `coffee_table_stone` | `modern_coffee_table_01` | 1200×650×380，rot 90° |
| `tv_cabinet_1800` / `category:tv_cabinet` | `modern_wooden_cabinet` | width 1800，rot 180°，不压扁 |
| `fixture:pendant` | `modern_ceiling_lamp_01` | height 820，顶部吊挂，globe 暖色 emissive |
| `decor:side_table` | `side_table_01` | native |
| `decor:potted_plant` | `potted_plant_04` | height 340，放边几台面 y=0.551 |

模型文件由 `/assets/assets/models/<model_id>/<model_id>_1k.gltf` 提供（`web/` 挂载在 `/assets`）。加载先显示程序化占位，GLTF 成功后在原 `root` 内替换；共享几何标记 `userData.shared=true`，不会因替换其他资产而误释放。

## 状态事件与回退

`window` 事件 `rd:assets-status`：

```js
{ loaded: 5, total: 5, failed: 0, pending: 0, source: "gltf" }
```

- `source`: `procedural | gltf | hybrid`
- `document.body.dataset.assetsSource` 与 canvas 同步；首件成功前保持 `procedural`
- 全部失败：`loaded=0, failed=total, source="procedural"`，所有程序化几何保留
- 部分失败：`loaded>0, failed>0, source="hybrid"`，成功项 GLTF、失败项程序化

调试句柄：`window.__rdWorkbench`。

## 验证

- `tests/test_asset_library.py`：manifest 文件存在、MD5/SHA-256/大小一致、全部 CC0、总大小/三角面预算、loader 本地依赖、workbench 绑定/回退/状态契约、第三方声明。
- `docs/assets/screenshots/`：改前/改后、showroom、全失败/部分失败回退证据。
- 自动化浏览器实测（assets-lead，降温前）：默认客厅 5/5 GLTF 就绪；全部失败回退程序化；部分失败 hybrid；showroom 8 实例全成功。
