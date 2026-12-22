# Third-Party Notices / 第三方组件与致谢

Residential Design 的代码以 Apache-2.0 发布（见 `LICENSE`）。本文件列出仓库中**再分发**的第三方组件与素材、它们的许可与署名，以及我们引用/依赖但不再分发的项目。完整合规说明见 [docs/legal/public-release-compliance.md](docs/legal/public-release-compliance.md)。

> 说明：品牌名称与商标归各自权利人所有；本项目对品牌仅作指名性引用（说明可检索/可对标的对象），不代表任何合作、授权或背书。

---

## 1. 随仓库分发的代码

### three.js 0.179.1（含 OrbitControls、GLTFLoader、BufferGeometryUtils）

- 来源：<https://github.com/mrdoob/three.js>
- 本地位置：`src/residential_design/web/vendor/`（`three.module.js`、`three.core.min.js`、`OrbitControls.js`、`GLTFLoader.js`、`BufferGeometryUtils.js`）
- 许可：MIT

```text
The MIT License

Copyright (c) 2010-2025 three.js authors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in
all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN
THE SOFTWARE.
```

- `GLTFLoader.js` / `BufferGeometryUtils.js` 取自 three.js r179 examples（npm `three@0.179.1`），唯一本地改动是 `GLTFLoader.js` 的相对导入由 `../utils/BufferGeometryUtils.js` 改为 `./BufferGeometryUtils.js`；两者只导入裸模块名 `three`（由本地 import map 解析到 `/assets/vendor/three.module.js`）。
- `three.module.js` / `three.core.min.js` 为 npm `three@0.179.1` 对应构建产物的逐字节副本。

### Lucide 0.468.0（图标）

- 来源：<https://github.com/lucide-icons/lucide>
- 本地位置：`src/residential_design/web/vendor/lucide.min.js`
- 许可：ISC

```text
ISC License

Copyright (c) for portions of Lucide are held by Cole Bemis 2013-2022 as part
of Feather (MIT). All other copyright (c) for Lucide are held by Lucide
Contributors 2022.

Permission to use, copy, modify, and/or distribute this software for any
purpose with or without fee is hereby granted, provided that the above
copyright notice and this permission notice appear in all copies.

THE SOFTWARE IS PROVIDED "AS IS" AND THE AUTHOR DISCLAIMS ALL WARRANTIES
WITH REGARD TO THIS SOFTWARE INCLUDING ALL IMPLIED WARRANTIES OF
MERCHANTABILITY AND FITNESS. IN NO EVENT SHALL THE AUTHOR BE LIABLE FOR
ANY SPECIAL, DIRECT, INDIRECT, OR CONSEQUENTIAL DAMAGES OR ANY DAMAGES
WHATSOEVER RESULTING FROM LOSS OF USE, DATA OR PROFITS, WHETHER IN AN
ACTION OF CONTRACT, NEGLIGENCE OR OTHER TORTIOUS ACTION, ARISING OUT OF
OR IN CONNECTION WITH THE USE OR PERFORMANCE OF THIS SOFTWARE.
```

---

## 2. 随仓库分发的 CC0 素材（Poly Haven）

Poly Haven 素材均为 **CC0 1.0 Universal（公有领域贡献）**：<https://creativecommons.org/publicdomain/zero/1.0/>（Poly Haven 许可说明：<https://polyhaven.com/license>）。CC0 不要求署名，我们在此自愿致谢作者并记录来源。逐文件的 URL、上游 MD5、大小、SHA-256 见 `src/residential_design/data/model_library.json` 与 `flooring_library.json`。

### 2.1 家具 3D 模型（7 个，1k glTF）

本地位置：`src/residential_design/web/assets/models/<model_id>/`

| Model ID | 名称 | 作者 | 三角面 | 来源 |
| --- | --- | --- | ---: | --- |
| `modern_arm_chair_01` | Modern Arm Chair 01 | Vibrant Nordic | 8,916 | <https://polyhaven.com/a/modern_arm_chair_01> |
| `mid_century_lounge_chair` | Mid Century Lounge Chair | Kuutti Siitonen | 6,148 | <https://polyhaven.com/a/mid_century_lounge_chair> |
| `modern_coffee_table_01` | Modern Coffee Table 01 | Amin | 4,504 | <https://polyhaven.com/a/modern_coffee_table_01> |
| `modern_wooden_cabinet` | Modern Wooden Cabinet | Patrik Pangerl | 24,976 | <https://polyhaven.com/a/modern_wooden_cabinet> |
| `modern_ceiling_lamp_01` | Modern Ceiling Lamp 01 | James Ray Cock | 5,602 | <https://polyhaven.com/a/modern_ceiling_lamp_01> |
| `side_table_01` | Side Table 01 | James Ray Cock | 2,756 | <https://polyhaven.com/a/side_table_01> |
| `potted_plant_04` | Potted Plant 04 | James Ray Cock | 8,929* | <https://polyhaven.com/a/potted_plant_04> |

