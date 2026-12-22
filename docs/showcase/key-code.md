# 关键代码导读：工具是怎么"融合"起来的

> 面向展示、评审与二次开发。每一段都摘自仓库当前代码（v0.4.0），并标注文件与行号；完整实现请直接打开对应文件。
> 配套架构图：[architecture.zh.svg](architecture.zh.svg)（[PNG 版](architecture.zh.png)）；英文版 [architecture.en.svg](architecture.en.svg)（[PNG 版](architecture.en.png)）。

## 0. 一句话的融合逻辑

**输入只有三种**（一句话需求 / 户型海报 / 品牌型号），**中间只有一份事实源**（`ProjectPreview`，即 Scene IR），**输出是三套工具消费同一份数据**（CAD 工作台、WebGL 工作台、Blender 原生 Worker），外围再挂上资产、选品、门禁、审计与发布。AI 只负责把自然语言变成受 Schema 约束的意图 JSON；坐标、规则、版本永远由确定性引擎产出。

```text
用户输入 ──► 语义智能体(可选) ──► 意图 JSON ──► 确定性引擎(rules/guard/preview/store)
                                                     │
                                                     ▼
                                 ProjectPreview（单一 Scene IR）
                   ┌─────────────────────────────────┼──────────────────────────────┐
                   ▼                                 ▼                              ▼
             CAD 工作台(app.js/cad.py)       WebGL 工作台(three.js)          Blender Worker(EEVEE/Cycles)
                   │                                 ▲                              ▲
                   │                                 │                              │
                   └────── 资产层：CC0 家具/地板 PBR · 真实商品入库门禁 · 品牌选品 · 穿模审计 ──────┘
```

---

## 1. 真实商品渲染门禁：只有"批准 + 未过期 + 未撤回"才上屏

**文件**：`src/residential_design/web/real-products-gate.js` L18–31

```js
export function isRealProductEligible(entry, today) {
  if (!entry || typeof entry !== "object") return false;
  const day = typeof today === "string" && today ? today : new Date().toISOString().slice(0, 10);
  const expires = expiresAt(entry);
  const gate = entry.render_gate;
  if (!gate || gate.eligible !== true) return false;
  if (entry.status !== "approved" || entry.review_status !== "approved") return false;
  if (entry.authorization_status === "revoked" || entry.revocation != null) return false;
  if (expires != null && String(expires) < day) return false;
  const url = entry.web_url;
  if (typeof url !== "string" || !url.startsWith(REAL_PRODUCT_PREFIX)) return false;
  if (url.includes("..")) return false;
  return true;
}
```

**为什么重要**：这是"合规"落到代码里的地方。未批准（`auto_validated`）、已过期、已撤回、或 URL 不在受控目录下的资产一律返回 `false`，工作台自动回退 CC0/程序化几何。同一规则在后端 `scripts/import_real_asset.py` 的 `_render_gate()` 与前端各自实现、由测试同时约束。

---

## 2. 工作台启动时动态绑定：真实商品 > CC0 扫描 > 程序化

**文件**：`src/residential_design/web/workbench.js` L259–290

```js
async function loadRealProductBindings() {
  try {
    const response = await fetch("/v1/assets/real-products", {
      headers: { Accept: "application/json" },
      cache: "no-store",
    });
    if (!response.ok) return;
    const manifest = await response.json();
    Object.assign(REAL_PRODUCT_BINDINGS, realProductBindings(manifest));
  } catch (error) {
    console.warn("[rd:assets] 真实商品清单不可用，继续使用程序化/CC0 资产：", error?.message || error);
  }
}

await loadRealProductBindings();

function resolveModelBinding(asset) {
  if (!asset) return null;
  const catalogId = String(asset.catalog_id || "");
  if (catalogId && Object.prototype.hasOwnProperty.call(REAL_PRODUCT_BINDINGS, catalogId)) {
    return { ...REAL_PRODUCT_BINDINGS[catalogId] };
  }
  const categoryKey = `category:${asset.category || ""}`;
  if (asset.category && Object.prototype.hasOwnProperty.call(REAL_PRODUCT_BINDINGS, categoryKey)) {
    return { ...REAL_PRODUCT_BINDINGS[categoryKey] };
  }
  // 再查 CC0 MODEL_LIBRARY，最后回退程序化几何
}
```

