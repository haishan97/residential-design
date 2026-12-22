# 写实渲染与 3DGS→Blender 质感改造方案（Realism Plan）

> 版本：Residential Design v0.4.0 · Realism Lead 审查稿（2026-12-22）
> 范围：`src/residential_design/web/workbench.js`、`src/residential_design/blender_worker.py`、
> `src/residential_design/plugins/builtin/capture_to_asset.py`、`asset_provider.py`、`config.py` 的 gaussian 配置。
> 方法：**只读静态审查**。按热管理约束未运行 Blender、浏览器或全量 pytest，未修改渲染代码。
> 快照：`workbench.js` sha256 `25B5128A44CF…`（约 2906–2911 行）、`blender_worker.py` sha256 `2C680E3A66DA…`（2165 行）、
> `capture_to_asset.py` sha256 `E10EFFDC209B…`（247 行）。flooring-lead 正在并行改这两个渲染文件，
> **下文行号是审查时快照**，合并时请以函数名/唯一代码片段为锚点。
>
> **并行变更补记（审查期间 flooring-lead 已落地）**：审查结束后两文件已更新为
> `workbench.js` sha256 `3C3D3AD756E1…`（3141 行）、`blender_worker.py` sha256 `A39EEEA0F5C1…`（2366 行），
> 新增地板样本库 PBR 接入（见 §1.4）。§1.1/§1.2 的行号与“地板仍为程序化”的描述是**合并前快照**，
> 地板相关现状以 §1.4 为准；其余结论（光照/AO/后期/景深/3DGS）在合并后代码上复核仍成立，
> 本方案的所有 P0 锚点（函数名/唯一片段）在当前文件中仍存在（由 `tests/test_realism_contract.py` 校验）。
>
> **P0 落地记录（第二轮，2026-12-22，realism-lead 获得写权后）**：W1/W2/W3、B1/B2/B3 已合入；
> W4 未改任何默认值，仅新增可选校准钩子 `lookCalibration`。落地后快照：
> `workbench.js` sha256 `CA2C4B510151…`（3244 行）、`blender_worker.py` sha256 `5DFA044ED211…`（2499 行）。
> 代码级验证通过（`tests/test_realism_contract.py` 23 passed、`ruff`、`node --check`、相关静态测试），
> **浏览器截图与 Blender 实机渲染验收仍未执行**（见 §7）。

## 0. 结论摘要

1. 当前 WebGL 与 Blender 都已具备“干净的暖调建筑可视化”底盘：PBR 材质库、PMREM 环境、PCFSoft 阴影、ACES/AgX、
   Nishita 天空、Principled 程序化凹凸与粗糙度扰动、EEVEE 景深都已存在。**不是空白起点**。
2. 但离“相机高斯重建 → Blender 的照片级真实感”仍有结构性差距，观感短板集中在：
   **① 没有真正的间接光/环境遮蔽/接触阴影；② IBL 与场景/天气/窗位无关；③ 程序化微表面分辨率与物理贴图缺失；
   ④ 预览（ACES 0.78）与成图（AgX −0.15）两套色彩管线；⑤ 真实资产覆盖极低且 Blender 完全不用那 7 个 CC0 扫描模型；
   ⑥ 3DGS 采集链路只落 metadata/placeholder，真实 splat 资产为 0，Blender 5.2 的原生导入能力未实测。**
3. **仅靠程序化无法达到照片级。** 程序化能消除“卡通/塑料/积木”的低级感（P0/P1 可做），
   但要接近“真实照片重建”的观感，必须引入**真实采集数据**：实测 HDRI、摄影测量/扫描 PBR 资产、
   地板公司样本库的实物扫描贴图（albedo/normal/roughness/AO/height），以及真正做全局光照的渲染路径。
4. 3DGS 资产链路现状必须如实表述：`capture-to-asset` 在未配置 provider 时明确保存 `placeholder-capture`；
   配置 provider 后也只登记 `spec.glb_url + point_count` 元数据，**不下载、不校验、不进入 WebGL/Blender 渲染**。
   官方 Blender 开发者博客（2026-10-30）把原生 Gaussian splat 导入/渲染归入 **Blender 5.3**（初始支持）；
   本项目目标是 **Blender 5.2**，在实机 RNA 探针通过前一律按“不支持/禁用”处理，不得假定、不得伪造。

---

## 1. 现状评估

### 1.1 WebGL 工作台（`workbench.js`，Three.js r179，r179 含 `AgXToneMapping` / `NeutralToneMapping` / `RectAreaLight` / `PMREMGenerator`）

| 项目 | 现状（文件:行，审查快照） | 评价 |
|---|---|---|
| 渲染器 | `WebGLRenderer({antialias:true, alpha:false, preserveDrawingBuffer:true, powerPreference:"high-performance"})` L798-804；`setPixelRatio(min(dpr,2))` L805 | MSAA 抗锯齿在；`preserveDrawingBuffer` 方便截图但有性能代价 |
| 色彩/色调映射 | `outputColorSpace = SRGBColorSpace` L808；`toneMapping = ACESFilmicToneMapping` L809；`toneMappingExposure = 0.78` L810；实际曝光由 `applyEnvironment()` 用 `look.exposure` 覆盖 L928 | ACES 高光滚降偏硬、暖木易偏橙；与 Blender 的 AgX 不一致 |
| 阴影 | `shadowMap.enabled = true`，`PCFSoftShadowMap` L806-807；仅 `sun`（DirectionalLight）`castShadow = true`，`mapSize 2048²`，`bias -0.00035`，`normalBias 0.025`，`radius 3.5` L886-892；阴影视锥 `±span*0.74`、`near .5`、`far span*3.4` L1013-1017 | 只有太阳投影；`fill`、`HemisphereLight`、环境贴图、所有筒灯/吊灯/台灯 PointLight 都**不投影**（L893-894、L2609-2610、L1472）→ 室内家具“漂浮”、无接触暗部 |
| 环境光/IBL | `buildStudioEnvironment()`：512×256 canvas 画暖色渐变 + 3 个径向柔光箱 → `CanvasTexture` 标 `EquirectangularReflectionMapping`/sRGB → `PMREMGenerator.fromEquirectangular()` L837-881；`scene.environment = this.studioEnv`、`environmentIntensity = look.envIntensity`（夜间 ×0.5）L917-920 | 是“暖摄影棚”而非场景 HDRI：所有天气/房间/窗向共用同一张环境，只改强度；无环境遮蔽，室内墙面/角落被环境均匀照亮；`try/catch` 失败时 `studioEnv=null` 静默失去 IBL（L872-879） |
| 背景 | `scene.background = gradientTexture(look.bgTop, look.bgBottom)` L916；8×256 两段竖直渐变 CanvasTexture L550-569 | 背景与照明环境不是同一张图；窗外/玻璃后只有色块渐变 |
| 光源 | `HemisphereLight(0xfff5e6, 0x9a8a76, 0.52)` L884-885；`sun` DirectionalLight `(0xfff0da, 2.5)` L886；`fill` DirectionalLight `(0xffe9d2, 0.38)` L893；台灯 `PointLight(0xffb774, 3.2, 3.8, 2)` L1472；灯具 `PointLight(color, power_w*1.9, 8.5, 1.8)` 每灯一个、`castShadow=false` L2609-2611 | 无面光源（窗、灯带）；灯具发光靠镜片 `emissiveIntensity 2.2` L2596，但无 bloom/glare，亮盘边缘生硬 |
| 光照预设 | `LIGHT_LOOKS` L732-753：daylight `sun 2.2 / hemi .30 / fill .20 / envIntensity .44 / exposure .78`；golden `1.9/.34/.28/.48/.9`；studio `1.0/.62/.45/.8/.86`；rainy `.55/.62/.25/.72/.88`；night `.02/.18/.04/.16/1.05`；`pickLook()` L755-761 | 参数是手调美术值；夜间只是把太阳关掉 + 环境×0.5，没有室内灯成为主光后的亮度重标定 |
| 材质库 | `MATERIAL_LIBRARY` 18 项 L54-73 + `ACCENTS` L77-107；`makeMaterial()` L575-627：clearcoat/sheen/transmission 任一 >0 → `MeshPhysicalMaterial`，否则 `MeshStandardMaterial`；木/石挂 `map`+`bumpMap`，布/皮挂 `bumpMap` | 参数本身合理（详见 §1.1.1），但全部是常量，无贴图级粗糙度/法线/AO 变化 |
| 程序化贴图 | `woodGrainCanvas` 256² sRGB、`stoneCanvas` 256² sRGB、`weaveCanvas/leatherCanvas/brushedCanvas/plasterCanvas` 128² 线性 L364-494；`cachedTexture` L349-361 `anisotropy=4`；`makeMaterial` L603-613 | 分辨率低、每种材质只有一张通用噪声；`map` 与 `bump` 同名时（wood/stone）**同一张 sRGB 纹理既当颜色又当高度**，色彩空间不对；UV `repeat=1` 按物体 0–1 铺，不同尺寸家具纹理密度不一致；无 roughnessMap/normalMap/aoMap |
| 地板（审查快照，已被 §1.4 取代） | `plankTexture()` 512² canvas L508-548（anisotropy 8）；`addFloorSlab()` L1071-1096：`repeat(width/1.9, depth/1.9)`、`MeshStandardMaterial roughness .44 / envMapIntensity .7`、`finishColor.lerp(灰,.38).multiplyScalar(.8)`；`addFloorZone()` L1098-1106 用 `MATERIAL_LIBRARY` 材质 | 审查时为程序化木板；flooring-lead 随后已接入 CC0 PBR 地板贴图，见 §1.4（仍是 CC0 占位，不是品牌授权实物样本） |
| glTF 真实资产 | `MODEL_LIBRARY` 12 条绑定 L130-221 → 7 个 Poly Haven CC0 模型；`src/residential_design/data/model_library.json`：`resolution 1k`、`model_count 7`、`total_triangles 61831`、`total_bytes 12035828`、`total_files 38`；`src/residential_design/web/assets/models/` 实有 7 gltf + 7 bin + 24 jpg（1024²） | 只有单椅/休闲椅/茶几/边柜/吊灯/边几/盆栽 7 件是真实扫描；沙发、床、餐桌、窗帘、地毯、厨卫、硬装仍是程序化；1k 贴图近景不足 |
| glTF 材质处理 | `cloneModelMaterial()` L256-270：克隆材质、`envMapIntensity` 来自绑定（均 1.0）、按 `material_overrides` 改 emissive/roughness/metalness/envMapIntensity；`prepareModelTemplate()` L1629-1652 开 cast/receiveShadow；`instantiateModel()` L1685-1759 可非均匀 `stretch` 缩放 | 保留了原始 PBR 贴图；但 `stretch` 会把法线/纹理各向异性一起拉伸；未统一设置各向异性过滤/`envMapIntensity` 分级；GLTF 替换时 `root` 子节点全部清空（L1774-1779） |
| 相机/镜头 | `PerspectiveCamera(42, 1, 0.03, 300)` L796；`fov_deg` 转竖直 FOV 夹在 28–105 L2866-2870；`OrbitControls` | 无景深、无暗角、无镜头光晕、无胶片颗粒 |
| 后处理 | `animate()` 仅 `controls.update(); renderer.render(scene, camera)` L2872-2876；`web/vendor/` 只有 three、OrbitControls、GLTFLoader、BufferGeometryUtils、lucide，无 `EffectComposer/RenderPass/GTAOPass/UnrealBloomPass/BokehPass/OutputPass` | 没有 AO/SSAO/GTAO、接触阴影、SSR/平面反射、Bloom、DOF、暗角、调色、降噪、颗粒 |