合计 7 个模型、38 个文件、12,035,828 字节（≈11.48 MiB）、61,831 场景三角面。\*`potted_plant_04` 的叶片为实例化引用，清单记录的是渲染三角面（Poly Haven 去重网格为 6,097）。这些模型在 **WebGL 工作台与 Blender 原生渲染**中都会使用（Blender 端由 `blender_worker.py` 的 `_place_gltf` 导入，贴图打包进 `.blend`；导入失败回退程序化几何）。未下载任何 4k 版本。

### 2.2 地板 / 石材 PBR 贴图（6 套，24 张 1k JPEG）

本地位置：`src/residential_design/web/assets/flooring/<id>/`（每套 diff / nor_gl / rough / arm 四张）

| 库内 ID | Poly Haven 素材 | 作者 | 来源 |
| --- | --- | --- | --- |
| `floor_oak_natural_wide` | Wood Floor | Dimitrios Savva | <https://polyhaven.com/a/wood_floor> |
| `floor_herringbone_oak_smoked` | Herringbone Parquet | Jenelle van Heerden, Sergej Majboroda | <https://polyhaven.com/a/herringbone_parquet> |
| `floor_walnut_dark` | Wood Floor Worn | Dimitrios Savva | <https://polyhaven.com/a/wood_floor_worn> |
| `floor_limestone_cream` | Marble 01 | Rob Tuytel | <https://polyhaven.com/a/marble_01> |
| `floor_terrazzo_warm` | Terrazzo Tiles | Amal Kumar | <https://polyhaven.com/a/terrazzo_tiles> |
| `floor_tile_microcement` | Concrete Floor Worn 02 | Dimitrios Savva | <https://polyhaven.com/a/concrete_floor_worn_02> |

> 注意：地板库中的"圣象 / 大自然 / 德尔"等品牌型号仅出现在 `brand_references` 文字规格中，作为公开官网参数参考；**仓库不包含任何品牌实物贴图**，6 套贴图全部是上述 CC0 占位样本。

---

### 2.3 真实商品 3D 资产（CC BY 4.0，随仓库分发，必须保留署名）

首个通过入库门禁的真实商品模型是 Khronos glTF Sample Assets 中的 **GlamVelvetSofa**（Wayfair 在售商品 Mercer41 Frankie Velvet 86" Recessed Arm Sofa Bed，SKU `MCRF6337`）。它**不是** CC0：以 CC BY 4.0 发布，再分发时必须保留以下署名并注明修改。

| 项 | 内容 |
| --- | --- |
| 本地 asset_id | `wayfair_mercer41_frankie_velvet_sofa` |
| 作品 / 商品 | GlamVelvetSofa · Mercer41 Frankie Velvet 86" Recessed Arm Sofa Bed（Champagne） |
| 版权与署名 | **© 2021 Wayfair, LLC；模型作者 Eric Chadwick（Khronos glTF Sample Assets）** |
| 上游来源 | <https://github.com/KhronosGroup/glTF-Sample-Assets/tree/main/Models/GlamVelvetSofa> · 商品页 <https://www.wayfair.com/furniture/pdp/mercer41-frankie-velvet-86-recessed-arm-sofa-bed-mcrf6337.html> |
| 许可 | **CC BY 4.0 International** — <https://creativecommons.org/licenses/by/4.0/>（允许复制、再分发、修改与商用，须署名并注明是否修改） |
| 本地文件 | `src/residential_design/web/assets/real_products/wayfair_mercer41_frankie_velvet_sofa/model.glb`（SHA-256 `a3797acb2b5b4bc257112e87692c837bc13ad628326a97a3a40e05ad2d6501c9`，3,149,520 B，4,196 三角面，2 张 1024×1024 内嵌贴图）及 `product_images/images/khronos_variants.jpg`（上游面料变体展示图，© 2021 Wayfair, LLC / Khronos glTF Sample Assets，作者 Eric Chadwick） |
| 修改说明（CC BY 要求注明） | 默认面料设为 Champagne 变体；移除 `KHR_materials_variants` 扩展与展示用 Key Light，以兼容 Blender 5.2 导入器；几何与贴图未改；重新打包为 GLB。上游说明与许可原文见入库证据 `evidence/khronos_readme.md`（记录于 `real_product_library.json`）。 |
| 用途与限制 | 已通过 `import_real_asset.py --approve`（`approved`、`render_gate.eligible=true`），绑定工作台三人位沙发 `sofa_3seat_modern`；可在保留本署名的前提下随项目分发。**宣传物料中不使用该品牌资产**（见 `handoff/publicity/` 禁用清单）。 |

