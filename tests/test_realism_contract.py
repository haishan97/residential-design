"""Realism contract (offline, static).

Locks the *existing* photographic-realism building blocks of the WebGL
workbench and the Blender worker, keeps the 3DGS capture chain honest about
being metadata/placeholder-only, and requires ``docs/rendering/realism-plan.md``
to document the gaps (AO / contact shadows / denoise / Cycles / splat import)
that the code does not implement yet.

No browser, Blender, GPU, network or ``bpy`` import is needed: everything here
is plain text/AST inspection, safe to run while heavy renders are forbidden.
When a documented gap gets implemented, the conditional assertions below
switch from "the plan must document it" to "the code must configure it
correctly", so the test does not fail merely because the code improved.
"""
from __future__ import annotations

import ast
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PKG = ROOT / "src" / "residential_design"
WORKBENCH = PKG / "web" / "workbench.js"
WORKER = PKG / "blender_worker.py"
CAPTURE = PKG / "plugins" / "builtin" / "capture_to_asset.py"
ASSET_PROVIDER = PKG / "plugins" / "builtin" / "asset_provider.py"
LIBRARY = PKG / "plugins" / "library.py"
CONFIG = PKG / "config.py"
MODEL_LIBRARY = PKG / "data" / "model_library.json"
PLAN = ROOT / "docs" / "rendering" / "realism-plan.md"

EXPECTED_CATALOG_MATERIALS = {
    "mat_oak", "mat_walnut", "mat_linen_green", "mat_linen_warm", "mat_stone_light",
    "mat_cabinet_white", "mat_metal_black", "mat_glass", "mat_gray_oak", "mat_herringbone",
    "mat_leather_black", "mat_leather_brown", "mat_leather_cream", "mat_fabric_gray",
    "mat_fabric_terracotta", "mat_paint_warmwhite", "mat_paint_sage", "mat_paint_clay",
}


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _js_block(source: str, opener: str) -> str:
    """Return the balanced ``{...}`` block that follows ``opener`` in JS source."""
    start = source.index(opener)
    first = source.index("{", start + len(opener) - 1)
    depth = 0
    in_string: str | None = None
    escaped = False
    for index in range(first, len(source)):
        char = source[index]
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == in_string:
                in_string = None
            continue
        if char in "\"'`":
            in_string = char
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return source[first:index + 1]
    raise AssertionError(f"unbalanced JS block after {opener!r}")


def _js_entries(block: str) -> dict[str, str]:
    """Split a JS object literal into its direct ``key: {...}`` entries."""
    entries: dict[str, str] = {}
    pattern = re.compile(r"^  ([A-Za-z_][A-Za-z0-9_]*):\s*\{", re.MULTILINE)
    for match in pattern.finditer(block):
        first = block.index("{", match.start())
        depth = 0
        for index in range(first, len(block)):
            char = block[index]
            if char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
                if depth == 0:
                    entries[match.group(1)] = block[first:index + 1]
                    break
    return entries


def _js_numbers(entry: str) -> dict[str, float]:
    return {
        key: float(value)
        for key, value in re.findall(r"([A-Za-z_][A-Za-z0-9_]*):\s*(-?\d+(?:\.\d+)?)\b", entry)
    }


def _py_literal(source: str, name: str):
    tree = ast.parse(source)
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == name for target in node.targets
        ):
            return ast.literal_eval(node.value)
    raise AssertionError(f"{name} assignment not found")


def _workbench() -> str:
    return _read(WORKBENCH)


def _worker() -> str:
    return _read(WORKER)


def _plan() -> str:
    assert PLAN.is_file(), "docs/rendering/realism-plan.md is missing"
    return _read(PLAN)


# ---------------------------------------------------------------------------
# WebGL workbench (Three.js) — existing realism building blocks
# ---------------------------------------------------------------------------