#### 1.1.1 WebGL 材质参数摘录（L55-72、L78-106）

- `mat_oak`：roughness 0.46，clearcoat 0.10 / coatRough 0.32，`map:wood`、`bump:wood` 0.06；`mat_walnut` 0.42 / 0.14 / 0.28；`mat_gray_oak` 0.50 / 0.10 / 0.34；`mat_herringbone` 0.48 / 0.10 / 0.34。
- `mat_linen_green`：roughness 0.88，sheen 0.45，sheenColor `0xfff4e4`，sheenRoughness 0.62，weave bump 0.12；`mat_linen_warm` 0.90 / sheen 0.50 / 0.60；`mat_fabric_gray/terracotta` 0.90 / sheen 0.40 / 0.64 / bump 0.11。
- `mat_stone_light`：roughness 0.40，clearcoat 0.06 / 0.24，stone map+bump 0.07；`mat_cabinet_white` 0.36，clearcoat 0.18 / 0.18，plaster bump 0.012。
- `mat_metal_black`：roughness 0.34，metalness 0.85，brushed bump 0.04；`mat_glass`：roughness 0.06，transmission 0.90，ior 1.46，opacity 0.40（同时 `transparent:true, depthWrite:false, DoubleSide`，见 L594-602）。
- `mat_leather_black/brown/cream`：roughness 0.40–0.42，clearcoat 0.20–0.25 / 0.30–0.32，leather bump 0.07；`mat_paint_*`：roughness 0.78–0.80，plaster bump 0.028。
- `ACCENTS`：`__brass` metalness 0.88 / roughness 0.30；`__porcelain` roughness 0.14 / clearcoat 0.30 / 0.10；`__rugField` roughness 0.96 / sheen 0.35 / weave bump 0.26；`__curtain` roughness 0.92 / sheen 0.40 / doubleSide；`__wall` 0.92 / plaster bump 0.035；`__ceiling` 0.94 / 0.025。
- 结论：数值覆盖了 sheen/clearcoat/transmission 等物理通道，方向正确；短板是**没有真实贴图空间变化**，以及若干硬编码表面仍是纯色 `MeshStandardMaterial`（如 `addBox` L1197 roughness 0.78 无贴图、踢脚线 `__skirting` roughness 0.50 无 bump）。

### 1.2 Blender 原生 Worker（`blender_worker.py`，目标 Blender 5.2，2165 行）

| 项目 | 现状（行号） | 评价 |
|---|---|---|
| 引擎 | `configure_scene()` L1815-1819：只设 `BLENDER_EEVEE_NEXT`（异常才回退旧 `BLENDER_EEVEE`）；全文 0 处 Cycles | 没有路径追踪分支；EEVEE 的“真实感”依赖屏幕空间光追 + 探针，默认无真正全局光照 |
| 分辨率/采样 | final `1600×1024`、standard `1120×720`，PNG RGBA L1820-1825；`taa_render_samples` 96 / 48，`taa_samples` 32 L1828-1836 | final 约 1.6MP，对“照片级”偏低；TAA 96 尚可 |
| 光追/AO/阴影设置 | L1828-1841 用 `setattr` 循环设置 `use_raytracing=True`、`use_shadows=True`、`use_raytraced_shadows=True`、`use_gtao=True`、`use_ssr=True`、`use_ssr_refraction=True`，每个属性 `except AttributeError: pass` | **关键问题**：`use_gtao / use_ssr / use_ssr_refraction / use_raytraced_shadows` 是旧 EEVEE 属性，EEVEE Next 已移除/改名，异常被静默吞掉；真正生效的 `eevee.ray_tracing_options`（`resolution_scale`、`screen_trace_quality`、`trace_max_roughness`、`use_denoise`、`denoise_spatial/temporal/bilateral`）与 `fast_gi_*`、`shadow_ray_count/step_count` 均未设置。**代码里写了 AO/SSR 不等于运行时有 AO/SSR** |
| 降噪 | 全文 0 处 `denois`/`use_denoising`/OIDN | EEVEE 只靠 TAA 累积；光追的时空降噪未开；若引入 Cycles 必须补 OIDN |
| 世界/IBL | `Residential daylight` Background L1842-1857：sunny `(0.58,0.50,0.41)×0.40`、cloudy `×0.34`、rainy `×0.22`、night `×0.08`，关日光时强度 ≤0.10；仅 `sunny && daylight` 时新建 `ShaderNodeTexSky`：`sky_type="NISHITA"`、`sun_elevation=30°`、`sun_rotation=150°`、`altitude=40`、`air_density=1.25`、`dust_density=2.4`，背景强度 0.30（L1858-1873） | 无 HDRI；非晴天是纯色环境；Nishita 太阳方位是硬编码，与 SUN 灯旋转 `(27°,−21°,−31°)`（L1948）**互不关联**，天空太阳与主光方向可能矛盾；无世界探针/窗口 portal |
| 直接光/补光 | SUN：sunny 2.9 / cloudy 0.9 / rainy 0.3 / night 0，色 `(1,.93,.84)`，`angle` 晴天 4.5° 否则 22°，旋转固定 L1941-1948；`Warm interior bounce` POINT 位于 `(0.38w, .70h, .30d)`，能量 260（非晴天 190，关日光 0），色 `(1,.91,.80)`，`shadow_soft_size=min(1.6,size*.16)` L1949-1955；每灯具 POINT：`power_w*9`，重点光 `(1,.74,.52)` / 基础光 `(1,.86,.70)`，soft size .28/.42 L1956-1971；`Presentation key light` AREA DISK size 3.6，色 `(1,.90,.78)`，能量 220（楼梯）/110（人眼）/0（总览），位置跟相机-目标中点 y=2.7 L2067-2072、L2118-2128 | 260W 无遮挡点光充当“反弹”，本质是假 GI，会把室内打平；跟随相机的面光是非物理补光，削弱体积与层次；无光探针/辐照体积 |
| 色彩管理 | `view_settings.view_transform="AgX"`、`look="AgX - Medium High Contrast"`、`exposure=-0.15` L1875-1886；无白平衡/曲线/看色 | 成图色调方向正确；但 `tests/test_interior_style.py:241-242` 锁死了 look 与 exposure 字面量，调整需同步改测试 |
| 程序化材质 | `MATERIAL_PRESETS` 18 项（线性 RGB、roughness、metallic、texture kind）L27-46；`MATERIAL_FINISH`（clearcoat, coat rough, sheen, sheen rough）L51-70；`MATERIAL_SECONDARY` L74-93；`TEXTURE_RECIPES` L102-111（见下表）；`principled_material()` L122-223：Object 坐标 → `ShaderNodeTexNoise`（3D）→ `ShaderNodeValToRGB` ColorRamp → Base Color；Noise Fac → `ShaderNodeBump` → Normal；Noise Fac → `ShaderNodeMapRange` → Roughness；Principled 输入通过 `Coat Weight` / `Coat Roughness` / `Sheen Weight` / `Sheen Roughness` 写入；木纹仅 `Mapping.Scale=(0.16,1,1)` 拉伸；`catalog_material()` L256-282；`wood_floor_material()` L285-362 | 有 bump + 粗糙度扰动，比纯色强；但全部是单层 3D 噪声，没有贴图级微表面（毛孔、织纹、矿物颗粒、年轮导管），没有各向异性、没有位移、没有 AO 贴图；`wood_floor_material` 用 `ShaderNodeTexBrick`（offset .5、mortar .0035、brick width 1.42、row height .165）+ 拉伸 Noise（scale 9、detail 8、distortion 1.6），roughness .34–.52，coat .12，bump .16/.006 |
| 真实资产 | 全文无 `import_scene` / `gltf` / `bpy.ops.import_*`；所有家具由 `add_sofa/add_bed/add_table/add_cabinet/add_chair/...` 程序化生成（L518-1102） | **WebGL 用的是 7 个 CC0 扫描模型，Blender 成图却是纯程序化家具**——预览与成图不是同一套资产 |
| 镜头/景深 | `lens_mm` 默认 28、`sensor_width=36`、`sensor_fit=HORIZONTAL`、`fov_deg` 优先 `lens=18/tan(fov/2)`、`clip_start=.04` L2129-2136；`dof.use_dof=True`、`focus_distance=max(1.5, |target−camera|)`、`aperture_fstop=6.3` L2137-2139 | 有景深，但恒定 f/6.3、对焦目标点；近于 1.5m 的主体对焦距离会被夹到 1.5m（近摄失焦）；无逐镜头/逐档位控制；无暗角、眩光、Bloom、颗粒、合成器节点（0 处 compositor） |
| 采样/降噪 | 仅 EEVEE TAA 48/96 | 见上；无光追降噪、无 Cycles OIDN |

`TEXTURE_RECIPES`（L104-110）：

| kind | scale | detail | distortion | bump strength | bump distance(m) | roughness spread |
|---|---|---|---|---|---|---|
| wood | 2.6 | 9.0 | 1.25 | 0.16 | 0.012 | 0.84–1.16 |
| stone | 3.1 | 8.0 | 0.55 | 0.10 | 0.006 | 0.86–1.18 |
| fabric | 240.0 | 2.5 | 0.35 | 0.30 | 0.0035 | 0.94–1.06 |
| leather | 85.0 | 5.0 | 0.22 | 0.12 | 0.0016 | 0.82–1.18 |
| metal | 75.0 | 3.0 | 0.35 | 0.06 | 0.0008 | 0.80–1.35 |
| wall | 1.4 | 3.0 | 0.08 | 0.022 | 0.0018 | 0.95–1.05 |
| paint | 120.0 | 2.0 | 0.0 | 0.014 | 0.0006 | 0.95–1.05 |

### 1.3 3DGS / 采集资产链路现状（只有 metadata / placeholder）