任何再分发者（包括从本仓库构建的发行包、镜像、衍生项目）都必须保留上述版权声明、许可链接与修改说明。该资产不适用 Apache-2.0，仅适用 CC BY 4.0。

---

## 3. 运行时按需加载、不再分发的素材（Khronos glTF Sample Assets）

"在线授权家具库"示例从 jsDelivr 按需加载 Khronos glTF Sample Assets 的 GLB；本仓库**不**再分发这些 GLB，仅保留清单 `src/residential_design/data/remote_assets.json` 与署名：

- `GlamVelvetSofa` — CC BY 4.0，© 2021 Wayfair, LLC — <https://github.com/KhronosGroup/glTF-Sample-Assets/tree/main/Models/GlamVelvetSofa>（另有本地真实商品衍生版随仓库分发，署名与修改说明见 2.3）
- `SheenChair` — CC0 1.0 — <https://github.com/KhronosGroup/glTF-Sample-Assets/tree/main/Models/SheenChair>
- `ChairDamaskPurplegold` — CC BY 4.0，Khronos glTF Sample Assets — <https://github.com/KhronosGroup/glTF-Sample-Assets/tree/main/Models/ChairDamaskPurplegold>

CC BY 4.0：<https://creativecommons.org/licenses/by/4.0/>；CC0 1.0：<https://creativecommons.org/publicdomain/zero/1.0/>

---

## 4. 依赖但不再分发的开源软件（致谢）

以下项目通过包管理器安装或由用户本机提供，不随本仓库分发源码；它们各自保留上游许可：

| 项目 | 用途 | 许可 | 链接 |
| --- | --- | --- | --- |
| FastAPI / Starlette | HTTP API 与静态资源服务 | MIT / BSD-3-Clause | <https://github.com/fastapi/fastapi> |
| Uvicorn | ASGI 服务器 | BSD-3-Clause | <https://github.com/encode/uvicorn> |
| Pydantic / pydantic-settings | 严格 Schema 与配置 | MIT | <https://github.com/pydantic/pydantic> |
| HTTPX | 异步 HTTP 客户端 | BSD-3-Clause | <https://github.com/encode/httpx> |
| Pillow | 图像处理（缩略图、图标） | MIT-CMU | <https://github.com/python-pillow/Pillow> |
| Shapely | 房间多边形与几何运算 | BSD-3-Clause | <https://github.com/shapely/shapely> |
| ReportLab | PDF 图纸 | BSD-3-Clause | <https://github.com/Distrotech/reportlab> |
| ezdxf | DXF/DWG 输出（可选依赖 `cad`） | MIT | <https://github.com/mozman/ezdxf> |
| python-multipart | 表单上传 | Apache-2.0 | <https://github.com/Kludex/python-multipart> |
| pytest / pytest-asyncio / Hypothesis / ruff / PyYAML / pypdf | 测试与静态检查（`dev` 依赖） | MIT / Apache-2.0 等 | 见 `pyproject.toml` |
| Blender（5.2 LTS） | 原生 EEVEE / Cycles 渲染 Worker（本机可执行文件，不随仓库分发） | GPL-3.0-or-later（仅作为独立程序调用） | <https://www.blender.org/> |

---

## 5. 参考与致谢（References & Acknowledgements）

- **外部语义智能体平台**（<https://agent-platform.example.com>）：外接语义智能体「住宅设计语义服务智能体」的发布、调试与 OpenAPI 通道；`` 保留了智能体的提示词、Schema 与打包说明，供复现与二次开发。视觉智能体框架同源，默认 `disabled`。
- **Poly Haven** 及第 2 节列出的所有作者：高质量的 CC0 扫描家具与 PBR 贴图，是本项目写实呈现的基础。
- **three.js** 社区（特别是 GLTFLoader / OrbitControls / BufferGeometryUtils 作者）与 **Lucide** 图标作者。
- **Khronos Group** 的 glTF Sample Assets 与 glTF 2.0 规范。
- **Blender Foundation** 与 EEVEE Next / Cycles 开发者。
- **FastAPI、Pydantic、Shapely、Pillow、ezdxf、ReportLab** 等所有开源依赖的维护者。
- **GitHub** 提供代码托管、Issue 与私密漏洞报告通道。
- 以及所有在 `docs/` 中留下评审、测试与 QA 记录的参与者。

如果你认为本项目遗漏了你的署名或使用方式需要调整，请通过仓库 Issue 联系我们，我们会尽快补充或更正。