def test_workbench_color_pipeline_and_light_looks():
    source = _workbench()
    assert "renderer.outputColorSpace = THREE.SRGBColorSpace" in source
    assert "renderer.shadowMap.enabled = true" in source
    assert re.search(
        r"renderer\.shadowMap\.type = THREE\.(PCFSoftShadowMap|VSMShadowMap|PCFShadowMap|BasicShadowMap)",
        source,
    ), "shadow map type must stay explicit"
    assert re.search(
        r"renderer\.toneMapping = THREE\.(ACESFilmicToneMapping|AgXToneMapping|NeutralToneMapping)",
        source,
    ), "a filmic / AgX / neutral tone mapper is required"
    assert "this.renderer.toneMappingExposure = look.exposure;" in source
    assert "function pickLook(" in source
    looks = _js_entries(_js_block(source, "const LIGHT_LOOKS = {"))
    assert set(looks) == {"daylight", "golden", "studio", "rainy", "night"}
    for name, entry in looks.items():
        values = _js_numbers(entry)
        for key in ("sun", "hemi", "fill", "envIntensity", "exposure"):
            assert key in values, f"LIGHT_LOOKS.{name} missing {key}"
        assert 0.5 <= values["exposure"] <= 1.6, f"{name} exposure out of sane range"
        assert 0.0 <= values["envIntensity"] <= 1.5, f"{name} envIntensity out of range"
        assert 0.0 <= values["fill"] <= 1.0, f"{name} fill out of range"
        assert 0.0 <= values["hemi"] <= 1.5, f"{name} hemisphere out of range"
        assert 0.0 <= values["sun"] <= 4.0, f"{name} sun out of range"


def test_workbench_pmrem_environment_contract():
    source = _workbench()
    for token in (
        "buildStudioEnvironment() {",
        "source.mapping = THREE.EquirectangularReflectionMapping;",
        "source.colorSpace = THREE.SRGBColorSpace;",
        "const pmrem = new THREE.PMREMGenerator(this.renderer);",
        "const target = pmrem.fromEquirectangular(source);",
        "this.studioEnv = target.texture;",
        "pmrem.dispose();",
        "this.scene.environment = this.studioEnv;",
        "this.scene.environmentIntensity =",
    ):
        assert token in source, f"workbench.js lost IBL contract: {token}"
    # The background is a gradient texture; lighting comes from the PMREM env.
    assert "this.scene.background = gradientTexture(look.bgTop, look.bgBottom);" in source


def test_workbench_shadows_and_light_rig_contract():
    source = _workbench()
    for token in (
        "this.sun.castShadow = true;",
        "this.sun.shadow.bias =",
        "this.sun.shadow.normalBias =",
        "this.sun.shadow.radius =",
        "shadowCamera.left =",
        "shadowCamera.updateProjectionMatrix();",
        "new THREE.HemisphereLight(",
        "this.fill = new THREE.DirectionalLight(",
    ):
        assert token in source, f"workbench.js lost light/shadow contract: {token}"
    map_size = re.search(r"this\.sun\.shadow\.mapSize\.set\((\d+),\s*(\d+)\)", source)
    assert map_size is not None, "sun shadow map size must stay explicit"
    assert map_size.group(1) == map_size.group(2)
    assert int(map_size.group(1)) >= 2048, "sun shadow map must not drop below 2048"
    assert re.search(r"const light = new THREE\.PointLight\(", source), "fixture point lights missing"
    assert "light.castShadow = false;" in source or "light.castShadow = true;" in source


def test_workbench_material_library_is_pbr_and_physical():
    source = _workbench()
    materials = _js_entries(_js_block(source, "const MATERIAL_LIBRARY = {"))
    assert set(materials) == EXPECTED_CATALOG_MATERIALS
    for material_id, entry in materials.items():
        values = _js_numbers(entry)
        assert "roughness" in values and 0.0 < values["roughness"] <= 1.0, material_id
        assert "metalness" in values and 0.0 <= values["metalness"] <= 1.0, material_id
    # Wood veneers: satin lacquer coat + colour/bump maps.
    for material_id in ("mat_oak", "mat_walnut", "mat_gray_oak", "mat_herringbone"):
        values = _js_numbers(materials[material_id])
        assert 0.3 <= values["roughness"] <= 0.6, material_id
        assert values.get("clearcoat", 0.0) >= 0.08, material_id
        assert "map: \"wood\"" in materials[material_id]
        assert "bump: \"wood\"" in materials[material_id]
    # Textiles: high roughness + sheen lobe + weave bump.
    for material_id in ("mat_linen_green", "mat_linen_warm", "mat_fabric_gray", "mat_fabric_terracotta"):
        values = _js_numbers(materials[material_id])
        assert values["roughness"] >= 0.82, material_id
        assert values.get("sheen", 0.0) >= 0.3, material_id
        assert "sheenRoughness" in values and "sheenColor" in materials[material_id]
        assert "bump: \"weave\"" in materials[material_id]
    # Leather: clearcoat sheen layer + leather grain bump.
    for material_id in ("mat_leather_black", "mat_leather_brown", "mat_leather_cream"):
        values = _js_numbers(materials[material_id])
        assert values.get("clearcoat", 0.0) >= 0.15, material_id
        assert "bump: \"leather\"" in materials[material_id]
    metal = _js_numbers(materials["mat_metal_black"])
    assert metal["metalness"] >= 0.8 and metal["roughness"] <= 0.45
    assert "bump: \"brushed\"" in materials["mat_metal_black"]
    glass = _js_numbers(materials["mat_glass"])
    assert glass["transmission"] >= 0.8 and 1.3 <= glass["ior"] <= 1.6
    stone = _js_numbers(materials["mat_stone_light"])
    assert 0.25 <= stone["roughness"] <= 0.55 and stone.get("clearcoat", 0.0) > 0
    assert "map: \"stone\"" in materials["mat_stone_light"]
    # Factory: physical material for coat/sheen/transmission, standard otherwise.
    for token in (
        "new THREE.MeshPhysicalMaterial(params)",
        "new THREE.MeshStandardMaterial(params)",
        "params.clearcoat = clearcoat;",
        "params.sheen = sheen;",
        "params.sheenRoughness = def?.sheenRoughness ?? 0.65;",
        "params.ior = def?.ior ?? 1.45;",
        "params.bumpMap = bump;",
        "params.bumpScale = opts.bumpScale ?? def.bumpScale ?? 0.1;",
        "envMapIntensity",
    ):
        assert token in source, f"workbench.js lost PBR factory contract: {token}"
    accents = _js_entries(_js_block(source, "const ACCENTS = {"))
    for accent_id in ("__linenWhite", "__rugField", "__curtain", "__wall", "__ceiling", "__brass", "__porcelain"):
        assert accent_id in accents, f"missing renderer accent material {accent_id}"