| 环节 | 证据 | 结论 |
|---|---|---|
| 配置 | `config.py` L91-92：`gaussian_provider_url: str \| None = None`、`gaussian_provider_token: SecretStr \| None = None` | 默认未配置 |
| 插件声明 | `capture_to_asset.py` L50-71：`id="capture-to-asset"`、`name="照片 → 3D 高斯家具"`、`capabilities=[CAPTURE_TO_ASSET]`、`provider_required=True`、`license="User-Provided-1.0"`、`provider_hint` 要求公网 HTTPS | 明确声明需要外部 provider |
| 输入 | L80-104：仅接受 `data:image/*`，不足 1 张 → `NEEDS_INPUT`（文案要求 3–8 张）；尺寸夹在 10–10000mm，默认 1200×600×750；缩略图只取第一张，320px JPEG q78（L25-39） | 真实 |
| provider 分支 | L106-194：`validate_public_http_url(provider_url)`（拒绝 localhost/私有地址）→ `httpx.AsyncClient(timeout=120).post(provider_url, json={photos,name,width_mm,depth_mm,height_mm}, Bearer token)` → 要求响应 `glb_url` 为字符串且过公网校验、`license` 在 `ALLOWED_LICENSES` → 组装 asset：`type="gaussian-splat"`、`mode="gaussian-splat"`、`source=f"gaussian:{provider_url}"`、`features=["3DGS · {point_count} points"]`、`spec={kind:"gaussian-splat", glb_url, point_count, provider}`、`confidence` 默认 0.8、`needs_verification=True` → `context.library.add(asset)`；失败返回 `FAILED`，警告“provider 失败时不会伪造高斯模型” | **只登记元数据**：响应契约是 `glb_url`（网格/场景 GLB 链接）而非 PLY/SPZ splat 文件；插件不下载 `glb_url`、不校验内容/哈希/格式，也不核对它是否真是高斯资产；`point_count` 只是外部自报数字 |
| 占位分支 | L195-247：无 provider 时 `type="capture-placeholder"`、`mode="placeholder-capture"`、`source="capture-placeholder"`、`confidence=0.2`、`features=["照片 N 张","占位几何","等待 3DGS provider"]`、`spec={kind:"placeholder-capture", photo_count, provider_required:True, provider_hint}`，警告“占位结果不是高斯模型；配置 DESIGN_GAUSSIAN_PROVIDER_URL 后可升级为真实重建” | 诚实占位，符合“不伪造” |
| 本地库持久化 | `plugins/library.py` L59-105 `_validate()`：只保留 JSON 字段（含 `spec`、`thumbnail_data_url ≤200k`、`created_at`），`_write()` 写单个 JSON 文件 | 无二进制资产目录、无下载、无哈希、无 LOD；`user_asset_path` 默认 `data/runtime/user_assets.json` |
| 在线资产 provider | `asset_provider.py` L16-69：`licensed-asset-provider` 读 `load_license_registry().remote_assets()`，按 query/category 过滤，返回 `assets/total/license_summary/streaming:True`；警告“不写入项目素材目录”“CC BY 必须署名” | 只做目录检索/在线流式加载，与 3DGS 无关；registry 中当前没有高斯资产 |
| 消费端 | 全仓 grep：`gaussian-splat` / `placeholder-capture` 仅出现在 `capture_to_asset.py` 与 `web/plugins.html` L598、L762-763；`workbench.js`、`preview.py`、`blender_worker.py` 无任何引用/导入 | **采集资产不进入 WebGL 场景，也不进入 Blender 渲染**；`plugins.html` “配置公网 provider 后可生成真实高斯模型”的措辞高于实际能力，建议改为“登记重建结果的元数据” |
| 仓库实有 splat | `src/residential_design/` 下 0 个 `.ply/.spz/.splat/.ksplat/.hdr/.exr`；`web/assets/` 为 7 gltf + 7 bin + 24 jpg 家具贴图，另有 flooring-lead 新增的 6 套×4 张地板 jpg（§1.4） | 没有任何真实 splat/HDRI 资产可渲染；地板贴图为 Poly Haven CC0 占位 |
| Blender 5.2 支持 | 项目目标版本见 `README.md:45`、`docs/development-manual.md:149`、`blender.py:27` 搜索路径 `Blender 5.2`、`blender_worker.py:1` docstring；官方 Blender Developers Blog《Splatting the Gaussians into Blender》（2026-10-30）称**在 Blender 5.3 引入初始原生支持**：导入 `.PLY`/`.SPZ`（及 USD），EEVEE/Workbench/Cycles 均可渲染；EEVEE 用 dithered 半透明、噪声较大需提高采样；Cycles 用随机交点、支持反射/间接光；重打光仍处早期、默认是自发光 radiance 材质 | **未实测，不得假定 5.2 可导入**；外部资料指向 5.3+。需按 §6 在本机 5.2 上做 RNA 探针后再决定是否启用 |

### 1.4 并行变更补记：地板样本库 PBR 已接入（flooring-lead，审查后落地）

- **清单**：`src/residential_design/data/flooring_library.json`（schema 含 `source/license/brand_policy/brand_references/integrity/material_map/items`），配套 `tests/test_flooring_library.py`。
  实有 `src/residential_design/web/assets/flooring/<item_id>/` 6 套 × 4 张 1k JPEG（`diff.jpg` / `nor_gl.jpg` / `rough.jpg` / `arm.jpg`，共 24 张）：
  `floor_oak_natural_wide`、`floor_herringbone_oak_smoked`、`floor_walnut_dark`、`floor_limestone_cream`、`floor_terrazzo_warm`、`floor_tile_microcement`。
- **来源与诚实标注**：manifest `source` 自述为“Poly Haven CC0 1k JPEG PBR 贴图 6 套”，并注明 **brand / series / sku 为示例占位，贴图仍为 CC0 占位**；`brand_references` 只是公开官网规格参考。
  因此它是“真实 CC0 PBR 贴图 + 品牌规格参考”的地板样本库骨架，**不等于已获得地板公司授权的实物样板扫描**；对用户宣称“地板来自地板公司样本库”前，需由 flooring-lead 补齐品牌授权、实物样板与色号对应关系，或用品牌提供的实测贴图替换占位。
- **WebGL（`workbench.js` 当前 3141 行）**：`FLOORING_LIBRARY`（L562-593，6 项：tint/roughness/normalStrength/clearcoat/clearcoatRoughness/envMapIntensity/repeatM）、`FLOORING_MATERIAL_MAP`（L598-604，`mat_oak/mat_gray_oak→floor_oak_natural_wide`、`mat_herringbone→floor_herringbone_oak_smoked`、`mat_walnut→floor_walnut_dark`、`mat_stone_light→floor_limestone_cream`）；`flooringTexture()` 用 `THREE.TextureLoader` 加载（L631-664，`map` 为 sRGB，normal/rough 为 `NoColorSpace`，`anisotropy=flooringAnisotropy` 默认 8，L609/L1044）；`makeFlooringMaterial()` L701-755 用 `MeshPhysicalMaterial` + `roughnessMap`（加载后 `roughness=1.0`，因 Poly Haven Rough 为绝对值）、`normalMap` + `normalScale`、`clearcoat`、`envMapIntensity`，按 `repeatM` 米制平铺（`repeatX=widthM/repeatM`）；加载失败保留程序化 `plankTexture` 回退；`makeFloorMaterial()` L766-774 统一地板材质入口，`makeMaterial()` L801-807 允许任意处直接使用 `floor_*` 样本 id。
- **Blender（`blender_worker.py` 当前 2366 行）**：`FLOORING_MATERIAL_MAP` / `FLOORING_LIBRARY` L261-276；`apply_flooring_textures()` L337-407 用 `ShaderNodeTexImage` + `ShaderNodeNormalMap` 接 diff（sRGB）/ nor_gl（Non-Color）/ rough（Non-Color），Object 坐标米制 `scale=1/repeat_m`，贴图 `image.pack()` 入 .blend；`floor_zone_material()` L429-440、`floor_slab_finish_material()` L443-454 在程序化兜底材质上叠加 PBR 贴图；`configure_scene` 现位于 L2016 起、AgX 设置约 L2077、景深约 L2340。
- **对写实方案的影响**：地板从“纯程序化”升级为“真实 PBR 贴图（CC0 占位）”，W8/B7 的“地板接真实 PBR”一项已由 flooring-lead 完成大部分；W2（bump 线性化）与 B1/B2 等 P0 仍适用。剩余待办：地板之外的墙漆/木饰面/石材台面/瓷砖/布艺/皮革仍是程序化；需用品牌授权实物样板替换 CC0 占位贴图；`arm.jpg`（AO/Rough/Metal 打包）目前两端均未使用，可在 P1 接 `aoMap` 或拆出 AO。

---

## 2. 与“3DGS→Blender 写实观感”的差距（为什么现在仍像 CG/塑料/积木）

1. **光照物理层级不同（最大短板）**：3DGS/照片里每个像素都含真实多次反弹、色溢、接触遮蔽与高光反射；当前 WebGL 是“1 个带阴影的太阳 + 3 个无遮蔽的环境/补光 + N 个不投影的点光”，Blender EEVEE 是“世界常量 + 260W 假反弹点光 + 追相机的面光”。结果是：角落不暗、家具底下不暗、白墙被均匀提亮（发灰/发平），物体像贴在地板上。
2. **环境光与场景无关**：WebGL 的 IBL 是一张手绘暖色柔光箱 equirect，所有天气/房间共用；Blender 只有晴天用 Nishita 且太阳方位与主光不一致，其余天气是纯色。没有真实 HDRI 的方向性明暗、窗景反射和高光形状，金属/玻璃/漆面反射“像”。
3. **微表面细节缺失**：WebGL 256px/128px canvas 噪声、Blender 单层 3D Noise，都只有一两个频率的起伏；没有实拍级 albedo 变化、法线细节、粗糙度贴图、AO/高度图。真实木材有导管/年轮/拼板色差/漆膜厚度，织物有经纬 + 绒毛 sheen，皮革有毛孔，石材有矿物颗粒与不同抛光区——缺失这些，所有表面共享同一套高光响应，就显“塑料”。
4. **真实资产覆盖率低且两端不一致**：只有 7 件 CC0 扫描 glTF（1k 贴图、合计 61,831 三角形）且只在 WebGL 生效；沙发、床、柜体、窗帘、地毯、厨卫、墙地顶全是程序化。Blender 连这 7 件扫描模型都不用（无 glTF 导入）。用户要的“家具/硬装/软装来自真实商品资产、地板来自地板公司样本库”目前只完成了一小部分（地板样本库由 flooring-lead 并行推进）。
5. **预览与成图两套色彩管线**：WebGL ACESFilmic、曝光 0.78；Blender AgX Medium High Contrast、曝光 −0.15、太阳能量 2.9、世界 0.30。同一场景在两边的高光滚降、对比、暖色饱和度都不同，无法用 WebGL 预览判断 Blender 成图，也无法把 Blender 的真实感“带回”工作台。
6. **镜头语言与后期缺位**：WebGL 无景深/暗角/眩光/颗粒/调色；Blender 景深恒定 f/6.3、近摄对焦被夹到 ≥1.5m，没有 Bloom/Glare（镜片 emissive 2.2 在成图里只是死白圆盘）、没有暗角/颗粒/合成器。照片感很大程度来自这些“不完美”。
7. **采样/降噪不完整**：Blender 只有 TAA，光追时空降噪未启用，更没有 Cycles+OIDN 的路径追踪选项；WebGL 目前无 AO/反射后处理，所以还谈不上降噪，但一旦上 GTAO/SSR 必须配套降噪与性能预算。
8. **3DGS 资产完全没接入**：`capture-to-asset` 的产物既不进 WebGL 也不进 Blender；没有 PLY/SPZ 资产、没有 splat 渲染器、没有经实测可用的 Blender 导入路径。当前的“3D 高斯”只是资产库里的一个 JSON 类型名。

**必须明确的边界**：程序化材质 + 调光调参可以把观感从“卡通/塑料/积木”提升到“干净、有层次的建筑可视化”，这是 P0/P1 的价值；但**仅靠程序化无法达到照片级**。照片级的必要条件是真实采集（HDRI + 扫描 PBR 资产/样本库贴图 + 可选的 splat 重建）+ 物理正确的全局光照 + 正确色彩管理与镜头后期。对外文案与验收标准都应守住这条线，不能用“照片级”描述纯程序化结果。

