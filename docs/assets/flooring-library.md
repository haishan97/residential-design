# 地板公司样本库与真实 PBR 铺装（Residential Design v0.4.0）

本文件说明「暖木静奢」的地板样本库：贴图来源与许可、样本清单、`workbench.js` / `blender_worker.py` 的消费方式，以及如何把 CC0 占位样本替换成地板公司提供的真实样本。

- 元数据（唯一权威）：`src/residential_design/data/flooring_library.json`（schema `residential-design.flooring-library/1`，version `0.4.0`）
- 贴图目录：`src/residential_design/web/assets/flooring/<item_id>/`
- 浏览器访问前缀：`/assets/assets/flooring/<item_id>/`（FastAPI 把 `web/` 挂在 `/assets`，与 `/assets/assets/models` 同理）
- 静态测试：`tests/test_flooring_library.py`（只读 manifest / 贴图 / 源码，不启动浏览器、Blender 或网络）

---

## 1. 许可与来源

| 项目 | 内容 |
| --- | --- |
| 贴图许可 | **CC0-1.0**（Poly Haven 全部资产为 CC0，可商用、可修改、无需署名；本库仍主动保留作者信息） |
| 许可链接 | https://polyhaven.com/license |
| 来源 | Poly Haven textures API：`https://api.polyhaven.com/files/<asset_id>`，取 `1k / jpg` |
| 采集日期 | 2026-12-22 |
| 分辨率 | 1k，1024×1024 JPEG；**未下载任何 2k/4k 贴图** |
| 包体 | 6 套 × 4 张 = 24 张，合计 **12,179,624 bytes（约 11.61 MiB）**，预算 20 MiB（20,971,520 bytes） |
| 校验 | 每张图的 `size` 与 `md5` 对照 Poly Haven API 返回值逐一核对；`sha256` 与 bundle digest 写入 manifest，由测试复核 |

每套贴图包含 4 张：

| 文件名 | 通道 | 用途 |
| --- | --- | --- |
| `diff.jpg` | sRGB | Base Color（浏览器 `map`，Blender `Base Color`） |
| `nor_gl.jpg` | linear，OpenGL +Y | 切线空间法线（浏览器 `normalMap`，Blender `Normal Map` 节点） |
| `rough.jpg` | linear 灰度 | 粗糙度（浏览器 `roughnessMap`，Blender `Roughness`） |
| `arm.jpg` | linear 打包 | R=AO / G=Roughness / B=Metalness；为后续支持 ORM 打包的渲染器预留，当前两个运行时未消费 |

> 品牌说明：manifest 中 `brand` 统一为「示例样本库（可替换为地板公司真实样本）」，`series` / `sku` 以 `Residential Sample` / `SAMPLE-` 开头并标记 `sample_only: true`，**不冒充任何真实地板公司在售型号**。`brand_references` 仅记录公开官网的型号规格作为选型映射，见第 5 节。

---

## 2. 样本清单（CC0 占位，共 6 套）

| item id | 显示名 | category | pattern | 规格（示例） | 贴图来源（Poly Haven） | 作者 | 大小 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `floor_oak_natural_wide` | 本色暖橡木宽板地板 | `engineered_wood` | `straight_plank` | 190 × 1800 × 15 mm | `wood_floor`（Wood Floor） | Dimitrios Savva | 2,133,405 B |
| `floor_herringbone_oak_smoked` | 烟熏橡木人字拼地板 | `herringbone` | `herringbone` | 120 × 600 × 15 mm | `herringbone_parquet`（Herringbone Parquet） | Jenelle van Heerden, Sergej Majboroda | 2,272,596 B |
| `floor_walnut_dark` | 深色烟熏胡桃木地板 | `engineered_wood` | `straight_plank_knotty` | 140 × 1600 × 15 mm | `wood_floor_worn`（Wood Floor Worn） | Dimitrios Savva | 2,227,793 B |
| `floor_limestone_cream` | 奶油米色石灰石质感地砖 | `stone` | `random_ashlar_tile` | 375 × 750 × 12 mm | `marble_01`（Marble 01） | Rob Tuytel | 561,847 B |
| `floor_terrazzo_warm` | 暖棕水磨石地砖 | `porcelain`（subcategory `terrazzo`） | `terrazzo_speckled` | 600 × 600 × 10 mm | `terrazzo_tiles`（Terrazzo Tiles） | Amal Kumar | 2,181,047 B |
| `floor_tile_microcement` | 暖灰褐微水泥地坪（无缝） | `microcement` | `seamless_troweled` | 无缝；批刮单元 2000 × 2000 mm，完成面 3 mm（示例） | `concrete_floor_worn_02`（Concrete Floor Worn 02） | Dimitrios Savva | 2,802,936 B |