def test_workbench_procedural_texture_and_floor_contract():
    source = _workbench()
    for token in (
        "function cachedTexture(",
        "new THREE.CanvasTexture(canvas)",
        "texture.colorSpace = srgb ? THREE.SRGBColorSpace : THREE.NoColorSpace;",
        "function woodGrainCanvas()",
        "function stoneCanvas()",
        "function weaveCanvas()",
        "function leatherCanvas()",
        "function brushedCanvas()",
        "function plasterCanvas()",
        "function textureFor(kind)",
        "function plankTexture()",
        "plankTextureCache.colorSpace = THREE.SRGBColorSpace;",
        "addFloorSlab(slab) {",
        "texture.repeat.set(",
    ):
        assert token in source, f"workbench.js lost texture/floor contract: {token}"
    assert re.search(r"plankTexture\(\)\.clone\(\)", source)
    assert re.search(r"roughness:\s*[\d.]+\s*,\s*metalness:\s*0\s*,\s*envMapIntensity:", source)
    assert re.search(r"texture\.anisotropy = \d+;", source)
    assert re.search(r"plankTextureCache\.anisotropy = \d+;", source)
    # Colour maps are authored as sRGB canvases; linear data maps must exist.
    assert "woodGrainCanvas" in source and "srgb: true" in source
    # Known gap: the same painted sRGB canvas is reused as height for wood/stone
    # until the P0 patch lands; the plan must describe the linear-data fix.
    plan = _plan()
    if "linearBumpTexture" not in source:
        assert "NoColorSpace" in plan and "bump" in plan


def test_workbench_camera_and_render_loop_contract():
    source = _workbench()
    camera = re.search(r"new THREE\.PerspectiveCamera\((\d+(?:\.\d+)?),\s*1,\s*([\d.]+),\s*(\d+)\)", source)
    assert camera is not None, "workbench camera must stay explicit"
    assert 35.0 <= float(camera.group(1)) <= 50.0
    assert float(camera.group(2)) <= 0.05 and int(camera.group(3)) >= 100
    assert "fov_deg" in source and "activeHorizontalFov" in source
    assert "this.renderer.render(this.scene, this.camera);" in source


def test_bundled_scan_library_is_cc0_and_bound_in_workbench():
    library = json.loads(_read(MODEL_LIBRARY))
    models = library["models"]
    assert library["model_count"] == len(models) >= 7
    assert library["source"]["license"] == "CC0-1.0"
    source = _workbench()
    for model_id, model in models.items():
        assert model["license"] == "CC0-1.0", model_id
        assert model.get("triangles", 0) > 0, model_id
        assert model.get("files"), model_id
        assert model_id in source, f"{model_id} is bundled but not bound in workbench.js"
        entry = PKG / "web" / "assets" / "models" / model_id / f"{model_id}_1k.gltf"
        assert entry.is_file(), f"missing bundled glTF {entry}"