---

## 3. 分阶段改造方案

优先级定义：**P0** = 1–2 天内可落地、低风险、无需新资产/新依赖，立刻减少“塑料/漂浮/两套管线”观感；**P1** = 需要引入真实资产或中等代码量（后处理、Cycles、HDRI、扫描贴图、glTF 进 Blender）；**P2** = 依赖实测/外部数据/较大工程（原生 splat、WebGL splat 查看器、烘焙、光探针）。

### 3.1 WebGL 工作台

| 优先级 | 编号 | 改造项 | 可执行参数 / 做法 | 验收 |
|---|---|---|---|---|
| P0 | W1 ✅ | **接触阴影贴片（blob contact shadow）** | **已落地**：每件落地家具（排除 `tv`/壁挂空调/`table_lamp`）在 asset root 内加一张径向渐变 alpha 平面：256² canvas，`rgba(24,16,10,.62) → .30@55% → 0@100%`；`MeshBasicMaterial({map, transparent:true, opacity:.55, depthWrite:false, polygonOffset:true, polygonOffsetFactor:-1, polygonOffsetUnits:-1, toneMapped:false})`；尺寸 `width*1.2 × depth*1.22`；高度 = 所在楼板完成面（或该家具脚下的抬高区）`+0.002m`；`raycast=()=>{}`、`renderOrder=1`；共享 `PlaneGeometry` 标 `userData.shared=true`。挂在 root 下随拖动/旋转移动，`installModelRequest()` 替换程序化几何时跳过 `userData.contactShadow`；`sceneStats()` 不计入 | 桌腿/沙发/柜底有柔和暗部过渡；选中/拖动/GLTF 替换后仍在；待浏览器截图确认 |
| P0 | W2 ✅ | **bump 贴图线性化** | **已落地**：`makeMaterial()` 中当 `def.bump === def.map`（wood/stone 共用 canvas）时经 `linearBumpTexture()` 克隆并设 `colorSpace = THREE.NoColorSpace`、`needsUpdate = true` 作为 `bumpMap`；颜色 `map` 仍为 sRGB | wood/stone 凹凸深度不再被 sRGB 解码压扁；待截图对比木纹/石纹对比度 |
| P0 | W3 ✅ | **环境贴图分辨率翻倍** | **已落地**：`buildStudioEnvironment()`：`canvas 512×256 → 1024×512`，`ctx.scale(2,2)` 后再画现有渐变/柔光箱（坐标不变）；PMREM 一次生成，开销可忽略 | 金属/玻璃/漆面高光边缘更干净；无运行时报错；待浏览器确认 |
| P0 | W4 ◐ | **曝光/补光起点重标定（需截图验收）** | **默认值未改**。已加可选钩子：`new BlenderWorkbench(canvas, { lookCalibration })` 或运行时设 `wb.lookCalibration = { daylight: {...}, night: {...} }` 后调用 `wb.applyEnvironment(wb.environmentOptions)`；按 `LIGHT_LOOKS` 名称浅合并覆盖字段。起始建议（仅通过钩子试验）：daylight `sun 2.2→2.0, hemi .30→.24, fill .20→.12, envIntensity .44→.50, exposure .78→.82`；golden `fill .28→.20, hemi .34→.30`；night `exposure 1.05→1.15, envIntensity .16→.12`。目标：墙面中间调 sRGB 0.55–0.72；除窗/发光体外高光溢出像素 <1%；暗部不死黑（≥0.06） | 用工作台截图 + 直方图对比；通过后再决定是否把数值写回默认；若更差则不改默认 |
| P1 | W5 | **后处理管线（AO + Bloom + 暗角 + 调色）** | vendor Three r179 `examples/jsm/postprocessing`：`EffectComposer`（HalfFloatType HDR 目标）+ `RenderPass` + `GTAOPass` + `UnrealBloomPass` + 自定义 `ShaderPass`（暗角/轻微 S 曲线/暖平衡）+ `OutputPass`（输出 AgX/ACES + sRGB）。起点：GTAO `radius .40m, distanceExponent 1.5, thickness 1.0, scale 1.0, samples 16, screenSpaceRadius:false`，配 Poisson 降噪；Bloom `threshold .85, strength .15, radius .45`（只让 emissive 灯具/镜片起晕）；Vignette 角落约 −0.15EV；对比 +4–6%、lift +0.005；胶片颗粒 ≤0.015（1080p）。低端 GPU/`prefers-reduced-motion` 自动关闭，保留纯前向路径 | 接触/角落暗部自然；灯具不再死白；帧率 ≥45fps（集显 1080p）；`OutputPass` 生效后颜色与旧路径同亮度量级 |
| P1 | W6 | **真实 HDRI 环境** | 引入 CC0 HDRI（Poly Haven 等，2k 预览 / 4k 截图，登记许可与 sha256），`PMREMGenerator.fromEquirectangular` 生成；按天气/时段切换 `sunny_day / overcast / dusk / night`；`scene.environmentRotation` 把窗外主光方位与 `sun` 方向对齐；`scene.background = hdri`（`backgroundBlurriness .6–1.0`, `backgroundIntensity 1.0–1.2`）或保留渐变但不再当照明。室内避免被“室外 HDRI”均匀灌亮：envIntensity 晴天 0.35–0.55、阴雨 0.30–0.45、夜 0.05–0.12，并配合 W7 窗光 | 金属/玻璃反射里能看到可信的窗/室内明暗；晴天有方向性；无“棚拍”高光 |
| P1 | W7 | **窗光面光源 / 室内光层级** | 给 `RectAreaLight` 初始化 `RectAreaLightUniformsLib`（需 vendor），在每个外窗内侧放一个与窗同宽高、朝室内的面光：色温 5500–6500K（`0xfff4e8` 左右），强度按窗面积 8–15 W/m²（起点，需标定）；夜间以现有灯具 PointLight 为主光并重标定曝光；把 `fill` 降到 0.08–0.12 或改为窗侧低强度面光；避免再用半球光提亮暗部 | 室内出现窗侧亮→内侧暗的真实梯度；夜间灯光有局部光池而非整体均匀 |
| P1 | W8 | **真实 PBR 贴图集** | 地板已由 flooring-lead 接入（§1.4，CC0 占位，后续换品牌授权实物扫描）。其余目录材质 + 墙/顶/踢脚/石材台面/瓷砖/布艺接扫描贴图（albedo sRGB、normal OpenGL、roughness 线性、AO 线性、height 可选；1k 预览 / 2k 成品）。按物理尺寸设 repeat：木饰面 0.6–1.2m、石材 1.0–1.5m、织物 0.15–0.30m、皮革 0.25–0.40m、墙漆 1.0–2.0m。材质：`map + normalMap(normalScale .6–1.0) + roughnessMap + aoMap(aoMapIntensity .8–1.0，需 uv2)`；`roughness` 作为全局乘数保留目录值；布 `sheen .35–.5, sheenRoughness .55–.65`；`anisotropy = min(8, renderer.capabilities.getMaxAnisotropy())`。用 `renderer.initTexture()` 预上传；地板 `arm.jpg` 的 AO 通道可拆出接 `aoMap` | 近景 1m 内木纹/布纹/石纹仍清晰、无重复感；目录色与 `asset_catalog.json` 的 ΔE 在可接受范围；纹理内存预算（≤2k，按需懒加载） |
| P1 | W9 | **色调映射与 Blender 对齐** | 改 `renderer.toneMapping = THREE.AgXToneMapping`（r179 vendor 已含）；AgX 更暗更柔，曝光需重标：daylight 0.95–1.10、golden 1.00–1.15、studio 1.0–1.05、rainy 1.0–1.10、night 1.15–1.30；或改用 `NeutralToneMapping` 保品牌色。**同步更新 `tests/test_interior_style.py:216`**（当前锁 `ACESFilmicToneMapping`） | 与 Blender 成图并排对比高光滚降/对比/暖色饱和度一致；若不改则文档保留差异声明 |
| P1 | W10 | **玻璃/镜面细化** | `mat_glass`：`thickness .006–.012, ior 1.50, roughness .02–.04, transmission .95–1.0, envMapIntensity 1.2`，避免 transmission 与 `transparent/opacity .40` 同时使用导致的排序/双重透明（现状 L594-602、L62）；镜面/石材台面加 `clearcoat` 与低粗糙度区域 | 玻璃透光+反射可信，无“塑料膜”感 |
| P2 | W11 | 屏幕空间反射/平面反射、PCSS/软阴影分级、体积窗光、镜头 dirt/bloom 分级、多曝光白平衡 | SSR pass 或地板/台面平面反射（低分辨率 + 模糊）；VSM/PCSS 仅高端设备；窗口 god-ray 默认关 | 反射/光束增强但不破坏 60fps 目标 |
| P2 | W12 | 离线烘焙 lightmap / WebGPU 路径追踪预览 | 用 Blender/Cycles 离线烘 AO/间接光到 UV2 lightmap，WebGL 加载；或后续评估 WebGPU path tracer | 实时端接近离线成图的室内明暗 |

### 3.2 Blender Worker