**融合点**：`GET /v1/assets/real-products` 只返回脱敏后的门禁/绑定/尺寸字段（授权证据、审核人、商品图记录留在后端）。用户导入并 `--approve` 一个带 `bind_catalog_ids` 的真实商品 GLB 后，工作台下次加载即自动替换对应家具，无需改代码。

---

## 3. 入库门禁：授权材料不全、未人工审核，就不给渲染资格

**文件**：`scripts/import_real_asset.py` L1370–1404（`_render_gate`，节选）

```python
def _render_gate(entry: dict, today: str) -> dict:
    """渲染门禁：只有 approved 且授权材料完整、未过期、未撤回的条目才 eligible。"""
    rs = entry.get("review_status")
    auth = entry.get("authorization_status")
    if rs == "revoked" or auth == "revoked":
        return {"eligible": False, "state": "revoked", "reasons": ["授权已撤回（revoked），不得进入渲染"]}
    missing, reasons, expired = _authorization_package_issues(entry, today)
    if expired:
        return {"eligible": False, "state": "expired", "reasons": [f"许可已到期：{r}" for r in reasons] or ["许可已到期"]}
    if missing or reasons:
        detail = [*[f"缺少 {m}" for m in missing], *reasons]
        return {"eligible": False, "state": "pending", "reasons": detail}
    if rs == "pending":
        return {"eligible": False, "state": "pending", "reasons": ["授权待补全或待复核"]}
    if rs != "approved":
        return {"eligible": False, "state": "unapproved", "reasons": ["尚未通过人工审核（review_status != approved）"]}
    ...
```

同一脚本还强制校验：`authorization_evidence`（授权书/聊天记录/购买凭证的文件路径 + SHA-256 或文字说明）、`license_scope.allowed_commercial_use / allowed_derivative`、`expires_at`、`authorized_by`、`authorized_at`；以及 glTF 2.0 格式、米制建模、+Y 朝上、pivot 落地容差 25 mm、声明尺寸误差 ≤ max(50 mm, 15%)、三角面 ≤500,000、单模型 ≤64 MB、单贴图 ≤24 MB 等。**当前真实商品库已入库 1 个真实商品资产**：`wayfair_mercer41_frankie_velvet_sofa`（Khronos GlamVelvetSofa / Wayfair Mercer41 沙发，CC BY 4.0，© 2021 Wayfair, LLC / Eric Chadwick，署名与修改说明见 `THIRD_PARTY_NOTICES.md` §2.3），经 `--approve` 后绑定到三人位沙发，WebGL 与 Blender 均已实测生效（`docs/qa/real-assets-alignment/`）。淘宝/京东等其余真实商品资产仍为 0，不伪造。

---

## 4. Blender 原生渲染接入同一批 CC0 扫描：`_place_gltf`

**文件**：`src/residential_design/blender_worker.py` L1372–1452（节选）

```python
def _place_gltf(model_id, *, mode, dims, yaw_offset, location, rotation_y, label, collection):
    """Import one bundled CC0 scan, fit it, and place it at ``location``.

    mode: "stretch" (dims=(w, d, h)), "width" (uniform, dims[0]), "height"
    (uniform, dims[2]) or "native" (metres as authored, scale 1.0).
    """
    gltf = models_directory() / model_id / f"{model_id}_1k.gltf"
    if not gltf.is_file():
        return None
    try:
        before = {obj.name for obj in bpy.data.objects}
        bpy.ops.import_scene.gltf(filepath=str(gltf))
        imported = [obj for obj in bpy.data.objects if obj.name not in before]
        ...
        # glTF is Y-up (Blender converts to Z-up on import): rotate -90° about X
        upright = Matrix.Rotation(math.radians(-90.0), 4, "X")
        # Match workbench.js: apply the per-binding yaw BEFORE measuring the bbox
        align = Matrix.Rotation(math.radians(yaw_offset), 4, "Y")
        for obj in imported:
            obj.matrix_world = align @ upright @ obj.matrix_world
        low, high = _gltf_world_bounds(imported)
        ...
        root = bpy.data.objects.new(label, None)
        collection.objects.link(root)
        root.location = tuple(location)
        root.rotation_euler[1] = rotation_y
        ...
        return root
    except Exception as exc:  # any import problem falls back to procedural geometry
        print(f"[blender_worker] glTF {model_id} 导入失败，回退程序化几何：{exc}", flush=True)
        return None
```