# ---------------------------------------------------------------------------
# Blender worker — existing realism building blocks
# ---------------------------------------------------------------------------


def test_blender_worker_engine_and_color_management_contract():
    source = _worker()
    ast.parse(source)  # stays syntactically valid
    assert 'scene.render.engine = "BLENDER_EEVEE_NEXT"' in source
    transform = re.search(r'scene\.view_settings\.view_transform = "([^"]+)"', source)
    assert transform is not None and transform.group(1) == "AgX"
    look = re.search(r'scene\.view_settings\.look = "([^"]+)"', source)
    assert look is not None and look.group(1).startswith("AgX")
    exposure = re.search(r"scene\.view_settings\.exposure = (-?\d+(?:\.\d+)?)", source)
    assert exposure is not None and -1.0 <= float(exposure.group(1)) <= 0.5
    assert 'scene.render.image_settings.file_format = "PNG"' in source
    assert "scene.render.film_transparent = False" in source
    resolution = re.search(
        r"scene\.render\.resolution_x = (\d+) if final_quality else (\d+)\s*\n"
        r"\s*scene\.render\.resolution_y = (\d+) if final_quality else (\d+)",
        source,
    )
    assert resolution is not None, "resolution contract missing"
    final_w, std_w, final_h, std_h = (int(value) for value in resolution.groups())
    assert final_w >= 1600 and final_h >= 1024 and std_w >= 1120 and std_h >= 720
    samples = re.search(r'\("taa_render_samples",\s*(\d+) if final_quality else (\d+)\)', source)
    assert samples is not None
    assert int(samples.group(1)) >= 96 and int(samples.group(2)) >= 48
    assert re.search(r'use_raytracing["\']?\s*,\s*True|use_raytracing\s*=\s*True', source)
    assert re.search(r'use_shadows["\']?\s*,\s*True|use_shadows\s*=\s*True', source)


def test_blender_worker_world_and_lighting_contract():
    source = _worker()
    for token in (
        "scene.world = bpy.data.worlds.new(",
        "scene.world.use_nodes = True",
        "weather_worlds = {",
        "ShaderNodeTexSky",
        'sky.sky_type = "NISHITA"',
        "sky.sun_elevation =",
        "sky.sun_rotation =",
        "sky.altitude =",
        "sky.air_density =",
        "sky.dust_density =",
        'bpy.ops.object.light_add(type="SUN"',
        "sun.data.angle =",
        'fill.name = "Warm interior bounce"',
        "fill.data.shadow_soft_size =",
        'bpy.ops.object.light_add(type="AREA"',
        'presentation_light.data.shape = "DISK"',
        "presentation_light.data.size =",
        "presentation_light.data.energy =",
        "def add_lighting(preview, width, depth, height, options):",
    ):
        assert token in source, f"blender_worker.py lost lighting contract: {token}"
    for weather in ("sunny", "cloudy", "rainy", "night"):
        assert f'"{weather}":' in source, f"weather look {weather} missing"
    # Point lights for fixtures are created inside add_lighting.
    lighting = source[source.index("def add_lighting("):source.index("def main(")]
    assert 'type="POINT"' in lighting
    assert "power_w" in lighting