| 优先级 | 编号 | 改造项 | 可执行参数 / 做法 | 验收 |
|---|---|---|---|---|
| P0 | B1 ✅ | **补上 EEVEE Next 真实光追/快速 GI/降噪参数**（替换被静默吞掉的 legacy 设置） | **已落地**（§5 Patch B1）：`scene.eevee.ray_tracing_options`：`resolution_scale '1'`(final)/`'2'`(standard)、`screen_trace_quality .5/.25`、`screen_trace_thickness .2`、`trace_max_roughness .5`、`use_denoise True`、`denoise_spatial/temporal/bilateral True`；`use_fast_gi True`、`fast_gi_method "GLOBAL_ILLUMINATION"`、`fast_gi_distance 2.5`、`fast_gi_ray_count 2`、`fast_gi_step_count 8`、`fast_gi_quality .5`；`shadow_ray_count 2/1`、`shadow_step_count 8/6`。全部用 `try/except (AttributeError, TypeError, ValueError)` 包裹；legacy 循环保留给旧引擎并在注释中说明其在新版被跳过 | 本机 5.2 探针确认属性存在（**未执行**）；渲染日志无异常；角落/家具底部出现遮蔽，玻璃/漆面出现屏幕空间反射；单帧耗时增量记录在案 |
| P0 | B2 ✅ | **近摄对焦下限修复 + 逐镜头 fstop** | **已落地**：`focus_distance = max(0.4, |target−camera|)`（原 1.5，近于 1.5m 必失焦）；`aperture_fstop = float(view.get("fstop", 6.3))` | 近景（相机距目标 0.6–1.2m）对焦正确；无 `fstop` 字段的视图仍为 6.3；待 Blender 实机验收 |
| P0 | B3 ✅ | **诚实能力门控（3DGS）** | **已落地**：新增常量 `GSPLAT_NATIVE_SUPPORTED = False`（5.2 未实测前，位于 `ACCENT_SMOKE_OAK` 之后、`TEXTURE_RECIPES` 之前）；未新增任何导入入口；UI/文档同步“需要 Blender 5.3+ 且实测通过” | 不会对 5.2 用户宣称支持 splat；测试锁定“不得假定” |
| P1 | B4 | **真实 HDRI / 对齐的 Nishita + 窗光** | 晴天：Nishita `sun_disc=True`，SUN 灯旋转由同一太阳方向推导（不要两套硬编码）；阴雨：HDRI 或软天空；世界强度按物理标定（Nishita 下起点 0.25–0.4，HDRI 室内起点 0.6–1.0，配合曝光 −0.15 标定）；外窗放 AREA 面光（窗宽×窗高、朝室内、色温 5500–6500K、能量起点 60–150W/窗，按面积缩放）；`Presentation key light` 能量 110/220→0–40，或改为固定窗位；`Warm interior bounce` 260W→80–120W（晴天）/60–80W（阴天），soft size .6–.9m | 室内出现真实窗侧亮暗梯度；家具阴影方向与窗外太阳一致；无“补光打平” |
| P1 | B5 | **Cycles 路径追踪 final 档（GPU）** | 新增 render option `engine: "eevee" \| "cycles"`（默认 eevee，保持现有契约）。Cycles final：`scene.render.engine="CYCLES"`；`scene.cycles.device="GPU"`（**仅 GPU**；本机无可用 GPU 或 CPU 温度敏感时保持 EEVEE，不默认 CPU Cycles）；`samples 256–512`、`use_adaptive_sampling True`、`adaptive_threshold 0.02`、`adaptive_min_samples 32`、`use_denoising True`、`denoiser "OPENIMAGEDENOISE"`、`denoising_input_passes "RGB_ALBEDO_NORMAL"`、`denoising_prefilter "ACCURATE"`（final）/`"FAST"`（standard）；`max_bounces 8`、`diffuse_bounces 4`、`glossy_bounces 4`、`transmission_bounces 8`、`transparent_max_bounces 8`、`volume_bounces 0`；`caustics_reflective False`、`caustics_refractive False`；`sample_clamp_indirect 8–10`；`use_light_tree True`；`film_transparent False`。分辨率 final 2000×1280（保持 25:16） | 成图有真实接触阴影、色溢、玻璃折射/反射、柔和面光；与 EEVEE 并排评审；单帧 GPU 时间与温度记录在案 |
| P1 | B6 | **Blender 导入同一批 CC0 glTF 扫描资产** | 新增 `load_model_library()`：读取 `src/residential_design/data/model_library.json`（`base_path` 指向 `web/assets/models`），对与 `MODEL_LIBRARY` 相同绑定的资产用 `bpy.ops.import_scene.gltf(filepath=...)` 导入并替换程序化家具；保留 transform/fit 逻辑；`bpy.ops.file.pack_all()` 打包贴图进 .blend；在 `add_asset()` 中按 `catalog_id` 选择扫描或程序化 | Blender 成图里的单椅/茶几/边柜/吊灯/边几/盆栽与 WebGL 是同一模型；贴图无丢失 |
| P1 | B7 | **程序化材质升级为真实 PBR 贴图 / 多层微表面** | 地板已由 flooring-lead 接入 `ShaderNodeTexImage`（diff/nor_gl/rough，Object 坐标米制 repeat，§1.4；仍为 CC0 占位，待换品牌授权实物样板，并可接 `arm.jpg` 的 AO）。优先给墙漆、木饰面、石材台面、瓷砖、布艺、皮革接扫描贴图（albedo/normal/roughness/AO，按米制 UV）；程序化兜底至少做到：木纹双层（拉伸 Noise + 细导管高频 Noise，roughness .38–.50，coat .08–.14 / coat rough .25–.32，各向异性 .3–.5）；石材 Voronoi 矿物 + Noise 脉纹，roughness .35–.45，bump .004–.006；瓷砖：砖缝粗糙度 .75–.85、釉面 roughness .12–.25（抛光）或 .35–.50（哑光），倒角/缝深 bump；织物：Wave X/Y 织纹 + Noise 绒毛，roughness .82–.92、sheen .35–.50 / sheen rough .55–.65、sheen tint 暖白；皮革：Voronoi 毛孔 + 大尺度褶皱，clearcoat .15–.25；金属拉丝各向异性 .4–.6 | 1m 近景下各材质高光宽度、纹理方向、粗糙度变化明显不同；不再共享“同一层噪声” |
| P1 | B8 | **分辨率/采样/降噪提升** | EEVEE final：`2000×1280`、`taa_render_samples 128`（standard 保持 1120×720/48）；光追降噪见 B1；若上 Cycles 见 B5。EEVEE 渲染仍按顺序执行，避免并行 Blender 任务 | 成图细节更清晰；耗时增量 ≤1.5×（记录实测） |
| P1 | B9 | **镜头后期** | 合成器：Glare（Fog Glow/Bloom，阈值 1.0–1.2、size 7–8、mix −0.85 左右）只作用于 emissive 灯具/高光；Ellipse Mask + Blur 乘性暗角（角落 −0.10～−0.18EV）；可选极轻颗粒（强度 0.02–0.04）；AgX 后不再叠加 LUT；`fstop` 按镜头：24–35mm 建筑全景 f/5.6–f/8，50mm 局部 f/4–f/5.6，85mm 特写 f/2.8–f/4；`dof.focus_distance` 取主体距离 | 灯具出现自然光晕；四角略收但不发黑；景深有选择而非全画面糊 |
| P2 | B10 | **光照探针 / 烘焙 / 体积光** | EEVEE 光探针（体积/球体）或 Cycles 离线烘 lightmap；窗边 god-ray、薄纱透光（translucent/SSS）、空气微尘按需 | 静态成图进一步接近实拍；实时预览不受影响 |
| P2 | B11 | **原生 3DGS（仅 5.3+ 实测通过后）** | 版本门控 + 能力探针 + 真实 PLY/SPZ 样例测试；EEVEE 下 TAA 提到 128–256 抗 dithered 噪声；仅用于只读展示/参考，不替换可编辑 PBR 家具 | 真实样例在目标版本导入并渲染成功；不满足则功能保持禁用 |

### 3.3 3DGS / 摄影测量资产如何真实进入 Blender / WebGL

**原则：没有真实 splat 文件就不启用 splat 渲染；元数据不等于资产；预览/参考不等于可编辑模型。**

#### 路径 A（推荐）：照片/视频 → 摄影测量或 3DGS 训练 → PBR 资产（glTF）→ WebGL + Blender 同一资产

1. **采集**：环绕照片/视频（≥3 视角，实际建议 24–60 张，重叠 ≥70%，带尺度标定物/尺寸测量），记录设备、日期、光照、白平衡、许可。
2. **重建**：COLMAP 位姿 → 3DGS 训练（gaussian-splatting / gsplat / Brush 等）或摄影测量（Meshroom / RealityCapture / Metashape）→ 去背景、对齐 mm 尺度、设定原点/前向/上轴（工作台：前 = 本地 −Z，宽 = +X）。
3. **资产化**：网格简化到 LOD（如 20k–80k 三角/件）+ UV + 烘焙 albedo / normal / roughness / AO（可选 height）→ glTF 2.0（metallic-roughness，1k 预览 / 2k–4k 成品，KTX2/JPEG）→ 写入 `model_library`（许可、作者、来源 URL、sha256、三角形数、包围盒 mm、捕获日期）。
4. **WebGL**：沿用现有 `GLTFLoader` + `MODEL_LIBRARY` 绑定（或新增 user binding 表），保持 PBR 贴图、各向异性过滤与阴影开关。
5. **Blender**：`bpy.ops.import_scene.gltf` 导入**同一 glTF**，打包贴图进 .blend（B6），保证预览与成图资产一致。
6. **地板样本库**：地板公司实物样板 → 色卡校色翻拍/平板扫描 → 无缝化 → 导出 albedo/normal/roughness/AO/height（2k/4k）→ 按样本编号、品牌、系列、色号、批次、许可登记。**不得用程序化/AI 生成纹理冒充样本**；每块样本保留原始翻拍归档以便复核。

#### 路径 B（只读展示/参考）：真实 PLY/SPZ splat 直接渲染

- **WebGL**：当前 vendor 无任何 3DGS 渲染库 → 需要新增兼容 Three r179 的 splat 渲染器（WebGL2/WebGPU，支持 PLY/SPZ、SH、排序），并评估包体、许可、移动端性能；在此之前 `gaussian-splat` 资产在工作台保持“已登记但不可渲染”的明确状态，不显示假模型。
- **Blender**：仅当目标版本**实测**支持。官方博客（2026-10-30）把初始原生支持归于 **5.3**：PLY/SPZ/USD 导入，EEVEE/Workbench/Cycles 可渲染；EEVEE 为 dithered 半透明，噪声偏大需提高 TAA；Cycles 随机交点支持反射/间接光；重打光仍早期、默认自发光 radiance。**5.2 不假定支持**（见 §6）。
- **限制**：splat 的外观（含光照）已烘焙进 radiance/SH，不能像 PBR 那样换色、换地板、改灯光；与程序化房间混用需匹配曝光、白平衡、尺度、遮挡关系；EEVEE 中半透明排序与噪声是固有问题。因此 splat 更适合“保留采集场景做背景/参考/对照”，而不是替代可编辑家具 PBR。

#### 路径 C（校准参考）：相机高斯重建只作 look-dev 基准

用真实采集的同一房间/家具作参考，提取曝光、白平衡、主光方向、材质观感目标，指导程序化场景调色；文档与 UI 明确“参考，不是可交付资产”。

#### `capture_to_asset` / provider 接口复用与最小升级（不伪造）

- **短期（P0）**：保留现有 `placeholder-capture` 行为与警告；把 `plugins.html` 的“可生成真实高斯模型”改为“登记重建结果（当前仅元数据，尚未进入渲染）”；新增能力标志（如 `GSPLAT_NATIVE_SUPPORTED=False`、`WEBGL_SPLAT_RENDERER=False`）。
- **中期（P1，向后兼容扩展响应 schema）**：provider 响应建议增加 `format: "ply"|"spz"|"glb"|"gltf"`、`asset_url`（保留 `glb_url` 兼容）、`sha256`、`byte_size`、`point_count`、`bbox_mm`、`up_axis/forward_axis/origin`、`capture_date`、`license/attribution/commercial_use/redistributable`、可选 `preview_url`。
- **落盘与校验**：下载到 `data/runtime/user_assets/<id>/`（`asset.ply|asset.spz|model.glb` + `asset.json` + `thumbnail.jpg`）；校验公网 URL、大小上限、格式文件头/解析、sha256、许可白名单；解析/校验失败则保留 placeholder 并报错，绝不把 `point_count` 当作已渲染证明。当前 `UserAssetLibrary` 只写单 JSON（`data/runtime/user_assets.json`），需要新增二进制目录与哈希字段；当前 URL 守卫拒绝 localhost/私网，意味着**本机训练/重建服务不能直接当 provider**，若要接本地服务需单独的、默认关闭的显式信任配置。
- **消费门控**：只有 `spec.kind == "gaussian-splat"` 且资产已下载校验、格式确认为 splat、运行时能力探针为真，才允许进入对应渲染器；否则禁用并展示原因。GLB 网格则按路径 A 走 PBR/glTF 导入，不冒充 splat。

---

## 4. 优先级总表与验收