覆盖检查：

- 客厅 / 卧室木地板：`engineered_wood` 2 套（本色暖橡木宽板、深色烟熏胡桃木）+ `herringbone` 1 套；
- 厨卫 / 湿区与公共区硬质面：**瓷砖类**（`floor_terrazzo_warm`，水磨石砖）、**石材类**（`floor_limestone_cream`）、**微水泥**（`floor_tile_microcement`）——三类齐全；
- `laminate` 与独立釉面瓷砖（例如 Poly Haven `interior_tiles`）已评估但受「4–6 套、总预算 <20 MB」上限约束未打包，可按第 4 节随时增补。

如实说明（贴图外观 ≠ 商业品名）：

- `floor_limestone_cream` 使用 Poly Haven `Marble 01` 的暖米色哑光石砖外观，作为「奶油色石灰石质感」的示例，不是岩相鉴定；
- `floor_tile_microcement` 使用 Poly Haven `Concrete Floor Worn 02` 的暖灰褐旧化混凝土批刮面作为无缝微水泥外观示例；
- `floor_walnut_dark` 的基材是带节疤的旧化松木条（`wood_floor_worn`），通过 `tint: "#93abf4"` 冷棕调色后平均色约为 `#4f3b2d`，对齐目录中的 `mat_walnut`；
- `floor_herringbone_oak_smoked` 原始贴图高光很强（`rough.jpg` 均值 ≈ 0.098），由 Rough 贴图直接驱动反射；`tint: "#dcd5cb"` 只做烟熏压暗，不篡改粗糙度数值；
- 每项的 `color_hex` 是原始 `diff.jpg` 的平均色，`appearance_hex` 是叠加 `tint` 后的近似呈现色；`roughness` 是 `rough.jpg` 的平均值（0–1），用作贴图未加载时的标量回退。

---

## 3. 运行时集成

### 3.1 材质 id → 样本映射（`material_map`）

| 现有目录材质 id | 样本 item | 覆盖 tint | 说明 |
| --- | --- | --- | --- |
| `mat_oak` | `floor_oak_natural_wide` | 样本自带 `#fff4e8` | 默认地板完成面（`finish_material_id` 缺省值） |
| `mat_gray_oak` | `floor_oak_natural_wide` | `#c4d8ec`（烟熏灰调色） | 卧室灰橡木分区 |
| `mat_herringbone` | `floor_herringbone_oak_smoked` | 样本自带 `#dcd5cb` | 卧室人字拼分区 |
| `mat_walnut` | `floor_walnut_dark` | 样本自带 `#93abf4` | **仅地面语境**；胡桃木家具仍走程序化材质 |
| `mat_stone_light` | `floor_limestone_cream` | 样本自带 `#fffaf0` | **仅地面分区语境**；台面 / 家具石材仍走程序化材质 |