def test_blender_worker_procedural_microdetail_contract():
    source = _worker()
    recipes = _py_literal(source, "TEXTURE_RECIPES")
    assert set(recipes) == {"wood", "stone", "fabric", "leather", "metal", "wall", "paint"}
    for kind, recipe in recipes.items():
        for key in ("scale", "detail", "distortion", "bump", "distance", "spread", "ramp"):
            assert key in recipe, f"TEXTURE_RECIPES.{kind} missing {key}"
        assert recipe["bump"] > 0 and recipe["distance"] > 0, kind
        low, high = recipe["spread"]
        assert 0.0 < low < 1.0 < high, f"{kind} roughness spread must bracket the base roughness"
    finish = _py_literal(source, "MATERIAL_FINISH")
    presets = _py_literal(source, "MATERIAL_PRESETS")
    assert set(finish) == set(presets) == EXPECTED_CATALOG_MATERIALS
    for material_id in ("mat_linen_green", "mat_linen_warm", "mat_fabric_gray", "mat_fabric_terracotta"):
        clearcoat, coat_rough, sheen, sheen_rough = finish[material_id]
        assert sheen >= 0.3 and 0.0 <= sheen_rough <= 1.0, material_id
    for material_id in ("mat_oak", "mat_walnut", "mat_leather_black"):
        clearcoat, coat_rough, _sheen, _sheen_rough = finish[material_id]
        assert clearcoat > 0 and 0.0 <= coat_rough <= 1.0, material_id
    for token in (
        'nodes.new("ShaderNodeTexNoise")',
        'nodes.new("ShaderNodeValToRGB")',
        'nodes.new("ShaderNodeBump")',
        'nodes.new("ShaderNodeMapRange")',
        'nodes.new("ShaderNodeTexCoord")',
        'bsdf.inputs["Roughness"].default_value = roughness',
        'bsdf.inputs["Metallic"].default_value = metallic',
        '"Coat Weight"',
        '"Coat Roughness"',
        '"Sheen Weight"',
        '"Sheen Roughness"',
        'links.new(tex.outputs["Fac"], bump.inputs["Height"])',
        'links.new(rough_map.outputs["Result"], bsdf.inputs["Roughness"])',
    ):
        assert token in source, f"blender_worker.py lost procedural material contract: {token}"
    floor = source[source.index("def wood_floor_material("):source.index("def shade_smooth(")]
    for token in (
        'nodes.new("ShaderNodeTexBrick")',
        "planks.offset =",
        '"Brick Width"',
        '"Row Height"',
        '"Mortar Size"',
        'bsdf.inputs["Coat Weight"].default_value =',
        'grain.inputs["Distortion"].default_value =',
    ):
        assert token in floor, f"wood_floor_material lost contract: {token}"


def test_blender_worker_camera_and_depth_of_field_contract():
    source = _worker()
    for token in (
        'camera.data.lens = view.get("lens_mm", 28)',
        'camera.data.sensor_fit = "HORIZONTAL"',
        "camera.data.sensor_width = 36",
        "18.0 / math.tan(math.radians(fov_deg) / 2)",
        "camera.data.dof.use_dof = True",
        "camera.data.dof.focus_distance =",
        "camera.data.dof.aperture_fstop =",
    ):
        assert token in source, f"blender_worker.py lost camera/DOF contract: {token}"
    fstop = re.search(r"camera\.data\.dof\.aperture_fstop = ([^\n]+)", source)
    assert fstop is not None
    # Either the historical fixed 6.3 or a per-view override is acceptable.
    assert "6.3" in fstop.group(1) or "view.get(" in fstop.group(1)


# ---------------------------------------------------------------------------
# P0 realism implementation guards (W1-W3, W4 hook, B1-B3)
# ---------------------------------------------------------------------------


def test_p0_workbench_contact_shadow_bump_and_env_resolution_landed():
    source = _workbench()
    for token in (
        # W1 contact-shadow decal
        "function contactShadowTexture()",
        "const contactShadowGeometry = new THREE.PlaneGeometry(1, 1);",
        "contactShadowGeometry.userData.shared = true;",
        "contactShadowY(asset = null) {",
        "addContactShadow(asset, width, depth) {",
        "mesh.raycast = () => {};",
        "if (!isFloorAsset(asset) || asset.category === \"table_lamp\") return;",
        "const contactShadow = this.addContactShadow(asset, width, depth);",
        "if (contactShadow) root.add(contactShadow);",
        "if (child.userData?.contactShadow) continue;",
        "if (!object.geometry || object.userData?.contactShadow) return;",
        # W2 linear bump data
        "function linearBumpTexture(source)",
        "data.colorSpace = THREE.NoColorSpace;",
        "const bump = painted && painted === params.map ? linearBumpTexture(painted) : painted;",
        # W3 1024x512 studio environment
        "canvas.width = 1024; canvas.height = 512;",
        "ctx.scale(2, 2); // keep the softbox layout below in 512x256 design units",
    ):
        assert token in source, f"P0 workbench change missing: {token}"
    # W1 must stay a child of the asset root so drag/rotation carry it along.
    contact = source[source.index("addContactShadow(asset, width, depth) {"):source.index("addCatalogAsset(asset) {")]
    assert "mesh.position.set(0, this.contactShadowY(asset), 0);" in contact
    assert "this.furnitureGroup.add(mesh)" not in contact