| 优先级 | WebGL | Blender | 3DGS/资产 | 预期收益 |
|---|---|---|---|---|
| **P0** | W1 接触阴影、W2 bump 线性化、W3 env 1024×512、W4 曝光起点（需截图验收） | B1 EEVEE Next 真光追/快速 GI/降噪参数、B2 近摄对焦修复、B3 能力门控 | 文案如实（仅元数据）、禁用未实测能力 | 消除“漂浮/塑料凹凸/假 AO”最明显的低级感；不改架构、不引入依赖 |
| **P1** | W5 后处理、W6 HDRI、W7 窗光、W8 扫描 PBR 贴图、W9 AgX 对齐、W10 玻璃 | B4 HDRI/窗光/去假补光、B5 Cycles GPU、B6 glTF 扫描资产、B7 真实/多层材质、B8 分辨率采样、B9 镜头后期 | 路径 A 摄影测量→glTF→两端；样本库贴图；provider schema 扩展 | 从“精致 CG”跃到“可信室内影像”；两端资产/色彩统一 |
| **P2** | W11 SSR/平面反射/体积光、W12 lightmap/WebGPU | B10 探针/烘焙/体积光、B11 原生 splat（5.3+ 实测后） | 路径 B splat 查看器/Blender 原生、splat→mesh 烘焙 | 照片级与实时预览的进一步收敛 |

**验收口径建议**

- 视觉：家具/柜体底部有接触暗部；墙角/顶角不“发灰发亮”；金属/玻璃/漆面反射有形状；木/石/布近景有各自微表面；灯具高光有柔和过渡；无塑料均匀高光与过曝白墙。
- 数值：截图直方图（中间调、暗部、高光溢出比例）；目录材质色卡 ΔE（目标 ΔE00 ≤ 3–5）；WebGL 预览 vs Blender 成图并排对比（同一相机、同一曝光标定后 SSIM/亮度差）；Blender 单帧耗时与 GPU/CPU 温度记录。
- 热管理：所有 Blender 渲染/探针 QA 串行执行；每步前读 `%LOCALAPPDATA%\dsh-cpu-temp\latest.json` 的 `cpu.temps['Core (Tctl/Tdie)']`，>65°C 等待；Cycles 仅 GPU，不用 CPU 跑重渲染；不并行浏览器/Blender/全量 pytest。
- 资产诚实：任何“3DGS/高斯/真实扫描/地板样本”宣称必须有对应二进制资产、许可、校验记录；没有就保持 placeholder/禁用。

---

## 5. P0 精确 Patch 与落地记录（W1–W3、B1–B3 已合并；W4 仅可选钩子）

> 行号会随并行改动漂移，以下均以唯一代码片段为锚点。W1–W3、B1–B3 已在第二轮按本节内容合入（落地差异见 §7），
> 保留为复核依据；W4 未写回默认值。验证：`tests/test_realism_contract.py`（23 passed）、`tests/test_interior_style.py` 相关静态用例、
> `tests/test_flooring_library.py`、`tests/test_blender.py`、`ruff`、`node --check` 均通过；浏览器/Blender 实机验收待做。

### Patch W1 — WebGL 接触阴影贴片（`workbench.js`）

1) 在 `const MODEL_STATUS_EVENT = "rd:assets-status";`（约 L223）之前加入模块级惰性缓存与共享几何：

```js
let contactShadowTextureCache = null;
function contactShadowTexture() {
  if (contactShadowTextureCache) return contactShadowTextureCache;
  const canvas = document.createElement("canvas");
  canvas.width = 256; canvas.height = 256;
  const ctx = canvas.getContext("2d");
  const gradient = ctx.createRadialGradient(128, 128, 16, 128, 128, 126);
  gradient.addColorStop(0, "rgba(24,16,10,0.62)");
  gradient.addColorStop(0.55, "rgba(24,16,10,0.30)");
  gradient.addColorStop(1, "rgba(24,16,10,0)");
  ctx.fillStyle = gradient;
  ctx.fillRect(0, 0, 256, 256);
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.NoColorSpace;
  contactShadowTextureCache = texture;
  return texture;
}
const contactShadowGeometry = new THREE.PlaneGeometry(1, 1);
contactShadowGeometry.userData.shared = true; // disposeObject() must not free the shared plane
```

2) 在 `BlenderWorkbench` 类里（例如 `addCatalogAsset(asset) {` 之前）加入两个方法：

```js
  contactShadowY() {
    const render = this.preview?.render || {};
    let top = 0;
    for (const slab of render.floor_slabs || []) top = Math.max(top, (slab.finish_thickness_mm ?? 18) / 1000);
    for (const zone of render.floor_zones || []) top = Math.max(top, Math.max(0.006, (zone.elevation_mm || 22) / 1000) + 0.018);
    return top + 0.002;
  }

  addContactShadow(asset, width, depth) {
    // Soft baked-AO decal under floor-standing furniture. A stand-in until a
    // real AO pass (P1/W5) exists; never selectable, never written into the asset root.
    if (!isFloorAsset(asset) || asset.category === "table_lamp") return;
    const material = new THREE.MeshBasicMaterial({
      map: contactShadowTexture(), transparent: true, opacity: 0.55,
      depthWrite: false, polygonOffset: true, polygonOffsetFactor: -1, polygonOffsetUnits: -1,
      toneMapped: false,
    });
    const mesh = new THREE.Mesh(contactShadowGeometry, material);
    mesh.position.set(asset.position.x_mm / 1000, this.contactShadowY(), asset.position.y_mm / 1000);
    mesh.rotation.set(-Math.PI / 2, 0, -THREE.MathUtils.degToRad(asset.rotation_deg || 0));
    mesh.scale.set(width * 1.2, depth * 1.22, 1);
    mesh.name = `Contact shadow · ${asset.id}`;
    mesh.renderOrder = 1;
    mesh.raycast = () => {};
    mesh.userData = { contactShadow: true };
    this.furnitureGroup.add(mesh);
  }
```

3) 在 `addCatalogAsset(asset)` 末尾、`const binding = resolveModelBinding(asset);` 之前调用：

```js
    this.addContactShadow(asset, width, depth);
```

说明：贴在 `furnitureGroup` 而非 `root`，因此 `installModelRequest()` 清空 `root.children` 换 glTF 时不会丢；`isFloorAsset()` 已排除 `tv` 与壁挂空调，这里再排除台灯。若地毯高于地面完成面，贴片会被地毯遮住（P1 的 GTAO 会覆盖地毯上的接触遮蔽）。

### Patch W2 — bump 贴图线性化（`workbench.js`，`makeMaterial` 内）

在 `function makeMaterial(id, opts = {}) {` 之前加：

```js
const linearBumpCache = new WeakMap();
function linearBumpTexture(source) {
  if (linearBumpCache.has(source)) return linearBumpCache.get(source);
  const data = source.clone();
  data.colorSpace = THREE.NoColorSpace; // height must be sampled as linear data
  data.needsUpdate = true;
  linearBumpCache.set(source, data);
  return data;
}
```

把

```js
  if (def?.bump) {
    const bump = textureFor(def.bump);
    if (bump) {
```

改为

```js
  if (def?.bump) {
    const painted = textureFor(def.bump);
    const bump = painted && painted === params.map ? linearBumpTexture(painted) : painted;
    if (bump) {
```

### Patch W3 — 环境贴图 1024×512（`workbench.js`，`buildStudioEnvironment` 内）

```diff
-    canvas.width = 512; canvas.height = 256;
-    const ctx = canvas.getContext("2d");
-    const gradient = ctx.createLinearGradient(0, 0, 0, 256);
+    canvas.width = 1024; canvas.height = 512;
+    const ctx = canvas.getContext("2d");
+    ctx.scale(2, 2); // keep the softbox layout below in 512x256 design units
+    const gradient = ctx.createLinearGradient(0, 0, 0, 256);
```

（`gradient.addColorStop` 与 `fillRect(0, 0, 512, 256)`、`softbox(...)` 坐标都不变。）

### Patch W4 — 曝光/补光起点（`workbench.js`，`LIGHT_LOOKS`；**需截图对比后再合并**）

```diff
   daylight: {
-    bgTop: "#F1E8DA", bgBottom: "#D0C2AE", sun: 2.2, sunColor: 0xfff3e2, hemi: 0.30,
-    hemiSky: 0xfff5e6, hemiGround: 0x9a8a76, fill: 0.20, fillColor: 0xffe9d2, envIntensity: 0.44, exposure: 0.78,
+    bgTop: "#F1E8DA", bgBottom: "#D0C2AE", sun: 2.0, sunColor: 0xfff3e2, hemi: 0.24,
+    hemiSky: 0xfff5e6, hemiGround: 0x9a8a76, fill: 0.12, fillColor: 0xffe9d2, envIntensity: 0.50, exposure: 0.82,
   },
   golden: {
-    bgTop: "#F2D6B0", bgBottom: "#C49A74", sun: 1.9, sunColor: 0xffc27a, hemi: 0.34,
-    hemiSky: 0xffdcb4, hemiGround: 0x7a5c44, fill: 0.28, fillColor: 0xffc48a, envIntensity: 0.48, exposure: 0.9,
+    bgTop: "#F2D6B0", bgBottom: "#C49A74", sun: 1.9, sunColor: 0xffc27a, hemi: 0.30,
+    hemiSky: 0xffdcb4, hemiGround: 0x7a5c44, fill: 0.20, fillColor: 0xffc48a, envIntensity: 0.48, exposure: 0.9,
   },
   night: {
-    bgTop: "#1C1B21", bgBottom: "#2C2620", sun: 0.02, sunColor: 0x8ea4c8, hemi: 0.18,
-    hemiSky: 0x9aa6bd, hemiGround: 0x3a3028, fill: 0.04, fillColor: 0x9aa6bd, envIntensity: 0.16, exposure: 1.05,
+    bgTop: "#1C1B21", bgBottom: "#2C2620", sun: 0.02, sunColor: 0x8ea4c8, hemi: 0.18,
+    hemiSky: 0x9aa6bd, hemiGround: 0x3a3028, fill: 0.04, fillColor: 0x9aa6bd, envIntensity: 0.12, exposure: 1.15,
   },
```

（这些是待验证的起始值，不是已实测结论；若截图对比变差，仅合并 W1–W3。）

### Patch B1 — Blender EEVEE Next 真实光追/快速 GI/降噪（`blender_worker.py`，`configure_scene` 的 legacy 循环之后、`scene.world = ...` 之前）

```python
    # EEVEE Next (4.2+/5.x) no longer exposes legacy use_gtao/use_ssr: the loop
    # above silently skips them. Configure the supported ray-tracing controls
    # explicitly so AO / SSR / reflections / denoise are actually requested.
    eevee = scene.eevee
    ray_tracing = getattr(eevee, "ray_tracing_options", None)
    if ray_tracing is not None:
        for attribute, value in (
            ("resolution_scale", "1" if final_quality else "2"),
            ("screen_trace_quality", 0.5 if final_quality else 0.25),
            ("screen_trace_thickness", 0.2),
            ("trace_max_roughness", 0.5),
            ("use_denoise", True),
            ("denoise_spatial", True),
            ("denoise_temporal", True),
            ("denoise_bilateral", True),
        ):
            try:
                setattr(ray_tracing, attribute, value)
            except (AttributeError, TypeError, ValueError):
                pass
    for attribute, value in (
        ("use_fast_gi", True),
        ("fast_gi_method", "GLOBAL_ILLUMINATION"),
        ("fast_gi_distance", 2.5),
        ("fast_gi_ray_count", 2),
        ("fast_gi_step_count", 8),
        ("fast_gi_quality", 0.5),
        ("shadow_ray_count", 2 if final_quality else 1),
        ("shadow_step_count", 8 if final_quality else 6),
    ):
        try:
            setattr(eevee, attribute, value)
        except (AttributeError, TypeError, ValueError):
            pass
```

