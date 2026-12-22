# 真实资产对齐验证（2026-12-22）

本目录记录首个真实商品资产入库并对齐到工作台的证据。

## 资产

| 项 | 值 |
| --- | --- |
| asset_id | `wayfair_mercer41_frankie_velvet_sofa` |
| 商品 | Wayfair「Mercer41 Frankie Velvet 86" Recessed Arm Sofa Bed」SKU `MCRF6337` |
| 来源 | Khronos glTF Sample Assets `Models/GlamVelvetSofa`（真实在售商品模型） |
| 许可 | CC-BY-4.0，© 2021 Wayfair, LLC / Eric Chadwick |
| 衍生版 | 默认 Champagne 面料；移除 `KHR_materials_variants` 与展示 `Key Light`；几何/贴图未改 |
| 文件 | `src/residential_design/web/assets/real_products/wayfair_mercer41_frankie_velvet_sofa/model.glb`，SHA-256 `a3797acb2b5b4bc257112e87692c837bc13ad628326a97a3a40e05ad2d6501c9` |
| 实测 | 2,188.4×1,022.8×787.5 mm；4,196 三角面；3,149,520 B；2 张 1024×1024 内嵌 PNG |
| 门禁 | `approved`、`render_gate.eligible=true`；`bind_catalog_ids=["sofa_3seat_modern"]`；`requirements.sofa_main=supplied` |

## 验证结果

- `scripts/import_real_asset.py --validate-only`：`ok=true`、`assets=1`、`errors=[]`。
- WebGL（隔离服务 8012，项目「郑州中原壹号院 319 大平层」v5，1440×900，SwiftShader）：请求真实 GLB 一次；最终状态 `高精度素材库 · 已就绪 5/5`、`Objects 549 · Tris 170,920`；0 pageerror、0 console error、0 失败请求。截图：`webgl_real_sofa_1440.png`。
- 原生 Blender 5.2 EEVEE（同项目 v5）：`POST /v1/projects/.../blender/render` 返回 `ok=true`；`.blend` 中 3 个沙发实例均带 `model_id=wayfair_mercer41_frankie_velvet_sofa`（9 个网格对象）。鸟瞰图：`blender_real_sofa_overview.png`。
- 自动化：`pytest` 全量 **552 passed**；`ruff check` 相关 Python 文件 **All checks passed**。

## 边界

- 该资产为 Wayfair CC-BY 真实商品模型，**不是淘宝/天猫商品**；其余 13 项需求仍待授权素材，不伪造品牌/店铺/SKU。
- H2 品牌地板贴图、H3 3DGS/摄影测量 provider、H4 外部搜索 API、H5 视觉模型端点仍需外部授权或凭据；本轮未伪造任何许可或密钥。