def test_w4_look_calibration_hook_is_optional_and_defaults_untouched():
    source = _workbench()
    for token in (
        "lookCalibration = null } = {}) {",
        "this.lookCalibration = lookCalibration && typeof lookCalibration === \"object\" ? lookCalibration : null;",
        "const baseLook = pickLook(weather, daylight, accent_lights);",
        "const lookName = Object.keys(LIGHT_LOOKS).find((name) => LIGHT_LOOKS[name] === baseLook);",
        "const calibrated = lookName ? this.lookCalibration?.[lookName] : null;",
        "const look = calibrated && typeof calibrated === \"object\" ? { ...baseLook, ...calibrated } : baseLook;",
        "this.renderer.toneMappingExposure = look.exposure;",
    ):
        assert token in source, f"W4 calibration hook missing: {token}"
    # Shipping defaults stay as reviewed until screenshot QA signs off W4.
    looks = _js_entries(_js_block(source, "const LIGHT_LOOKS = {"))
    daylight = _js_numbers(looks["daylight"])
    assert (daylight["sun"], daylight["hemi"], daylight["fill"], daylight["envIntensity"], daylight["exposure"]) == (
        2.2, 0.30, 0.20, 0.44, 0.78,
    ), "W4 defaults must not change without screenshot QA"
    night = _js_numbers(looks["night"])
    assert (night["envIntensity"], night["exposure"]) == (0.16, 1.05)


def test_p0_blender_worker_eevee_next_guards_dof_and_capability_gate_landed():
    source = _worker()
    for token in (
        # B3 capability gate
        "GSPLAT_NATIVE_SUPPORTED = False",
        # B1 EEVEE Next raytracing options (all guarded)
        'ray_tracing = getattr(eevee, "ray_tracing_options", None)',
        '("resolution_scale", "1" if final_quality else "2")',
        '("screen_trace_quality", 0.5 if final_quality else 0.25)',
        '("screen_trace_thickness", 0.2)',
        '("trace_max_roughness", 0.5)',
        '("use_denoise", True)',
        '("denoise_spatial", True)',
        '("denoise_temporal", True)',
        '("denoise_bilateral", True)',
        '("use_fast_gi", True)',
        '("fast_gi_method", "GLOBAL_ILLUMINATION")',
        '("fast_gi_distance", 2.5)',
        '("fast_gi_ray_count", 2)',
        '("fast_gi_step_count", 8)',
        '("fast_gi_quality", 0.5)',
        '("shadow_ray_count", 2 if final_quality else 1)',
        '("shadow_step_count", 8 if final_quality else 6)',
        # B2 DOF close-up focus + per-view aperture
        "camera.data.dof.focus_distance = max(0.4, (Vector(target) - camera.location).length)",
        'camera.data.dof.aperture_fstop = float(view.get("fstop", 6.3))',
    ):
        assert token in source, f"P0 blender change missing: {token}"
    # Both new blocks must swallow unsupported RNA names/types instead of aborting.
    configure = source[source.index("def configure_scene("):source.index("def add_ceiling_system(")]
    modern = configure[configure.index("ray_tracing = getattr("):]
    assert modern.count("except (AttributeError, TypeError, ValueError):") >= 2
    assert "except (AttributeError, TypeError, ValueError):\n                pass" in modern
    # Gate constant is defined before use and no splat importer was added on 5.2.
    assert source.index("GSPLAT_NATIVE_SUPPORTED = False") < source.index("TEXTURE_RECIPES = {")
    assert not re.search(r"import_scene\.ply|\.spz\b|gaussian_splat", source, re.IGNORECASE)


# ---------------------------------------------------------------------------
# Conditional gap contracts: code fixes it, or the plan documents it honestly
# ---------------------------------------------------------------------------


def test_eevee_next_raytracing_denoise_and_contact_shadow_gap_is_documented_or_fixed():
    source = _worker()
    plan = _plan()
    has_modern_rt = "ray_tracing_options" in source
    has_rt_denoise = bool(re.search(r"use_denoise\D+True", source))
    has_cycles_denoise = "use_denoising" in source
    if not has_modern_rt:
        assert "ray_tracing_options" in plan, "plan must name the real EEVEE Next ray-tracing settings"
        assert "use_gtao" in plan and "AttributeError" in plan, (
            "plan must record that legacy use_gtao/use_ssr are silently swallowed on EEVEE Next"
        )
    if not (has_rt_denoise or has_cycles_denoise):
        assert "use_denoise" in plan and "降噪" in plan, "plan must document the missing denoise stage"
        assert "denoise" not in source.lower() or "use_denoise" in source, (
            "worker must not pretend to configure denoise with unknown attributes"
        )
    if "use_gtao" in source:
        assert "旧 EEVEE" in plan or "legacy" in plan.lower()
    if re.search(r'scene\.render\.engine\s*=\s*["\']CYCLES', source):
        assert has_cycles_denoise, "Cycles path must enable denoising"
        assert "OPENIMAGEDENOISE" in source or "OIDN" in source
    # Contact shadows / AO: either implemented in WebGL, or planned with an anchor.
    workbench = _workbench()
    has_contact_impl = any(token in workbench for token in ("addContactShadow", "contactShadow", "GTAOPass", "SSAOPass"))
    if not has_contact_impl:
        assert "接触阴影" in plan and "addContactShadow" in plan