注意：属性名以本机 5.2 RNA 探针为准（§6）；`fast_gi_method` 的枚举值、`resolution_scale` 的可用档位若因小版本不同而报 `TypeError/ValueError`，会被逐个跳过，不影响其余参数。若 `use_fast_gi` 全局 GI 带来明显耗时，可先只保留 `ray_tracing_options` 并把 `fast_gi_method` 改为 `"AMBIENT_OCCLUSION_ONLY"`。

### Patch B2 — 景深近摄对焦修复 + 逐镜头 fstop（`blender_worker.py` L2137-2139）

```diff
         camera.data.dof.use_dof = True
-        camera.data.dof.focus_distance = max(1.5, (Vector(target) - camera.location).length)
-        camera.data.dof.aperture_fstop = 6.3
+        camera.data.dof.focus_distance = max(0.4, (Vector(target) - camera.location).length)
+        camera.data.dof.aperture_fstop = float(view.get("fstop", 6.3))
```

### Patch B3 — 能力门控常量（`blender_worker.py` 顶部常量区，例如 `ACCENT_SMOKE_OAK = ...` 之后）

```python
# Native Gaussian-splat import is documented by Blender for 5.3+. Never claim
# support on 5.2 (or any build) until tests/test_realism_contract.py's probe
# protocol has passed on the actual installed binary.
GSPLAT_NATIVE_SUPPORTED = False
```

---

## 6. Blender 5.2 Gaussian Splat 导入：实测协议（未执行，仅规范）

在获准运行 Blender 且 CPU 温度 ≤65°C 时，由 lead 串行执行一次（只读探针，不渲染）：

```powershell
# 0) 热约束
(Get-Content (Join-Path $env:LOCALAPPDATA 'dsh-cpu-temp\latest.json') -Raw | ConvertFrom-Json).cpu.temps.'Core (Tctl/Tdie)'
# 1) 版本（不启动 GUI；--background 仅查询）
& 'C:\Program Files\Blender Foundation\Blender 5.2\blender.exe' --background --factory-startup --python-expr "import bpy; print('VERSION', bpy.app.version_string); print('PLY_IMPORT', hasattr(bpy.ops.wm,'ply_import')); print('POINTCLOUD', hasattr(bpy.types,'PointCloud')); print('IMPORT_OPS', [n for n in dir(bpy.ops.import_scene) if 'gauss' in n.lower() or 'splat' in n.lower() or 'ply' in n.lower()]); print('SCENE_EEVEE', [p.identifier for p in bpy.types.SceneEEVEE.bl_rna.properties if 'ray' in p.identifier or 'fast_gi' in p.identifier or 'gtao' in p.identifier or 'ssr' in p.identifier or 'shadow' in p.identifier]); print('RT_OPTS', [p.identifier for p in bpy.types.RaytraceEEVEE.bl_rna.properties] if hasattr(bpy.types,'RaytraceEEVEE') else 'NO RaytraceEEVEE')"
```

判定：

- 只有 `VERSION` ≥ 5.3 **且** `Pointcloud Type`/splat 导入算子存在，**且** 用一个真实 PLY/SPZ 小样例（记录 sha256、许可）导入 + 任一渲染器出图成功，才可把 `GSPLAT_NATIVE_SUPPORTED` 置 True 并在 UI 开放。
- 若 5.2 无原生导入：保持禁用；可选评估第三方扩展，但需单独许可/安全/维护性评审，不默认捆绑。
- 探针同时输出 `SceneEEVEE`/`RaytraceEEVEE` 真实属性清单，用于核对 Patch B1 的属性名；把结果贴回本文档“实测记录”一节。

外部依据（截至 2026-12-22，仅作线索，不代替本机实测）：

- Blender Developers Blog, *Splatting the Gaussians into Blender*（2026-10-30）：https://code.blender.org/2026/10/splatting-the-gaussians-into-blender/
- Blender Python API, `SceneEEVEE` / `RaytraceEEVEE`（current docs）：https://docs.blender.org/api/current/bpy.types.SceneEEVEE.html
- EEVEE Next raytracing preset（`ray_tracing_options` 字段示例）：https://projects.blender.org/blender/blender/pulls/116223

---

## 7. 实测记录（待填）

| 日期 | 项目 | 环境/版本 | 结果 | 备注 |
|---|---|---|---|---|
| 2026-12-22 | P0 代码落地：W1/W2/W3、B1/B2/B3、W4 可选钩子 | `workbench.js` `CA2C4B510151…`（3244 行）；`blender_worker.py` `5DFA044ED211…`（2499 行） | ✅ 代码级完成 | W1 落地差异：`contactShadowY(asset)` 只在该家具脚下的抬高区加高、`sceneStats()` 排除 contactShadow、阴影挂在 asset root 并由 `installModelRequest()` 保留；W2 用 `WeakMap` 缓存线性克隆；W3 `ctx.scale(2,2)`；W4 `lookCalibration` 默认 null，`LIGHT_LOOKS` 默认值未改；B1 现代属性块全 try/except，legacy 循环保留；B3 `GSPLAT_NATIVE_SUPPORTED = False`（L106） |
| 2026-12-22 | 静态验证 | `.venv\Scripts\python.exe -X utf8 -m pytest tests/test_realism_contract.py -q` | ✅ 23 passed | 含新增 P0 守卫：W1/W2/W3 结构、W4 默认值未变、B1/B2/B3 字面量与 try/except 覆盖 |
| 2026-12-22 | 相关静态回归 | `test_interior_style.py -k "material_presets or workbench_material_colors or webgl_workbench or blender_worker_geometry"`；`test_flooring_library.py`；`test_blender.py`；`ruff check`；`node --check`（临时 .mjs 副本，不执行） | ✅ 3 + 9 + 5 passed；ruff 通过；node check exit 0 | 地板 PBR、目录材质、GLTF/几何契约未被破坏 |
| — | Blender 5.2 RNA 探针 / B1 实机生效性 | 未执行 | 待测 | 本审查按约束未运行 Blender；需确认 `ray_tracing_options`、`fast_gi_*` 属性与耗时 |
| — | WebGL W1–W4 截图对比 | 未执行 | 待测 | 需浏览器 QA（串行、非并行重活）；W4 先通过 `lookCalibration` 试值 |
| — | Cycles GPU / EEVEE 成图耗时与温度 | 未执行 | 待测 | >65°C 先等待 |

## 8. 实机验证结果（2026-12-22 09:50，Lead 串行执行）

### 8.1 原生 Blender 5.2.0 LTS 渲染复跑

- 命令：`POST http://127.0.0.1:8001/v1/projects/prj_d049d31606214521a987262739fca210/blender/render`（澄园 128㎡ v1）。
- 结果：`ok=true`，4 视图（客厅/卧室/餐区/鸟瞰）约 16 s 完成，无 Traceback；CPU 44.3→54.3°C、GPU 31→38°C（热管理阈值内）。
- 成图归档：`docs/qa/v0.4.0/native/native_{living,bedroom,dining,overview}.png`。
- 目检：PBR 木地板贴图（diff/normal/rough）已替换程序化木板；窗帘（杆/帘片/纱帘）在窗内侧且不再埋墙；沙发旁为橡木边几+多肉（旧橄榄树已移除）；主卧床靠东墙（不再压窗）；暖白墙面、胡桃木门、干邑皮餐椅保持暖木静奢。
- 对比图：`docs/qa/v0.4.0/realism_compare_v0.3_vs_v0.4.png`（v0.3.0 原生 → v0.4.0 原生 → v0.4.0 WebGL）。

### 8.2 已保存 `.blend` 的 RNA 探针（B1/B2 实机生效性）

对 `tmp/blender/prj_d049d31606214521a987262739fca210/v1/scene-sunny-standard-solid-slab-dca.blend` 运行 headless 探针，原始结果见 `docs/qa/v0.4.0/blender_5_2_probe.json`：

| 属性 | 实测值 | 结论 |
| --- | --- | --- |
| `bpy.app.version_string` / engine | `5.2.0 LTS` / `BLENDER_EEVEE` | EEVEE Next |
| `eevee.use_raytracing` | `True` | 光线追踪已开 |
| `eevee.use_fast_gi` / `fast_gi_method` / `fast_gi_distance` | `True` / `GLOBAL_ILLUMINATION` / `2.5` | Fast GI 生效 |
| `eevee.fast_gi_ray_count` / `fast_gi_step_count` / `fast_gi_quality` | `2` / `8` / `0.5` | 生效 |
| `eevee.shadow_ray_count` / `shadow_step_count` | `1` / `6` | 生效 |
| `eevee.taa_render_samples` | `48` | 生效 |
| `ray_tracing_options.resolution_scale` / `screen_trace_quality` / `trace_max_roughness` | `"2"` / `0.25` / `0.5` | 生效 |
| `ray_tracing_options.use_denoise` / `denoise_spatial` / `denoise_temporal` / `denoise_bilateral` | 全 `True` | 降噪生效 |
| `eevee.use_gtao` / `eevee.use_ssr` | `AttributeError`（属性不存在） | 旧属性在 5.2 已移除，代码保留 legacy 循环但被 try/except 跳过属预期 |
| 相机 DOF | `use_dof=True`、`focus_distance=15.62 m`、`aperture_fstop=6.3`、`lens=34 mm` | 保存的场景为鸟瞰相机；对焦距离由 `max(0.4, dist)` 得出，B2 生效 |

结论：P0 的 B1/B2 在 Blender 5.2.0 LTS 上真实生效（不是被静默跳过），legacy 属性确实不存在。单帧耗时与温度在可接受范围；真实 GPU 与 Cycles GPU final 仍未测（本机为 GTX 1070，本次未启用 Cycles）。

### 8.3 Blender 5.2 Gaussian Splat 原生能力实测（回应 §6 待测项）

同一探针结果（`docs/qa/v0.4.0/blender_5_2_probe.json` → `gaussian_splat_support`）：

- `dir(bpy.ops.import_scene)` 仅含 `gltf`（无 `gsplat` / `ply` / `splat` / `usd` 导入算子）。
- `dir(bpy.ops.wm)` 含 `ply_export` / `ply_import` —— 这是 **mesh PLY** 导入导出，不是 3D Gaussian Splat 属性点云渲染。
- `scene.eevee` 属性中无任何 `splat` / `gauss` 相关项；`bpy.types` 中仅 `GaussianBlurStrip`（合成器模糊条，与 3DGS 无关）。
- `bpy.ops.import_scene.gltf` 可用（`hasattr=True`），为后续把真实商品 glTF 导入 Blender 原生渲染提供了入口（P1 工作项）。