此外，六个 `floor_*` 样本 id 本身就是合法地板材质 id，可直接写入 `floor_slabs[].finish_material_id` 或 `floor_zones[].material_id`（例如 `"floor_terrazzo_warm"`、`"floor_tile_microcement"`）。`preview.py` 目前只产出 `mat_stone_light` / `mat_herringbone` / `mat_gray_oak` 分区；厨卫瓷砖 / 微水泥的自动分区属于 preview 的后续接线（本任务未改 `preview.py`）。

### 3.2 `workbench.js`（Three.js 实时预览）

- `FLOORING_LIBRARY` 镜像 manifest 的 `items[]`（`tint`、`roughness`、`normalStrength`、`clearcoat`、`clearcoatRoughness`、`envMapIntensity`、`repeatM`、`files`）；`FLOORING_MATERIAL_MAP` 镜像 `material_map`。两处由测试与 manifest 逐字段比对，防止漂移。
- `makeFloorMaterial(id, { widthM, depthM, anisotropy })` 是地板表面唯一入口：
  - 命中样本库 → `makeFlooringMaterial` 创建 `MeshPhysicalMaterial`，先用程序化 `plankTexture()` 作为占位（`map` + `bumpMap`）；随后用 **`new THREE.TextureLoader()`** 从 `/assets/assets/flooring/<id>/` 懒加载 `diff.jpg` / `nor_gl.jpg` / `rough.jpg`；
  - `diff.jpg`：`colorSpace = THREE.SRGBColorSpace`，替换 `material.map`，颜色重置为 `tint`；
  - `nor_gl.jpg`：`colorSpace = THREE.NoColorSpace`，作为 `normalMap`，`normalScale` 取 `normalStrength`，并移除程序化 `bumpMap`；
  - `rough.jpg`：`colorSpace = THREE.NoColorSpace`，作为 `roughnessMap`，`material.roughness = 1.0`（Poly Haven 的 Rough 已是绝对值）；
  - 三者均 `wrapS = wrapT = THREE.RepeatWrapping`，`repeat = (widthM / repeatM, depthM / repeatM)`（每 `repeatM` 米重复一次），`anisotropy` 取渲染器 `getMaxAnisotropy()` 与 8 的较小值；
  - 贴图按 `itemId:kind` 全局缓存，每个材质克隆自己的 `Texture` 以独立设置 `repeat`。
- **回退**：贴图加载失败（`onError`）时仅标记 `state = "failed"`，不清空已有程序化 `map`/`bumpMap`；未知材质 id 或自定义 `#rrggbb` 继续走原有程序化染色木板（`proceduralFloorFallback`），行为与改动前一致。
- 应用位置：`addFloorSlab` 的地板完成面改用 `makeFloorMaterial(finishId, …)`；`addFloorZone` 对 `resolveFlooring(zone.material_id)` 命中的分区使用 `makeFloorMaterial`，其他材质保持 `makeMaterial` 原路径；`makeMaterial` 对直接传入的 `floor_*` id 也委托给 `makeFlooringMaterial`。
- 状态事件（可选监听）：
  ```js
  window.addEventListener("rd:flooring-status", (event) => {
    const { loaded, total, failed, pending } = event.detail;
    // 每张 diff / nor_gl / rough 加载成功或失败各派发一次
  });
  ```
- 与 assets-lead 的 GLTF 改动兼容：本次只在材质工厂与两个地板方法处插入代码，未触碰 `MODEL_LIBRARY`、`GLTFLoader` 与模型回退逻辑。

### 3.3 `blender_worker.py`（Cycles 写实渲染）