**融合点**：同一批 Poly Haven CC0 模型，WebGL 里用 three.js 的 GLTFLoader 加载，Blender 里用 `bpy.ops.import_scene.gltf` 导入；yaw 与 `workbench.js` 的 `MODEL_LIBRARY` 完全一致，先旋转后测量包围盒，贴图 `pack()` 进 `.blend`，失败自动回退程序化。7 个 CC0 模型（茶几、边柜、边几、多肉、吊灯、休闲椅、餐椅）全部走这条路径。

---

## 5. 可选 Cycles GPU 路径追踪：同一 Worker 的第二条渲染管线

**文件**：`src/residential_design/blender_worker.py` L2436–2477（`configure_cycles`，节选）

```python
def configure_cycles(scene, final_quality):
    """v0.4.0 opt-in path-traced still: Cycles on GPU when a backend exists."""
    scene.render.engine = "CYCLES"
    cycles = scene.cycles
    try:
        preferences = bpy.context.preferences.addons["cycles"].preferences
        for backend in ("OPTIX", "CUDA"):
            try:
                preferences.compute_device_type = backend
                preferences.get_devices()
                devices = [device for device in preferences.devices if device.type == backend]
                if devices:
                    for device in preferences.devices:
                        device.use = device.type == backend
                    cycles.device = "GPU"
                    break
            except Exception:
                continue
    except Exception:
        pass
    for attribute, value in (
        ("samples", 128 if final_quality else 64),
        ("use_adaptive_sampling", True),
        ("adaptive_threshold", 0.02),
        ("use_denoising", True),
        ...
    ):
        setattr(cycles, attribute, value)
```

API 侧只需在 `POST /v1/projects/{id}/blender/render` 的请求体里传 `{"engine":"cycles","quality":"final"}`（或环境变量 `DESIGN_BLENDER_ENGINE=cycles`）；Cycles 成图带 `-cycles` 后缀，不覆盖 EEVEE 预览。`blender.py` 的 `_render_timeout()` 会为 Cycles 自动放宽超时预算（standard ≥300 s / final ≥600 s）。

---

## 6. 品牌选品：本地公开快照 + 可插拔外部搜索，不抓受限页面、不伪造模型

**文件**：`src/residential_design/sourcing.py` L1178–1215（`search_candidates`，节选）

```python
async def search_candidates(
    query: SourcingQuery | Mapping[str, Any],
    connector: SearchConnector | None = None,
    *,
    catalog: BrandCatalog | Mapping[str, Any] | None = None,
    settings: Any = None,
) -> list[ProductCandidate]:
    """Search the local seed catalogue and optionally an external connector.
    Results are filtered by the structured query, merged (seed first), deduped
    by normalized URL / brand+model / title, ranked and truncated to query.limit.
    """
    ...
    local = [
        item.model_copy(deep=True)
        for item in catalog.items
        if candidate_matches_query(item, query) and _passes_constraints(item, query)
    ]
    active = connector
    if active is None and resolved.sourcing_provider != "disabled":
        ...
```

- 本地目录 `src/residential_design/data/brand_catalog.json`：21 条 **2026-12-22 公开检索快照**（家具 13 / 地板 8），只有公开可见的名称、型号、规格、价格与来源 URL，**没有商品图、没有 3D 模型**；每条 `authorization_status = public_reference_only`。
- 外部连接器支持 Serper / Tavily / SearXNG / generic JSON，通过 `DESIGN_SOURCING_PROVIDER=http` + `DESIGN_SOURCING_SEARCH_URL` + `DESIGN_SOURCING_API_KEY` 启用；默认 `disabled`，本次未用真实 Key 实测。
- 插件 `brand-sourcing`（`src/residential_design/plugins/builtin/brand_sourcing.py`）把结果包装为候选卡片，可登记**建模请求**（状态机 `queued / needs_provider / processing / ready / failed`）。没有厂商 GLB 或 3DGS/摄影测量 provider 时明确返回 `needs_provider`，**不生成假模型**。

---

## 7. 穿模审计：逐房间、逐构件、可白名单的几何体检