**结论**：本机 Blender 5.2.0 LTS **没有原生 Gaussian Splat 导入/渲染能力**，`GSPLAT_NATIVE_SUPPORTED = False` 的门控是正确的。要呈现真正的 3DGS 写实资产，当前只能：① 用外部 3DGS 渲染器（WebGL splat viewer / 专用渲染器）单独出图后作为参考或贴图；② 把 splat/摄影测量结果转成带 PBR 贴图的 mesh glTF（需外部工具，质量取决于重建）；③ 升级到宣称支持原生 splat 的 Blender 版本并重新做 RNA 探针与成图验证（本机未安装，未验证，不得宣称可用）。

### 8.4 WebGL 最终截图（Lead 串行，Chrome 2370×1167 / 1440×900）

- `docs/qa/v0.4.0/final_realism_blender_1440.png`（P0 合入后，澄园 v1，assets 5/5，Objects 308 / Tris 170,817，0 pageerror；CPU 47→67.4°C 后回落）。
- `docs/qa/v0.4.0/final_realism_blender_render_gate_1440.png`（真实商品渲染门禁 + PWA v10 后，assets 5/5，Objects 308 / Tris 170,817，0 pageerror / 0 失败请求 / 无横向溢出；CPU 49.6→68.5°C 后回落）。
- 目检：暖白实体墙+吊顶、PBR 木地板、真实 GLTF 茶几/边几+多肉/餐椅、程序化亚麻沙发、接触阴影暗部可见；与 v0.3 相比消除塑料积木感，但仍是程序化+CC0 扫描混合，非照片级 3DGS。

### 8.5 Blender 原生 glTF 导入（P1，2026-12-22 10:02）

- lender_worker.py 新增 MODEL_GLTF_BINDINGS（4 个绑定：lounge_chair→mid_century_lounge_chair、dining_chair_case→modern_arm_chair_01、coffee_table_stone→modern_coffee_table_01、	v_cabinet_1800→modern_wooden_cabinet，模型/朝向与 workbench.js 的 MODEL_LIBRARY 一致）与 	ry_add_gltf_asset()：py.ops.import_scene.gltf 导入本地 CC0 1k glTF → 解除导入层级 → 先做 Y-up 矫正（绕 X −90°）与绑定 yaw → 再按目标尺寸（stretch/width）缩放、落地居中 → 挂到原 
oot（保留 sset["label"]、(x,0,z)、
otation_euler[1]=rotation_deg）→ 图片 pack() 进 .blend → 写 sset_source=gltf、model_id。任何异常打印告警并返回 None，dd_asset() 回退原程序化几何；DESIGN_MODEL_DIR 可覆盖模型目录。
- 实机：POST /v1/projects/prj_d049…/blender/render → ok=true，4 视图，约 16 s，无异常；CPU 49→59.5°C、GPU 27→35°C；.blend 由 2.1 MB 增至 6.0 MB（贴图已打包）。成图 docs/qa/v0.4.0/native/native_*.png 已更新：客厅可见真实 glTF 洞石+橡木几何腿茶几（长边沿沙发方向）、鸟瞰可见木格栅边柜；程序化亚麻沙发/床/餐桌/窗帘保持。说明：当前预览把餐椅作为餐桌资产的子件程序化生成，没有独立 dining_chair_case 资产，因此 modern_arm_chair_01 绑定只在存在独立餐椅/休闲椅资产时生效；potted_plant_04/side_table_01 的 Blender 侧仍为程序化边几+多肉。
- 测试：新增 	ests/test_blender_gltf_import.py（3 项：绑定与 workbench 模型/yaw 一致、glTF 优先+回退顺序、根对象/打包契约）；相关 Blender 测试合计 40 passed。对比图已用新成图重生成。

### 8.6 Cycles GPU 路径追踪（可选引擎，2026-12-22 10:11）

- 开关：POST /v1/projects/{id}/blender/render 请求体新增 engine: "eevee" | "cycles"（默认 eevee，models.BlenderRenderRequest），或环境变量 DESIGN_BLENDER_ENGINE=cycles；EEVEE 行为与成图完全不变。
- lender_worker.configure_cycles()：scene.render.engine="CYCLES"；优先 OPTIX / CUDA 设备（找到即 cycles.device="GPU"，找不到回退 CPU）；samples=64（final 128）、use_adaptive_sampling=True、daptive_threshold=0.02、use_denoising=True + OPENIMAGEDENOISE、max_bounces=6 / diffuse 4 / glossy 3 / transmission 4 / transparent 8、关闭反射/折射焦散；world（Nishita 天空/暖中性背景）、AgX Medium High Contrast、曝光 -0.15 与 EEVEE 共用。
- 命名：_render_variant() 仅对 Cycles 追加 -cycles 后缀，Cycles 成图（
ender-sunny-standard-solid-slab-dca-cycles*.png）与 EEVEE 成图并存互不覆盖。
- 实测（旗舰 prj_d049d31606214521a987262739fca210，standard，1120×720）：ok=true，4 视图 **49.6 s**（EEVEE 约 16 s）；CPU 47.5→56°C（功率约 55 W）、GPU 28→38°C、显存约 1.3 GB / 8 GB（GTX 1070）。成图归档 docs/qa/v0.4.0/cycles/cycles_{living,bedroom,dining,overview}.png；对比图 docs/qa/v0.4.0/realism_compare_eevee_vs_cycles.png。
- 目检：Cycles 带来真实间接光与柔和接触阴影，沙发亚麻、皮椅、木地板与洞石台面的高光/阴影过渡更自然，画面更接近照片；EEVEE 保留为默认实时预览/快速迭代。
- 测试：新增 	ests/test_blender_cycles.py 4 项（默认 eevee/接受 cycles/拒绝未知引擎、configure_cycles 结构与回退、payload 透传、变体命名空间）；全量 **540 passed**。

### 8.7 Cycles final 高质量成图与超时预算（2026-12-22 10:22）

- 发现：Settings.blender_render_timeout_seconds 默认 120 s，Cycles standard（约 50 s）可通过，但 Cycles final（1600×1024、128 采样、4 视图）在 120.3 s 时被 
ender_preview 判超时（ok=false、error="Blender render timed out."，子进程被回收、无残留 lender 进程）。
- 修复：lender.py 新增 _render_timeout(settings, options) —— EEVEE 沿用配置值（120 s）；Cycles 下限 standard 300 s / final 600 s，配置值更大时以配置为准；subprocess.run(timeout=_render_timeout(...))。
- 实测（旗舰 prj_d049d31606214521a987262739fca210，{"engine":"cycles","quality":"final"}）：ok=true、4 视图 **158.5 s**、无异常；CPU 48.8→55.3°C、GPU 38→54°C、显存约 1.3 / 8 GB（GTX 1070）。成图 1600×1024 归档 docs/qa/v0.4.0/cycles_final/cycles_final_{living,bedroom,dining,overview}.png。
- 目检：更高分辨率 + 128 采样下，窗帘褶皱、亚麻沙发织感、皮革椅高光、洞石台面与橡木茶几的接触阴影、木地板反射均更细腻，作为 v0.4.0 写实主图（README 引用 cycles_final_living.png）。
- 测试：	ests/test_blender_cycles.py 增至 5 项（新增 _render_timeout 预算断言）；全量 **541 passed / 0 failed（15.04 s）**；ruff PASS。

### 8.8 沙发旁软装（边几 + 多肉）接入 CC0 扫描 glTF（2026-12-22 10:45）

- 重构：lender_worker.py 抽出 _place_gltf(model_id, *, mode, dims, yaw_offset, location, rotation_y, label, collection)，支持 stretch / width / height / 
ative 四种适配；	ry_add_gltf_asset 与新的 	ry_add_gltf_vignette 共用它。新增 VIGNETTE_GLTF_BINDINGS：side_table → side_table_01（native，Poly Haven 原生 550×450×550.66 mm，与 SIDE_TABLE_TOP_M=0.5507 一致）、potted_plant → potted_plant_04（height 340 mm，对应 workbench it.height_mm: 340）。
- dd_side_table_vignette() 先尝试导入上述两件扫描（与 WebGL 工作台同款）；任一失败则移除已建节点（_remove_tree）并回退原程序化橡木边几 + 十二卷多肉（保留为 fallback）。
- 实机（旗舰 prj_d049d31606214521a987262739fca210）：
  - EEVEE standard：ok=true、4 视图 12.6 s、CPU 52→54.5°C、GPU 27→36°C；.blend 8.6 MB（含全部打包贴图）；
  - Cycles standard：ok=true、49.7 s、CPU 52.5→62.3°C、GPU 29→39°C；
  - Cycles final（1600×1024，128 采样）：ok=true、156.2 s、CPU 57.4°C、GPU 52°C。
- 成图已刷新：docs/qa/v0.4.0/native/native_*.png（EEVEE）、docs/qa/v0.4.0/cycles/cycles_*.png、docs/qa/v0.4.0/cycles_final/cycles_final_*.png；对比图 
ealism_compare_v0.3_vs_v0.4.png 与 
ealism_compare_eevee_vs_cycles.png 已重生成。客厅可见真实橡木边几（下层搁板）与陶盆多肉扫描替换了程序化方块边几。
- 测试：	ests/test_blender_gltf_import.py 增至 4 项（新增边几/多肉绑定与回退顺序断言）；Blender 相关 41 passed；全量 **546 passed / 0 failed（16.59 s）**；ruff PASS。

### 8.9 餐桌吊灯接入 CC0 glTF（modern_ceiling_lamp_01，2026-12-22 11:00）

- dd_ceiling_system()：对 kind == "pendant" 的灯具优先 _place_gltf("modern_ceiling_lamp_01", mode="height", dims=(0.4316, 0.4316, 0.82), ...)，按 workbench 的 nchor: "top" 从吊顶下缘悬挂（根节点 y = 灯具标高 + 0.045 − 0.82 m）；新增 _set_material_emission(prefix, color, strength) 给 modern_ceiling_globe 材质写暖色自发光（开启 2.4 / 关闭 0），由 ceiling_lights 开关控制。导入失败（或非 pendant 灯具）仍走原程序化镜片 + 边框。
- 至此 7 个 CC0 模型全部进入 Blender 原生渲染路径：茶几、电视柜、休闲椅、餐椅（有独立资产时）、边几、多肉、吊灯。
- 实机（旗舰）：EEVEE standard ok=true 16.2 s（CPU 53→54.9°C、GPU 31→39°C）；Cycles standard ok=true 50.7 s（CPU 52→63.1°C、GPU 32→41°C）；Cycles final ok=true 163.3 s（CPU 61.6°C、GPU 51°C）。餐区成图由原来的扁平圆盘换成白色玻璃球吊灯（吊线 + 吸顶盘 + 球罩），Cycles 下可见暖光。
- 成图刷新：docs/qa/v0.4.0/{native,cycles,cycles_final}/；对比图 
ealism_compare_eevee_vs_cycles.png 已重生成。
- 测试：	ests/test_blender_gltf_import.py 增至 5 项（吊灯绑定/发光/回退）；全量 **547 passed / 0 failed（21.47 s）**；ruff PASS。
- **热管理记录（如实）**：Cycles final 结束后未等 CPU 回落即启动全量 pytest，采样峰值 **76.1°C**（超过 70°C 阈值）；发现后立即停止重任务，静置冷却至 52.4°C。后续重任务须等采样 <65°C 再启动。