- 新增 `FLOORING_LIBRARY`、`FLOORING_MATERIAL_MAP`、`FLOORING_MATERIAL_TINTS`（与 manifest 同步，测试用 AST 解析校验）。
- `flooring_directory()` 解析贴图目录：优先环境变量 `DESIGN_FLOORING_DIR`；否则用 `Path(__file__).parent / "web/assets/flooring"`；当 worker 因非 ASCII 安装路径被 `blender.py` 复制到临时目录时，回退为从工作目录与 `sys.path` 逐级向上查找 `src/residential_design/web/assets/flooring`。
- `apply_flooring_textures(mat, item_id, tint_override=None)`：在已有程序化材质的 `Principled BSDF` 上追加节点并改接：
  - `ShaderNodeTexCoord(Object)` → `ShaderNodeMapping(Scale = 1/repeat_m)` → 各 `ShaderNodeTexImage`（Object 坐标以米为单位，顶面 X/Y 即 U/V，因此 1 次重复 = `repeat_m` 米）；
  - `diff.jpg`（`sRGB`）→ 可选 `MixRGB(MULTIPLY, tint)` → `Base Color`；
  - `nor_gl.jpg`（`Non-Color`）→ `ShaderNodeNormalMap(Strength = normal_strength)` → `Normal`；
  - `rough.jpg`（`Non-Color`）→ `Roughness`；
  - `Coat Weight` 设为样本 `clearcoat`；图片 `pack()` 进 `.blend`，保存的场景自包含。
  - **回退**：`diff.jpg` 缺失或加载失败立即 `return False`，不改接任何输入，程序化材质原样保留；法线 / 粗糙度单独缺失时只接入已存在的贴图。
- `floor_slab_finish_material(identifier, tone_hex=None)`：楼板完成面先用原 `wood_floor_material`（砖排木板 + 噪声木纹 + 缝 bump）生成回退底材，再尝试套用样本贴图；自定义 `#rrggbb` 不走样本库。
- `floor_zone_material(identifier)`：地面饰面分区使用**独立命名** `Floor zone <identifier>` 的材质，避免把地砖贴图污染到共用 `mat_stone_light` / `mat_herringbone` 的家具与台面；未映射的材质仍回退到 `catalog_material(identifier)`。
- `add_decorations` 等家具逻辑未因地板改动而改变。

### 3.4 静态验证命令（轻量）

```powershell
.venv\Scripts\python.exe -m pytest tests/test_flooring_library.py -q
.venv\Scripts\python.exe -m ruff check tests/test_flooring_library.py src/residential_design/blender_worker.py
Copy-Item src\residential_design\web\workbench.js $env:TEMP\wb_check.mjs -Force
node --check $env:TEMP\wb_check.mjs
```

真实浏览器 / Blender 渲染验证由 lead 在 CPU 温度允许时单独执行（本任务不启动 Blender / 浏览器）。

---

## 4. 如何替换成地板公司真实样本

> 贴图替换的前提：已取得地板公司对样本贴图（照片 / PBR 扫描）用于本项目渲染的书面授权或许可。`brand_references` 里的官网规格只解决「选型映射」，不包含任何品牌图片。

### 4.1 字段约定（每个 `items[]` 条目）

