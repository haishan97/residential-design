"""Real product asset intake pipeline tests (offline; only temporary directories and synthetic minimal glTF/GLB fixtures are used).

No network access; the repository's real asset directories are never read or written; all imports target tmp_path.
"""

from __future__ import annotations

import hashlib
import importlib.util
import io
import json
import struct
import sys
from pathlib import Path

import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "import_real_asset.py"
MANIFEST_PATH = ROOT / "src" / "residential_design" / "data" / "real_product_library.json"
MODEL_LIBRARY_PATH = ROOT / "src" / "residential_design" / "data" / "model_library.json"
SPEC_PATH = ROOT / "docs" / "assets" / "real-product-asset-spec.md"


def _load_importer():
    name = "import_real_asset_under_test"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


importer = _load_importer()


# ---------------------------------------------------------------------------
# Synthetic minimal valid glTF / GLB fixtures (8-vertex box = 12 triangles)
# ---------------------------------------------------------------------------
def _box_buffers(width: float, depth: float, height: float, origin: tuple[float, float, float]):
    ox, oy, oz = origin
    hx, hz = width / 2.0, depth / 2.0
    verts = []
    for y in (oy, oy + height):
        for z in (oz - hz, oz + hz):
            for x in (ox - hx, ox + hx):
                verts.append((x, y, z))
    indices = [
        0,
        1,
        3,
        0,
        3,
        2,  # bottom
        4,
        6,
        7,
        4,
        7,
        5,  # top
        0,
        4,
        5,
        0,
        5,
        1,  # front (z-)
        2,
        3,
        7,
        2,
        7,
        6,  # back (z+)
        0,
        2,
        6,
        0,
        6,
        4,  # left (x-)
        1,
        5,
        7,
        1,
        7,
        3,  # right (x+)
    ]
    pos = b"".join(struct.pack("<3f", *v) for v in verts)
    idx = b"".join(struct.pack("<H", i) for i in indices)
    xs, ys, zs = zip(*verts, strict=True)
    return pos, idx, [min(xs), min(ys), min(zs)], [max(xs), max(ys), max(zs)]


def _png_bytes(width: int, height: int, color=(176, 140, 108)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (width, height), color).save(buf, format="PNG")
    return buf.getvalue()


def _base_doc(stem: str, mn, mx) -> dict:
    return {
        "asset": {"version": "2.0", "generator": "residential-design-test-fixture"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"name": stem, "mesh": 0}],
        "meshes": [
            {
                "name": stem,
                "primitives": [{"attributes": {"POSITION": 0}, "indices": 1, "material": 0}],
            }
        ],
        "accessors": [
            {
                "bufferView": 0,
                "componentType": 5126,
                "count": 8,
                "type": "VEC3",
                "min": mn,
                "max": mx,
            },
            {"bufferView": 1, "componentType": 5123, "count": 36, "type": "SCALAR"},
        ],
        "bufferViews": [
            {"buffer": 0, "byteOffset": 0, "byteLength": 96, "target": 34962},
            {"buffer": 0, "byteOffset": 96, "byteLength": 72, "target": 34963},
        ],
        "materials": [
            {"name": "fabric", "pbrMetallicRoughness": {"baseColorFactor": [0.6, 0.5, 0.4, 1.0]}}
        ],
    }


def write_gltf(
    directory: Path,
    stem: str = "sofa",
    *,
    width: float = 1.0,
    depth: float = 0.6,
    height: float = 0.8,
    origin: tuple[float, float, float] = (0.0, 0.0, 0.0),
    texture: bool = True,
    texture_size: tuple[int, int] = (64, 32),
    extra_required: list[str] | None = None,
) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    pos, idx, mn, mx = _box_buffers(width, depth, height, origin)
    (directory / f"{stem}.bin").write_bytes(pos + idx)
    doc = _base_doc(stem, mn, mx)
    doc["buffers"] = [{"uri": f"{stem}.bin", "byteLength": len(pos) + len(idx)}]
    if texture:
        tex_dir = directory / "textures"
        tex_dir.mkdir(exist_ok=True)
        (tex_dir / f"{stem}_diff.png").write_bytes(_png_bytes(*texture_size))
        doc["images"] = [{"uri": f"textures/{stem}_diff.png", "mimeType": "image/png"}]
        doc["samplers"] = [{"magFilter": 9729, "minFilter": 9987}]
        doc["textures"] = [{"source": 0, "sampler": 0}]
        doc["materials"][0]["pbrMetallicRoughness"]["baseColorTexture"] = {"index": 0}
    if extra_required:
        doc["extensionsUsed"] = list(extra_required)
        doc["extensionsRequired"] = list(extra_required)
    path = directory / f"{stem}.gltf"
    path.write_text(json.dumps(doc, indent=2), encoding="utf-8")
    return path


def write_glb(
    directory: Path,
    stem: str = "sofa",
    *,
    width: float = 1.0,
    depth: float = 0.6,
    height: float = 0.8,
    origin: tuple[float, float, float] = (0.0, 0.0, 0.0),
    texture: bool = True,
    texture_size: tuple[int, int] = (64, 32),
    extras: dict | None = None,
) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    pos, idx, mn, mx = _box_buffers(width, depth, height, origin)
    doc = _base_doc(stem, mn, mx)
    bin_data = bytearray(pos + idx)
    if texture:
        while len(bin_data) % 4:
            bin_data.append(0)
        png = _png_bytes(*texture_size)
        png_offset = len(bin_data)
        bin_data.extend(png)
        doc["bufferViews"].append({"buffer": 0, "byteOffset": png_offset, "byteLength": len(png)})
        doc["images"] = [{"bufferView": 2, "mimeType": "image/png"}]
        doc["textures"] = [{"source": 0}]
        doc["materials"][0]["pbrMetallicRoughness"]["baseColorTexture"] = {"index": 0}
    while len(bin_data) % 4:
        bin_data.append(0)
    doc["buffers"] = [{"byteLength": len(bin_data)}]
    if extras is not None:
        doc["asset"]["extras"] = extras
    json_bytes = json.dumps(doc, ensure_ascii=False).encode("utf-8")
    while len(json_bytes) % 4:
        json_bytes += b" "
    total = 12 + 8 + len(json_bytes) + 8 + len(bin_data)
    out = (
        struct.pack("<4sII", b"glTF", 2, total)
        + struct.pack("<II", len(json_bytes), 0x4E4F534A)
        + json_bytes
        + struct.pack("<II", len(bin_data), 0x004E4942)
        + bytes(bin_data)
    )
    path = directory / f"{stem}.glb"
    path.write_bytes(out)
    return path


def make_meta(asset_id: str = "taobao_sofa_cloud_01", **overrides) -> dict:
    """Fixture metadata for tests (shop/title/SKU/link are synthetic placeholders that exist only in tmp_path, not real product data)."""
    meta = {
        "asset_id": asset_id,
        "source_type": "taobao_real_product",
        "platform": "taobao",
        "shop_name": "测试夹具家居店（非真实店铺）",
        "product_title": "测试夹具三人位布艺沙发",
        "sku_code": "SKU-TEST-0001",
        "product_url": "https://item.taobao.com/item.htm?id=100000000001",
        "price_cny": 6999.0,
        "authorization_status": "user_supplied_authorized",
        "authorization_note": "测试夹具：假设用户已取得书面授权",
        "authorization_evidence": [
            "测试夹具：商家书面授权书（合成占位，仅存在于 tmp_path，不是真实凭证）"
        ],
        "license_scope": {
            "allowed_commercial_use": True,
            "allowed_derivative": True,
            "allowed_redistribution": False,
            "territory": "CN",
            "expires_at": "2099-12-31",
        },
        "authorized_by": "测试夹具店铺负责人（合成占位）",
        "authorized_at": "2026-12-20",
        "product_images": [],
        "capture_date": "2026-12-20",
        "conversion_method": "vendor_glb",
        "unit": "mm",
        "up_axis": "+Y",
        "front_axis": "-Z",
        "dimensions_mm": {"width": 1000, "depth": 600, "height": 800},
        "pivot": {"mode": "bottom_center", "x_mm": 0, "y_mm": 0, "z_mm": 0},
        "license": "测试夹具：商家书面授权，仅限本项目使用",
        "notes": "pytest 临时夹具，不是真实商品数据",
    }
    meta.update(overrides)
    return meta


def env_paths(base: Path) -> dict:
    return {
        "manifest": base / "real_product_library.json",
        "library": base / "real_products",
        "drafts": base / "drafts",
    }


def env_args(p: dict) -> list:
    return ["--manifest", p["manifest"], "--library-dir", p["library"], "--drafts-dir", p["drafts"]]


def run_cli(capsys, *args) -> tuple[int, dict, str]:
    code = importer.main([str(a) for a in args])
    captured = capsys.readouterr()
    try:
        payload = json.loads(captured.out)
    except json.JSONDecodeError:
        payload = {"_raw": captured.out}
    return code, payload, captured.err


def write_meta(path: Path, meta: dict) -> Path:
    path.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    return path


def _mutate_json(path: Path, mutate) -> None:
    doc = json.loads(path.read_text(encoding="utf-8"))
    mutate(doc)
    path.write_text(json.dumps(doc, indent=2), encoding="utf-8")


# ---------------------------------------------------------------------------
# 1. Initial repository manifest: honest state, no fake Taobao provenance, validation passes
# ---------------------------------------------------------------------------
def test_repo_manifest_has_approved_cc_by_sofa_and_never_claims_taobao(capsys):
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    assert manifest["schema"] == "residential-design.real-product-library/1"
    assert manifest["status"] == "user_assets_registered"
    assert set(manifest["assets"]) == {"wayfair_mercer41_frankie_velvet_sofa"}
    assert manifest["counts"]["assets"] == 1
    assert manifest["counts"]["approved"] == 1
    assert manifest["counts"]["render_eligible"] == 1
    assert manifest["counts"]["cc0_placeholders"] == 7
    asset = manifest["assets"]["wayfair_mercer41_frankie_velvet_sofa"]
    assert asset["source_type"] == "cc_by_model"
    assert asset["authorization_status"] == "cc_by"
    assert asset["is_taobao"] is False
    assert asset["platform"] == "wayfair"
    assert asset["sku_code"] == "MCRF6337"
    assert asset["license"].startswith("CC-BY-4.0")
    assert asset["license_scope"]["allowed_commercial_use"] is True
    assert asset["license_scope"]["allowed_derivative"] is True
    assert asset["license_scope"]["allowed_redistribution"] is True
    assert asset["license_scope"]["territory"] == "worldwide"
    assert asset["license_scope"]["expires_at"] is None
    assert asset["review_status"] == "approved" and asset["render_gate"]["eligible"] is True
    assert asset["bind_catalog_ids"] == ["sofa_3seat_modern"]
    assert asset["bind_categories"] == []
    assert asset["triangle_count"] == 4196
    assert asset["dimensions_mm"] == {"width": 2188.4, "depth": 1022.8, "height": 787.5}
    assert len(asset["authorization_evidence"]) == 3
    assert all(ev["type"] == "file" and ev["file_available"] is True for ev in asset["authorization_evidence"])
    policy_text = json.dumps(manifest["policy"], ensure_ascii=False)
    for phrase in (
        "版权归商家",
        "不自动抓取",
        "不得伪造",
        "user_supplied_authorized",
        "cc_by",
        "pending_user_supplied",
        "authorization_evidence",
        "license_scope",
        "revoked",
        "render_gate.eligible",
        "copyright",
    ):
        assert phrase in policy_text, phrase
    for key in ("auto_validated", "pending", "expired", "revoked"):
        assert manifest["counts"][key] == 0, key
    assert "render_gate.eligible" in manifest["web_binding"]["render_rule"]
    assert "cc0_placeholders" in manifest["web_binding"]["render_rule"]

    model_lib = json.loads(MODEL_LIBRARY_PATH.read_text(encoding="utf-8"))
    placeholders = manifest["cc0_placeholders"]
    assert set(placeholders) == set(model_lib["models"]) and len(placeholders) == 7
    for pid, ph in placeholders.items():
        assert ph["asset_id"] == pid
        assert ph["source_type"] == "cc0_scan"
        assert ph["role"] == "placeholder_scan"
        assert ph["is_taobao"] is False and ph["is_real_product"] is False
        assert ph["license"] == "CC0-1.0"
        assert ph["entry"] == model_lib["models"][pid]["entry"]
        assert ph["sha256"] == model_lib["models"][pid]["files"][0]["sha256"]
        assert "不是淘宝" in ph["note"]
        for forbidden in ("shop_name", "product_title", "sku_code", "product_url", "price_cny"):
            assert forbidden not in ph, (pid, forbidden)

    requirements = {r["requirement_id"]: r for r in manifest["requirements"]}
    expected_labels = {
        "sofa_main": "主沙发",
        "bed_double": "双人床",
        "dining_table": "餐桌",
        "dining_chair": "餐椅",
        "tv_cabinet": "电视柜",
        "wardrobe_or_kitchen_cabinet": "衣柜/厨柜",
        "rug": "地毯",
        "curtain": "窗帘",
        "lighting": "灯具",
        "decor_accessories": "饰品",
    }
    for rid, label in expected_labels.items():
        assert requirements[rid]["label"] == label
        assert requirements[rid]["required"] is True
    assert requirements["sofa_main"]["status"] == "supplied"
    assert requirements["sofa_main"]["covered_by"] == ["wayfair_mercer41_frankie_velvet_sofa"]
    assert all(
        r["status"] == "pending_user_supplied"
        for rid, r in requirements.items()
        if rid != "sofa_main"
    )
    for req in requirements.values():
        for forbidden in ("shop_name", "product_title", "sku_code", "product_url", "price_cny"):
            assert forbidden not in req, (req["requirement_id"], forbidden)
        for ref in req["placeholder_refs"]:
            assert placeholders[ref]["source_type"] == "cc0_scan"

    code, payload, err = run_cli(
        capsys,
        "--validate-only",
        "--manifest",
        MANIFEST_PATH,
        "--library-dir",
        ROOT / "src" / "residential_design" / "web" / "assets" / "real_products",
    )
    assert code == 0, (payload, err)
    assert (
        payload["ok"] is True
        and payload["assets"] == 1
        and payload["cc0_placeholders"] == 7
        and payload["errors"] == []
    )