def test_cycles_path_tracing_is_documented_as_p1_with_gpu_only_guard():
    source = _worker()
    plan = _plan()
    if "CYCLES" not in source:
        assert "Cycles" in plan and "OIDN" in plan and "OPENIMAGEDENOISE" in plan
        assert "GPU" in plan and "65°C" in plan
        assert "仅靠程序化无法达到照片级" in plan
    else:
        assert "use_denoising" in source and "adaptive_threshold" in source


# ---------------------------------------------------------------------------
# 3DGS / capture chain honesty
# ---------------------------------------------------------------------------


def test_capture_plugin_keeps_explicit_placeholder_and_metadata_only_contract():
    source = _read(CAPTURE)
    ast.parse(source)
    for token in (
        "provider_required=True",
        '"gaussian-splat"',
        '"capture-placeholder"',
        '"placeholder-capture"',
        "占位结果不是高斯模型",
        "provider 失败时不会伪造高斯模型",
        "validate_public_http_url",
        "context.settings.gaussian_provider_url",
        "context.settings.gaussian_provider_token",
        '"glb_url"',
        '"spec"',
        "needs_verification",
    ):
        assert token in source, f"capture_to_asset.py lost honesty contract: {token}"
    # Provider branch only POSTs photos and stores metadata: it never fetches
    # or parses the returned asset, so point_count/glb_url are claims, not renders.
    assert "client.post(" in source and "client.get(" not in source
    assert "bpy" not in source
    assert not re.search(r"\.ply\b|\.spz\b|splat_loader|plyfile", source, re.IGNORECASE)
    # Library persists JSON metadata only (no binary asset store yet).
    library = _read(LIBRARY)
    assert "json.dumps(payload" in library
    assert 'asset.get("spec")' in library
    assert "write_bytes" not in library
    assert "async def add(" in library
    # Config exposes the provider knobs and defaults them to off.
    config = _read(CONFIG)
    assert re.search(r"gaussian_provider_url:\s*str \| None = None", config)
    assert re.search(r"gaussian_provider_token:\s*SecretStr \| None = None", config)


def test_online_asset_provider_is_licensed_catalog_only():
    source = _read(ASSET_PROVIDER)
    ast.parse(source)
    assert "licensed-asset-provider" in source
    assert "registry.remote_assets()" in source
    assert '"streaming": True' in source
    assert "gaussian" not in source.lower() and "splat" not in source.lower()
    assert "不写入项目素材目录" in source


def test_no_fake_splat_assets_and_plan_states_real_chain_status():
    plan = _plan()
    web_assets = PKG / "web" / "assets"
    splat_files = [
        path for path in web_assets.rglob("*")
        if path.is_file() and path.suffix.lower() in {".ply", ".spz", ".splat", ".ksplat"}
    ]
    workbench = _workbench()
    if not splat_files and not re.search(r"gaussian-splat|placeholder-capture", workbench):
        # No real splat asset exists and the workbench cannot draw one: the plan
        # must say so rather than implying that metadata is already renderable.
        assert "真实 splat 资产为 0" in plan or "没有任何真实 splat" in plan
        assert "仅登记元数据" in plan or "只登记" in plan
        assert "不进入 WebGL" in plan or "不进入渲染" in plan
    else:
        # If real splats / renderer support ever land, every bundled splat must
        # be non-empty and the plan must be updated to describe the real path.
        for path in splat_files:
            assert path.stat().st_size > 1024, f"suspiciously small splat file: {path}"
        assert "真实 splat" in plan


def test_blender_52_native_gsplat_support_is_not_assumed():
    plan = _plan()
    source = _worker()
    for token in ("5.3", "5.2", "实测", "不得假定", "PLY", "SPZ"):
        assert token in plan, f"realism plan missing gsplat version/format fact: {token}"
    assert "Splatting the Gaussians into Blender" in plan
    assert "code.blender.org" in plan
    assert "GSPLAT_NATIVE_SUPPORTED = False" in plan
    # Current worker has no splat importer at all; if one is added it must be
    # gated on an explicit runtime version/capability check.
    if re.search(r"gaussian.?splat|import_scene\.ply|\.spz\b", source, re.IGNORECASE):
        assert "bpy.app.version" in source or "GSPLAT_NATIVE_SUPPORTED" in source
    else:
        assert "GSPLAT_NATIVE_SUPPORTED = False" in plan