| 字段 | 类型 | 说明与真实样本填写建议 |
| --- | --- | --- |
| `id` | string | `floor_<系列>_<色/工艺>`，小写蛇形；同时是贴图文件夹名，全库唯一 |
| `display_name` | string | 客户可读名称，例如「圣象 WEQ9955Y-CD 白蜡木拉丝套色」 |
| `category` | enum | `engineered_wood` / `herringbone` / `laminate` / `porcelain` / `stone` / `microcement` |
| `subcategory` | string? | 可选，如 `terrazzo` |
| `brand` / `series` / `sku` | string | 替换为真实品牌名、系列名、官网型号；同时把 `sample_only` 改为 `false`、`sku` 不再需要 `SAMPLE-` 前缀（测试会据此放宽占位校验） |
| `color` / `color_hex` / `appearance_hex` | string | 中文色名 / 样本平均色 / 叠加调色后的呈现色 |
| `finish` | string | 表面工艺，如「拉丝套色」「手刮拉丝」「哑光木蜡油」「柔光釉面」 |
| `plank_size_mm` | object | `{length, width, thickness}`，单位 mm；真实规格直接照样本填写（如 `{910,125,12}`）。无缝类可加 `seamless: true` 并把 `length/width` 记为批刮单元 |
| `pattern` | string | `straight_plank` / `herringbone` / `chevron` / `random_ashlar_tile` / `terrazzo_speckled` / `seamless_troweled` 等；决定客户看到的铺法描述 |
| `layout_direction` | string | 铺贴方向中文说明：沿长边通铺 / 45° 人字拼 / 工字拼 / 斜铺 45° / 无缝批刮等 |
| `layout_rotation_deg` | number | 建议默认旋转角（度）；实际分区仍由 `floor_zones[].rotation_deg` 驱动 |
| `roughness` | number | `rough.jpg` 的平均值（0–1），贴图缺失时的标量回退；真实样本不要手填「看起来的」值，用脚本统计 |
| `tint` | hex | 真实样本请填 `"#ffffff"`（原色呈现）；只有需要对 CC0 占位做调色时才填其他颜色 |
| `normal_strength` / `clearcoat` / `clearcoat_roughness` / `env_map_intensity` | number | 法线强度 / 清漆权重与粗糙度 / 环境反射强度；拉丝套色木地板清漆建议 0.06–0.16，哑光石材 0.04 左右 |
| `repeat` | object | `{"tile_size_m": 实际贴图覆盖边长(米), "source_tile_mm": 同值毫米, "note": 说明}`；真实扫描若有物理尺寸（如 1.2 m 扫描范围）按实测填写 |
| `resolution` | object | `{"label":"1k","width":1024,"height":1024,"format":"JPEG"}`；真实样本若用 2k 需同步改宽高并确认总预算 <20 MB |
| `texture_base` / `textures` | string / object | 见 4.2；`textures` 的 `diff/nor_gl/rough/arm` 各含 `file/path/web/size/sha256/md5/channel/width/height` |
| `size` / `sha256` | number / hex | 四张图字节数之和 / bundle digest（`diff:sha256\n`… 顺序拼接后的 SHA-256，算法见 manifest `integrity`） |
| `source` | object | 真实样本写 `{provider: 品牌或供应商, asset_id, asset_name, url, authors, license, license_url, retrieved}`；CC0 样本保持 Poly Haven 字段 |
| `license` | string | CC0 占位为 `CC0-1.0`；品牌授权样本按实际授权填写（例如 `Brand-Sample-License` 并在 `license_url`/`notes` 写明授权范围） |
| `texture_source` / `brand_texture_status` | string | CC0 占位为 `CC0-1.0 placeholder — …` / `placeholder_pending_authorization`；授权样本改为 `licensed brand sample` / `licensed` |
| `brand_reference` | array | 选型参考链接（`ref_id`、`match`、`note`），可为空数组 |

### 4.2 贴图目录与命名

```
src/residential_design/web/assets/flooring/<item_id>/
  diff.jpg      # sRGB 基色，JPEG
  nor_gl.jpg    # OpenGL (+Y) 切线空间法线，Non-Color
  rough.jpg     # 灰度粗糙度，Non-Color
  arm.jpg       # R=AO, G=Roughness, B=Metalness（可选；缺失不影响运行时，但 manifest/测试要求四张齐全）
```

- 每张图 1k（1024×1024）优先；确需 2k 时总包体仍须 <20 MB，并同步更新 `resolution`、`size`、`sha256`、`md5` 与 `textures[*].width/height`。
- 命名固定为 `diff.jpg` / `nor_gl.jpg` / `rough.jpg` / `arm.jpg`；不要放 4k、PNG、预览图或源文件到该目录（测试会检查目录内文件集合）。
- 法线必须是 OpenGL 约定（绿色通道 +Y）；若供应商给的是 DirectX 法线（`nor_dx`），需翻转绿色通道后另存为 `nor_gl.jpg`，不要只改文件名。
- 若供应商只给 Base Color，可先只放 `diff.jpg` 并删除对应 `nor_gl/rough/arm` 条目；运行时会优雅降级，但需同步调整测试的「四图齐全」断言。