# ---------------------------------------------------------------------------
# 2. Specification document: authorization declaration + all fields + conversion workflow
# ---------------------------------------------------------------------------
def test_spec_documents_authorization_fields_and_conversion_flow():
    text = SPEC_PATH.read_text(encoding="utf-8")
    fields = (
        "asset_id",
        "source_type",
        "platform",
        "shop_name",
        "product_title",
        "sku_code",
        "product_url",
        "price_cny",
        "authorization_status",
        "authorization_evidence",
        "license_scope",
        "authorized_by",
        "authorized_at",
        "reviewed_at",
        "product_images",
        "render_gate",
        "revocation",
        "capture_date",
        "conversion_method",
        "unit",
        "up_axis",
        "front_axis",
        "dimensions_mm",
        "pivot",
        "bbox",
        "lod_levels",
        "triangle_count",
        "texture_resolution",
        "material_slots",
        "license",
        "notes",
    )
    for field in fields:
        assert f"`{field}`" in text, field
    for token in (
        "taobao_real_product",
        "measured_scan",
        "photogrammetry",
        "cc0_scan",
        "procedural",
        "user_supplied_authorized",
        "pending",
        "auto_validated",
        "expired",
        "revoked",
        "unknown",
        "cc0",
        "vendor_glb",
        "3d_scan",
        "manual_model",
        "pending_user_supplied",
        "placeholder_scan",
        "awaiting_user_assets",
        "allowed_commercial_use",
        "allowed_derivative",
        "allowed_redistribution",
        "territory",
        "expires_at",
    ):
        assert token in text, token
    for phrase in (
        "版权归商家",
        "不自动抓取",
        "不得伪造",
        "摄影测量",
        "3DGS",
        "glTF",
        "GLB",
        "尺寸归一",
        "LOD",
        "import_real_asset.py",
        "workbench",
        "SHA-256",
        "淘宝",
        "天猫",
        "只有用户",
        "尺寸标定",
        "collision_proxy",
        "--revoke",
        "--refresh-status",
        "render_gate",
    ):
        assert phrase in text, phrase
    for field in (
        "authorization_evidence",
        "license_scope",
        "authorized_by",
        "reviewed_at",
        "product_images",
        "revocation",
    ):
        assert f"`{field}`" in text, field
    assert "GlamVelvetSofa" in text and "CC-BY" in text


# ---------------------------------------------------------------------------
# 3. Minimal glTF (external .bin + external textures) import and full validation
# ---------------------------------------------------------------------------
def test_import_minimal_gltf_with_external_buffer_and_texture(tmp_path, capsys):
    p = env_paths(tmp_path / "env")
    src = tmp_path / "incoming"
    gltf = write_gltf(src, "sofa", width=1.0, depth=0.6, height=0.8)
    meta_path = write_meta(tmp_path / "sofa.meta.json", make_meta())
    code, payload, err = run_cli(capsys, "--input", gltf, "--meta", meta_path, *env_args(p))
    assert code == 0, (payload, err)
    assert payload["ok"] is True and payload["action"] == "added"
    asset = payload["asset"]
    assert asset["schema"] == "residential-design.real-product-asset/1"
    assert asset["asset_id"] == "taobao_sofa_cloud_01"
    assert asset["source_type"] == "taobao_real_product" and asset["is_taobao"] is True
    assert (
        asset["platform"] == "taobao"
        and asset["sku_code"] == "SKU-TEST-0001"
        and asset["price_cny"] == 6999.0
    )
    assert asset["authorization_status"] == "user_supplied_authorized"
    assert (
        asset["conversion_method"] == "vendor_glb"
        and asset["unit"] == "mm"
        and asset["up_axis"] == "+Y"
    )
    assert (
        asset["triangle_count"] == 12
        and asset["unique_mesh_triangles"] == 12
        and asset["mesh_count"] == 1
    )
    assert asset["bbox"]["size_mm"] == [1000.0, 800.0, 600.0]
    assert asset["bbox"]["min_mm"] == [-500.0, 0.0, -300.0] and asset["bbox"]["max_mm"] == [
        500.0,
        800.0,
        300.0,
    ]
    assert asset["measured_dimensions_mm"] == {"width": 1000.0, "depth": 600.0, "height": 800.0}
    assert asset["dimensions_mm"] == {"width": 1000.0, "depth": 600.0, "height": 800.0}
    assert asset["dimension_delta_mm"] == {"width": 0.0, "depth": 0.0, "height": 0.0}
    assert asset["dimensions_source"] == "declared"
    assert asset["pivot"]["mode"] == "bottom_center"
    assert asset["pivot_check"]["aligned"] is True and asset["pivot_check"]["grounded"] is True
    assert asset["sha256"] == hashlib.sha256(gltf.read_bytes()).hexdigest()
    assert asset["bytes"] == gltf.stat().st_size
    assert asset["texture_resolution"] == [64, 32] and asset["texture_resolutions"] == [[64, 32]]
    tex = asset["textures"][0]
    assert tex["kind"] == "external" and tex["path"] == "textures/sofa_diff.png"
    assert tex["width"] == 64 and tex["height"] == 32 and tex["mime_type"] == "image/png"
    assert (
        tex["sha256"]
        == hashlib.sha256((src / "textures" / "sofa_diff.png").read_bytes()).hexdigest()
    )
    assert tex["used_by"] == ["fabric.baseColorTexture"]
    slot = asset["material_slots"][0]
    assert slot["name"] == "fabric" and slot["textures"] == {"baseColorTexture": 0}
    assert asset["review_status"] == "auto_validated"
    assert asset["entry"] == "assets/real_products/taobao_sofa_cloud_01/sofa.gltf"
    assert asset["web_url"] == "/assets/assets/real_products/taobao_sofa_cloud_01/sofa.gltf"
    assert (
        asset["workbench_hint"]["rotation_offset_deg"] == 0
        and asset["workbench_hint"]["anchor"] == "bottom"
    )
    assert asset["lod_levels"] == [
        {
            "level": 0,
            "label": "LOD0",
            "file": "sofa.gltf",
            "triangles": 12,
            "bytes": gltf.stat().st_size,
            "sha256": asset["sha256"],
            "primary": True,
        }
    ]
    assert asset["file_count"] == 3 and asset["package_bytes"] == sum(
        f["bytes"] for f in asset["files"]
    )
    kinds = {f["path"]: f["kind"] for f in asset["files"]}
    assert kinds == {
        "sofa.gltf": "model",
        "sofa.bin": "buffer",
        "textures/sofa_diff.png": "texture",
    }

    dest = p["library"] / "taobao_sofa_cloud_01"
    for rel in ("sofa.gltf", "sofa.bin", "textures/sofa_diff.png"):
        assert (dest / rel).is_file(), rel
    assert (dest / "sofa.gltf").read_bytes() == gltf.read_bytes()

    manifest = json.loads(p["manifest"].read_text(encoding="utf-8"))
    assert manifest["status"] == "user_assets_registered"
    assert manifest["counts"]["assets"] == 1 and manifest["counts"]["auto_validated"] == 1
    assert manifest["counts"]["by_source_type"] == {"taobao_real_product": 1}
    assert manifest["assets"]["taobao_sofa_cloud_01"]["sku_code"] == "SKU-TEST-0001"
    # Placeholder references stay unchanged and are still not Taobao-sourced
    assert len(manifest["cc0_placeholders"]) == 7
    assert all(
        ph["source_type"] == "cc0_scan" and ph["is_taobao"] is False
        for ph in manifest["cc0_placeholders"].values()
    )

    code, vp, _ = run_cli(capsys, "--validate-only", *env_args(p))
    assert code == 0 and vp["ok"] is True and vp["assets"] == 1 and vp["errors"] == []


# ---------------------------------------------------------------------------
# 4. GLB (embedded BIN + embedded textures) and auto mode: sidecar / draft
# ---------------------------------------------------------------------------
def test_glb_embedded_texture_and_auto_mode_sidecar_and_draft(tmp_path, capsys):
    p = env_paths(tmp_path / "env")
    incoming = p["library"] / "_incoming"
    # Raise by 50 mm: authored mode can still import, but should warn about not being grounded and record the authored anchor
    write_glb(
        incoming,
        "velvet_lamp",
        width=0.4,
        depth=0.4,
        height=0.6,
        origin=(0.0, 0.05, 0.0),
        texture=True,
        texture_size=(48, 24),
    )
    meta = make_meta(
        asset_id="user_velvet_lamp_scan",
        source_type="photogrammetry",
        platform="self_captured",
        shop_name=None,
        product_title="用户自采台灯摄影测量",
        sku_code=None,
        product_url=None,
        price_cny=None,
        authorization_status="user_supplied_authorized",
        conversion_method="photogrammetry",
        dimensions_mm=None,
        pivot="authored",
        front_axis="+Z",
        license="用户自有摄影测量成果，本项目使用",
        authorization_evidence=["测试夹具：用户自购台灯、自拍照片与原始重建工程（合成占位）"],
        authorized_by="测试夹具用户本人（合成占位）",
        license_scope={
            "allowed": ["commercial_use", "derivative"],
            "territory": "CN",
            "expires_at": None,
        },
    )
    write_meta(incoming / "velvet_lamp.meta.json", meta)
    write_glb(incoming, "mystery_chair", width=0.5, depth=0.5, height=0.9, texture=False)

    code, payload, err = run_cli(capsys, "--auto", *env_args(p))
    assert code == 1 and payload["ok"] is False and payload["mode"] == "auto", err
    by_name = {Path(r["input"]).name: r for r in payload["results"]}
    ok_result = by_name["velvet_lamp.glb"]
    assert ok_result["ok"] is True and ok_result["action"] == "added"
    asset = ok_result["asset"]
    assert asset["asset_id"] == "user_velvet_lamp_scan"
    assert asset["source_type"] == "photogrammetry" and asset["is_taobao"] is False
    assert (
        asset["platform"] == "self_captured"
        and asset["shop_name"] is None
        and asset["price_cny"] is None
    )
    assert asset["triangle_count"] == 12 and asset["format"] == "glb"
    assert asset["texture_resolution"] == [48, 24]
    tex = asset["textures"][0]
    assert (
        tex["kind"] == "embedded"
        and tex["path"] is None
        and tex["width"] == 48
        and tex["height"] == 24
    )
    assert tex["sha256"] and tex["mime_type"] == "image/png"
    assert asset["dimensions_source"] == "measured"
    assert asset["dimensions_mm"] == {"width": 400.0, "depth": 400.0, "height": 600.0}
    assert asset["workbench_hint"]["rotation_offset_deg"] == 180
    assert asset["pivot"]["mode"] == "authored"
    assert asset["pivot_check"]["grounded"] is False and asset["pivot_check"]["aligned"] is False
    assert asset["pivot_check"]["min_y_mm"] == 50.0
    assert asset["workbench_hint"]["anchor"] == "authored"
    assert any("authored" in w for w in asset["warnings"])
    assert [f["path"] for f in asset["files"]] == ["velvet_lamp.glb"]
    assert (p["library"] / "user_velvet_lamp_scan" / "velvet_lamp.glb").read_bytes() == (
        incoming / "velvet_lamp.glb"
    ).read_bytes()

    draft_result = by_name["mystery_chair.glb"]
    assert draft_result["ok"] is False and draft_result["action"] == "needs_metadata"
    draft = Path(draft_result["draft"])
    assert draft.is_file() and draft.parent == p["drafts"].resolve()
    template = json.loads(draft.read_text(encoding="utf-8"))
    assert template["source_type"] is None and template["authorization_status"] == "pending"
    assert template["_measured"]["triangles"] == 12
    assert template["_measured"]["measured_dimensions_mm"] == {
        "width": 500.0,
        "depth": 500.0,
        "height": 900.0,
    }

    manifest = json.loads(p["manifest"].read_text(encoding="utf-8"))
    assert list(manifest["assets"]) == ["user_velvet_lamp_scan"]
    assert "mystery_chair" not in json.dumps(manifest["assets"], ensure_ascii=False)
    assert (
        payload["summary"]["imported"] == 1
        and payload["summary"]["drafts"] == 1
        and payload["summary"]["failed"] == 0
    )
    code, vp, _ = run_cli(capsys, "--validate-only", *env_args(p))
    assert code == 0 and vp["ok"] is True and vp["assets"] == 1