# ---------------------------------------------------------------------------
# realism-plan.md — required sections, parameter inventory, actionable patches
# ---------------------------------------------------------------------------


def test_realism_plan_has_required_sections_and_priority_matrix():
    plan = _plan()
    assert len(plan) >= 12_000, "realism plan is suspiciously thin"
    for heading in (
        r"^#{1,3} .*WebGL",
        r"^#{1,3} .*Blender",
        r"^#{1,3} .*3DGS",
        r"^#{1,3} .*P0",
        r"^#{1,3} .*优先级",
    ):
        assert re.search(heading, plan, re.MULTILINE), f"plan missing section matching {heading}"
    for priority in ("P0", "P1", "P2"):
        assert len(re.findall(rf"\b{priority}\b", plan)) >= 3, f"plan must assign {priority} work items"


def test_realism_plan_covers_all_required_realism_topics():
    plan = _plan()
    required = (
        # WebGL current state
        "PMREMGenerator", "ACESFilmicToneMapping", "toneMappingExposure", "PCFSoftShadowMap",
        "HemisphereLight", "environmentIntensity", "LIGHT_LOOKS", "MATERIAL_LIBRARY",
        "MeshPhysicalMaterial", "sheen", "clearcoat", "transmission", "bumpMap", "CanvasTexture",
        "MODEL_LIBRARY", "model_library.json", "61,831", "1k", "EffectComposer", "GTAOPass",
        # Blender current state
        "AgX", "AgX - Medium High Contrast", "exposure", "-0.15", "NISHITA", "Bump",
        "ShaderNodeTexBrick", "TEXTURE_RECIPES", "Coat Weight", "Sheen Weight", "use_dof",
        "aperture_fstop", "6.3", "BLENDER_EEVEE_NEXT", "ray_tracing_options", "use_gtao", "AttributeError",
        "use_denoise", "fast_gi", "OIDN", "OPENIMAGEDENOISE", "Cycles", "1600×1024",
        # gaps / targets
        "接触阴影", "AO", "景深", "暗角", "降噪", "Bloom", "HDRI", "roughnessMap", "normalMap", "aoMap",
        "各向异性", "仅靠程序化无法达到照片级",
        # 3DGS chain
        "capture_to_asset", "asset_provider", "gaussian_provider_url", "placeholder-capture",
        "gaussian-splat", "glb_url", "point_count", "摄影测量", "PLY", "SPZ", "5.3", "5.2",
        "实测", "不得假定", "GSPLAT_NATIVE_SUPPORTED",
    )
    missing = [token for token in required if token not in plan]
    assert not missing, f"realism-plan.md missing required topics/parameters: {missing}"


def test_realism_plan_p0_patches_are_anchored_in_current_code():
    plan = _plan()
    workbench = _workbench()
    worker = _worker()
    # Anchors the patch text relies on must still exist in the reviewed code.
    for token in (
        'const MODEL_STATUS_EVENT = "rd:assets-status";',
        "function makeMaterial(id, opts = {}) {",
        "buildStudioEnvironment() {",
        "const LIGHT_LOOKS = {",
        "addCatalogAsset(asset) {",
    ):
        assert token in workbench, f"P0 patch anchor missing from workbench.js: {token}"
    for token in (
        "def configure_scene(scene, width, depth, options):",
        "camera.data.dof.focus_distance =",
        "ACCENT_SMOKE_OAK =",
    ):
        assert token in worker, f"P0 patch anchor missing from blender_worker.py: {token}"
    # The plan must carry the concrete, ready-to-merge P0 patch payloads.
    for token in (
        "function contactShadowTexture()",
        "this.addContactShadow(asset, width, depth);",
        "function linearBumpTexture(source)",
        "ctx.scale(2, 2);",
        '("use_denoise", True)',
        '("fast_gi_method", "GLOBAL_ILLUMINATION")',
        '("trace_max_roughness", 0.5)',
        "max(0.4, (Vector(target) - camera.location).length)",
        'float(view.get("fstop", 6.3))',
        "GSPLAT_NATIVE_SUPPORTED = False",
    ):
        assert token in plan, f"realism-plan.md lost P0 patch payload: {token}"
    # No fake claims in the plan.
    assert "未实测" in plan or "待实测" in plan or "待测" in plan
    assert "不伪造" in plan or "不得伪造" in plan