### 4.3 替换步骤

1. **取得授权**：记录品牌方许可的样本范围、可用场景与有效期。
2. **建档**：在 `web/assets/flooring/` 新建 `<item_id>/`，放入四张标准命名贴图。
3. **计算校验**：脚本统计每张图的 `size`、`md5`、`sha256`、像素尺寸，以及 `rough.jpg` 的平均值填入 `roughness`、`diff.jpg` 平均值填入 `color_hex`。
4. **更新 manifest**：修改 `data/flooring_library.json` 的 `items[]`（可整条替换 CC0 占位条目或新增），更新 `item_count`、`total_size_bytes`、`categories_covered`、`direct_floor_ids`；如新增了目录材质映射，同时更新 `material_map`。
5. **同步两个运行时镜像**（测试会逐字段比对，漏改即失败）：
   - `web/workbench.js`：`FLOORING_LIBRARY[<id>]`（`tint`、`roughness`、`normalStrength`、`clearcoat`、`clearcoatRoughness`、`envMapIntensity`、`repeatM`、`files`）与 `FLOORING_MATERIAL_MAP`；
   - `blender_worker.py`：`FLOORING_LIBRARY[<id>]`（`tint`、`repeat_m`、`roughness`、`normal_strength`、`clearcoat`、`files`）、`FLOORING_MATERIAL_MAP`、`FLOORING_MATERIAL_TINTS`。
6. **如需把真实型号暴露给客户选择**：在 `brand_references` 增补规格条目，并在对应 item 的 `brand_reference` 里注明 `match`（`closest_wide_plank_spec` / `color_finish_reference_only` 等）与 `note`；把该 item 的 `brand_texture_status` 改为 `licensed`、`sample_only` 改为 `false`。
7. **更新测试期望**：`tests/test_flooring_library.py` 中 `REQUIRED_IDS`、占位品牌断言（`sample_only is True`、`SAMPLE-` 前缀）与 `test_brand_references_are_spec_only_placeholders` 需按「占位 / 已授权」分类调整；建议保留至少 4 套 CC0 样本作为离线回退。
8. **验证**：跑 `pytest tests/test_flooring_library.py -q`、`ruff check`、`node --check`；由 lead 在浏览器与 Blender 中目视确认真实样本的色温、反射、板缝方向与比例，并检查 `rd:flooring-status` 的 `failed == 0`。

### 4.4 示例：新增一个已授权真实样本

```json
{
  "id": "floor_powerdekor_weq9955y_cd",
  "display_name": "圣象 WEQ9955Y-CD 多层实木复合 · 白蜡木拉丝套色",
  "category": "engineered_wood",
  "brand": "圣象",
  "series": "（以官网/授权资料为准）",
  "sku": "WEQ9955Y-CD",
  "sample_only": false,
  "color": "烟熏白蜡木（以授权实拍为准）",
  "color_hex": "#7a6350",
  "finish": "拉丝套色",
  "plank_size_mm": {"length": 910, "width": 125, "thickness": 12, "veneer_mm": 0.6},
  "pattern": "straight_plank",
  "layout_direction": "沿房间长边通铺（+X）",
  "layout_rotation_deg": 0,
  "roughness": 0.42,
  "tint": "#ffffff",
  "normal_strength": 0.9,
  "clearcoat": 0.08,
  "clearcoat_roughness": 0.3,
  "env_map_intensity": 0.7,
  "repeat": {"tile_size_m": 1.0, "source_tile_mm": 1000, "note": "按授权扫描实际覆盖边长填写"},
  "resolution": {"label": "1k", "width": 1024, "height": 1024, "format": "JPEG"},
  "texture_base": "src/residential_design/web/assets/flooring/floor_powerdekor_weq9955y_cd",
  "textures": {"diff": {"file": "diff.jpg", "path": "…/diff.jpg", "web": "/assets/assets/flooring/floor_powerdekor_weq9955y_cd/diff.jpg", "size": 0, "sha256": "…", "md5": "…", "width": 1024, "height": 1024}, "nor_gl": {"…": "…"}, "rough": {"…": "…"}, "arm": {"…": "…"}},
  "size": 0,
  "sha256": "…",
  "source": {"provider": "圣象（授权样本）", "asset_id": "WEQ9955Y-CD", "url": "https://www.powerdekor.com.cn/107/pn7/", "authors": ["品牌授权样本"], "license": "Brand-Sample-License", "license_url": "（授权文件编号/链接）", "retrieved": "YYYY-MM-DD"},
  "license": "Brand-Sample-License",
  "texture_source": "licensed brand sample — 待粘贴授权扫描贴图后替换占位数值",
  "brand_texture_status": "licensed",
  "brand_reference": [{"ref_id": "powerdekor-WEQ9955Y-CD", "match": "exact_model", "note": "真实型号，贴图待授权后替换"}],
  "notes": "仅作字段示例；未取得授权前请继续使用 CC0 占位条目。"
}
```