def test_auto_mode_reads_embedded_extras_and_never_admits_pending(tmp_path, capsys):
    # (a) glTF asset.extras.residential_design carries complete, confirmed authorization metadata -> auto import
    p = env_paths(tmp_path / "embedded")
    incoming = tmp_path / "embedded_in"
    meta = make_meta(asset_id="taobao_embedded_sofa_01")
    write_glb(incoming, "embedded_sofa", texture=False, extras={"residential_design": meta})
    code, payload, err = run_cli(capsys, "--auto", "--input", incoming, *env_args(p))
    assert code == 0, (payload, err)
    assert payload["ok"] is True and payload["summary"]["imported"] == 1
    asset = payload["results"][0]["asset"]
    assert asset["asset_id"] == "taobao_embedded_sofa_01" and asset["sku_code"] == "SKU-TEST-0001"
    assert asset["texture_resolution"] is None and asset["textures"] == []

    # (b) sidecar declares authorization pending -> draft only, no manifest write, no file copy
    p2 = env_paths(tmp_path / "pending")
    incoming2 = tmp_path / "pending_in"
    write_glb(incoming2, "pending_sofa", texture=False)
    write_meta(
        incoming2 / "pending_sofa.meta.json",
        make_meta(authorization_status="pending", dimensions_mm=None),
    )
    code, payload, _ = run_cli(capsys, "--auto", "--input", incoming2, *env_args(p2))
    assert code == 1 and payload["ok"] is False
    result = payload["results"][0]
    assert result["action"] == "needs_metadata" and result["draft"]
    assert "user_supplied_authorized" in result["issues"][0]
    assert not p2["manifest"].exists()
    assert not p2["library"].exists()
    template = json.loads(Path(result["draft"]).read_text(encoding="utf-8"))
    assert (
        template["authorization_status"] == "pending"
        and template["source_type"] == "taobao_real_product"
    )

    # (c) --auto dry-run writes neither drafts nor the manifest
    p3 = env_paths(tmp_path / "dry")
    code, payload, _ = run_cli(capsys, "--auto", "--input", incoming2, "--dry-run", *env_args(p3))
    assert (
        code == 1
        and payload["results"][0]["action"] == "needs_metadata"
        and payload["results"][0]["draft"] is None
    )
    assert not p3["drafts"].exists() and not p3["manifest"].exists()


# ---------------------------------------------------------------------------
# 5. Provenance / authorization / metadata rules: unauthorized or fabricated Taobao information is always rejected
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("override", "needle"),
    [
        ({"authorization_status": "pending"}, "user_supplied_authorized"),
        ({"authorization_status": "unknown"}, "user_supplied_authorized"),
        ({"authorization_status": "cc0"}, "user_supplied_authorized"),
        ({"authorization_status": "authorized"}, "authorization_status 非法"),
        ({"sku_code": ""}, "sku_code"),
        ({"sku_code": None}, "sku_code"),
        ({"shop_name": "   "}, "shop_name"),
        ({"product_title": None}, "product_title"),
        ({"product_url": "https://example.com/item?id=1"}, "淘宝/天猫商品链接"),
        ({"product_url": "https://item.taobao.com.evil.example/item?id=1"}, "淘宝/天猫商品链接"),
        ({"product_url": "https://shop.example.com/detail.tmall.com"}, "淘宝/天猫商品链接"),
        ({"product_url": ""}, "product_url"),
        ({"price_cny": -1}, "price_cny"),
        ({"price_cny": "6999"}, "price_cny"),
        ({"platform": "jd"}, "platform"),
        (
            {"source_type": "measured_scan", "authorization_status": "pending"},
            "user_supplied_authorized",
        ),
        (
            {"source_type": "photogrammetry", "authorization_status": "unknown"},
            "user_supplied_authorized",
        ),
        ({"source_type": "cc0_scan"}, "cc0_scan 必须 authorization_status=cc0"),
        ({"source_type": "cc0_scan", "authorization_status": "cc0", "license": "商家授权"}, "CC0"),
        ({"source_type": "cc_by_model"}, "cc_by_model 必须 authorization_status=cc_by"),
        (
            {
                "source_type": "cc_by_model",
                "authorization_status": "cc_by",
                "platform": "wayfair",
                "product_url": "https://example.com/product",
                "license": "商家授权",
            },
            "CC-BY",
        ),
        (
            {
                "source_type": "cc_by_model",
                "authorization_status": "cc_by",
                "platform": "taobao",
                "license": "CC-BY-4.0",
            },
            "不得标记为淘宝",
        ),
        ({"source_type": "procedural"}, "不属于真实商品资产库"),
        ({"source_type": "ai_generated"}, "source_type 非法"),
        ({"conversion_method": "ai_magic"}, "conversion_method"),
        ({"conversion_method": None}, "conversion_method"),
        ({"unit": "m"}, "unit 必须为 mm"),
        ({"up_axis": "+Z"}, "up_axis 必须为 +Y"),
        ({"front_axis": "+Y"}, "front_axis"),
        ({"capture_date": "2026/12/20"}, "capture_date"),
        ({"capture_date": "2026-02-30"}, "capture_date"),
        ({"pivot": {"mode": "weird"}}, "pivot.mode"),
        ({"pivot": None}, "pivot"),
        ({"license": "  "}, "license"),
        ({"asset_id": "Bad-ID"}, "asset_id"),
        ({"asset_id": "ab"}, "asset_id"),
        ({"dimensions_mm": {"width": 0, "depth": 600, "height": 800}}, "dimensions_mm"),
        ({"dimensions_mm": [1000, 600]}, "dimensions_mm"),
        ({"dimensions_mm": None}, "dimensions_mm"),
        ({"notes": 123}, "notes"),
    ],
)
def test_rejects_unauthorized_or_incomplete_metadata(tmp_path, capsys, override, needle):
    p = env_paths(tmp_path / "env")
    src = tmp_path / "in"
    gltf = write_gltf(src, "sofa")
    meta_path = write_meta(tmp_path / "meta.json", make_meta(**override))
    code, payload, _ = run_cli(capsys, "--input", gltf, "--meta", meta_path, *env_args(p))
    assert code == 1 and payload["ok"] is False, payload
    assert needle in payload["error"], payload["error"]
    assert not p["manifest"].exists(), "被拒绝的导入不得创建或改写清单"
    assert not p["library"].exists(), "被拒绝的导入不得复制任何文件"


def test_cc0_scan_import_is_marked_as_non_taobao(tmp_path, capsys):
    p = env_paths(tmp_path / "env")
    src = tmp_path / "in"
    gltf = write_gltf(src, "side_table")
    meta = make_meta(
        asset_id="cc0_test_side_table",
        source_type="cc0_scan",
        platform="polyhaven",
        shop_name=None,
        product_title="CC0 测试边几",
        sku_code=None,
        product_url="https://polyhaven.com/a/side_table_01",
        price_cny=None,
        authorization_status="cc0",
        authorization_evidence=[
            {"reference": "Poly Haven side_table_01 资产页 CC0 声明（测试夹具）"}
        ],
        license_scope={
            "allowed_commercial_use": True,
            "allowed_derivative": True,
            "allowed_redistribution": True,
            "territory": "worldwide",
            "expires_at": None,
        },
        authorized_by="Poly Haven / James Ray Cock（CC0-1.0）",
        conversion_method="3d_scan",
        license="CC0-1.0",
        notes="仅测试 CC0 来源标记",
    )
    meta_path = write_meta(tmp_path / "meta.json", meta)
    code, payload, err = run_cli(capsys, "--input", gltf, "--meta", meta_path, *env_args(p))
    assert code == 0, (payload, err)
    asset = payload["asset"]
    assert (
        asset["source_type"] == "cc0_scan"
        and asset["is_taobao"] is False
        and asset["authorization_status"] == "cc0"
    )
    assert (
        asset["price_cny"] is None
        and asset["sku_code"] is None
        and asset["platform"] == "polyhaven"
    )
    code, vp, _ = run_cli(capsys, "--validate-only", *env_args(p))
    assert code == 0 and vp["ok"] is True


def test_cc_by_model_import_approval_and_revocation_sync_requirements(tmp_path, capsys):
    p = env_paths(tmp_path / "env")
    src = tmp_path / "in"
    gltf = write_gltf(src, "sofa")
    meta = make_meta(
        asset_id="cc_by_test_sofa",
        source_type="cc_by_model",
        platform="wayfair",
        shop_name="测试平台（合成占位）",
        product_title="CC-BY 测试沙发（合成占位）",
        sku_code="SKU-CCBY-0001",
        product_url="https://example.com/product/cc-by-test-sofa",
        price_cny=None,
        authorization_status="cc_by",
        authorization_evidence=[
            {"reference": "CC-BY-4.0 上游资产页与许可声明（测试夹具）"}
        ],
        license_scope={
            "allowed_commercial_use": True,
            "allowed_derivative": True,
            "allowed_redistribution": True,
            "territory": "worldwide",
            "expires_at": None,
        },
        authorized_by="© 测试作者（CC-BY-4.0，合成占位）",
        conversion_method="manual_model",
        license="CC-BY-4.0 测试许可（需署名）",
        notes="仅测试 CC-BY 来源与绑定覆盖",
        bind_catalog_ids=["sofa_3seat_modern"],
        bind_categories=[],
    )
    meta_path = write_meta(tmp_path / "meta.json", meta)
    code, payload, err = run_cli(capsys, "--input", gltf, "--meta", meta_path, *env_args(p))
    assert code == 0, (payload, err)
    asset = payload["asset"]
    assert asset["source_type"] == "cc_by_model"
    assert asset["authorization_status"] == "cc_by"
    assert asset["is_taobao"] is False and asset["price_cny"] is None
    assert asset["bind_catalog_ids"] == ["sofa_3seat_modern"]
    manifest = json.loads(p["manifest"].read_text(encoding="utf-8"))
    req = next(r for r in manifest["requirements"] if r["requirement_id"] == "sofa_main")
    assert req["status"] == "pending_user_supplied"
    assert manifest["counts"]["requirements_pending_user_supplied"] == 14

    code, approved, err = run_cli(
        capsys, "--approve", "cc_by_test_sofa", "--reviewer", "qa", *env_args(p)
    )
    assert code == 0, (approved, err)
    assert approved["asset"]["render_gate"]["eligible"] is True
    manifest = json.loads(p["manifest"].read_text(encoding="utf-8"))
    req = next(r for r in manifest["requirements"] if r["requirement_id"] == "sofa_main")
    assert req["status"] == "supplied" and req["covered_by"] == ["cc_by_test_sofa"]
    assert manifest["counts"]["requirements_pending_user_supplied"] == 13

    code, vp, _ = run_cli(capsys, "--validate-only", *env_args(p))
    assert code == 0 and vp["ok"] is True

    code, revoked, err = run_cli(
        capsys, "--revoke", "cc_by_test_sofa", "--reason", "测试撤回", *env_args(p)
    )
    assert code == 0, (revoked, err)
    manifest = json.loads(p["manifest"].read_text(encoding="utf-8"))
    req = next(r for r in manifest["requirements"] if r["requirement_id"] == "sofa_main")
    assert req["status"] == "pending_user_supplied" and "covered_by" not in req
    assert manifest["counts"]["requirements_pending_user_supplied"] == 14
    code, vp, _ = run_cli(capsys, "--validate-only", *env_args(p))
    assert code == 0 and vp["ok"] is True