**文件**：`scripts/audit_clipping.py` L2163–2180（`audit_preview`，节选）

```python
def audit_preview(preview: Any, *, curtain_rule: str = "workbench", title: str = "") -> dict[str, Any]:
    """Audit one preview payload (ProjectPreview model or its JSON dict)."""
    payload = _as_payload(preview)
    ctx = AuditContext(payload, curtain_rule=curtain_rule, title=title)
    report = ctx.report
    _check_walls_and_openings(ctx)
    _check_floor_furniture(ctx)
    ...
    _check_furniture_furniture(ctx, floor_parts)
    _check_wall_mounted(ctx)
    ...
```

- 用 2D 多边形相交 + 竖向区间门控，按 `workbench.js` 同一套几何公式镜像检查：墙/门窗、地面家具、家具之间、挂墙设备、窗帘、吊顶等。
- 结果：90 / 128 / 160㎡ 三个户型 `--strict-external` 全部 **0 违规**（白名单 13 项，见 `docs/qa/clipping-audit-v0.4.0.md`）。

---

## 8. 单一事实源：`build_preview`

**文件**：`src/residential_design/preview.py` L3980–3994

```python
def build_preview(
    spec: ProjectSpec,
    cad_ingestion: CadIngestion | None = None,
    cad_scene_ir: CadSceneIR | None = None,
) -> ProjectPreview:
    if (cad_ingestion is not None and cad_scene_ir is not None
            and cad_ingestion.status == "confirmed" and cad_ingestion.confirmed_candidate_id):
        return _build_cad_import_preview(spec, cad_ingestion, cad_scene_ir)
    if spec.rooms and all(len(room.boundary) >= 4 for room in spec.rooms):
        ...
```

`ProjectPreview` 由 `api.py`（74 个路由）分发给 CAD 平面、WebGL 场景、Blender 渲染、穿模审计、DXF/PDF 图纸；规格变更只能由服务端生成新版本并触发规则重检，前端只读。

---

## 9. 工程规模与验证（v0.4.0，2026-12-22）

| 指标 | 数值 |
| --- | --- |
| API 路由 | 74 |
| 内置插件 | 6（文字/语音平面、海报识别、商品图/型号建模、照片→3D 高斯、在线授权家具库、品牌选品与建模请求） |
| CC0 家具模型 | 7 个（38 文件，约 11.5 MiB，61,831 三角面），WebGL + Blender 双端使用 |
| CC0 地板 PBR | 6 套 / 24 张贴图，WebGL + Blender 双端铺装 |
| 穿模审计 | 3 户型 0 违规（白名单 13） |
| 自动化测试 | **547 passed**（pytest）+ **62** 项在线 smoke + ruff 通过 |
| 原生渲染（旗舰 4 视图） | EEVEE Next ≈16 s；Cycles GPU ≈50 s；Cycles final 1600×1024 ≈160 s |
| 版本 | `0.4.0`（PWA `rd-shell-v11`） |

完整数据与证据见 [docs/qa/v0.4.0/README.md](../qa/v0.4.0/README.md)、[发布说明](../product/release-notes-v0.4.0.md)、[写实方案](../rendering/realism-plan.md)。

---

## 10. 引用与感谢

本项目站在许多优秀开源工作的肩膀上，完整许可见 [THIRD_PARTY_NOTICES.md](../../THIRD_PARTY_NOTICES.md)：

- **外部语义智能体平台**：外接语义智能体的发布与 OpenAPI 通道；
- **Poly Haven** 与 Dimitrios Savva、Jenelle van Heerden、Sergej Majboroda、Rob Tuytel、Amal Kumar、Vibrant Nordic、Kuutti Siitonen、Amin、Patrik Pangerl、James Ray Cock：CC0 家具模型与 PBR 贴图；
- **three.js**（mrdoob 与贡献者）：WebGL 渲染、GLTFLoader、OrbitControls、BufferGeometryUtils；
- **Lucide**：图标；**Khronos Group**：glTF 规范与 Sample Assets；
- **Blender Foundation**：EEVEE Next 与 Cycles；
- **FastAPI、Pydantic、Uvicorn、HTTPX、Pillow、Shapely、ReportLab、ezdxf、pytest、ruff、Hypothesis** 等依赖的维护者。