---

## 5. 真实品牌样本映射（规格参考，贴图仍为 CC0 占位）

以下型号与规格由 lead 从品牌公开官网页面采集（2026-12-22），写入 manifest 的 `brand_references`，每个条目均标注 `asset_status: "spec_reference_only"`、`texture_source: "CC0 placeholder (Poly Haven 1k JPEG; no brand imagery bundled)"`、`texture_status: "品牌样本贴图待授权替换"`。**本库没有下载、复制或使用这些品牌的任何图片/贴图；页面规格与在售状态请以官网为准。**

| ref_id | 品牌 | 型号 / 系列 | 结构 / 材种 | 规格 (mm) | 面层 / 工艺 | 环保等级 | 官网 URL | 建议映射到的 CC0 样本 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `powerdekor-WEQ9955Y-CD` | 圣象 | WEQ9955Y-CD | 多层实木复合 / 白蜡木 | 910 × 125 × 12，面层 0.6 mm | 拉丝套色 | E0 | https://www.powerdekor.com.cn/107/pn7/ | `floor_walnut_dark`（仅深色套色工艺参考；原型号为白蜡木，非胡桃木） |
| `powerdekor-WHQ8164L-CD` | 圣象 | WHQ8164L-CD | 栎木 | 499 × 288 × 15，面层 1.2 mm | 拉丝套色 | — | https://www.powerdekor.com.cn/107/pn7/ | `floor_herringbone_oak_smoked`（栎木色系 / 拉丝套色参考；原型号非人字拼） |
| `powerdekor-EAL5074L-CD` | 圣象 | EAL5074L-CD | （材种以官网为准） | 1223 × 195 × 15 | 木纹面 | E0 | https://www.powerdekor.com.cn/107/pn7/ | `floor_oak_natural_wide`（**最接近的宽板规格**：195 mm 宽） |
| `powerdekor-WFQ9668L-CD` | 圣象 | WFQ9668L-CD | 栎木 | 1210 × 165 × 15，面层 0.6 mm | （以官网为准） | — | https://powerdekor.com.cn/107/pn6 | `floor_oak_natural_wide`（栎木宽板规格参考） |
| `nature-3739` | 大自然 | 温馨 手作系列 | 实木 / 栎木（白橡） | 910 × 153 × 18 | 手作面，工字拼 | — | https://www.nature-cn.cn/productview/3739.html | `floor_oak_natural_wide`（本色直铺橡木参考） |
| `der-272` | 德尔 | 臻境3号 | 纯实木 / 栎木 | 910 × 124 × 18 | 手刮拉丝 | — | https://der.com.cn/index.php/product/detail/272.html | `floor_herringbone_oak_smoked`（橡木手刮表面工艺参考；原型号非人字拼） |
| `der-SFR06` | 德尔 | 阿维尼翁之曲 SFR06 | 地热实木 / 栎木 | 900 × 116 × 18 | 手刮 | — | https://der.com.cn/index.php/product/detail/180.html | `floor_oak_natural_wide`（本色手刮橡木参考） |