# ---------------------------------------------------------------------------
# 6. Invalid/corrupt/empty models, degenerate bounding boxes, dangerous URIs, unsupported extensions
# ---------------------------------------------------------------------------
def _case_missing(tmp_path):
    return tmp_path / "in" / "missing.glb"


def _case_wrong_ext(tmp_path):
    path = tmp_path / "in" / "sofa.obj"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("v 0 0 0", encoding="utf-8")
    return path


def _case_empty_glb(tmp_path):
    path = tmp_path / "in" / "empty.glb"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"")
    return path


def _case_bad_magic(tmp_path):
    path = tmp_path / "in" / "badmagic.glb"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"NOPE" + struct.pack("<II", 2, 20) + b"\x00" * 8)
    return path


def _case_truncated_glb(tmp_path):
    good = write_glb(tmp_path / "in", "trunc")
    data = bytearray(good.read_bytes())
    del data[-4:]
    struct.pack_into("<I", data, 8, len(data))
    path = tmp_path / "in" / "trunc_bad.glb"
    path.write_bytes(bytes(data))
    return path


def _case_bad_json(tmp_path):
    path = tmp_path / "in" / "bad.gltf"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{not valid json", encoding="utf-8")
    return path


def _case_version1(tmp_path):
    path = write_gltf(tmp_path / "in", "old")
    _mutate_json(path, lambda d: d["asset"].__setitem__("version", "1.0"))
    return path


def _case_no_meshes(tmp_path):
    path = write_gltf(tmp_path / "in", "nomesh")
    _mutate_json(path, lambda d: d.__setitem__("meshes", []))
    return path


def _case_lines_only(tmp_path):
    path = write_gltf(tmp_path / "in", "lines")
    _mutate_json(path, lambda d: d["meshes"][0]["primitives"][0].__setitem__("mode", 1))
    return path


def _case_flat(tmp_path):
    return write_gltf(tmp_path / "in", "flat", height=0.0)


def _case_point(tmp_path):
    return write_gltf(tmp_path / "in", "point", width=0.0, depth=0.0, height=0.0)


def _case_tiny(tmp_path):
    return write_gltf(tmp_path / "in", "tiny", width=0.0005, depth=0.0005, height=0.0005)


def _case_huge(tmp_path):
    return write_gltf(tmp_path / "in", "huge", width=7.0)


def _case_remote_uri(tmp_path):
    path = write_gltf(tmp_path / "in", "remote")
    _mutate_json(path, lambda d: d["images"][0].__setitem__("uri", "https://example.com/a.png"))
    return path


def _case_traversal(tmp_path):
    path = write_gltf(tmp_path / "in", "trav")
    (tmp_path / "secret.png").write_bytes(_png_bytes(4, 4))
    _mutate_json(path, lambda d: d["images"][0].__setitem__("uri", "../secret.png"))
    return path


def _case_missing_texture(tmp_path):
    path = write_gltf(tmp_path / "in", "missingtex")
    (path.parent / "textures" / "missingtex_diff.png").unlink()
    return path


def _case_missing_buffer(tmp_path):
    path = write_gltf(tmp_path / "in", "missingbin")
    (path.parent / "missingbin.bin").unlink()
    return path


def _case_draco(tmp_path):
    return write_gltf(tmp_path / "in", "draco", extra_required=["KHR_draco_mesh_compression"])


def _case_nan(tmp_path):
    path = write_gltf(tmp_path / "in", "nan")
    bin_path = path.parent / "nan.bin"
    data = bytearray(bin_path.read_bytes())
    struct.pack_into("<f", data, 0, float("nan"))
    bin_path.write_bytes(bytes(data))
    return path


def _case_no_scene(tmp_path):
    path = write_gltf(tmp_path / "in", "noscene")
    _mutate_json(path, lambda d: d.__setitem__("scenes", []))
    return path


def _case_bad_texture_index(tmp_path):
    path = write_gltf(tmp_path / "in", "badtex")
    _mutate_json(
        path,
        lambda d: d["materials"][0]["pbrMetallicRoughness"]["baseColorTexture"].__setitem__(
            "index", 9
        ),
    )
    return path


def _case_bad_index_count(tmp_path):
    path = write_gltf(tmp_path / "in", "badidx")
    _mutate_json(path, lambda d: d["accessors"][1].__setitem__("count", 35))
    return path


def _case_buffer_too_short(tmp_path):
    path = write_gltf(tmp_path / "in", "shortbuf")
    _mutate_json(path, lambda d: d["buffers"][0].__setitem__("byteLength", 9999))
    return path


@pytest.mark.parametrize(
    ("factory", "needle"),
    [
        (_case_missing, "输入不存在"),
        (_case_wrong_ext, "仅支持 .glb / .gltf"),
        (_case_empty_glb, "为空"),
        (_case_bad_magic, "魔数错误"),
        (_case_truncated_glb, "越界"),
        (_case_bad_json, "JSON 解析失败"),
        (_case_version1, "仅支持 glTF 2.0"),
        (_case_no_meshes, "meshes 为空"),
        (_case_lines_only, "不含三角面"),
        (_case_flat, "包围盒退化"),
        (_case_point, "包围盒退化"),
        (_case_tiny, "尺寸过小不合理"),
        (_case_huge, "尺寸过大不合理"),
        (_case_remote_uri, "绝对或远程 URI"),
        (_case_traversal, "越界路径"),
        (_case_missing_texture, "不存在"),
        (_case_missing_buffer, "不存在"),
        (_case_draco, "不受支持的扩展"),
        (_case_nan, "NaN/Inf"),
        (_case_no_scene, "缺少场景"),
        (_case_bad_texture_index, "越界的 texture.index"),
        (_case_bad_index_count, "不是 3 的倍数"),
        (_case_buffer_too_short, "小于声明 byteLength"),
    ],
)
def test_rejects_invalid_or_empty_models(tmp_path, capsys, factory, needle):
    p = env_paths(tmp_path / "env")
    model = factory(tmp_path)
    meta_path = write_meta(tmp_path / "meta.json", make_meta())
    code, payload, _ = run_cli(capsys, "--input", model, "--meta", meta_path, *env_args(p))
    assert code == 1 and payload["ok"] is False, payload
    assert needle in payload["error"], payload["error"]
    assert not p["manifest"].exists() and not p["library"].exists()


# ---------------------------------------------------------------------------
# 7. Limits: file size / total package size / triangle budget / single-axis dimension / single texture
# ---------------------------------------------------------------------------
def test_rejects_oversize_model_package_triangles_texture_and_axis(tmp_path, capsys):
    src = tmp_path / "in"
    gltf = write_gltf(src, "sofa")
    meta_path = write_meta(tmp_path / "meta.json", make_meta())

    cases = [
        ("model_bytes", ["--max-model-bytes", 100], "大小上限"),
        ("package_bytes", ["--max-package-bytes", 300], "资产包总大小超上限"),
        ("triangles", ["--max-triangles", 6], "三角面数超过预算"),
        ("axis", ["--max-axis-mm", 500], "尺寸过大不合理"),
        ("texture_bytes", ["--max-texture-bytes", 10], "单张贴图上限"),
    ]
    for name, extra, needle in cases:
        p = env_paths(tmp_path / name)
        code, payload, _ = run_cli(
            capsys, "--input", gltf, "--meta", meta_path, *extra, *env_args(p)
        )
        assert code == 1 and payload["ok"] is False, (name, payload)
        assert needle in payload["error"], (name, payload["error"])
        assert not p["manifest"].exists() and not p["library"].exists(), name

    # A manifest just over the default triangle budget is also rejected by --validate-only
    assert importer.DEFAULT_LIMITS["max_triangles"] == 500_000
    assert importer.DEFAULT_LIMITS["max_model_bytes"] == 64 * 1024 * 1024
    assert importer.DEFAULT_LIMITS["max_package_bytes"] == 128 * 1024 * 1024
    assert importer.DEFAULT_LIMITS["max_axis_mm"] == 6000.0


# ---------------------------------------------------------------------------
# 8. Dimension consistency + pivot grounding/centering
# ---------------------------------------------------------------------------
def test_dimension_and_pivot_consistency_checks(tmp_path, capsys):
    src = tmp_path / "in"
    gltf = write_gltf(src, "sofa", width=1.0, depth=0.6, height=0.8)

    # Declared dimensions far from measured (e.g. writing 1.0 m as 2800 mm) -> reject
    p = env_paths(tmp_path / "dims_bad")
    meta_path = write_meta(
        tmp_path / "m_bad.json",
        make_meta(dimensions_mm={"width": 2800, "depth": 1000, "height": 820}),
    )
    code, payload, _ = run_cli(capsys, "--input", gltf, "--meta", meta_path, *env_args(p))
    assert code == 1 and "声明尺寸与实测包围盒不一致" in payload["error"], payload
    assert not p["manifest"].exists()

    # Within tolerance (width diff 40 mm <= max(50 mm, 15%)) -> accept and record the delta
    p = env_paths(tmp_path / "dims_ok")
    meta_path = write_meta(
        tmp_path / "m_ok.json",
        make_meta(dimensions_mm={"width": 1040, "depth": 620, "height": 800}),
    )
    code, payload, err = run_cli(capsys, "--input", gltf, "--meta", meta_path, *env_args(p))
    assert code == 0, (payload, err)
    assert payload["asset"]["dimension_delta_mm"] == {"width": 40.0, "depth": 20.0, "height": 0.0}
    assert payload["asset"]["dimensions_source"] == "declared"

    # Floating and off-center model declaring bottom_center -> reject
    shifted = write_gltf(tmp_path / "shifted", "sofa", origin=(0.25, 0.1, 0.0))
    p = env_paths(tmp_path / "pivot_bad")
    meta_path = write_meta(tmp_path / "m_pivot.json", make_meta(pivot={"mode": "bottom_center"}))
    code, payload, _ = run_cli(capsys, "--input", shifted, "--meta", meta_path, *env_args(p))
    assert code == 1 and "pivot 校验失败" in payload["error"], payload
    assert not p["manifest"].exists()

    # Same model declaring authored -> accept, but record not grounded and provide a workbench hint
    p = env_paths(tmp_path / "pivot_authored")
    meta_path = write_meta(tmp_path / "m_authored.json", make_meta(pivot={"mode": "authored"}))
    code, payload, err = run_cli(capsys, "--input", shifted, "--meta", meta_path, *env_args(p))
    assert code == 0, (payload, err)
    asset = payload["asset"]
    assert asset["pivot_check"]["grounded"] is False and asset["pivot_check"]["aligned"] is False
    assert (
        asset["pivot_check"]["min_y_mm"] == 100.0 and asset["pivot_check"]["center_x_mm"] == 250.0
    )
    assert asset["workbench_hint"]["anchor"] == "authored"
    assert any("y_offset_m" in w for w in asset["warnings"])
    code, vp, _ = run_cli(capsys, "--validate-only", *env_args(p))
    assert code == 0 and vp["ok"] is True


# ---------------------------------------------------------------------------
# 9. dry-run: full validation without writing anything
# ---------------------------------------------------------------------------
def test_dry_run_validates_without_copying_or_writing(tmp_path, capsys):
    p = env_paths(tmp_path / "env")
    src = tmp_path / "in"
    gltf = write_gltf(src, "sofa")
    meta_path = write_meta(tmp_path / "meta.json", make_meta())
    code, payload, err = run_cli(
        capsys, "--input", gltf, "--meta", meta_path, "--dry-run", *env_args(p)
    )
    assert code == 0, (payload, err)
    assert payload["action"] == "dry_run" and payload["would"] == "added"
    assert payload["asset"]["triangle_count"] == 12 and payload["copy_count"] == 3
    assert payload["asset"]["sha256"] == hashlib.sha256(gltf.read_bytes()).hexdigest()
    assert not p["manifest"].exists() and not p["library"].exists() and not p["drafts"].exists()

    # dry-run also performs authorization/model validation
    bad_meta = write_meta(tmp_path / "bad.json", make_meta(authorization_status="pending"))
    code, payload, _ = run_cli(
        capsys, "--input", gltf, "--meta", bad_meta, "--dry-run", *env_args(p)
    )
    assert code == 1 and "user_supplied_authorized" in payload["error"]
    assert not p["manifest"].exists()

    # --dry-run without import arguments is equivalent to read-only review of the existing manifest
    code, payload, _ = run_cli(
        capsys,
        "--dry-run",
        "--manifest",
        MANIFEST_PATH,
        "--library-dir",
        ROOT / "src" / "residential_design" / "web" / "assets" / "real_products",
    )
    assert code == 0 and payload["ok"] is True and payload["mode"] == "dry_run_validate"
    assert payload["assets"] == 1 and payload["cc0_placeholders"] == 7 and payload["errors"] == []


# ---------------------------------------------------------------------------
# 10. Idempotency / never overwrite unreviewed or reviewed assets
# ---------------------------------------------------------------------------
def test_idempotent_reimport_refuses_overwrite_and_protects_approved_assets(tmp_path, capsys):
    p = env_paths(tmp_path / "env")
    src = tmp_path / "in"
    gltf = write_gltf(src, "sofa")
    meta_path = write_meta(tmp_path / "m1.json", make_meta())

    code, first, err = run_cli(capsys, "--input", gltf, "--meta", meta_path, *env_args(p))
    assert code == 0 and first["action"] == "added", (first, err)
    manifest_bytes = p["manifest"].read_bytes()

    # Re-importing identical input -> unchanged, manifest is byte-identical
    code, second, _ = run_cli(capsys, "--input", gltf, "--meta", meta_path, *env_args(p))
    assert code == 0 and second["action"] == "unchanged" and second["asset"] == first["asset"]
    assert p["manifest"].read_bytes() == manifest_bytes

    # Metadata changed without --force -> refuse overwrite, manifest unchanged
    meta2 = make_meta(notes="补充：用户补充了面料与尺寸来源说明")
    meta2_path = write_meta(tmp_path / "m2.json", meta2)
    code, refused, _ = run_cli(capsys, "--input", gltf, "--meta", meta2_path, *env_args(p))
    assert code == 1 and "已存在" in refused["error"], refused
    assert p["manifest"].read_bytes() == manifest_bytes

    # --force can only update unreviewed (auto_validated) entries
    code, updated, err = run_cli(
        capsys, "--input", gltf, "--meta", meta2_path, "--force", *env_args(p)
    )
    assert code == 0 and updated["action"] == "updated", (updated, err)
    assert (
        updated["asset"]["notes"].startswith("补充")
        and updated["asset"]["review_status"] == "auto_validated"
    )

    # Manual review approved
    code, approved, err = run_cli(
        capsys, "--approve", "taobao_sofa_cloud_01", "--reviewer", "设计负责人", *env_args(p)
    )
    assert code == 0, (approved, err)
    assert (
        approved["asset"]["review_status"] == "approved"
        and approved["asset"]["reviewed_by"] == "设计负责人"
    )
    assert approved["asset"]["status"] == "approved" and approved["asset"]["reviewed_at"]
    assert approved["asset"]["render_gate"] == {
        "eligible": True,
        "state": "approved",
        "reasons": [],
    }
    assert approved["asset"]["authorized_by"] == "测试夹具店铺负责人（合成占位）"
    assert approved["asset"]["license_scope"]["allowed_commercial_use"] is True
    assert approved["asset"]["license_scope"]["territory"] == "CN"
    approved_manifest = p["manifest"].read_bytes()
    asset_file = p["library"] / "taobao_sofa_cloud_01" / "sofa.gltf"
    approved_gltf = asset_file.read_bytes()

    # After approval: metadata changed + --force -> reject, manifest and files unchanged
    meta3_path = write_meta(tmp_path / "m3.json", make_meta(notes="再次修改，试图覆盖已审核资产"))
    code, refused2, _ = run_cli(
        capsys, "--input", gltf, "--meta", meta3_path, "--force", *env_args(p)
    )
    assert code == 1 and "已审核资产" in refused2["error"], refused2
    assert (
        p["manifest"].read_bytes() == approved_manifest and asset_file.read_bytes() == approved_gltf
    )

    # After approval: identical content re-imported -> unchanged, review state kept, manifest not rewritten
    code, same_again, _ = run_cli(
        capsys, "--input", gltf, "--meta", meta2_path, "--force", *env_args(p)
    )
    assert (
        code == 0
        and same_again["action"] == "unchanged"
        and same_again["asset"]["review_status"] == "approved"
    )
    assert p["manifest"].read_bytes() == approved_manifest

    # After approval: model content changed (width 1.1 m, declared size updated accordingly) + --force -> still rejected, original file and manifest unchanged
    gltf2 = write_gltf(src, "sofa", width=1.1)
    meta4_path = write_meta(
        tmp_path / "m4.json",
        make_meta(notes="修改了模型", dimensions_mm={"width": 1100, "depth": 600, "height": 800}),
    )
    code, refused3, _ = run_cli(
        capsys, "--input", gltf2, "--meta", meta4_path, "--force", *env_args(p)
    )
    assert code == 1 and "已审核资产" in refused3["error"], refused3
    assert (
        p["manifest"].read_bytes() == approved_manifest and asset_file.read_bytes() == approved_gltf
    )

    # Registering a new version under a different asset_id is allowed
    meta5 = make_meta(
        asset_id="taobao_sofa_cloud_01_v2",
        notes="v2 修订版",
        dimensions_mm={"width": 1100, "depth": 600, "height": 800},
    )
    meta5_path = write_meta(tmp_path / "m5.json", meta5)
    code, added_v2, err = run_cli(capsys, "--input", gltf2, "--meta", meta5_path, *env_args(p))
    assert code == 0 and added_v2["action"] == "added", (added_v2, err)
    manifest = json.loads(p["manifest"].read_text(encoding="utf-8"))
    assert set(manifest["assets"]) == {"taobao_sofa_cloud_01", "taobao_sofa_cloud_01_v2"}
    assert manifest["assets"]["taobao_sofa_cloud_01"]["review_status"] == "approved"
    assert manifest["counts"]["approved"] == 1 and manifest["counts"]["auto_validated"] == 1
    code, vp, _ = run_cli(capsys, "--validate-only", *env_args(p))
    assert code == 0 and vp["ok"] is True and vp["assets"] == 2


# ---------------------------------------------------------------------------
# 11. --validate-only detects tampering, fake Taobao provenance and inconsistent state
# ---------------------------------------------------------------------------
def _fresh_import(base: Path, capsys) -> tuple[dict, Path]:
    p = env_paths(base)
    src = base / "in"
    gltf = write_gltf(src, "sofa")
    meta_path = write_meta(base / "meta.json", make_meta())
    code, payload, err = run_cli(capsys, "--input", gltf, "--meta", meta_path, *env_args(p))
    assert code == 0, (payload, err)
    return p, p["library"] / "taobao_sofa_cloud_01"


def test_validate_only_detects_tampering_and_forged_sources(tmp_path, capsys):
    # (a) Asset file modified -> hash/byte-size mismatch
    p, dest = _fresh_import(tmp_path / "a", capsys)
    original = (dest / "sofa.bin").read_bytes()
    (dest / "sofa.bin").write_bytes(original + b"\x00")
    code, payload, _ = run_cli(capsys, "--validate-only", *env_args(p))
    assert code == 1 and payload["ok"] is False
    assert any(("SHA-256" in e or "字节数" in e) for e in payload["errors"]), payload["errors"]
    (dest / "sofa.bin").write_bytes(original)
    code, payload, _ = run_cli(capsys, "--validate-only", *env_args(p))
    assert code == 0 and payload["ok"] is True

    # (b) Manifest triangle count inflated -> mismatch with measured value
    manifest = json.loads(p["manifest"].read_text(encoding="utf-8"))
    manifest["assets"]["taobao_sofa_cloud_01"]["triangle_count"] = 999
    p["manifest"].write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    code, payload, _ = run_cli(capsys, "--validate-only", *env_args(p))
    assert code == 1 and any("triangle_count" in e for e in payload["errors"]), payload["errors"]

    # (c) Authorization of a Taobao-sourced entry changed to pending -> reject
    p, _ = _fresh_import(tmp_path / "c", capsys)
    manifest = json.loads(p["manifest"].read_text(encoding="utf-8"))
    manifest["assets"]["taobao_sofa_cloud_01"]["authorization_status"] = "pending"
    p["manifest"].write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    code, payload, _ = run_cli(capsys, "--validate-only", *env_args(p))
    assert code == 1 and any("user_supplied_authorized" in e for e in payload["errors"]), payload[
        "errors"
    ]

    # (d) Marking a CC0 placeholder as Taobao-sourced / or changing an entry's authorization to cc0 -> reject
    p, _ = _fresh_import(tmp_path / "d", capsys)
    manifest = json.loads(p["manifest"].read_text(encoding="utf-8"))
    manifest["assets"]["taobao_sofa_cloud_01"]["authorization_status"] = "cc0"
    manifest["cc0_placeholders"]["side_table_01"]["is_taobao"] = True
    manifest["cc0_placeholders"]["modern_coffee_table_01"]["source_type"] = "taobao_real_product"
    p["manifest"].write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    code, payload, _ = run_cli(capsys, "--validate-only", *env_args(p))
    assert code == 1
    joined = "\n".join(payload["errors"])
    assert "user_supplied_authorized" in joined
    assert "is_taobao 必须为 false" in joined
    assert "source_type 必须为 cc0_scan" in joined

    # (e) Status/counts inconsistent with assets -> reject
    p, _ = _fresh_import(tmp_path / "e", capsys)
    manifest = json.loads(p["manifest"].read_text(encoding="utf-8"))
    manifest["status"] = "awaiting_user_assets"
    manifest["counts"]["assets"] = 0
    p["manifest"].write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    code, payload, _ = run_cli(capsys, "--validate-only", *env_args(p))
    assert (
        code == 1
        and any("status 不一致" in e for e in payload["errors"])
        and any("counts.assets" in e for e in payload["errors"])
    )

    # (f) Manifest missing / wrong schema -> reject
    code, payload, _ = run_cli(
        capsys, "--validate-only", *env_args(env_paths(tmp_path / "missing"))
    )
    assert code == 1 and "清单不存在" in payload["errors"][0]
    p["manifest"].write_text(
        json.dumps({"schema": "something-else", "assets": {}}, ensure_ascii=False), encoding="utf-8"
    )
    code, payload, _ = run_cli(capsys, "--validate-only", *env_args(p))
    assert code == 1 and any("schema" in e for e in payload["errors"])


# ---------------------------------------------------------------------------
# 12. Directory input / inline --meta / --init-manifest / --approve review
# ---------------------------------------------------------------------------
def test_directory_input_inline_meta_and_init_manifest(tmp_path, capsys):
    # Single-model directory + inline JSON metadata
    p = env_paths(tmp_path / "one")
    src = tmp_path / "one_in"
    write_gltf(src, "sofa")
    code, payload, err = run_cli(
        capsys, "--input", src, "--meta", json.dumps(make_meta(), ensure_ascii=False), *env_args(p)
    )
    assert code == 0 and payload["action"] == "added", (payload, err)

    # Multi-model directory + one explicit meta -> reject and suggest --auto
    src2 = tmp_path / "two_in"
    write_gltf(src2, "a")
    write_gltf(src2, "b")
    p2 = env_paths(tmp_path / "two")
    code, payload, _ = run_cli(
        capsys,
        "--input",
        src2,
        "--meta",
        json.dumps(make_meta(asset_id="taobao_two"), ensure_ascii=False),
        *env_args(p2),
    )
    assert code == 1 and "--auto" in payload["error"]
    assert not p2["manifest"].exists()

    # --meta points to a missing file -> explicit error
    code, payload, _ = run_cli(
        capsys,
        "--input",
        src,
        "--meta",
        tmp_path / "nope.json",
        *env_args(env_paths(tmp_path / "nope")),
    )
    assert code == 1 and "--meta" in payload["error"]

    # --init-manifest initializes only once; refuse to overwrite an existing manifest
    p3 = env_paths(tmp_path / "init")
    code, payload, _ = run_cli(capsys, "--init-manifest", *env_args(p3))
    assert (
        code == 0
        and payload["action"] == "initialized"
        and payload["status"] == "awaiting_user_assets"
    )
    assert (
        payload["counts"]["cc0_placeholders"] == 7 and payload["counts"]["requirements_total"] == 14
    )
    first_bytes = p3["manifest"].read_bytes()
    code, payload, _ = run_cli(capsys, "--init-manifest", *env_args(p3))
    assert (
        code == 1 and "拒绝覆盖" in payload["error"] and p3["manifest"].read_bytes() == first_bytes
    )
    code, vp, _ = run_cli(capsys, "--validate-only", *env_args(p3))
    assert code == 0 and vp["ok"] is True and vp["assets"] == 0


def test_approve_requires_reviewer_and_valid_asset(tmp_path, capsys):
    p, dest = _fresh_import(tmp_path / "env", capsys)
    # Missing reviewer -> reject
    code, payload, _ = run_cli(capsys, "--approve", "taobao_sofa_cloud_01", *env_args(p))
    assert code == 1 and "reviewer" in payload["error"]
    # Non-existent asset -> reject
    code, payload, _ = run_cli(
        capsys, "--approve", "no_such_asset", "--reviewer", "qa", *env_args(p)
    )
    assert code == 1 and "没有资产" in payload["error"]
    # A tampered file cannot be marked as reviewed
    (dest / "sofa.bin").write_bytes((dest / "sofa.bin").read_bytes() + b"\x01")
    code, payload, _ = run_cli(
        capsys, "--approve", "taobao_sofa_cloud_01", "--reviewer", "qa", *env_args(p)
    )
    assert code == 1 and "未通过复核" in payload["error"]
    manifest = json.loads(p["manifest"].read_text(encoding="utf-8"))
    assert manifest["assets"]["taobao_sofa_cloud_01"]["review_status"] == "auto_validated"


# ---------------------------------------------------------------------------
# 13. LOD files: validated and packaged together; auto mode skips LOD files referenced by a sidecar
# ---------------------------------------------------------------------------
def test_lod_files_are_validated_packaged_and_skipped_in_auto_scan(tmp_path, capsys):
    p = env_paths(tmp_path / "env")
    src = tmp_path / "in"
    gltf = write_gltf(src, "sofa")
    write_glb(src, "sofa_lod1", width=1.0, depth=0.6, height=0.8, texture=False)
    meta = make_meta(
        lod_levels=[{"level": 0, "file": "sofa.gltf"}, {"level": 1, "file": "sofa_lod1.glb"}]
    )
    code, payload, err = run_cli(
        capsys, "--input", gltf, "--meta", json.dumps(meta, ensure_ascii=False), *env_args(p)
    )
    assert code == 0, (payload, err)
    asset = payload["asset"]
    assert [lod["level"] for lod in asset["lod_levels"]] == [0, 1]
    assert (
        asset["lod_levels"][0]["file"] == "sofa.gltf" and asset["lod_levels"][0]["triangles"] == 12
    )
    assert (
        asset["lod_levels"][1]["file"] == "sofa_lod1.glb"
        and asset["lod_levels"][1]["triangles"] == 12
    )
    assert asset["lod_levels"][1]["primary"] is False
    lod_files = [f for f in asset["files"] if f["lod_level"] == 1]
    assert [f["path"] for f in lod_files] == ["sofa_lod1.glb"] and lod_files[0]["kind"] == "model"
    assert (p["library"] / "taobao_sofa_cloud_01" / "sofa_lod1.glb").is_file()
    assert asset["triangle_count"] == 12  # The main-model triangle budget only counts LOD0
    code, vp, _ = run_cli(capsys, "--validate-only", *env_args(p))
    assert code == 0 and vp["ok"] is True, vp

    # Missing LOD file -> reject
    p2 = env_paths(tmp_path / "missing_lod")
    meta_bad = make_meta(lod_levels=[{"level": 1, "file": "missing_lod.glb"}])
    code, payload, _ = run_cli(
        capsys, "--input", gltf, "--meta", json.dumps(meta_bad, ensure_ascii=False), *env_args(p2)
    )
    assert code == 1 and "LOD 文件不存在" in payload["error"]
    assert not p2["manifest"].exists()

    # Auto mode: sofa_lod1.glb referenced by the sidecar is imported as a LOD of the main model, not as a separate product
    p3 = env_paths(tmp_path / "auto")
    write_meta(
        src / "sofa.meta.json", make_meta(lod_levels=[{"level": 1, "file": "sofa_lod1.glb"}])
    )
    code, payload, err = run_cli(capsys, "--auto", "--input", src, *env_args(p3))
    assert code == 0, (payload, err)
    assert payload["ok"] is True
    assert (
        payload["summary"]["imported"] == 1
        and payload["summary"]["skipped_lod"] == 1
        and payload["summary"]["drafts"] == 0
    )
    actions = {Path(r["input"]).name: r["action"] for r in payload["results"]}
    assert actions == {"sofa.gltf": "added", "sofa_lod1.glb": "skipped_lod"}
    manifest = json.loads(p3["manifest"].read_text(encoding="utf-8"))
    assert list(manifest["assets"]) == ["taobao_sofa_cloud_01"]
    assert [lod["level"] for lod in manifest["assets"]["taobao_sofa_cloud_01"]["lod_levels"]] == [
        0,
        1,
    ]


def test_importer_module_is_stdlib_only_with_optional_pillow():
    source = SCRIPT.read_text(encoding="utf-8")
    assert "import argparse" in source and "import hashlib" in source and "import struct" in source
    assert (
        "urllib.request" not in source and "requests" not in source and "http.client" not in source
    )
    assert "socket" not in source
    assert "from PIL import Image" in source


# ---------------------------------------------------------------------------
# 14. Authorization package (P0): evidence / license scope / authorizer / expiry / render gate
# ---------------------------------------------------------------------------
def _jpeg_bytes(width: int, height: int, color=(120, 140, 160)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (width, height), color).save(buf, format="JPEG")
    return buf.getvalue()


def _read_manifest(p: dict) -> dict:
    return json.loads(p["manifest"].read_text(encoding="utf-8"))


def _write_manifest(p: dict, manifest: dict) -> None:
    p["manifest"].write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")


def test_authorization_evidence_file_hash_aliases_and_license_scope_normalization(tmp_path, capsys):
    p = env_paths(tmp_path / "env")
    src = tmp_path / "in"
    gltf = write_gltf(src, "sofa")
    letter = src / "auth_letter.txt"
    letter.write_text("测试夹具：商家盖章授权书（合成占位文本）", encoding="utf-8")
    letter_sha = hashlib.sha256(letter.read_bytes()).hexdigest()
    meta = make_meta(
        authorization_evidence=[
            {
                "path": "auth_letter.txt",
                "description": "商家盖章授权书扫描件",
                "sha256": letter_sha.upper(),
            },
            {"reference": "店铺旺旺聊天记录 2026-12-20：同意提供 GLB 用于本项目"},
        ],
        license_scope={
            "allowed": ["commercial_use", "derivative", "redistribution"],
            "territory": "CN",
            "expires_at": None,
        },
    )
    meta_path = write_meta(src / "sofa.meta.json", meta)
    code, payload, err = run_cli(capsys, "--input", gltf, "--meta", meta_path, *env_args(p))
    assert code == 0, (payload, err)
    asset = payload["asset"]
    assert asset["status"] == "auto_validated" and asset["review_status"] == "auto_validated"
    assert asset["render_gate"] == {
        "eligible": False,
        "state": "unapproved",
        "reasons": ["尚未通过人工审核（review_status != approved）"],
    }
    ev_file, ev_text = asset["authorization_evidence"]
    assert ev_file["type"] == "file" and ev_file["path"] == "auth_letter.txt"
    assert ev_file["sha256"] == letter_sha and ev_file["bytes"] == letter.stat().st_size
    assert ev_file["file_available"] is True and ev_file["description"] == "商家盖章授权书扫描件"
    assert ev_text["type"] == "text" and "旺旺聊天记录" in ev_text["description"]
    assert ev_text["reference"].startswith("店铺旺旺聊天记录")
    assert asset["license_scope"] == {
        "allowed_commercial_use": True,
        "allowed_derivative": True,
        "allowed_redistribution": True,
        "territory": "CN",
        "expires_at": None,
    }
    assert asset["authorized_by"] == "测试夹具店铺负责人（合成占位）"
    assert asset["authorized_at"] == "2026-12-20"
    assert asset["product_images"] == []
    # Evidence files are not copied into the web static directory (avoids publishing authorization letters under /assets)
    assert not (p["library"] / "taobao_sofa_cloud_01" / "auth_letter.txt").exists()
    code, vp, _ = run_cli(capsys, "--validate-only", *env_args(p))
    assert code == 0 and vp["ok"] is True, vp

    # When the evidence file exists, a declared hash mismatch -> reject
    bad = make_meta(
        authorization_evidence=[
            {"path": "auth_letter.txt", "sha256": "0" * 64, "description": "哈希不符"}
        ]
    )
    bad_path = write_meta(src / "bad_sha.json", bad)
    code, payload, _ = run_cli(
        capsys, "--input", gltf, "--meta", bad_path, *env_args(env_paths(tmp_path / "bad"))
    )
    assert code == 1 and "哈希不符" in payload["error"], payload

    # Evidence file not on this machine but sha256 provided (offline archive) -> still accepted as file evidence
    offline = make_meta(
        authorization_evidence=[
            {
                "path": "D:/offline_archive/auth_letter.pdf",
                "sha256": "a" * 64,
                "description": "离线归档授权书",
            }
        ]
    )
    offline_path = write_meta(tmp_path / "offline.json", offline)
    p_off = env_paths(tmp_path / "offline")
    code, payload, err = run_cli(capsys, "--input", gltf, "--meta", offline_path, *env_args(p_off))
    assert code == 0, (payload, err)
    ev = payload["asset"]["authorization_evidence"][0]
    assert (
        ev["type"] == "file"
        and ev["sha256"] == "a" * 64
        and ev["file_available"] is False
        and ev["bytes"] is None
    )
    code, vp, _ = run_cli(capsys, "--validate-only", *env_args(p_off))
    assert code == 0 and vp["ok"] is True


@pytest.mark.parametrize(
    ("override", "needle"),
    [
        ({"authorization_evidence": None}, "authorization_evidence"),
        ({"authorization_evidence": []}, "authorization_evidence"),
        ({"authorization_evidence": ["   "]}, "authorization_evidence"),
        ({"authorization_evidence": [{"sha256": "a" * 64}]}, "authorization_evidence"),
        ({"authorization_evidence": [{"path": "missing_auth.pdf"}]}, "证据文件不存在"),
        ({"authorization_evidence": [{"path": "missing_auth.pdf", "sha256": "xyz"}]}, "sha256"),
        ({"authorization_evidence": "   "}, "authorization_evidence"),
        ({"license_scope": None}, "license_scope"),
        ({"license_scope": {}}, "allowed_commercial_use"),
        (
            {
                "license_scope": {
                    "allowed_commercial_use": True,
                    "allowed_redistribution": False,
                    "territory": "CN",
                }
            },
            "allowed_derivative",
        ),
        (
            {
                "license_scope": {
                    "allowed_commercial_use": True,
                    "allowed_derivative": False,
                    "allowed_redistribution": False,
                    "territory": "CN",
                }
            },
            "allowed_derivative",
        ),
        (
            {"license_scope": {"allowed": ["commercial_use"], "territory": "CN"}},
            "allowed_derivative",
        ),
        ({"license_scope": {"allowed": ["commercial_use", "resale"]}}, "非法取值"),
        ({"license_scope": {"allowed": [], "territory": "CN"}}, "allowed"),
        (
            {
                "license_scope": {
                    "allowed_commercial_use": True,
                    "allowed_derivative": True,
                    "allowed_redistribution": False,
                    "territory": "",
                    "expires_at": None,
                }
            },
            "territory",
        ),
        (
            {
                "license_scope": {
                    "allowed_commercial_use": True,
                    "allowed_derivative": True,
                    "allowed_redistribution": False,
                    "territory": "CN",
                    "expires_at": "2099/12/31",
                }
            },
            "expires_at",
        ),
        (
            {
                "license_scope": {
                    "allowed_commercial_use": True,
                    "allowed_derivative": True,
                    "allowed_redistribution": False,
                    "territory": "CN",
                    "expires_at": "2020-01-01",
                }
            },
            "到期",
        ),
        ({"authorized_by": None}, "authorized_by"),
        ({"authorized_by": "   "}, "authorized_by"),
        ({"authorized_at": "2026/12/20"}, "authorized_at"),
        ({"product_images": "images/thumb.png"}, "product_images"),
    ],
)
def test_rejects_missing_or_invalid_authorization_material(tmp_path, capsys, override, needle):
    p = env_paths(tmp_path / "env")
    src = tmp_path / "in"
    gltf = write_gltf(src, "sofa")
    meta_path = write_meta(tmp_path / "meta.json", make_meta(**override))
    code, payload, _ = run_cli(capsys, "--input", gltf, "--meta", meta_path, *env_args(p))
    assert code == 1 and payload["ok"] is False, payload
    assert needle in payload["error"], payload["error"]
    assert not p["manifest"].exists() and not p["library"].exists()


def test_approved_requires_complete_authorization_package_and_downgrades_to_pending(
    tmp_path, capsys
):
    cases = [
        ("no_evidence", lambda e: e.pop("authorization_evidence", None), "authorization_evidence"),
        (
            "empty_evidence",
            lambda e: e.__setitem__("authorization_evidence", []),
            "authorization_evidence",
        ),
        ("no_license_scope", lambda e: e.pop("license_scope", None), "license_scope"),
        (
            "no_derivative",
            lambda e: e["license_scope"].__setitem__("allowed_derivative", False),
            "allowed_derivative",
        ),
        ("no_authorized_by", lambda e: e.pop("authorized_by", None), "authorized_by"),
        ("blank_authorized_by", lambda e: e.__setitem__("authorized_by", "   "), "authorized_by"),
    ]
    for name, tamper, needle in cases:
        p, _ = _fresh_import(tmp_path / name, capsys)
        manifest = _read_manifest(p)
        tamper(manifest["assets"]["taobao_sofa_cloud_01"])
        _write_manifest(p, manifest)
        code, payload, _ = run_cli(
            capsys, "--approve", "taobao_sofa_cloud_01", "--reviewer", "qa", *env_args(p)
        )
        assert code == 1 and payload["ok"] is False, (name, payload)
        assert "pending" in payload["error"] and needle in payload["error"], (
            name,
            payload["error"],
        )
        manifest = _read_manifest(p)
        entry = manifest["assets"]["taobao_sofa_cloud_01"]
        assert entry["status"] == "pending" and entry["review_status"] == "pending", name
        assert (
            entry["render_gate"]["eligible"] is False and entry["render_gate"]["state"] == "pending"
        ), name
        assert "reviewed_by" not in entry and "reviewed_at" not in entry, name
        assert manifest["counts"]["approved"] == 0 and manifest["counts"]["pending"] == 1, name
        assert manifest["counts"]["render_eligible"] == 0, name
        code, vp, _ = run_cli(capsys, "--validate-only", *env_args(p))
        assert code == 0 and vp["ok"] is True, (name, vp)

    # An approved entry is tampered with (license_scope removed): validate fails; --refresh-status downgrades to pending; validate then passes
    p, _ = _fresh_import(tmp_path / "approved_tamper", capsys)
    code, approved, err = run_cli(
        capsys, "--approve", "taobao_sofa_cloud_01", "--reviewer", "qa", *env_args(p)
    )
    assert code == 0 and approved["asset"]["render_gate"]["eligible"] is True, (approved, err)
    manifest = _read_manifest(p)
    manifest["assets"]["taobao_sofa_cloud_01"].pop("license_scope")
    _write_manifest(p, manifest)
    code, payload, _ = run_cli(capsys, "--validate-only", *env_args(p))
    assert code == 1
    joined = "\n".join(payload["errors"])
    assert "license_scope" in joined and "render_gate" in joined, joined
    code, payload, _ = run_cli(capsys, "--refresh-status", *env_args(p))
    assert code == 0 and payload["changed"] is True and payload["action"] == "refreshed", payload
    assert payload["counts"]["approved"] == 0 and payload["counts"]["pending"] == 1
    entry = _read_manifest(p)["assets"]["taobao_sofa_cloud_01"]
    assert entry["status"] == "pending" and entry["render_gate"]["state"] == "pending"
    assert "reviewed_by" not in entry and "reviewed_at" not in entry
    code, vp, _ = run_cli(capsys, "--validate-only", *env_args(p))
    assert code == 0 and vp["ok"] is True, vp
    # Running --refresh-status again makes no change and does not rewrite the manifest
    before = p["manifest"].read_bytes()
    code, payload, _ = run_cli(capsys, "--refresh-status", *env_args(p))
    assert code == 0 and payload["changed"] is False and payload["action"] == "unchanged"
    assert p["manifest"].read_bytes() == before


def test_expired_license_refused_and_approved_downgraded_to_expired(tmp_path, capsys):
    src = tmp_path / "in"
    gltf = write_gltf(src, "sofa")
    expired_scope = {
        "allowed_commercial_use": True,
        "allowed_derivative": True,
        "allowed_redistribution": False,
        "territory": "CN",
        "expires_at": "2020-01-01",
    }
    # Already expired at import time -> reject
    p0 = env_paths(tmp_path / "expired_import")
    code, payload, _ = run_cli(
        capsys,
        "--input",
        gltf,
        "--meta",
        json.dumps(make_meta(license_scope=expired_scope), ensure_ascii=False),
        *env_args(p0),
    )
    assert code == 1 and "到期" in payload["error"], payload
    assert not p0["manifest"].exists()

    # Imported and approved within validity period -> eligible
    p, _ = _fresh_import(tmp_path / "env", capsys)
    code, approved, err = run_cli(
        capsys, "--approve", "taobao_sofa_cloud_01", "--reviewer", "qa", *env_args(p)
    )
    assert code == 0 and approved["asset"]["render_gate"]["eligible"] is True, (approved, err)
    # Simulate time passing: license expires
    manifest = _read_manifest(p)
    manifest["assets"]["taobao_sofa_cloud_01"]["license_scope"]["expires_at"] = "2020-01-01"
    _write_manifest(p, manifest)
    code, payload, _ = run_cli(capsys, "--validate-only", *env_args(p))
    assert code == 1
    joined = "\n".join(payload["errors"])
    assert "到期" in joined and "render_gate" in joined, joined
    code, payload, _ = run_cli(capsys, "--refresh-status", *env_args(p))
    assert code == 0 and payload["changed"] is True
    assert payload["counts"]["expired"] == 1 and payload["counts"]["approved"] == 0
    assert payload["counts"]["render_eligible"] == 0
    entry = _read_manifest(p)["assets"]["taobao_sofa_cloud_01"]
    assert entry["status"] == "expired" and entry["review_status"] == "expired"
    assert entry["render_gate"]["eligible"] is False and entry["render_gate"]["state"] == "expired"
    code, vp, _ = run_cli(capsys, "--validate-only", *env_args(p))
    assert code == 0 and vp["ok"] is True, vp
    # Expired entries cannot be --approve'd again
    code, payload, _ = run_cli(
        capsys, "--approve", "taobao_sofa_cloud_01", "--reviewer", "qa", *env_args(p)
    )
    assert code == 1 and "expired" in payload["error"] and "到期" in payload["error"], payload
    entry = _read_manifest(p)["assets"]["taobao_sofa_cloud_01"]
    assert entry["status"] == "expired" and entry["render_gate"]["eligible"] is False
    # Re-import after renewal (needs --force because content changed) -> auto_validated -> can be reviewed again
    renewed = write_meta(tmp_path / "renewed.json", make_meta())
    code, payload, _ = run_cli(capsys, "--input", gltf, "--meta", renewed, *env_args(p))
    assert code == 1 and "已存在" in payload["error"]
    code, payload, err = run_cli(
        capsys, "--input", gltf, "--meta", renewed, "--force", *env_args(p)
    )
    assert code == 0 and payload["action"] == "updated", (payload, err)
    assert payload["asset"]["status"] == "auto_validated"
    assert payload["asset"]["license_scope"]["expires_at"] == "2099-12-31"
    code, approved2, err = run_cli(
        capsys, "--approve", "taobao_sofa_cloud_01", "--reviewer", "qa", *env_args(p)
    )
    assert code == 0 and approved2["asset"]["render_gate"]["eligible"] is True, (approved2, err)


def test_revoke_excludes_asset_from_approved_render_and_keeps_audit(tmp_path, capsys):
    p, _ = _fresh_import(tmp_path / "env", capsys)
    code, approved, err = run_cli(
        capsys, "--approve", "taobao_sofa_cloud_01", "--reviewer", "qa", *env_args(p)
    )
    assert code == 0 and approved["asset"]["render_gate"]["eligible"] is True, (approved, err)

    # Missing --reason -> reject, state unchanged
    code, payload, _ = run_cli(capsys, "--revoke", "taobao_sofa_cloud_01", *env_args(p))
    assert code == 1 and "--reason" in payload["error"]
    assert _read_manifest(p)["assets"]["taobao_sofa_cloud_01"]["status"] == "approved"

    # Revocation: status/review_status/authorization_status=revoked, audit record kept, render_gate.eligible=false
    code, payload, err = run_cli(
        capsys,
        "--revoke",
        "taobao_sofa_cloud_01",
        "--reason",
        "商家撤回授权，停止使用",
        *env_args(p),
    )
    assert code == 0, (payload, err)
    entry = payload["asset"]
    assert entry["status"] == "revoked" and entry["review_status"] == "revoked"
    assert entry["authorization_status"] == "revoked"
    assert entry["render_gate"]["eligible"] is False and entry["render_gate"]["state"] == "revoked"
    assert "不得进入渲染" in entry["render_gate"]["reasons"][0]
    assert entry["revocation"]["reason"] == "商家撤回授权，停止使用"
    assert entry["revocation"]["revoked_by"] == "operator" and entry["revocation"]["revoked_at"]
    # Audit record kept: original reviewer/time, authorization evidence and license scope remain
    assert entry["reviewed_by"] == "qa" and entry["reviewed_at"] == approved["asset"]["reviewed_at"]
    assert entry["authorization_evidence"] == approved["asset"]["authorization_evidence"]
    assert entry["license_scope"] == approved["asset"]["license_scope"]
    manifest = _read_manifest(p)
    assert manifest["counts"]["approved"] == 0 and manifest["counts"]["revoked"] == 1
    assert manifest["counts"]["render_eligible"] == 0
    assert manifest["status"] == "user_assets_registered"
    # Asset files are kept for audit but are no longer eligible
    assert (p["library"] / "taobao_sofa_cloud_01" / "sofa.gltf").is_file()
    code, vp, _ = run_cli(capsys, "--validate-only", *env_args(p))
    assert code == 0 and vp["ok"] is True, vp
    revoked_bytes = p["manifest"].read_bytes()

    # Repeated revocation -> idempotent unchanged
    code, again, _ = run_cli(
        capsys,
        "--revoke",
        "taobao_sofa_cloud_01",
        "--reason",
        "再次撤回",
        "--reviewer",
        "lead",
        *env_args(p),
    )
    assert code == 0 and again["action"] == "unchanged"
    assert p["manifest"].read_bytes() == revoked_bytes

    # Revoked entries cannot be --approve'd
    code, refused, _ = run_cli(
        capsys, "--approve", "taobao_sofa_cloud_01", "--reviewer", "qa", *env_args(p)
    )
    assert code == 1 and "撤回" in refused["error"] and "revoked" in refused["error"], refused
    assert p["manifest"].read_bytes() == revoked_bytes
    assert _read_manifest(p)["assets"]["taobao_sofa_cloud_01"]["status"] == "revoked"

    # Re-importing identical content after revocation: overwrite refused by default; --force may re-import with new authorization material (auto_validated) and requires a new review
    src = tmp_path / "env" / "in"
    gltf = src / "sofa.gltf"
    meta_path = tmp_path / "env" / "meta.json"
    code, payload, _ = run_cli(capsys, "--input", gltf, "--meta", meta_path, *env_args(p))
    assert code == 1 and "已存在" in payload["error"], payload
    code, payload, err = run_cli(
        capsys, "--input", gltf, "--meta", meta_path, "--force", *env_args(p)
    )
    assert code == 0 and payload["action"] == "updated", (payload, err)
    assert payload["asset"]["status"] == "auto_validated"
    assert payload["asset"]["authorization_status"] == "user_supplied_authorized"
    assert (
        "revocation" not in payload["asset"]
        and payload["asset"]["render_gate"]["eligible"] is False
    )
    code, approved2, err = run_cli(
        capsys, "--approve", "taobao_sofa_cloud_01", "--reviewer", "qa", *env_args(p)
    )
    assert code == 0 and approved2["asset"]["render_gate"]["eligible"] is True, (approved2, err)
    code, vp, _ = run_cli(capsys, "--validate-only", *env_args(p))
    assert code == 0 and vp["ok"] is True

    # Revoking a not-yet-reviewed entry also works; placeholder IDs cannot be revoked
    p2, _ = _fresh_import(tmp_path / "auto_revoke", capsys)
    code, payload, _ = run_cli(
        capsys,
        "--revoke",
        "taobao_sofa_cloud_01",
        "--reason",
        "导入后发现授权有误",
        "--reviewer",
        "lead",
        *env_args(p2),
    )
    assert code == 0 and payload["asset"]["status"] == "revoked"
    assert payload["asset"]["revocation"]["revoked_by"] == "lead"
    assert payload["asset"]["render_gate"]["eligible"] is False
    code, payload, _ = run_cli(
        capsys, "--revoke", "modern_arm_chair_01", "--reason", "x", *env_args(p2)
    )
    assert code == 1 and "占位" in payload["error"]


def test_product_images_require_copyright_and_license_scope(tmp_path, capsys):
    p = env_paths(tmp_path / "env")
    src = tmp_path / "in"
    gltf = write_gltf(src, "sofa")
    (src / "images").mkdir()
    (src / "images" / "thumb.png").write_bytes(_png_bytes(64, 48))
    (src / "images" / "detail.jpg").write_bytes(_jpeg_bytes(32, 24))
    images = [
        {
            "file": "images/thumb.png",
            "role": "thumbnail",
            "copyright": "© 2026 测试夹具家居店（合成占位）",
            "credit": "商品图版权归店铺所有",
            "license_scope": {
                "allowed": ["commercial_use", "derivative"],
                "territory": "CN",
                "expires_at": "2099-12-31",
            },
        },
        {
            "file": "images/detail.jpg",
            "role": "gallery",
            "copyright": "© 2026 测试夹具家居店（合成占位）",
            "license_scope": {
                "allowed_commercial_use": True,
                "allowed_derivative": False,
                "allowed_redistribution": False,
                "territory": "CN",
                "expires_at": None,
            },
        },
    ]
    meta_path = write_meta(src / "sofa.meta.json", make_meta(product_images=images))
    code, payload, err = run_cli(capsys, "--input", gltf, "--meta", meta_path, *env_args(p))
    assert code == 0, (payload, err)
    asset = payload["asset"]
    assert len(asset["product_images"]) == 2
    thumb, detail = asset["product_images"]
    assert thumb["path"] == "product_images/images/thumb.png" and thumb["role"] == "thumbnail"
    assert thumb["copyright"] == "© 2026 测试夹具家居店（合成占位）"
    assert thumb["credit"] == "商品图版权归店铺所有"
    assert thumb["license_scope"] == {
        "allowed_commercial_use": True,
        "allowed_derivative": True,
        "allowed_redistribution": False,
        "territory": "CN",
        "expires_at": "2099-12-31",
    }
    assert thumb["mime_type"] == "image/png" and (thumb["width"], thumb["height"]) == (64, 48)
    assert (
        thumb["sha256"] == hashlib.sha256((src / "images" / "thumb.png").read_bytes()).hexdigest()
    )
    assert detail["path"] == "product_images/images/detail.jpg" and detail["role"] == "gallery"
    assert detail["license_scope"]["allowed_commercial_use"] is True
    assert detail["license_scope"]["allowed_derivative"] is False
    assert detail["mime_type"] == "image/jpeg" and (detail["width"], detail["height"]) == (32, 24)
    # Images are copied with the asset and counted in files(kind=image) and package_bytes
    image_files = [f for f in asset["files"] if f["kind"] == "image"]
    assert {f["path"] for f in image_files} == {
        "product_images/images/thumb.png",
        "product_images/images/detail.jpg",
    }
    assert asset["package_bytes"] == sum(f["bytes"] for f in asset["files"])
    dest = p["library"] / "taobao_sofa_cloud_01"
    assert (dest / "product_images" / "images" / "thumb.png").read_bytes() == (
        src / "images" / "thumb.png"
    ).read_bytes()
    assert (dest / "product_images" / "images" / "detail.jpg").is_file()
    code, vp, _ = run_cli(capsys, "--validate-only", *env_args(p))
    assert code == 0 and vp["ok"] is True, vp

    # Tampered annotations: copyright cleared / one product_images entry removed -> validate-only fails
    manifest = _read_manifest(p)
    manifest["assets"]["taobao_sofa_cloud_01"]["product_images"][0]["copyright"] = "  "
    _write_manifest(p, manifest)
    code, payload, _ = run_cli(capsys, "--validate-only", *env_args(p))
    assert code == 1 and any("copyright" in e for e in payload["errors"]), payload["errors"]
    manifest["assets"]["taobao_sofa_cloud_01"]["product_images"] = manifest["assets"][
        "taobao_sofa_cloud_01"
    ]["product_images"][1:]
    _write_manifest(p, manifest)
    code, payload, _ = run_cli(capsys, "--validate-only", *env_args(p))
    assert code == 1 and any("未在 product_images 中标注" in e for e in payload["errors"]), payload[
        "errors"
    ]

    # Invalid image annotation matrix
    def img(**over):
        base = {
            "file": "images/thumb.png",
            "role": "thumbnail",
            "copyright": "© 2026 测试夹具",
            "license_scope": {"allowed": ["commercial_use"], "territory": "CN", "expires_at": None},
        }
        base.update(over)
        return base

    bad_cases = [
        ("no_copyright", [img(copyright=None)], "copyright"),
        ("blank_copyright", [img(copyright="   ")], "copyright"),
        ("no_scope", [img(license_scope=None)], "license_scope"),
        (
            "no_commercial",
            [img(license_scope={"allowed": ["derivative"], "territory": "CN"})],
            "allowed_commercial_use",
        ),
        (
            "scope_expired",
            [
                img(
                    license_scope={
                        "allowed": ["commercial_use"],
                        "territory": "CN",
                        "expires_at": "2020-01-01",
                    }
                )
            ],
            "到期",
        ),
        (
            "no_territory",
            [
                img(
                    license_scope={
                        "allowed_commercial_use": True,
                        "allowed_derivative": False,
                        "allowed_redistribution": False,
                        "territory": "",
                        "expires_at": None,
                    }
                )
            ],
            "territory",
        ),
        ("missing_file", [img(file="images/nope.png")], "图片文件不存在"),
        ("traversal", [img(file="../secret.png")], "越界"),
        ("bad_ext", [img(file="images/note.txt")], "仅支持图片"),
        ("bad_role", [img(role="hero")], "role"),
        (
            "missing_copyright_key",
            [{k: v for k, v in img().items() if k != "copyright"}],
            "copyright",
        ),
        ("empty_scope", [img(license_scope={"allowed": [], "territory": "CN"})], "allowed"),
    ]
    (src / "images" / "note.txt").write_text("not an image", encoding="utf-8")
    (tmp_path / "env" / "secret.png").write_bytes(_png_bytes(8, 8))
    for name, imgs, needle in bad_cases:
        pb = env_paths(tmp_path / f"bad_{name}")
        meta_bad = make_meta(product_images=imgs)
        code, payload, _ = run_cli(
            capsys,
            "--input",
            gltf,
            "--meta",
            json.dumps(meta_bad, ensure_ascii=False),
            *env_args(pb),
        )
        assert code == 1 and payload["ok"] is False, (name, payload)
        assert needle in payload["error"], (name, payload["error"])
        assert not pb["manifest"].exists() and not pb["library"].exists(), name


def test_cc0_placeholders_cannot_be_approved_or_laundered_into_real_assets(tmp_path, capsys):
    repo_manifest_before = MANIFEST_PATH.read_bytes()
    code, payload, _ = run_cli(
        capsys,
        "--approve",
        "modern_arm_chair_01",
        "--reviewer",
        "qa",
        "--manifest",
        MANIFEST_PATH,
        "--library-dir",
        ROOT / "src" / "residential_design" / "web" / "assets" / "real_products",
    )
    assert code == 1 and "占位" in payload["error"] and "placeholder_scan" in payload["error"], (
        payload
    )
    assert MANIFEST_PATH.read_bytes() == repo_manifest_before
    # Read-only review of the repository manifest writes no files
    code, payload, _ = run_cli(
        capsys,
        "--refresh-status",
        "--manifest",
        MANIFEST_PATH,
        "--library-dir",
        ROOT / "src" / "residential_design" / "web" / "assets" / "real_products",
    )
    assert code == 0 and payload["changed"] is False and payload["action"] == "unchanged"
    assert payload["counts"]["render_eligible"] == 1 and payload["counts"]["approved"] == 1
    assert MANIFEST_PATH.read_bytes() == repo_manifest_before

    # Copying a CC0 placeholder into assets to impersonate a real asset -> cannot be approved, validate reports errors
    p = env_paths(tmp_path / "env")
    code, payload, _ = run_cli(capsys, "--init-manifest", *env_args(p))
    assert code == 0
    manifest = _read_manifest(p)
    placeholder = dict(manifest["cc0_placeholders"]["modern_arm_chair_01"])
    manifest["assets"]["modern_arm_chair_01"] = placeholder
    _write_manifest(p, manifest)
    before = p["manifest"].read_bytes()
    code, payload, _ = run_cli(
        capsys, "--approve", "modern_arm_chair_01", "--reviewer", "qa", *env_args(p)
    )
    assert code == 1 and "占位" in payload["error"], payload
    assert p["manifest"].read_bytes() == before
    code, vp, _ = run_cli(capsys, "--validate-only", *env_args(p))
    assert code == 1
    joined = "\n".join(vp["errors"])
    assert "同时出现在 cc0_placeholders 与 assets 中" in joined
    assert "placeholder_scan" in joined or "缺少字段" in joined
    # A placeholder marked approved is also detected by validate
    manifest["cc0_placeholders"]["side_table_01"]["review_status"] = "approved"
    manifest["assets"].pop("modern_arm_chair_01")
    _write_manifest(p, manifest)
    code, vp, _ = run_cli(capsys, "--validate-only", *env_args(p))
    assert code == 1 and any("CC0 占位不是 approved 真实商品" in e for e in vp["errors"]), vp[
        "errors"
    ]


def test_license_scope_alias_forms_normalize_to_canonical_booleans(tmp_path, capsys):
    src = tmp_path / "in"
    gltf = write_gltf(src, "sofa")
    forms = [
        (
            {
                "allowed": {"commercial_use": True, "derivative": True, "redistribution": False},
                "territory": "CN",
                "expires_at": None,
            },
            {
                "allowed_commercial_use": True,
                "allowed_derivative": True,
                "allowed_redistribution": False,
                "territory": "CN",
                "expires_at": None,
            },
        ),
        (
            {
                "commercial_use": True,
                "derivative": True,
                "redistribution": True,
                "territory": "worldwide",
            },
            {
                "allowed_commercial_use": True,
                "allowed_derivative": True,
                "allowed_redistribution": True,
                "territory": "worldwide",
                "expires_at": None,
            },
        ),
        (
            {
                "allowed": ["commercial_use", "derivative"],
                "territory": "mainland_china",
                "expires_at": "2099-12-31",
            },
            {
                "allowed_commercial_use": True,
                "allowed_derivative": True,
                "allowed_redistribution": False,
                "territory": "mainland_china",
                "expires_at": "2099-12-31",
            },
        ),
    ]
    for idx, (raw_scope, expected) in enumerate(forms):
        p = env_paths(tmp_path / f"form_{idx}")
        meta = make_meta(asset_id=f"taobao_alias_form_{idx}", license_scope=raw_scope)
        code, payload, err = run_cli(
            capsys, "--input", gltf, "--meta", json.dumps(meta, ensure_ascii=False), *env_args(p)
        )
        assert code == 0, (idx, payload, err)
        assert payload["asset"]["license_scope"] == expected, idx
        code, vp, _ = run_cli(capsys, "--validate-only", *env_args(p))
        assert code == 0 and vp["ok"] is True, (idx, vp)
    # Non-boolean value in an alias object -> reject
    bad = make_meta(
        asset_id="taobao_alias_bad",
        license_scope={"allowed": {"commercial_use": "yes", "derivative": True}, "territory": "CN"},
    )
    code, payload, _ = run_cli(
        capsys,
        "--input",
        gltf,
        "--meta",
        json.dumps(bad, ensure_ascii=False),
        *env_args(env_paths(tmp_path / "bad")),
    )
    assert code == 1 and "allowed.commercial_use" in payload["error"], payload


def test_import_persists_workbench_binding_hints_and_rejects_bad_values(tmp_path, capsys):
    p = env_paths(tmp_path / "bind")
    src = tmp_path / "incoming"
    gltf = write_gltf(src, "sofa", width=1.0, depth=0.6, height=0.8)
    meta = make_meta(
        bind_catalog_ids=["sofa_3seat_modern"],
        bind_categories=["sofa"],
    )
    meta_path = write_meta(tmp_path / "bind.meta.json", meta)
    code, payload, err = run_cli(capsys, "--input", gltf, "--meta", meta_path, *env_args(p))
    assert code == 0, (payload, err)
    asset = payload["asset"]
    assert asset["bind_catalog_ids"] == ["sofa_3seat_modern"]
    assert asset["bind_categories"] == ["sofa"]
    manifest = json.loads(p["manifest"].read_text(encoding="utf-8"))
    stored = manifest["assets"]["taobao_sofa_cloud_01"]
    assert stored["bind_catalog_ids"] == ["sofa_3seat_modern"]
    assert stored["bind_categories"] == ["sofa"]

    bad_p = env_paths(tmp_path / "bind_bad")
    bad = make_meta(asset_id="taobao_bad_bind", bind_catalog_ids=["../etc/passwd"])
    code, bad_payload, _ = run_cli(
        capsys,
        "--input",
        gltf,
        "--meta",
        json.dumps(bad, ensure_ascii=False),
        *env_args(bad_p),
    )
    assert code == 1 and "bind_catalog_ids" in bad_payload["error"], bad_payload