使用建议：

- 客户说「我要圣象 EAL5074L-CD」时，当前先用 `floor_oak_natural_wide` 的 CC0 橡木宽板贴图占位，并按真实规格（1223 × 195 × 15 mm）向客户说明这是**外观近似**；取得授权样本贴图后按第 4 节替换为专属 `floor_powerdekor_eal5074l_cd` 条目。
- 人字拼（`floor_herringbone_oak_smoked`）暂无采集到的人字拼真实型号，`brand_reference` 仅列栎木色系/工艺参考并明确标注「原型号非人字拼」，不把直铺/工字拼型号冒充人字拼。
- 石材、水磨石、微水泥三类暂无对应真实品牌规格，保持纯 CC0 占位。
- 真实样本替换后，manifest 中 `brand_references` 的规格字段可直接复用为 item 的 `brand/sku/plank_size_mm/finish`；`veneer_mm`、`grade` 等额外字段可原样保留在 item 或 `notes` 中。

---

## 6. 测试覆盖与已知限制

`tests/test_flooring_library.py`（9 个用例，纯静态）：

1. manifest 顶层 schema、版本、许可、4–6 套上限、id 唯一；
2. 每条 item 的必填字段、占位品牌标记、CC0 来源与作者、1k 分辨率；
3. 24 张贴图逐一存在、`size`/`md5`/`sha256` 与 API 记录一致、JPEG SOF 尺寸为 1024×1024、bundle digest；
4. 总包体 = 12,179,624 B ≤ 20 MiB，目录内无孤儿文件/目录；
5. 类别覆盖：木地板 + 人字拼 + 瓷砖（水磨石）/ 石材 / 微水泥三类；
6. `brand_references` 七条规格与占位声明（不冒充授权贴图）；
7. `workbench.js`：TextureLoader、色彩空间、重复、各向异性、状态事件、回退分支、slab/zone 调用点、JS 镜像与 manifest 逐字段一致；
8. `blender_worker.py`：Image Texture → Principled BSDF、Non-Color、回退逻辑、AST 镜像与 manifest 一致、分区材质不污染目录材质；
9. 文档覆盖清单、许可、替换字段与品牌映射。

已知限制 / 剩余风险：

- **真实品牌样本贴图需用户 / 地板公司提供并授权**：当前 6 套均为 CC0 占位，外观与真实品牌型号只是色系/工艺近似；`brand_references` 仅为公开官网规格，页面信息可能随品牌更新。
- 贴图为 1k：大平层广角近距离时木纹与石材细节不如 2k/4k；若升级 2k 需重新核算 <20 MB 预算与移动端显存。
- `arm.jpg` 已打包并校验，但 Three.js 与 Blender 当前只消费 `diff/nor_gl/rough`；AO / Metalness 打包通道尚未接线。
- 浏览器端贴图加载是异步的：极短时间内可能先看到程序化木板再切换为 PBR；加载失败会保留程序化回退并派发 `failed` 计数。
- Blender 侧 `apply_flooring_textures` 仅做了语法与静态校验，尚未在本任务内实际启动 Blender 渲染验证节点连线与色彩空间；由 lead 在 CPU 温度允许时单独运行确认。
- `preview.py` 未修改：厨卫瓷砖 / 微水泥分区需后续由 preview 输出 `floor_terrazzo_warm` / `floor_tile_microcement` 等 `material_id` 才会自动出现在场景中（当前可直接作为默认楼板 `finish_material_id` 或已有分区材质 id 使用）。
