#!/usr/bin/env python3
r"""Real product asset importer for Residential Design v0.4.0.

Validates and registers real product models that users provide and confirm they
have the right to use (Taobao/Tmall merchant GLBs, user-captured photogrammetry /
3D scans, CC0 open scans, etc.) into ``real_product_library.json``. This tool
**never accesses the network, never visits Taobao/Tmall and never downloads any
product material**; all technical fields (triangles, bounding box, textures,
SHA-256) are measured locally from the model files.

Usage (from the repository root)::

    .venv\Scripts\python.exe scripts/import_real_asset.py --init-manifest
    .venv\Scripts\python.exe scripts/import_real_asset.py --input sofa.glb --meta sofa.meta.json
    .venv\Scripts\python.exe scripts/import_real_asset.py --input sofa.glb --meta sofa.meta.json --dry-run
    .venv\Scripts\python.exe scripts/import_real_asset.py --auto --input incoming_dir
    .venv\Scripts\python.exe scripts/import_real_asset.py --validate-only
    .venv\Scripts\python.exe scripts/import_real_asset.py --approve taobao_sofa_cloud_01 --reviewer "Design Lead"

Dependencies: standard library only; Pillow is optional (used to read texture pixel
dimensions; when missing, texture_resolution may be null).
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import math
import os
import re
import shutil
import struct
import sys
import tempfile
import unicodedata
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import unquote, urlsplit

try:  # Pillow is an existing project dependency; without it the importer still works, but cannot read texture pixel dimensions.
    from PIL import Image
except Exception:  # pragma: no cover - optional dependency
    Image = None

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "src" / "residential_design" / "data"
WEB_DIR = ROOT / "src" / "residential_design" / "web"
DEFAULT_MANIFEST = DATA_DIR / "real_product_library.json"
DEFAULT_LIBRARY_DIR = WEB_DIR / "assets" / "real_products"
MODEL_LIBRARY = DATA_DIR / "model_library.json"

IMPORTER_VERSION = "0.4.0"
MANIFEST_SCHEMA = "residential-design.real-product-library/1"
ASSET_SCHEMA = "residential-design.real-product-asset/1"

SOURCE_TYPES = (
    "taobao_real_product",
    "measured_scan",
    "photogrammetry",
    "cc0_scan",
    "cc_by_model",
    "procedural",
)
AUTH_STATUSES = (
    "user_supplied_authorized",
    "pending",
    "unknown",
    "cc0",
    "cc_by",
    "revoked",
)
CONVERSION_METHODS = ("vendor_glb", "photogrammetry", "3d_scan", "manual_model")
PIVOT_MODES = ("bottom_center", "center", "authored")
REVIEW_STATUSES = ("auto_validated", "pending", "approved", "expired", "revoked")
MODEL_EXTENSIONS = (".glb", ".gltf")

# License scope (license_scope): canonical fields are three boolean flags + territory + expires_at (null means perpetual).
LICENSE_SCOPE_FLAGS = ("allowed_commercial_use", "allowed_derivative", "allowed_redistribution")
LICENSE_SCOPE_ALIASES = {
    "commercial_use": "allowed_commercial_use",
    "derivative": "allowed_derivative",
    "redistribution": "allowed_redistribution",
}
# Rendering/scaling/compositing in the workbench requires at least commercial use + derivative use; redistribution is only needed when shipping the model with the product.
RENDER_REQUIRED_FLAGS = ("allowed_commercial_use", "allowed_derivative")
CC0_REQUIRED_FLAGS = ("allowed_commercial_use", "allowed_derivative", "allowed_redistribution")
CC_BY_REQUIRED_FLAGS = CC0_REQUIRED_FLAGS
IMAGE_REQUIRED_FLAGS = ("allowed_commercial_use",)
PRODUCT_IMAGE_ROLES = ("thumbnail", "gallery", "reference")
PRODUCT_IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".webp", ".avif")

AXIS_ALIASES = {
    "X": "+X",
    "+X": "+X",
    "-X": "-X",
    "Y": "+Y",
    "+Y": "+Y",
    "-Y": "-Y",
    "Z": "+Z",
    "+Z": "+Z",
    "-Z": "-Z",
}
PLATFORM_ALIASES = {
    "taobao": "taobao",
    "淘宝": "taobao",
    "淘宝网": "taobao",
    "tmall": "tmall",
    "天猫": "tmall",
    "天猫商城": "tmall",
}
FRONT_ROTATION_DEG = {"-Z": 0, "+Z": 180, "+X": 90, "-X": -90}

UNSUPPORTED_REQUIRED_EXTENSIONS = {
    "KHR_draco_mesh_compression": "Draco 压缩（workbench 未内置 DRACOLoader）",
    "EXT_meshopt_compression": "Meshopt 压缩（workbench 未内置 MeshoptDecoder）",
    "KHR_texture_basisu": "KTX2/Basis 贴图（workbench 未内置 KTX2Loader）",
}

# Default intake limits (written to manifest.limits as the policy baseline; the CLI may only tighten or temporarily override them for one validation).
DEFAULT_LIMITS = {
    "max_model_bytes": 64 * 1024 * 1024,
    "max_package_bytes": 128 * 1024 * 1024,
    "max_texture_bytes": 24 * 1024 * 1024,
    "max_images": 32,
    "max_triangles": 500_000,
    "warn_triangles": 150_000,
    "min_axis_mm": 1.0,
    "max_axis_mm": 6000.0,
    "pivot_ground_tolerance_mm": 25.0,
    "pivot_center_tolerance_mm": 50.0,
    "dimension_tolerance_ratio": 0.15,
    "dimension_tolerance_mm": 50.0,
}

REQUIRED_ENTRY_FIELDS = (
    "schema",
    "asset_id",
    "source_type",
    "is_taobao",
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
    "product_images",
    "capture_date",
    "conversion_method",
    "unit",
    "up_axis",
    "front_axis",
    "dimensions_mm",
    "measured_dimensions_mm",
    "pivot",
    "pivot_check",
    "bbox",
    "lod_levels",
    "triangle_count",
    "texture_resolution",
    "material_slots",
    "license",
    "notes",
    "status",
    "review_status",
    "render_gate",
    "format",
    "entry",
    "web_url",
    "source_filename",
    "sha256",
    "bytes",
    "package_sha256",
    "package_bytes",
    "files",
    "textures",
    "workbench_hint",
)

GLB_MAGIC = b"glTF"
GLB_CHUNK_JSON = 0x4E4F534A
GLB_CHUNK_BIN = 0x004E4942
COMPONENT_FORMATS = {
    5120: ("b", 1),
    5121: ("B", 1),
    5122: ("h", 2),
    5123: ("H", 2),
    5125: ("I", 4),
    5126: ("f", 4),
}

VOLATILE_ENTRY_KEYS = (
    "imported_at",
    "warnings",
    "status",
    "review_status",
    "reviewed_by",
    "reviewed_at",
    "render_gate",
    "pending_reason",
    "status_reason",
    "revocation",
)


class AssetError(ValueError):
    """Validation/intake failed; message is a user-facing explanation."""


# ---------------------------------------------------------------------------
# Basic utilities
# ---------------------------------------------------------------------------
def _now_iso() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _slugify(text: str) -> str:
    normalized = unicodedata.normalize("NFKD", text)
    ascii_only = normalized.encode("ascii", "ignore").decode("ascii").lower()
    slug = re.sub(r"[^a-z0-9]+", "_", ascii_only).strip("_")
    if not slug:
        slug = "asset_" + hashlib.sha1(text.encode("utf-8")).hexdigest()[:8]
    if not slug[0].isalpha():
        slug = "a_" + slug
    return slug[:48].rstrip("_")


def _read_json(path: Path, what: str):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        raise AssetError(f"{what}不存在：{path}") from None
    except (OSError, UnicodeDecodeError) as exc:
        raise AssetError(f"{what}无法读取或不是 UTF-8：{path}（{exc}）") from exc
    except json.JSONDecodeError as exc:
        raise AssetError(
            f"{what}不是合法 JSON：{path}（{exc.msg}，行 {exc.lineno} 列 {exc.colno}）"
        ) from exc


def _is_safe_rel(rel: object) -> bool:
    if (
        not isinstance(rel, str)
        or not rel
        or rel.startswith("/")
        or "\\" in rel
        or re.match(r"^[A-Za-z]:", rel)
    ):
        return False
    return all(part not in ("", ".", "..") for part in rel.split("/"))


def _package_digest(files: list[dict]) -> str:
    """Deterministic digest over (relative path, SHA-256) of every file in the package."""
    digest = hashlib.sha256()
    for rec in sorted(files, key=lambda r: str(r.get("path", ""))):
        digest.update(f"{rec.get('path')}\0{rec.get('sha256')}\n".encode())
    return digest.hexdigest()


# ---------------------------------------------------------------------------
# glTF / GLB parsing
# ---------------------------------------------------------------------------
def _parse_glb(data: bytes, name: str) -> tuple[dict, bytes | None]:
    if len(data) < 12:
        raise AssetError(f"GLB 文件过短（<12 字节）：{name}")
    magic, version, total = struct.unpack_from("<4sII", data, 0)
    if magic != GLB_MAGIC:
        raise AssetError(f"GLB 魔数错误（应为 'glTF'）：{name}")
    if version != 2:
        raise AssetError(f"仅支持 GLB 版本 2，实际为 {version}：{name}")
    if total != len(data):
        raise AssetError(f"GLB 头声明长度 {total} 与文件实际长度 {len(data)} 不一致：{name}")
    offset = 12
    index = 0
    doc = None
    bin_chunk = None
    while offset < total:
        if offset + 8 > total:
            raise AssetError(f"GLB 块头被截断：{name}")
        chunk_len, chunk_type = struct.unpack_from("<II", data, offset)
        offset += 8
        if offset + chunk_len > total:
            raise AssetError(f"GLB 块长度越界（声明 {chunk_len}，剩余 {total - offset}）：{name}")
        chunk = data[offset : offset + chunk_len]
        offset += chunk_len
        if index == 0:
            if chunk_type != GLB_CHUNK_JSON:
                raise AssetError(f"GLB 首个块必须是 JSON 块：{name}")
            try:
                doc = json.loads(chunk.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise AssetError(f"GLB JSON 块解析失败：{name}（{exc}）") from exc
        elif chunk_type == GLB_CHUNK_BIN and bin_chunk is None:
            bin_chunk = chunk
        index += 1
    if doc is None or not isinstance(doc, dict):
        raise AssetError(f"GLB 缺少合法 JSON 块：{name}")
    return doc, bin_chunk


def load_gltf_document(path: Path, max_model_bytes: int) -> tuple[dict, bytes | None]:
    try:
        size = path.stat().st_size
    except OSError as exc:
        raise AssetError(f"无法读取模型文件：{path}（{exc}）") from exc
    if not path.is_file():
        raise AssetError(f"输入不是普通文件：{path}")
    if size == 0:
        raise AssetError(f"模型文件为空（0 字节）：{path.name}")
    if size > max_model_bytes:
        raise AssetError(f"模型文件超过大小上限：{size:,} B > {max_model_bytes:,} B（{path.name}）")
    data = path.read_bytes()
    if path.suffix.lower() == ".glb":
        doc, bin_chunk = _parse_glb(data, path.name)
    else:
        try:
            doc = json.loads(data.decode("utf-8-sig"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise AssetError(f"glTF JSON 解析失败：{path.name}（{exc}）") from exc
        bin_chunk = None
    if not isinstance(doc, dict):
        raise AssetError(f"glTF 根节点必须是 JSON 对象：{path.name}")
    asset = doc.get("asset")
    if not isinstance(asset, dict) or not str(asset.get("version", "")).startswith("2."):
        raise AssetError(f"仅支持 glTF 2.0（asset.version=2.x）：{path.name}")
    return doc, bin_chunk


def _decode_data_uri(uri: str, what: str) -> bytes:
    header, sep, payload = uri[5:].partition(",")
    if not sep:
        raise AssetError(f"{what} 的 data URI 缺少逗号分隔的负载")
    if ";base64" in header.lower():
        try:
            return base64.b64decode(payload, validate=False)
        except Exception as exc:  # binascii.Error / ValueError
            raise AssetError(f"{what} 的 data URI base64 解码失败：{exc}") from exc
    return unquote(payload).encode("latin-1")


def _resolve_uri(uri: object, base_dir: Path, rel_root: Path, what: str) -> tuple[Path, str]:
    if not isinstance(uri, str) or not uri:
        raise AssetError(f"{what} 的 uri 为空")
    decoded = unquote(uri).replace("\\", "/")
    if re.match(r"^[A-Za-z][A-Za-z0-9+.-]*:", decoded) or decoded.startswith("/"):
        raise AssetError(
            f"{what} 使用了不支持的绝对或远程 URI（仅允许随模型本地提供的相对路径，禁止运行时下载）：{uri}"
        )
    parts = [part for part in decoded.split("/") if part not in ("", ".")]
    if not parts or any(part == ".." for part in parts):
        raise AssetError(f"{what} 的 URI 含越界路径：{uri}")
    base_resolved = base_dir.resolve()
    target = base_dir.joinpath(*parts).resolve()
    try:
        target.relative_to(base_resolved)
    except ValueError:
        raise AssetError(f"{what} 的 URI 越出模型目录：{uri}") from None
    if not target.is_file():
        raise AssetError(f"{what} 引用的本地文件不存在：{decoded}")
    try:
        rel = target.relative_to(rel_root.resolve()).as_posix()
    except ValueError:
        raise AssetError(f"{what} 引用的文件不在允许的资产根目录内：{uri}") from None
    return target, rel


def _load_buffers(
    doc: dict,
    base_dir: Path,
    rel_root: Path,
    bin_chunk: bytes | None,
    limits: dict,
    external: list[dict],
) -> list[memoryview]:
    buffers = doc.get("buffers") or []
    if not isinstance(buffers, list):
        raise AssetError("glTF 的 buffers 必须为数组")
    loaded: list[memoryview] = []
    for i, buf in enumerate(buffers):
        if not isinstance(buf, dict):
            raise AssetError(f"buffers[{i}] 不是对象")
        blen = buf.get("byteLength")
        if isinstance(blen, bool) or not isinstance(blen, int) or blen < 0:
            raise AssetError(f"buffers[{i}].byteLength 非法")
        uri = buf.get("uri")
        if uri is None:
            if i == 0 and bin_chunk is not None:
                raw: bytes | memoryview = bin_chunk
            else:
                raise AssetError(f"buffers[{i}] 缺少 uri，且没有对应的 GLB BIN 块")
        elif isinstance(uri, str) and uri.startswith("data:"):
            raw = _decode_data_uri(uri, f"buffers[{i}]")
        else:
            target, rel = _resolve_uri(uri, base_dir, rel_root, f"buffers[{i}]")
            fsize = target.stat().st_size
            if fsize > int(limits["max_package_bytes"]):
                raise AssetError(
                    f"外部缓冲 {rel} 过大：{fsize:,} B > {int(limits['max_package_bytes']):,} B"
                )
            raw = target.read_bytes()
            external.append(
                {
                    "abs": target,
                    "rel": rel,
                    "kind": "buffer",
                    "bytes": len(raw),
                    "sha256": _sha256_bytes(raw),
                }
            )
        if len(raw) < blen:
            raise AssetError(f"buffers[{i}] 实际字节数 {len(raw)} 小于声明 byteLength {blen}")
        loaded.append(memoryview(raw)[:blen])
    return loaded


def _read_position_bounds(
    doc: dict, buffers: list[memoryview], accessor_index: object
) -> tuple[tuple[float, float, float], tuple[float, float, float], int] | None:
    """Read the FLOAT VEC3 POSITION buffer directly to compute the bounding box; return None if not directly readable (fallback to accessor.min/max)."""
    if isinstance(accessor_index, bool) or not isinstance(accessor_index, int):
        return None
    accessors = doc.get("accessors") or []
    if not 0 <= accessor_index < len(accessors):
        return None
    acc = accessors[accessor_index]
    if not isinstance(acc, dict) or acc.get("type") != "VEC3" or acc.get("componentType") != 5126:
        return None
    if "sparse" in acc or "bufferView" not in acc:
        return None
    views = doc.get("bufferViews") or []
    bv_index = acc["bufferView"]
    if (
        isinstance(bv_index, bool)
        or not isinstance(bv_index, int)
        or not 0 <= bv_index < len(views)
    ):
        raise AssetError("POSITION accessor.bufferView 越界")
    view = views[bv_index]
    if not isinstance(view, dict):
        raise AssetError("bufferView 非法")
    buf_index = view.get("buffer", 0)
    if (
        isinstance(buf_index, bool)
        or not isinstance(buf_index, int)
        or not 0 <= buf_index < len(buffers)
    ):
        raise AssetError("bufferView.buffer 越界")
    buf = buffers[buf_index]
    view_offset = view.get("byteOffset", 0)
    view_len = view.get("byteLength", 0)
    if (
        any(isinstance(v, bool) or not isinstance(v, int) for v in (view_offset, view_len))
        or view_offset < 0
        or view_len < 0
    ):
        raise AssetError("bufferView.byteOffset/byteLength 非法")
    if view_offset + view_len > len(buf):
        raise AssetError("bufferView 超出 buffer 范围")
    count = acc.get("count")
    if isinstance(count, bool) or not isinstance(count, int) or count <= 0:
        return None
    stride = view.get("byteStride") or 12
    acc_offset = acc.get("byteOffset", 0)
    if (
        any(isinstance(v, bool) or not isinstance(v, int) for v in (stride, acc_offset))
        or stride < 12
        or acc_offset < 0
    ):
        raise AssetError("POSITION accessor/bufferView 的 byteStride/byteOffset 非法")
    start = view_offset + acc_offset
    if start + stride * (count - 1) + 12 > view_offset + view_len:
        raise AssetError("POSITION accessor 超出 bufferView 范围")
    unpack_from = struct.unpack_from
    mn = [math.inf, math.inf, math.inf]
    mx = [-math.inf, -math.inf, -math.inf]
    for k in range(count):
        x, y, z = unpack_from("<3f", buf, start + k * stride)
        if not (math.isfinite(x) and math.isfinite(y) and math.isfinite(z)):
            raise AssetError("POSITION 含 NaN/Inf，模型非法")
        if x < mn[0]:
            mn[0] = x
        if y < mn[1]:
            mn[1] = y
        if z < mn[2]:
            mn[2] = z
        if x > mx[0]:
            mx[0] = x
        if y > mx[1]:
            mx[1] = y
        if z > mx[2]:
            mx[2] = z
    return (mn[0], mn[1], mn[2]), (mx[0], mx[1], mx[2]), count


def _position_bounds(
    doc: dict, buffers: list[memoryview], accessor_index: object, where: str
) -> tuple[tuple[float, float, float], tuple[float, float, float], int]:
    accessors = doc.get("accessors") or []
    if (
        isinstance(accessor_index, bool)
        or not isinstance(accessor_index, int)
        or not 0 <= accessor_index < len(accessors)
    ):
        raise AssetError(f"{where} 的 POSITION accessor 索引越界：{accessor_index!r}")
    acc = accessors[accessor_index]
    if not isinstance(acc, dict):
        raise AssetError(f"{where} 的 POSITION accessor 非法")
    if acc.get("type") != "VEC3":
        raise AssetError(f"{where} 的 POSITION accessor 类型必须为 VEC3")
    count = acc.get("count")
    if isinstance(count, bool) or not isinstance(count, int) or count <= 0:
        raise AssetError(f"{where} 的 POSITION accessor.count 必须为正整数")
    direct = _read_position_bounds(doc, buffers, accessor_index)
    if direct is not None:
        return direct
    mn, mx = acc.get("min"), acc.get("max")
    ok = True
    for vec in (mn, mx):
        if (
            not isinstance(vec, list)
            or len(vec) != 3
            or any(
                isinstance(v, bool)
                or not isinstance(v, (int, float))
                or not math.isfinite(float(v))
                for v in vec
            )
        ):
            ok = False
    if not ok:
        raise AssetError(f"{where} 的 POSITION accessor 缺少合法 min/max，且无法直接读取浮点缓冲")
    if any(float(mn[k]) > float(mx[k]) for k in range(3)):
        raise AssetError(f"{where} 的 POSITION accessor min > max")
    return (
        (float(mn[0]), float(mn[1]), float(mn[2])),
        (float(mx[0]), float(mx[1]), float(mx[2])),
        count,
    )


def _identity() -> list[list[float]]:
    return [[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0], [0.0, 0.0, 1.0, 0.0], [0.0, 0.0, 0.0, 1.0]]


def _mat_mul(a: list[list[float]], b: list[list[float]]) -> list[list[float]]:
    return [[sum(a[r][k] * b[k][c] for k in range(4)) for c in range(4)] for r in range(4)]


def _local_matrix(node: dict) -> list[list[float]]:
    if "matrix" in node:
        m = node["matrix"]
        if (
            not isinstance(m, list)
            or len(m) != 16
            or any(isinstance(v, bool) or not isinstance(v, (int, float)) for v in m)
        ):
            raise AssetError("node.matrix 必须为 16 个数字")
        if not all(math.isfinite(float(v)) for v in m):
            raise AssetError("node.matrix 含非有限值")
        return [[float(m[c * 4 + r]) for c in range(4)] for r in range(4)]
    try:
        translation = node.get("translation") or [0.0, 0.0, 0.0]
        rotation = node.get("rotation") or [0.0, 0.0, 0.0, 1.0]
        scale = node.get("scale") or [1.0, 1.0, 1.0]
        if len(translation) != 3 or len(rotation) != 4 or len(scale) != 3:
            raise ValueError
        tx, ty, tz = (float(v) for v in translation)
        qx, qy, qz, qw = (float(v) for v in rotation)
        sx, sy, sz = (float(v) for v in scale)
    except (TypeError, ValueError):
        raise AssetError("node 的 TRS 分量非法") from None
    if not all(math.isfinite(v) for v in (tx, ty, tz, qx, qy, qz, qw, sx, sy, sz)):
        raise AssetError("node 的 TRS 含非有限值")
    norm = math.sqrt(qx * qx + qy * qy + qz * qz + qw * qw)
    if norm < 1e-12:
        raise AssetError("node.rotation 四元数长度为 0")
    qx, qy, qz, qw = qx / norm, qy / norm, qz / norm, qw / norm
    xx, yy, zz = qx * qx, qy * qy, qz * qz
    xy, xz, yz = qx * qy, qx * qz, qy * qz
    wx, wy, wz = qw * qx, qw * qy, qw * qz
    r = [
        [1 - 2 * (yy + zz), 2 * (xy - wz), 2 * (xz + wy)],
        [2 * (xy + wz), 1 - 2 * (xx + zz), 2 * (yz - wx)],
        [2 * (xz - wy), 2 * (yz + wx), 1 - 2 * (xx + yy)],
    ]
    return [
        [r[0][0] * sx, r[0][1] * sy, r[0][2] * sz, tx],
        [r[1][0] * sx, r[1][1] * sy, r[1][2] * sz, ty],
        [r[2][0] * sx, r[2][1] * sy, r[2][2] * sz, tz],
        [0.0, 0.0, 0.0, 1.0],
    ]


def _transform_point(
    m: list[list[float]], p: tuple[float, float, float]
) -> tuple[float, float, float]:
    x, y, z = p
    return (
        m[0][0] * x + m[0][1] * y + m[0][2] * z + m[0][3],
        m[1][0] * x + m[1][1] * y + m[1][2] * z + m[1][3],
        m[2][0] * x + m[2][1] * y + m[2][2] * z + m[2][3],
    )


def _analyze_geometry(doc: dict, buffers: list[memoryview], name: str) -> dict:
    accessors = doc.get("accessors") or []
    meshes = doc.get("meshes") or []
    if not isinstance(accessors, list) or not isinstance(meshes, list):
        raise AssetError(f"glTF 的 accessors/meshes 必须为数组：{name}")
    if not meshes:
        raise AssetError(f"模型不含任何网格（meshes 为空）：{name}")
    per_mesh_tris: list[int] = []
    per_mesh_bounds: list[tuple[tuple[float, float, float], tuple[float, float, float]] | None] = []
    primitive_count = 0
    non_triangle_primitives = 0
    for mi, mesh in enumerate(meshes):
        if not isinstance(mesh, dict):
            raise AssetError(f"meshes[{mi}] 非法")
        prims = mesh.get("primitives") or []
        if not isinstance(prims, list):
            raise AssetError(f"meshes[{mi}].primitives 必须为数组")
        tris = 0
        mn = [math.inf, math.inf, math.inf]
        mx = [-math.inf, -math.inf, -math.inf]
        has_bounds = False
        for pi, prim in enumerate(prims):
            where = f"meshes[{mi}].primitives[{pi}]"
            if not isinstance(prim, dict):
                raise AssetError(f"{where} 非法")
            primitive_count += 1
            attrs = prim.get("attributes") or {}
            if not isinstance(attrs, dict):
                raise AssetError(f"{where}.attributes 非法")
            mode = prim.get("mode", 4)
            if (
                isinstance(mode, bool)
                or not isinstance(mode, int)
                or mode not in (0, 1, 2, 3, 4, 5, 6)
            ):
                raise AssetError(f"{where}.mode 非法：{mode!r}")
            if "POSITION" not in attrs:
                raise AssetError(f"{where} 缺少 POSITION 属性")
            pmin, pmax, pcount = _position_bounds(doc, buffers, attrs["POSITION"], where)
            for k in range(3):
                mn[k] = min(mn[k], pmin[k])
                mx[k] = max(mx[k], pmax[k])
            has_bounds = True
            if "indices" in prim:
                idx = prim["indices"]
                if (
                    isinstance(idx, bool)
                    or not isinstance(idx, int)
                    or not 0 <= idx < len(accessors)
                ):
                    raise AssetError(f"{where} 的 indices accessor 越界：{idx!r}")
                iacc = accessors[idx]
                if not isinstance(iacc, dict) or iacc.get("type") != "SCALAR":
                    raise AssetError(f"{where} 的索引 accessor 必须为 SCALAR")
                if iacc.get("componentType") not in (5121, 5123, 5125):
                    raise AssetError(
                        f"{where} 的索引 accessor.componentType 非法：{iacc.get('componentType')!r}"
                    )
                count = iacc.get("count", 0)
                if isinstance(count, bool) or not isinstance(count, int) or count < 0:
                    raise AssetError(f"{where} 的索引 accessor.count 非法")
            else:
                count = pcount
            if mode == 4:
                if count % 3 != 0:
                    raise AssetError(f"{where} 的 TRIANGLES 索引数量 {count} 不是 3 的倍数")
                tris += count // 3
            elif mode in (5, 6):
                tris += max(count - 2, 0)
            else:
                non_triangle_primitives += 1
        per_mesh_tris.append(tris)
        per_mesh_bounds.append(
            ((mn[0], mn[1], mn[2]), (mx[0], mx[1], mx[2])) if has_bounds else None
        )

    nodes = doc.get("nodes") or []
    scenes = doc.get("scenes") or []
    if not isinstance(nodes, list) or not isinstance(scenes, list) or not scenes:
        raise AssetError(f"模型缺少场景（scenes 为空）：{name}")
    scene_index = doc.get("scene", 0)
    if (
        isinstance(scene_index, bool)
        or not isinstance(scene_index, int)
        or not 0 <= scene_index < len(scenes)
    ):
        raise AssetError(f"默认 scene 索引越界：{scene_index!r}")
    scene = scenes[scene_index]
    if not isinstance(scene, dict):
        raise AssetError("默认 scene 非法")
    roots = scene.get("nodes") or []
    if not isinstance(roots, list) or not roots:
        raise AssetError(f"默认场景为空（没有根节点）：{name}")

    world_min = [math.inf, math.inf, math.inf]
    world_max = [-math.inf, -math.inf, -math.inf]
    triangles = 0
    instances = 0
    nodes_visited = 0
    used_meshes: set[int] = set()
    max_visits = 100_000
    stack: list[tuple[object, list[list[float]], frozenset[int]]] = [
        (root, _identity(), frozenset()) for root in roots
    ]
    while stack:
        node_index, parent_world, ancestors = stack.pop()
        if (
            isinstance(node_index, bool)
            or not isinstance(node_index, int)
            or not 0 <= node_index < len(nodes)
        ):
            raise AssetError(f"node 索引越界：{node_index!r}")
        if node_index in ancestors:
            raise AssetError("节点层级存在环（node children 循环引用）")
        nodes_visited += 1
        if nodes_visited > max_visits:
            raise AssetError("场景节点实例超过 100000，疑似实例化炸弹，拒绝入库")
        node = nodes[node_index]
        if not isinstance(node, dict):
            raise AssetError(f"nodes[{node_index}] 非法")
        world = _mat_mul(parent_world, _local_matrix(node))
        if "mesh" in node:
            mi = node["mesh"]
            if isinstance(mi, bool) or not isinstance(mi, int) or not 0 <= mi < len(meshes):
                raise AssetError(f"nodes[{node_index}].mesh 索引越界：{mi!r}")
            instances += 1
            triangles += per_mesh_tris[mi]
            used_meshes.add(mi)
            bounds = per_mesh_bounds[mi]
            if bounds is not None:
                bmin, bmax = bounds
                for cx in (bmin[0], bmax[0]):
                    for cy in (bmin[1], bmax[1]):
                        for cz in (bmin[2], bmax[2]):
                            px, py, pz = _transform_point(world, (cx, cy, cz))
                            if not (math.isfinite(px) and math.isfinite(py) and math.isfinite(pz)):
                                raise AssetError("节点变换产生了非有限坐标")
                            if px < world_min[0]:
                                world_min[0] = px
                            if py < world_min[1]:
                                world_min[1] = py
                            if pz < world_min[2]:
                                world_min[2] = pz
                            if px > world_max[0]:
                                world_max[0] = px
                            if py > world_max[1]:
                                world_max[1] = py
                            if pz > world_max[2]:
                                world_max[2] = pz
        children = node.get("children") or []
        if not isinstance(children, list):
            raise AssetError(f"nodes[{node_index}].children 必须为数组")
        for child in children:
            stack.append((child, world, ancestors | {node_index}))
    if instances == 0 or not math.isfinite(world_min[0]):
        raise AssetError(f"默认场景未引用任何带几何的网格：{name}")
    if triangles <= 0:
        raise AssetError(f"模型不含三角面（0 triangles）：{name}")
    size = [world_max[k] - world_min[k] for k in range(3)]
    return {
        "triangles": triangles,
        "unique_mesh_triangles": sum(per_mesh_tris),
        "mesh_count": len(meshes),
        "used_meshes": len(used_meshes),
        "node_instances": instances,
        "primitive_count": primitive_count,
        "non_triangle_primitives": non_triangle_primitives,
        "bbox_min": world_min,
        "bbox_max": world_max,
        "bbox_size": size,
    }


def _guess_mime(suffix: str) -> str:
    return {
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".webp": "image/webp",
        ".avif": "image/avif",
        ".ktx2": "image/ktx2",
    }.get(suffix.lower(), "application/octet-stream")


def _sniff_mime(data: bytes) -> str | None:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8"):
        return "image/jpeg"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def _collect_material_texture_refs(
    obj: object,
    mname: str,
    texture_count: int,
    usage: dict[int, list[str]],
    tex_refs: dict[str, int],
) -> None:
    """Recursively collect all *Texture.index references in materials (including extension slots such as sheen/specular/clearcoat)."""
    if isinstance(obj, dict):
        for key, value in obj.items():
            if key.endswith("Texture") and isinstance(value, dict) and "index" in value:
                ti = value.get("index")
                if isinstance(ti, bool) or not isinstance(ti, int) or not 0 <= ti < texture_count:
                    raise AssetError(f"材质 {mname} 引用了越界的 texture.index={ti!r}")
                usage.setdefault(ti, []).append(f"{mname}.{key}")
                tex_refs[key] = ti
            else:
                _collect_material_texture_refs(value, mname, texture_count, usage, tex_refs)
    elif isinstance(obj, list):
        for item in obj:
            _collect_material_texture_refs(item, mname, texture_count, usage, tex_refs)


def _analyze_materials(
    doc: dict,
    buffers: list[memoryview],
    base_dir: Path,
    rel_root: Path,
    limits: dict,
    external: list[dict],
    warnings: list[str],
) -> dict:
    materials = doc.get("materials") or []
    textures = doc.get("textures") or []
    images = doc.get("images") or []
    for label, arr in (("materials", materials), ("textures", textures), ("images", images)):
        if not isinstance(arr, list):
            raise AssetError(f"glTF 的 {label} 必须为数组")
    if len(images) > int(limits["max_images"]):
        raise AssetError(f"贴图数量超上限：{len(images)} > {int(limits['max_images'])}")
    usage: dict[int, list[str]] = {}
    slots: list[dict] = []
    for mi, mat in enumerate(materials):
        if not isinstance(mat, dict):
            raise AssetError(f"materials[{mi}] 非法")
        mname = (
            mat.get("name")
            if isinstance(mat.get("name"), str) and mat.get("name")
            else f"material_{mi}"
        )
        tex_refs: dict[str, int] = {}
        _collect_material_texture_refs(mat, mname, len(textures), usage, tex_refs)
        alpha = mat.get("alphaMode", "OPAQUE")
        exts = mat.get("extensions")
        slots.append(
            {
                "index": mi,
                "name": mname,
                "double_sided": bool(mat.get("doubleSided", False)),
                "alpha_mode": alpha if isinstance(alpha, str) else "OPAQUE",
                "extensions": sorted(exts.keys()) if isinstance(exts, dict) else [],
                "textures": tex_refs,
            }
        )
    tex_records: list[dict] = []
    for ti, tex in enumerate(textures):
        if not isinstance(tex, dict):
            raise AssetError(f"textures[{ti}] 非法")
        src = tex.get("source")
        if src is not None and (
            isinstance(src, bool) or not isinstance(src, int) or not 0 <= src < len(images)
        ):
            raise AssetError(f"textures[{ti}].source 越界：{src!r}")
        tex_records.append(
            {
                "index": ti,
                "name": tex.get("name") or f"texture_{ti}",
                "source_image": src,
                "used_by": sorted(set(usage.get(ti, []))),
            }
        )
    image_records: list[dict] = []
    max_tex = int(limits["max_texture_bytes"])
    for ii, image in enumerate(images):
        if not isinstance(image, dict):
            raise AssetError(f"images[{ii}] 非法")
        mime = image.get("mimeType") if isinstance(image.get("mimeType"), str) else None
        rec: dict = {
            "index": ii,
            "name": image.get("name") if isinstance(image.get("name"), str) else None,
            "kind": None,
            "path": None,
            "mime_type": mime,
            "bytes": None,
            "sha256": None,
            "width": None,
            "height": None,
        }
        data: bytes
        if "uri" in image:
            uri = image.get("uri")
            if not isinstance(uri, str) or not uri:
                raise AssetError(f"images[{ii}].uri 非法")
            if uri.startswith("data:"):
                data = _decode_data_uri(uri, f"images[{ii}]")
                if len(data) > max_tex:
                    raise AssetError(
                        f"贴图 images[{ii}] 超过单张贴图上限：{len(data):,} B > {max_tex:,} B"
                    )
                rec["kind"] = "data_uri"
                header = uri[5:].split(",", 1)[0]
                rec["mime_type"] = mime or header.split(";")[0] or None
            else:
                target, rel = _resolve_uri(uri, base_dir, rel_root, f"images[{ii}]")
                fsize = target.stat().st_size
                if fsize > max_tex:
                    raise AssetError(f"贴图 {rel} 超过单张贴图上限：{fsize:,} B > {max_tex:,} B")
                data = target.read_bytes()
                sha = _sha256_bytes(data)
                rec.update({"kind": "external", "path": rel, "bytes": len(data), "sha256": sha})
                external.append(
                    {
                        "abs": target,
                        "rel": rel,
                        "kind": "texture",
                        "bytes": len(data),
                        "sha256": sha,
                    }
                )
                rec["mime_type"] = mime or _guess_mime(target.suffix)
        elif "bufferView" in image:
            bvi = image["bufferView"]
            views = doc.get("bufferViews") or []
            if (
                isinstance(bvi, bool)
                or not isinstance(bvi, int)
                or not 0 <= bvi < len(views)
                or not isinstance(views[bvi], dict)
            ):
                raise AssetError(f"images[{ii}].bufferView 越界：{bvi!r}")
            view = views[bvi]
            bi = view.get("buffer", 0)
            off = view.get("byteOffset", 0)
            ln = view.get("byteLength", 0)
            if isinstance(bi, bool) or not isinstance(bi, int) or not 0 <= bi < len(buffers):
                raise AssetError(f"images[{ii}] 的 bufferView.buffer 越界")
            if (
                any(isinstance(v, bool) or not isinstance(v, int) for v in (off, ln))
                or off < 0
                or ln < 0
                or off + ln > len(buffers[bi])
            ):
                raise AssetError(f"images[{ii}] 的 bufferView 超出 buffer 范围")
            if ln > max_tex:
                raise AssetError(
                    f"内嵌贴图 images[{ii}] 超过单张贴图上限：{ln:,} B > {max_tex:,} B"
                )
            data = bytes(buffers[bi][off : off + ln])
            rec.update({"kind": "embedded", "bytes": len(data), "sha256": _sha256_bytes(data)})
        else:
            raise AssetError(f"images[{ii}] 既没有 uri 也没有 bufferView")
        width = height = None
        if Image is not None and data:
            try:
                with Image.open(io.BytesIO(data)) as im:
                    width, height = int(im.width), int(im.height)
            except Exception as exc:  # Undecodable textures only raise a warning and do not block (e.g. KTX2).
                warnings.append(
                    f"贴图 images[{ii}] 无法用 Pillow 解析尺寸（{type(exc).__name__}），不计入 texture_resolution"
                )
        if width and height:
            rec["width"], rec["height"] = width, height
        if rec["mime_type"] is None:
            rec["mime_type"] = _sniff_mime(data)
        rec["used_by"] = sorted(
            {u for tex in tex_records if tex["source_image"] == ii for u in tex["used_by"]}
        )
        image_records.append(rec)
    resolutions = sorted(
        {(r["width"], r["height"]) for r in image_records if r["width"] and r["height"]}
    )
    texture_resolution = (
        [max(w for w, _ in resolutions), max(h for _, h in resolutions)] if resolutions else None
    )
    return {
        "material_slots": slots,
        "textures": image_records,
        "texture_nodes": tex_records,
        "texture_resolution": texture_resolution,
        "texture_resolutions": [[w, h] for w, h in resolutions],
    }


def analyze_model(path: Path, limits: dict, rel_root: Path | None = None) -> dict:
    """Parse a single .glb/.gltf and return measured technical metrics plus the package file inventory."""
    path = Path(path).resolve()
    ext = path.suffix.lower()
    if ext not in MODEL_EXTENSIONS:
        raise AssetError(f"仅支持 .glb / .gltf，收到：{path.name}")
    doc, bin_chunk = load_gltf_document(path, int(limits["max_model_bytes"]))
    required = doc.get("extensionsRequired") or []
    used = doc.get("extensionsUsed") or []
    if not isinstance(required, list) or not isinstance(used, list):
        raise AssetError("extensionsRequired/extensionsUsed 必须为数组")
    for req in required:
        if req in UNSUPPORTED_REQUIRED_EXTENSIONS:
            raise AssetError(
                f"模型要求不受支持的扩展 {req}：{UNSUPPORTED_REQUIRED_EXTENSIONS[req]}；请导出未压缩的 glTF/GLB"
            )
    base_dir = path.parent
    root = rel_root.resolve() if rel_root is not None else base_dir.resolve()
    external: list[dict] = []
    warnings: list[str] = []
    buffers = _load_buffers(doc, base_dir, root, bin_chunk, limits, external)
    geom = _analyze_geometry(doc, buffers, path.name)
    mats = _analyze_materials(doc, buffers, base_dir, root, limits, external, warnings)
    try:
        main_rel = path.relative_to(root).as_posix()
    except ValueError:
        raise AssetError(f"模型文件不在资产根目录内：{path}") from None
    if not _is_safe_rel(main_rel):
        raise AssetError(f"模型相对路径非法：{main_rel!r}")
    sha = _sha256_file(path)
    size = path.stat().st_size
    files: dict[str, dict] = {main_rel: {"kind": "model", "bytes": size, "sha256": sha}}
    for item in external:
        rel = item["rel"]
        if not _is_safe_rel(rel):
            raise AssetError(f"资源相对路径非法：{rel!r}")
        if rel in files:
            if files[rel]["sha256"] != item["sha256"]:
                raise AssetError(f"同一路径被引用为不同内容：{rel}")
            continue
        files[rel] = {"kind": item["kind"], "bytes": item["bytes"], "sha256": item["sha256"]}
    if len(mats["material_slots"]) == 0:
        warnings.append("模型没有材质（将使用渲染器默认材质）")
    asset = doc.get("asset") or {}
    extras = asset.get("extras") if isinstance(asset.get("extras"), dict) else {}
    embedded_meta = None
    for key in ("residential_design", "real_product"):
        if isinstance(extras.get(key), dict):
            embedded_meta = extras[key]
            break
    return {
        "format": ext.lstrip("."),
        "generator": asset.get("generator") if isinstance(asset.get("generator"), str) else None,
        "gltf_version": asset.get("version"),
        "extensions_used": [str(x) for x in used],
        "extensions_required": [str(x) for x in required],
        "bytes": size,
        "sha256": sha,
        "main_rel": main_rel,
        "embedded_meta": embedded_meta,
        "material_count": len(mats["material_slots"]),
        "warnings": warnings,
        "files": files,
        **geom,
        **{
            k: mats[k]
            for k in ("material_slots", "textures", "texture_resolution", "texture_resolutions")
        },
    }


# ---------------------------------------------------------------------------
# Metadata normalization and provenance/authorization rules
# ---------------------------------------------------------------------------
def _is_http_url(url: object) -> bool:
    if not isinstance(url, str) or not url or any(ch.isspace() for ch in url):
        return False
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    return parts.scheme in ("http", "https") and bool(parts.hostname)


def _is_taobao_url(url: object) -> bool:
    if not _is_http_url(url):
        return False
    host = (urlsplit(str(url)).hostname or "").lower()
    return any(
        host == base or host.endswith("." + base)
        for base in ("taobao.com", "tmall.com", "tmall.hk", "tb.cn")
    )


def _is_cc_by_license(text: object) -> bool:
    """CC-BY 4.0 requires attribution; accept the common spellings used by sources."""
    return isinstance(text, str) and bool(
        re.search(r"cc[- ]by|creative commons attribution", text, re.IGNORECASE)
    )


def _requires_full_open_flags(source_type: object, auth: object) -> bool:
    """CC0 / CC-BY sources allow commercial use, derivatives and redistribution."""
    return auth in ("cc0", "cc_by") or source_type in ("cc0_scan", "cc_by_model")


def _is_iso_date(value: object) -> bool:
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return False
    try:
        datetime.strptime(value, "%Y-%m-%d")
        return True
    except ValueError:
        return False


def _require_text(m: dict, key: str) -> str:
    value = m.get(key)
    if not isinstance(value, str) or not value.strip():
        raise AssetError(f"元数据缺少必填字段 {key}（非空字符串）")
    return value.strip()


def _opt_text(m: dict, key: str) -> str | None:
    value = m.get(key)
    if value is None:
        return None
    if not isinstance(value, str):
        raise AssetError(f"{key} 必须为字符串或 null")
    value = value.strip()
    return value or None


# ---------------------------------------------------------------------------
# Authorization package: evidence, license scope, authorizer; render gate (render_gate) and status
# ---------------------------------------------------------------------------
def _license_scope_issues(
    scope: object, *, where: str, required_flags: tuple[str, ...], today: str
) -> tuple[list[str], list[str], bool]:
    """Re-check the normalized license_scope; return (missing fields, unmet reasons, expired flag)."""
    missing: list[str] = []
    reasons: list[str] = []
    expired = False
    if not isinstance(scope, dict):
        return [where], [], False
    flags_ok = True
    for flag in LICENSE_SCOPE_FLAGS:
        if not isinstance(scope.get(flag), bool):
            missing.append(f"{where}.{flag}")
            flags_ok = False
    if flags_ok:
        for flag in required_flags:
            if not scope.get(flag):
                reasons.append(f"{where}.{flag}=false（未允许必需用途）")
    territory = scope.get("territory")
    if not isinstance(territory, str) or not territory.strip():
        missing.append(f"{where}.territory")
    expires_at = scope.get("expires_at")
    if expires_at is not None:
        if not _is_iso_date(expires_at):
            missing.append(f"{where}.expires_at")
        elif str(expires_at) < today:
            expired = True
            reasons.append(f"{where} 已于 {expires_at} 到期")
    return missing, reasons, expired


def _normalize_license_scope(
    raw: object, *, where: str, required_flags: tuple[str, ...], today: str
) -> dict:
    """Normalize the license scope in metadata to {allowed_*, territory, expires_at}; raise AssetError when non-compliant."""
    if not isinstance(raw, dict):
        raise AssetError(
            f"元数据缺少必填字段 {where}（对象：allowed_commercial_use / allowed_derivative / allowed_redistribution / territory / expires_at）"
        )
    flags: dict[str, bool] = {}
    short_keys = ("commercial_use", "derivative", "redistribution")
    if not any(key in raw for key in LICENSE_SCOPE_FLAGS) and (
        "allowed" in raw or any(key in raw for key in short_keys)
    ):
        # Alias forms: allowed may be a list ["commercial_use", ...] or an object {"commercial_use": true, ...},
        # or top-level boolean keys commercial_use / derivative / redistribution; normalized to the three allowed_* booleans.
        allowed = raw.get("allowed", {key: raw[key] for key in short_keys if key in raw})
        mapped: set[str] = set()
        if isinstance(allowed, list):
            if not allowed:
                raise AssetError(
                    f"{where}.allowed 必须为非空数组，元素取自 commercial_use / derivative / redistribution"
                )
            for item in allowed:
                if not isinstance(item, str) or item not in LICENSE_SCOPE_ALIASES:
                    raise AssetError(
                        f"{where}.allowed 含非法取值：{item!r}（允许：commercial_use / derivative / redistribution）"
                    )
                mapped.add(LICENSE_SCOPE_ALIASES[item])
        elif isinstance(allowed, dict):
            for key, value in allowed.items():
                if key not in LICENSE_SCOPE_ALIASES:
                    raise AssetError(
                        f"{where}.allowed 含非法取值：{key!r}（允许：commercial_use / derivative / redistribution）"
                    )
                if not isinstance(value, bool):
                    raise AssetError(f"{where}.allowed.{key} 必须为 true 或 false")
                if value:
                    mapped.add(LICENSE_SCOPE_ALIASES[key])
        else:
            raise AssetError(
                f"{where}.allowed 必须为数组或对象（commercial_use / derivative / redistribution）"
            )
        for flag in LICENSE_SCOPE_FLAGS:
            flags[flag] = flag in mapped
    else:
        for flag in LICENSE_SCOPE_FLAGS:
            value = raw.get(flag)
            if not isinstance(value, bool):
                raise AssetError(f"{where}.{flag} 必须显式为 true 或 false")
            flags[flag] = value
    territory = raw.get("territory")
    if not isinstance(territory, str) or not territory.strip():
        raise AssetError(
            f"{where}.territory 必须为非空字符串（如 CN / mainland_china / worldwide）"
        )
    expires_at = raw.get("expires_at")
    if expires_at is not None and not _is_iso_date(expires_at):
        raise AssetError(f"{where}.expires_at 必须为 YYYY-MM-DD 或 null（永久有效）")
    scope = {**flags, "territory": territory.strip(), "expires_at": expires_at}
    missing, reasons, _expired = _license_scope_issues(
        scope, where=where, required_flags=required_flags, today=today
    )
    if missing or reasons:
        detail = "；".join([*[f"缺少 {m}" for m in missing], *reasons])
        raise AssetError(
            f"{where} 不满足要求：{detail}（工作台渲染至少需要 allowed_commercial_use=true 与 allowed_derivative=true；CC0 需三项全为 true）"
        )
    return scope


def _normalize_evidence(raw: object, meta_dir: Path | None) -> list[dict]:
    """Normalize authorization evidence: file paths (+ SHA-256) of authorization letters, chat logs or purchase receipts, or a written statement."""
    if raw is None:
        raise AssetError(
            "元数据缺少必填字段 authorization_evidence（授权书/聊天记录/购买凭证的文件路径或说明）"
        )
    items = raw if isinstance(raw, list) else [raw]
    if not items:
        raise AssetError("authorization_evidence 不能为空数组")
    out: list[dict] = []
    for idx, item in enumerate(items):
        where = f"authorization_evidence[{idx}]"
        if isinstance(item, str):
            text = item.strip()
            if not text:
                raise AssetError(f"{where} 说明不能为空字符串")
            out.append(
                {
                    "type": "text",
                    "description": text,
                    "path": None,
                    "sha256": None,
                    "bytes": None,
                    "reference": None,
                    "file_available": None,
                }
            )
            continue
        if not isinstance(item, dict):
            raise AssetError(
                f"{where} 必须为字符串（说明）或对象（path/description/reference/sha256）"
            )
        desc = item.get("description")
        ref = item.get("reference")
        path_raw = item.get("path")
        sha_raw = item.get("sha256")
        for key, val in (
            ("description", desc),
            ("reference", ref),
            ("path", path_raw),
            ("sha256", sha_raw),
        ):
            if val is not None and not isinstance(val, str):
                raise AssetError(f"{where}.{key} 必须为字符串")
        desc = (desc or "").strip()
        ref = (ref or "").strip()
        path_text = (path_raw or "").strip()
        sha_text = (sha_raw or "").strip().lower()
        if sha_text and not re.fullmatch(r"[0-9a-f]{64}", sha_text):
            raise AssetError(f"{where}.sha256 必须为 64 位十六进制 SHA-256")
        if path_text:
            candidate = Path(path_text).expanduser()
            if not candidate.is_absolute() and meta_dir is not None:
                candidate = Path(meta_dir) / candidate
            if candidate.is_file():
                actual = _sha256_file(candidate)
                if sha_text and sha_text != actual:
                    raise AssetError(
                        f"{where} 证据文件哈希不符：声明 {sha_text}，实际 {actual}（{path_text}）"
                    )
                out.append(
                    {
                        "type": "file",
                        "description": desc or ref or candidate.name,
                        "path": path_text,
                        "sha256": actual,
                        "bytes": candidate.stat().st_size,
                        "reference": ref or None,
                        "file_available": True,
                    }
                )
                continue
            if sha_text:
                out.append(
                    {
                        "type": "file",
                        "description": desc or ref or Path(path_text).name,
                        "path": path_text,
                        "sha256": sha_text,
                        "bytes": None,
                        "reference": ref or None,
                        "file_available": False,
                    }
                )
                continue
            raise AssetError(f"{where} 证据文件不存在，且未提供 sha256 或说明：{path_text}")
        if sha_text:
            raise AssetError(f"{where}.sha256 只能与 path 一起使用")
        if not desc and not ref:
            raise AssetError(f"{where} 必须提供 path、description 或 reference 之一")
        out.append(
            {
                "type": "text",
                "description": desc or ref,
                "path": None,
                "sha256": None,
                "bytes": None,
                "reference": ref or None,
                "file_available": None,
            }
        )
    return out


def _evidence_issues(evidence: object) -> list[str]:
    if not isinstance(evidence, list) or not evidence:
        return ["authorization_evidence"]
    for item in evidence:
        if isinstance(item, str) and item.strip():
            return []
        if not isinstance(item, dict):
            continue
        etype = item.get("type", "text")
        if etype == "file":
            path = item.get("path")
            sha = item.get("sha256")
            if (
                isinstance(path, str)
                and path.strip()
                and isinstance(sha, str)
                and re.fullmatch(r"[0-9a-f]{64}", sha)
            ):
                return []
        elif etype == "text":
            desc = item.get("description")
            ref = item.get("reference")
            if (isinstance(desc, str) and desc.strip()) or (isinstance(ref, str) and ref.strip()):
                return []
    return ["authorization_evidence"]


def _authorization_package_issues(entry: dict, today: str) -> tuple[list[str], list[str], bool]:
    """Check the authorization package (evidence + license scope + authorizer); return (missing fields, reasons, expired)."""
    missing: list[str] = []
    reasons: list[str] = []
    missing += _evidence_issues(entry.get("authorization_evidence"))
    st = entry.get("source_type")
    auth = entry.get("authorization_status")
    required = (
        CC0_REQUIRED_FLAGS if _requires_full_open_flags(st, auth) else RENDER_REQUIRED_FLAGS
    )
    m, r, expired = _license_scope_issues(
        entry.get("license_scope"), where="license_scope", required_flags=required, today=today
    )
    missing += m
    reasons += r
    authorized_by = entry.get("authorized_by")
    if not isinstance(authorized_by, str) or not authorized_by.strip():
        missing.append("authorized_by")
    if auth not in ("user_supplied_authorized", "cc0", "cc_by", "revoked"):
        missing.append("authorization_status(user_supplied_authorized|cc0|cc_by)")
    return missing, reasons, expired


def _render_gate(entry: dict, today: str) -> dict:
    """Render gate: only entries that are approved, have complete authorization material, are unexpired and not revoked are eligible."""
    rs = entry.get("review_status")
    auth = entry.get("authorization_status")
    if rs == "revoked" or auth == "revoked":
        return {
            "eligible": False,
            "state": "revoked",
            "reasons": ["授权已撤回（revoked），不得进入渲染"],
        }
    missing, reasons, expired = _authorization_package_issues(entry, today)
    if expired:
        return {
            "eligible": False,
            "state": "expired",
            "reasons": [f"许可已到期：{r}" for r in reasons] or ["许可已到期"],
        }
    if missing or reasons:
        detail = [*[f"缺少 {m}" for m in missing], *reasons]
        return {"eligible": False, "state": "pending", "reasons": detail}
    if rs == "expired":
        return {"eligible": False, "state": "expired", "reasons": ["许可已到期"]}
    if rs == "pending":
        return {"eligible": False, "state": "pending", "reasons": ["授权待补全或待复核"]}
    if rs != "approved":
        return {
            "eligible": False,
            "state": "unapproved",
            "reasons": ["尚未通过人工审核（review_status != approved）"],
        }
    reviewed_by = entry.get("reviewed_by")
    reviewed_at = entry.get("reviewed_at")
    if not (
        isinstance(reviewed_by, str)
        and reviewed_by.strip()
        and isinstance(reviewed_at, str)
        and reviewed_at.strip()
    ):
        return {"eligible": False, "state": "pending", "reasons": ["缺少 reviewed_by/reviewed_at"]}
    return {"eligible": True, "state": "approved", "reasons": []}


def _normalize_product_images(
    raw: object, *, meta_dir: Path | None, limits: dict, today: str
) -> tuple[list[dict], dict[str, Path]]:
    """Product thumbnails/images: each must declare copyright and license_scope; copied with the asset into product_images/."""
    if raw is None:
        return [], {}
    if not isinstance(raw, list):
        raise AssetError("product_images 必须为数组（可为空数组）")
    records: list[dict] = []
    sources: dict[str, Path] = {}
    max_bytes = int(limits["max_texture_bytes"])
    for idx, item in enumerate(raw):
        where = f"product_images[{idx}]"
        if not isinstance(item, dict):
            raise AssetError(
                f"{where} 必须为对象：{{file, role, copyright, license_scope, credit}}"
            )
        file_raw = item.get("file")
        if not isinstance(file_raw, str) or not file_raw.strip():
            raise AssetError(f"{where}.file 必须为非空字符串（相对元数据目录的图片路径）")
        rel = unquote(file_raw.strip()).replace("\\", "/")
        parts = [p for p in rel.split("/") if p not in ("", ".")]
        if (
            rel.startswith("/")
            or re.match(r"^[A-Za-z][A-Za-z0-9+.-]*:", rel)
            or any(p == ".." for p in parts)
            or not parts
        ):
            raise AssetError(
                f"{where}.file 必须为元数据目录内的相对路径（禁止绝对路径、URL 或 .. 越界）：{file_raw}"
            )
        rel = "/".join(parts)
        suffix = Path(rel).suffix.lower()
        if suffix not in PRODUCT_IMAGE_EXTENSIONS:
            raise AssetError(
                f"{where}.file 仅支持图片 {', '.join(PRODUCT_IMAGE_EXTENSIONS)}：{rel}"
            )
        base_dir = Path(meta_dir) if meta_dir is not None else Path.cwd()
        src = (base_dir / rel).resolve()
        try:
            src.relative_to(base_dir.resolve())
        except ValueError:
            raise AssetError(f"{where}.file 越出元数据目录：{file_raw}") from None
        if not src.is_file():
            raise AssetError(f"{where} 图片文件不存在：{rel}")
        size = src.stat().st_size
        if size <= 0:
            raise AssetError(f"{where} 图片文件为空：{rel}")
        if size > max_bytes:
            raise AssetError(f"{where} 图片超过单张上限：{size:,} B > {max_bytes:,} B")
        data = src.read_bytes()
        width = height = None
        if Image is not None:
            try:
                with Image.open(io.BytesIO(data)) as im:
                    width, height = int(im.width), int(im.height)
            except Exception as exc:
                raise AssetError(
                    f"{where} 图片无法解码为有效图片：{rel}（{type(exc).__name__}）"
                ) from exc
        copyright_text = item.get("copyright")
        if not isinstance(copyright_text, str) or not copyright_text.strip():
            raise AssetError(
                f"{where}.copyright 必须为非空字符串（版权标注，如 © 2026 权利人名称）"
            )
        scope = _normalize_license_scope(
            item.get("license_scope"),
            where=f"{where}.license_scope",
            required_flags=IMAGE_REQUIRED_FLAGS,
            today=today,
        )
        credit = item.get("credit")
        if credit is not None and not isinstance(credit, str):
            raise AssetError(f"{where}.credit 必须为字符串或 null")
        role = item.get("role", "gallery")
        if role not in PRODUCT_IMAGE_ROLES:
            raise AssetError(
                f"{where}.role 非法：{role!r}；允许值：{', '.join(PRODUCT_IMAGE_ROLES)}"
            )
        dest_rel = f"product_images/{rel}"
        if dest_rel in sources:
            raise AssetError(f"{where}.file 与其它图片路径重复：{rel}")
        records.append(
            {
                "path": dest_rel,
                "role": role,
                "copyright": copyright_text.strip(),
                "credit": credit.strip() if isinstance(credit, str) and credit.strip() else None,
                "license_scope": scope,
                "mime_type": _sniff_mime(data) or _guess_mime(suffix),
                "bytes": len(data),
                "sha256": _sha256_bytes(data),
                "width": width,
                "height": height,
            }
        )
        sources[dest_rel] = src
    return records, sources


def _normalize_meta(
    meta: object,
    *,
    stem: str,
    auto: bool,
    today: str,
    meta_dir: Path | None = None,
    limits: dict | None = None,
) -> dict:
    """Normalize user metadata into entry fields; raise AssetError when non-compliant (auto mode turns it into a draft)."""
    if not isinstance(meta, dict):
        raise AssetError("元数据必须是 JSON 对象")
    m = dict(meta)
    warnings: list[str] = []

    raw_id = m.get("asset_id")
    if raw_id is None or (isinstance(raw_id, str) and not raw_id.strip()):
        if auto:
            raw_id = "user_" + _slugify(stem)
            warnings.append(f"asset_id 未提供，自动派生为 {raw_id}")
        else:
            raise AssetError("元数据缺少必填字段 asset_id")
    if not isinstance(raw_id, str) or not re.fullmatch(r"[a-z][a-z0-9_]{2,63}", raw_id):
        raise AssetError(
            "asset_id 必须为 3–64 位小写字母/数字/下划线且以字母开头（例如 taobao_sofa_cloud_01）"
        )
    asset_id = raw_id

    source_type = m.get("source_type")
    if source_type is None:
        raise AssetError(
            "缺少 source_type（taobao_real_product / measured_scan / photogrammetry / cc0_scan / cc_by_model）；自动模式不会猜测来源"
        )
    if source_type not in SOURCE_TYPES:
        raise AssetError(f"source_type 非法：{source_type!r}；允许值：{', '.join(SOURCE_TYPES)}")
    if source_type == "procedural":
        raise AssetError("procedural（程序化几何）不属于真实商品资产库，请在 workbench.js 中维护")

    auth = m.get("authorization_status")
    if auth is None:
        raise AssetError("缺少 authorization_status；自动模式不会代替用户确认授权")
    if auth not in AUTH_STATUSES:
        raise AssetError(f"authorization_status 非法：{auth!r}；允许值：{', '.join(AUTH_STATUSES)}")
    is_taobao = source_type == "taobao_real_product"
    if is_taobao and auth != "user_supplied_authorized":
        raise AssetError(
            "拒绝入库：淘宝/天猫真实商品模型仅接受用户提供并确认有权使用的素材"
            f"（authorization_status=user_supplied_authorized），当前为 {auth}。未获授权的素材不得入库。"
        )

    platform_raw = m.get("platform")
    platform: str | None = None
    if is_taobao:
        product_url = _require_text(m, "product_url")
        if not _is_taobao_url(product_url):
            raise AssetError(
                "product_url 必须为 http(s) 的淘宝/天猫商品链接（如 item.taobao.com / detail.tmall.com），不得使用占位、非电商或第三方链接"
            )
        if platform_raw is None or (isinstance(platform_raw, str) and not platform_raw.strip()):
            host = (urlsplit(product_url).hostname or "").lower()
            if "tmall" in host:
                platform = "tmall"
            elif host == "taobao.com" or host.endswith(".taobao.com"):
                platform = "taobao"
            else:
                raise AssetError(
                    "无法从 product_url 判定 platform，请显式提供 platform=taobao 或 tmall"
                )
        else:
            if not isinstance(platform_raw, str) or (
                platform_raw.strip().lower() not in PLATFORM_ALIASES
                and platform_raw.strip() not in PLATFORM_ALIASES
            ):
                raise AssetError(f"platform 非法：{platform_raw!r}；仅接受 taobao 或 tmall")
            platform = PLATFORM_ALIASES.get(
                platform_raw.strip(), PLATFORM_ALIASES.get(platform_raw.strip().lower())
            )
        shop_name = _require_text(m, "shop_name")
        product_title = _require_text(m, "product_title")
        sku_code = _require_text(m, "sku_code")
        price_raw = m.get("price_cny")
        if price_raw is None:
            price_cny = None
        elif (
            isinstance(price_raw, bool)
            or not isinstance(price_raw, (int, float))
            or not math.isfinite(float(price_raw))
            or float(price_raw) < 0
        ):
            raise AssetError("price_cny 若提供必须为非负数或 null")
        else:
            price_cny = round(float(price_raw), 2)
    else:
        platform = _opt_text(m, "platform")
        shop_name = _opt_text(m, "shop_name")
        product_title = _opt_text(m, "product_title")
        sku_code = _opt_text(m, "sku_code")
        product_url = _opt_text(m, "product_url")
        if product_url is not None and not _is_http_url(product_url):
            raise AssetError("product_url 若提供必须为 http(s) 链接")
        price_cny = None
        if source_type == "cc0_scan":
            if auth != "cc0":
                raise AssetError("cc0_scan 必须 authorization_status=cc0")
            platform = platform or "other_cc0"
        elif source_type == "cc_by_model":
            if auth != "cc_by":
                raise AssetError("cc_by_model 必须 authorization_status=cc_by")
            platform = platform or "other_cc_by"
            for key in ("shop_name", "product_title", "sku_code"):
                if not _opt_text(m, key):
                    raise AssetError(f"cc_by_model 真实商品模型必须提供 {key}（不得留空或伪造）")
            if not _is_http_url(product_url):
                raise AssetError("cc_by_model 必须提供 http(s) 的真实商品 product_url")
            if platform.strip().lower() in {"taobao", "tmall"}:
                raise AssetError("cc_by_model 不得标记为淘宝/天猫来源；淘宝商品仍需用户授权")
        else:
            if auth != "user_supplied_authorized":
                raise AssetError(
                    f"{source_type} 仅接受 authorization_status=user_supplied_authorized（用户自有或已获授权的采集），当前为 {auth}"
                )
            platform = platform or "self_captured"

    license_text = m.get("license")
    if not isinstance(license_text, str) or not license_text.strip():
        raise AssetError("元数据缺少必填字段 license（许可或授权范围说明，非空字符串）")
    license_text = license_text.strip()
    if source_type == "cc0_scan" and "cc0" not in license_text.lower():
        raise AssetError("cc0_scan 的 license 必须明确写出 CC0")
    if source_type == "cc_by_model" and not _is_cc_by_license(license_text):
        raise AssetError("cc_by_model 的 license 必须明确写出 CC-BY / Creative Commons Attribution")

    # ---- Authorization package: evidence + license scope + authorizer (required for all assets; approved additionally needs manual review) ----
    evidence = _normalize_evidence(m.get("authorization_evidence"), meta_dir)
    license_scope = _normalize_license_scope(
        m.get("license_scope"),
        where="license_scope",
        required_flags=(
            CC_BY_REQUIRED_FLAGS
            if source_type == "cc_by_model"
            else (CC0_REQUIRED_FLAGS if source_type == "cc0_scan" else RENDER_REQUIRED_FLAGS)
        ),
        today=today,
    )
    authorized_by = _require_text(m, "authorized_by")
    authorized_at = m.get("authorized_at")
    if authorized_at is not None and not _is_iso_date(authorized_at):
        raise AssetError("authorized_at 必须为 YYYY-MM-DD 或 null")
    product_images, image_sources = _normalize_product_images(
        m.get("product_images"), meta_dir=meta_dir, limits=limits or DEFAULT_LIMITS, today=today
    )

    notes_raw = m.get("notes", "")
    if notes_raw is None:
        notes_raw = ""
    if not isinstance(notes_raw, str):
        raise AssetError("notes 必须为字符串")
    notes = notes_raw.strip()
    authorization_note = _opt_text(m, "authorization_note")

    capture_date = m.get("capture_date")
    if capture_date is None or (isinstance(capture_date, str) and not capture_date.strip()):
        if auto:
            capture_date = today
            warnings.append("capture_date 未提供，按入库日期记录")
        else:
            raise AssetError("元数据缺少必填字段 capture_date（YYYY-MM-DD，商品实拍/模型获取日期）")
    if not _is_iso_date(capture_date):
        raise AssetError(f"capture_date 必须为有效的 YYYY-MM-DD 日期，收到：{capture_date!r}")
    capture_date = str(capture_date).strip()

    conversion_method = m.get("conversion_method")
    if conversion_method is None or (
        isinstance(conversion_method, str) and not conversion_method.strip()
    ):
        raise AssetError(
            "缺少 conversion_method（vendor_glb / photogrammetry / 3d_scan / manual_model）"
        )
    if conversion_method not in CONVERSION_METHODS:
        raise AssetError(
            f"conversion_method 非法：{conversion_method!r}；允许值：{', '.join(CONVERSION_METHODS)}"
        )

    unit_raw = m.get("unit")
    if unit_raw is None or (isinstance(unit_raw, str) and not unit_raw.strip()):
        if auto:
            warnings.append("unit 未提供，按入库统一单位 mm 记录")
        else:
            raise AssetError("元数据缺少必填字段 unit（入库统一为 mm）")
    elif not isinstance(unit_raw, str) or unit_raw.strip().lower() not in {
        "mm",
        "millimeter",
        "millimeters",
        "millimetre",
        "millimetres",
        "毫米",
    }:
        raise AssetError("unit 必须为 mm：入库尺寸统一为毫米，其他单位请先在建模软件中换算")

    up_raw = m.get("up_axis")
    if up_raw is None or (isinstance(up_raw, str) and not up_raw.strip()):
        if auto:
            up_raw = "+Y"
            warnings.append("up_axis 未提供，按 glTF 规范 +Y 记录")
        else:
            raise AssetError("元数据缺少必填字段 up_axis（入库要求 +Y）")
    up_axis = AXIS_ALIASES.get(str(up_raw).strip().upper(), str(up_raw).strip())
    if up_axis != "+Y":
        raise AssetError(
            f"up_axis 必须为 +Y（glTF 规范）；当前 {up_raw!r}，请先旋转模型使 +Y 朝上再导入"
        )

    front_raw = m.get("front_axis")
    if front_raw is None or (isinstance(front_raw, str) and not front_raw.strip()):
        if auto:
            front_raw = "-Z"
            warnings.append(
                "front_axis 未声明，按工作台约定 -Z 记录；若模型正面朝向不同请在元数据中声明"
            )
        else:
            raise AssetError("元数据缺少必填字段 front_axis（+Z / -Z / +X / -X）")
    front_axis = AXIS_ALIASES.get(str(front_raw).strip().upper(), str(front_raw).strip())
    if front_axis not in FRONT_ROTATION_DEG:
        raise AssetError(f"front_axis 必须为 +Z / -Z / +X / -X 之一，收到：{front_raw!r}")

    dims_raw = m.get("dimensions_mm")
    declared: dict | None = None
    if dims_raw is None:
        if not auto:
            raise AssetError("元数据缺少必填字段 dimensions_mm（W×D×H，单位 mm）")
    else:
        if isinstance(dims_raw, dict):
            if not all(k in dims_raw for k in ("width", "depth", "height")):
                raise AssetError("dimensions_mm 对象必须含 width/depth/height")
            w, d, h = dims_raw["width"], dims_raw["depth"], dims_raw["height"]
        elif isinstance(dims_raw, (list, tuple)) and len(dims_raw) == 3:
            w, d, h = dims_raw
        else:
            raise AssetError("dimensions_mm 必须为 {width,depth,height} 或 [W,D,H]（单位 mm）")
        declared = {}
        for key, value in (("width", w), ("depth", d), ("height", h)):
            if (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not math.isfinite(float(value))
                or float(value) <= 0
            ):
                raise AssetError(f"dimensions_mm.{key} 必须为正数（mm）")
            declared[key] = round(float(value), 1)

    pivot_raw = m.get("pivot")
    if pivot_raw is None:
        if auto:
            pivot_raw = {"mode": "authored"}
            warnings.append("pivot 未声明，按 authored 记录；workbench 绑定时需自行设置 y_offset_m")
        else:
            raise AssetError("元数据缺少必填字段 pivot（bottom_center / center / authored）")
    if isinstance(pivot_raw, str):
        pivot_raw = {"mode": pivot_raw}
    if not isinstance(pivot_raw, dict) or pivot_raw.get("mode") not in PIVOT_MODES:
        raise AssetError(f"pivot.mode 非法；允许值：{', '.join(PIVOT_MODES)}")
    declared_pivot: list[float] = []
    for key in ("x_mm", "y_mm", "z_mm"):
        value = pivot_raw.get(key, 0.0)
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(float(value))
        ):
            raise AssetError(f"pivot.{key} 必须为数字（mm）")
        declared_pivot.append(round(float(value), 1))
    pivot = {"mode": pivot_raw["mode"], "declared_mm": declared_pivot}

    lod_raw = m.get("lod_levels")
    lod_decls: list[dict] = []
    if lod_raw is not None:
        if not isinstance(lod_raw, list):
            raise AssetError("lod_levels 必须为数组")
        for i, item in enumerate(lod_raw):
            if isinstance(item, str):
                lod_decls.append({"level": i, "label": item, "file": None})
            elif isinstance(item, dict):
                level = item.get("level", i)
                if isinstance(level, bool) or not isinstance(level, int) or level < 0:
                    raise AssetError("lod_levels[].level 必须为非负整数")
                file_value = item.get("file")
                if file_value is not None and (
                    not isinstance(file_value, str) or not file_value.strip()
                ):
                    raise AssetError("lod_levels[].file 必须为非空字符串")
                decl = {
                    "level": level,
                    "label": str(item["label"]) if "label" in item else None,
                    "file": file_value.strip().replace("\\", "/") if file_value else None,
                }
                lod_decls.append(decl)
            else:
                raise AssetError("lod_levels 的每一项必须为对象或字符串")

    # Optional workbench binding hints: which catalog ids / categories this
    # approved real product replaces once it passes the render gate.
    bind_catalog_ids: list[str] = []
    bind_categories: list[str] = []
    for bind_key, target, pattern in (
        ("bind_catalog_ids", bind_catalog_ids, r"[a-z0-9_]{2,64}"),
        ("bind_categories", bind_categories, r"[a-z_]{2,32}"),
    ):
        raw_bind = m.get(bind_key)
        if raw_bind is None:
            continue
        if not isinstance(raw_bind, list) or any(
            not isinstance(item, str) or not re.fullmatch(pattern, item.strip())
            for item in raw_bind
        ):
            raise AssetError(
                f"{bind_key} 若提供必须为小写字母/数字/下划线的字符串数组（例如 [\"sofa_3seat_modern\"]）"
            )
        target.extend(dict.fromkeys(item.strip() for item in raw_bind))

    fields = {
        "asset_id": asset_id,
        "source_type": source_type,
        "is_taobao": is_taobao,
        "platform": platform,
        "shop_name": shop_name,
        "product_title": product_title,
        "sku_code": sku_code,
        "product_url": product_url,
        "price_cny": price_cny,
        "authorization_status": auth,
        "authorization_note": authorization_note,
        "authorization_evidence": evidence,
        "license_scope": license_scope,
        "authorized_by": authorized_by,
        "authorized_at": authorized_at,
        "product_images": product_images,
        "capture_date": capture_date,
        "conversion_method": conversion_method,
        "unit": "mm",
        "up_axis": "+Y",
        "front_axis": front_axis,
        "dimensions_mm": declared,
        "pivot": pivot,
        "license": license_text,
        "notes": notes,
        "bind_catalog_ids": bind_catalog_ids,
        "bind_categories": bind_categories,
        "review_status": "auto_validated",
        "status": "auto_validated",
    }
    _validate_source_fields(
        {**fields, "dimensions_mm": declared or {"width": 1.0, "depth": 1.0, "height": 1.0}}
    )
    missing, reasons, _expired = _authorization_package_issues(fields, today)
    if missing or reasons:
        detail = "；".join([*[f"缺少 {m}" for m in missing], *reasons])
        raise AssetError(f"授权材料不完整：{detail}")
    return {
        "fields": fields,
        "lod_decls": lod_decls,
        "warnings": warnings,
        "image_sources": image_sources,
    }


def _validate_source_fields(n: dict) -> None:
    """Re-check provenance and authorization rules on normalized fields (or a manifest entry); raise AssetError when non-compliant."""
    st = n.get("source_type")
    auth = n.get("authorization_status")
    if st not in SOURCE_TYPES:
        raise AssetError(f"source_type 非法：{st!r}")
    if st == "procedural":
        raise AssetError("procedural 资产由 workbench.js 程序化生成，不进入真实商品资产库")
    if auth not in AUTH_STATUSES:
        raise AssetError(f"authorization_status 非法：{auth!r}")
    rs = n.get("review_status")
    if (auth == "revoked") != (rs == "revoked"):
        raise AssetError("revoked 状态必须同时体现在 authorization_status 与 review_status")
    license_text = n.get("license")
    if not isinstance(license_text, str) or not license_text.strip():
        raise AssetError("license 必须为非空字符串")
    if not isinstance(n.get("notes"), str):
        raise AssetError("notes 必须为字符串")
    if not _is_iso_date(n.get("capture_date")):
        raise AssetError("capture_date 必须为有效的 YYYY-MM-DD 日期")
    if n.get("conversion_method") not in CONVERSION_METHODS:
        raise AssetError(f"conversion_method 非法：{n.get('conversion_method')!r}")
    if n.get("unit") != "mm":
        raise AssetError("unit 必须为 mm")
    if n.get("up_axis") != "+Y":
        raise AssetError("up_axis 必须为 +Y")
    if n.get("front_axis") not in FRONT_ROTATION_DEG:
        raise AssetError("front_axis 必须为 +Z/-Z/+X/-X 之一")
    dims = n.get("dimensions_mm")
    if not isinstance(dims, dict) or set(dims.keys()) != {"width", "depth", "height"}:
        raise AssetError("dimensions_mm 必须为只含 width/depth/height 的对象")
    for key, value in dims.items():
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(float(value))
            or float(value) <= 0
        ):
            raise AssetError(f"dimensions_mm.{key} 必须为正数")
    if auth == "revoked":
        # Revoked audit entries stay in the manifest, but their authorization declarations are no longer required to be valid and they must never render.
        return
    if st == "taobao_real_product":
        if auth != "user_supplied_authorized":
            raise AssetError(
                "淘宝/天猫真实商品模型仅接受 authorization_status=user_supplied_authorized；pending/unknown/cc0 一律不得入库"
            )
        if n.get("is_taobao") is not True:
            raise AssetError("taobao_real_product 必须标记 is_taobao=true")
        if n.get("platform") not in {"taobao", "tmall"}:
            raise AssetError("淘宝真实商品 platform 必须为 taobao 或 tmall")
        for key in ("shop_name", "product_title", "sku_code"):
            if not isinstance(n.get(key), str) or not n[key].strip():
                raise AssetError(f"淘宝真实商品必须提供 {key}（不得留空或伪造）")
        if not _is_taobao_url(n.get("product_url")):
            raise AssetError("product_url 必须为 http(s) 的淘宝/天猫商品链接")
        price = n.get("price_cny")
        if price is not None and (
            isinstance(price, bool)
            or not isinstance(price, (int, float))
            or not math.isfinite(float(price))
            or float(price) < 0
        ):
            raise AssetError("price_cny 必须为非负数或 null")
    elif st == "cc0_scan":
        if auth != "cc0":
            raise AssetError("cc0_scan 必须 authorization_status=cc0")
        if "cc0" not in license_text.lower():
            raise AssetError("cc0_scan 的 license 必须明确为 CC0")
        if n.get("is_taobao") is not False:
            raise AssetError("cc0_scan 不得标记为淘宝商品（is_taobao 必须为 false）")
    elif st == "cc_by_model":
        if auth != "cc_by":
            raise AssetError("cc_by_model 必须 authorization_status=cc_by")
        if not _is_cc_by_license(license_text):
            raise AssetError("cc_by_model 的 license 必须明确写出 CC-BY / Creative Commons Attribution")
        if n.get("is_taobao") is not False:
            raise AssetError("cc_by_model 不得标记为淘宝商品（is_taobao 必须为 false）")
        platform = n.get("platform")
        if not isinstance(platform, str) or not platform.strip():
            raise AssetError("cc_by_model 必须提供 platform（真实销售平台或来源）")
        if platform.strip().lower() in {"taobao", "tmall"}:
            raise AssetError("cc_by_model 不得标记为淘宝/天猫来源")
        for key in ("shop_name", "product_title", "sku_code"):
            if not isinstance(n.get(key), str) or not n[key].strip():
                raise AssetError(f"cc_by_model 真实商品模型必须提供 {key}（不得留空或伪造）")
        if not _is_http_url(n.get("product_url")):
            raise AssetError("cc_by_model 必须提供 http(s) 的真实商品 product_url")
        if n.get("price_cny") is not None:
            raise AssetError("cc_by_model 的 price_cny 必须为 null（不猜测或编造价格）")
    else:  # measured_scan / photogrammetry
        if auth != "user_supplied_authorized":
            raise AssetError(
                f"{st} 仅接受 authorization_status=user_supplied_authorized，当前为 {auth}"
            )
        if n.get("is_taobao") is not False:
            raise AssetError(f"{st} 不是淘宝商品来源，is_taobao 必须为 false")
        url = n.get("product_url")
        if url is not None and not _is_http_url(url):
            raise AssetError("product_url 若提供必须为 http(s) 链接")


# ---------------------------------------------------------------------------
# Geometry / dimension / pivot validation
# ---------------------------------------------------------------------------
def _validate_geometry(analysis: dict, declared: dict | None, limits: dict) -> list[str]:
    warnings: list[str] = []
    tris = int(analysis["triangles"])
    if tris <= 0:
        raise AssetError("模型不含三角面（0 triangles），拒绝入库")
    if tris > int(limits["max_triangles"]):
        raise AssetError(
            f"三角面数超过预算：{tris:,} > {int(limits['max_triangles']):,}（请减面或提供 LOD 后再导入）"
        )
    if tris > int(limits["warn_triangles"]):
        warnings.append(
            f"三角面数 {tris:,} 超过建议阈值 {int(limits['warn_triangles']):,}，建议补充 LOD"
        )
    mins = analysis["bbox_min"]
    maxs = analysis["bbox_max"]
    size_m = [maxs[i] - mins[i] for i in range(3)]
    labels = ("X(宽)", "Y(高)", "Z(深)")
    for i in range(3):
        value = size_m[i]
        if not math.isfinite(value) or value <= 0:
            raise AssetError(
                f"包围盒退化：{labels[i]} 方向尺寸为 0（空模型、单面片未加厚或顶点共面），拒绝入库"
            )
        mm = value * 1000.0
        if mm < float(limits["min_axis_mm"]):
            raise AssetError(
                f"尺寸过小不合理：{labels[i]} = {mm:.2f} mm < {float(limits['min_axis_mm']):g} mm"
            )
        if mm > float(limits["max_axis_mm"]):
            raise AssetError(
                f"尺寸过大不合理：{labels[i]} = {mm:.1f} mm > {float(limits['max_axis_mm']):.0f} mm（常见原因：按毫米建模却未换算为 glTF 米，或尺寸未归一）"
            )
    measured = {
        "width": round(size_m[0] * 1000.0, 1),
        "depth": round(size_m[2] * 1000.0, 1),
        "height": round(size_m[1] * 1000.0, 1),
    }
    if declared is not None:
        for key in ("width", "depth", "height"):
            tol = max(
                float(limits["dimension_tolerance_mm"]),
                float(limits["dimension_tolerance_ratio"]) * float(declared[key]),
            )
            diff = float(declared[key]) - measured[key]
            if abs(diff) > tol:
                raise AssetError(
                    f"声明尺寸与实测包围盒不一致：dimensions_mm={declared}，实测 W×D×H={measured}（{key} 相差 {diff:+.1f} mm，容差 {tol:.0f} mm）；"
                    "请检查单位、up_axis/front_axis 或重新量测"
                )
    return warnings


def _pivot_check(analysis: dict, pivot: dict, limits: dict) -> dict:
    mn = [v * 1000.0 for v in analysis["bbox_min"]]
    mx = [v * 1000.0 for v in analysis["bbox_max"]]
    cx, cy, cz = ((mn[i] + mx[i]) / 2.0 for i in range(3))
    gtol = float(limits["pivot_ground_tolerance_mm"])
    ctol = float(limits["pivot_center_tolerance_mm"])
    grounded = abs(mn[1]) <= gtol
    centered_xz = abs(cx) <= ctol and abs(cz) <= ctol
    centered = centered_xz and abs(cy) <= ctol
    mode = pivot.get("mode")
    if mode == "bottom_center" and not (grounded and centered_xz):
        raise AssetError(
            f"pivot 校验失败：声明 bottom_center，但实测 min_y={mn[1]:.1f} mm、XZ 中心=({cx:.1f}, {cz:.1f}) mm；"
            f"容差：落地 {gtol:.0f} mm、居中 {ctol:.0f} mm。请先把原点移到包围盒底面中心并落地"
        )
    if mode == "center" and not centered:
        raise AssetError(
            f"pivot 校验失败：声明 center，但实测包围盒中心=({cx:.1f}, {cy:.1f}, {cz:.1f}) mm，超出容差 {ctol:.0f} mm"
        )
    return {
        "declared_mode": mode,
        "min_y_mm": round(mn[1], 1),
        "center_x_mm": round(cx, 1),
        "center_y_mm": round(cy, 1),
        "center_z_mm": round(cz, 1),
        "grounded": grounded,
        "centered_xz": centered_xz,
        "aligned": grounded and centered_xz,
    }


# ---------------------------------------------------------------------------
# Manifest initialization, reading and writing
# ---------------------------------------------------------------------------
NEEDED_METADATA = [
    "platform",
    "shop_name",
    "product_title",
    "sku_code",
    "product_url",
    "authorization_status",
    "capture_date",
    "conversion_method",
    "unit",
    "up_axis",
    "front_axis",
    "dimensions_mm",
    "pivot",
    "license",
]


def _requirement(
    req_id: str,
    label: str,
    category: str,
    priority: str,
    required: bool,
    coverage: str,
    placeholder_refs: list[str],
    envelope: dict,
    note: str,
) -> dict:
    return {
        "requirement_id": req_id,
        "category": category,
        "label": label,
        "priority": priority,
        "required": required,
        "status": "pending_user_supplied",
        "accepted_source_types": [
            "taobao_real_product",
            "photogrammetry",
            "measured_scan",
            "cc0_scan",
            "cc_by_model",
        ],
        "expected_envelope_mm": envelope,
        "current_coverage": coverage,
        "placeholder_refs": placeholder_refs,
        "needed_metadata": NEEDED_METADATA,
        "note": note,
    }


# Catalog IDs / category bindings that satisfy each requirement.  The map is
# deliberately explicit: a generic `category:chair` replacement must not be
# reported as covering the dining-chair requirement unless it binds to the
# catalog slot or the dedicated category key.
REQUIREMENT_COVERAGE = {
    "sofa_main": {
        "catalog_ids": {"sofa_3seat_modern", "sofa_case_modular_2800", "sofa_case_compact_1960"},
        "categories": {"sofa"},
    },
    "bed_double": {
        "catalog_ids": {
            "bed_queen_soft",
            "bed_case_master_2300",
            "bed_case_guest_2120",
            "bed_case_guest_2000",
            "bed_case_guest_1800",
        },
        "categories": {"bed"},
    },
    "dining_table": {
        "catalog_ids": {"dining_table_6", "dining_table_case_8"},
        "categories": {"dining_table"},
    },
    "dining_chair": {
        "catalog_ids": {"dining_chair_case"},
        "categories": {"dining_chair"},
    },
    "tv_cabinet": {
        "catalog_ids": {"tv_cabinet_1800"},
        "categories": {"tv_cabinet"},
    },
    "wardrobe_or_kitchen_cabinet": {
        "catalog_ids": {"wardrobe_2400", "kitchen_base_1800", "bath_vanity_900"},
        "categories": {"wardrobe_or_kitchen_cabinet", "wardrobe", "kitchen_cabinet"},
    },
    "rug": {"catalog_ids": set(), "categories": {"rug"}},
    "curtain": {"catalog_ids": set(), "categories": {"curtain"}},
    "lighting": {
        "catalog_ids": {"table_lamp_warm"},
        "categories": {"lighting", "table_lamp"},
    },
    "decor_accessories": {
        "catalog_ids": set(),
        "categories": {"decor", "decor_accessories"},
    },
    "coffee_table": {
        "catalog_ids": {"coffee_table_stone"},
        "categories": {"coffee_table"},
    },
    "lounge_chair": {
        "catalog_ids": {"lounge_chair"},
        "categories": {"lounge_chair"},
    },
    "side_table": {"catalog_ids": set(), "categories": {"side_table"}},
    "potted_plant": {"catalog_ids": set(), "categories": {"potted_plant"}},
}


def _sync_requirements(manifest: dict) -> None:
    """Recompute requirement coverage from render-eligible approved assets."""
    reqs = manifest.get("requirements")
    if not isinstance(reqs, list):
        return
    assets = manifest.get("assets") if isinstance(manifest.get("assets"), dict) else {}
    eligible = [
        (aid, entry)
        for aid, entry in assets.items()
        if isinstance(entry, dict)
        and entry.get("review_status") == "approved"
        and isinstance(entry.get("render_gate"), dict)
        and entry["render_gate"].get("eligible") is True
    ]
    for req in reqs:
        if not isinstance(req, dict):
            continue
        rid = req.get("requirement_id")
        coverage = REQUIREMENT_COVERAGE.get(rid)
        if not coverage:
            continue
        matched: list[str] = []
        for aid, entry in eligible:
            ids = {item for item in (entry.get("bind_catalog_ids") or []) if isinstance(item, str)}
            cats = {item for item in (entry.get("bind_categories") or []) if isinstance(item, str)}
            if ids & coverage["catalog_ids"] or cats & coverage["categories"]:
                matched.append(aid)
        if matched:
            req["status"] = "supplied"
            req["covered_by"] = sorted(matched)
        else:
            req["status"] = "pending_user_supplied"
            req.pop("covered_by", None)


def _build_requirements() -> list[dict]:
    def env(w, d, h):
        return {"width": list(w), "depth": list(d), "height": list(h)}

    return [
        _requirement(
            "sofa_main",
            "主沙发",
            "sofa_main",
            "P0",
            True,
            "procedural_only",
            [],
            env((2200, 3200), (850, 1050), (700, 950)),
            "客厅三人位/直排或模块沙发。当前仅 workbench 程序化几何，是写实感缺口最大的 hero 资产。",
        ),
        _requirement(
            "bed_double",
            "双人床",
            "bed_double",
            "P0",
            True,
            "procedural_only",
            [],
            env((1500, 2200), (2000, 2300), (900, 1300)),
            "1.5 m / 1.8 m 床架（含床头与床垫示意）。当前仅程序化几何。",
        ),
        _requirement(
            "dining_table",
            "餐桌",
            "dining_table",
            "P0",
            True,
            "procedural_only",
            [],
            env((1400, 2200), (800, 1000), (720, 780)),
            "四人/六人餐桌。当前仅程序化几何。",
        ),
        _requirement(
            "dining_chair",
            "餐椅",
            "dining_chair",
            "P0",
            True,
            "placeholder_scan_only",
            ["modern_arm_chair_01"],
            env((450, 600), (480, 620), (780, 950)),
            "现有 Poly Haven CC0 单椅仅作写实占位，不是在售餐椅，也不代表任何淘宝/天猫商品。",
        ),
        _requirement(
            "tv_cabinet",
            "电视柜",
            "tv_cabinet",
            "P1",
            True,
            "placeholder_scan_only",
            ["modern_wooden_cabinet"],
            env((1600, 2600), (380, 500), (420, 750)),
            "现有 CC0 格栅门边柜作电视柜占位；实际在售电视柜需用户提供。",
        ),
        _requirement(
            "wardrobe_or_kitchen_cabinet",
            "衣柜/厨柜",
            "wardrobe_or_kitchen_cabinet",
            "P0",
            True,
            "procedural_only",
            [],
            env((1200, 3600), (550, 650), (2100, 2600)),
            "定制硬装柜体（衣柜、橱柜、浴室柜等）。可提供门板/柜体单件 GLB，或整组定制模型。",
        ),
        _requirement(
            "rug",
            "地毯",
            "rug",
            "P1",
            True,
            "procedural_only",
            [],
            env((1600, 3000), (2300, 4000), (5, 40)),
            "客厅/餐厅地毯。必须是加厚实体（H≥5 mm），零厚度单面片会因包围盒退化被拒绝。",
        ),
        _requirement(
            "curtain",
            "窗帘",
            "curtain",
            "P1",
            True,
            "procedural_only",
            [],
            env((1200, 3000), (80, 300), (2300, 2800)),
            "布帘/纱帘，可提供成对左右帘或单幅；当前为程序化几何。",
        ),
        _requirement(
            "lighting",
            "灯具",
            "lighting",
            "P1",
            True,
            "placeholder_scan_only",
            ["modern_ceiling_lamp_01"],
            env((200, 1500), (200, 1500), (150, 1200)),
            "现有 CC0 吊灯仅覆盖餐厅吊灯；筒灯、壁灯、台灯、落地灯仍为程序化。",
        ),
        _requirement(
            "decor_accessories",
            "饰品",
            "decor_accessories",
            "P2",
            True,
            "placeholder_scan_only",
            ["side_table_01", "potted_plant_04"],
            env((80, 600), (80, 600), (80, 900)),
            "花瓶、摆件、书籍、果盘、绿植等软装饰品；现有 CC0 边几+多肉盆栽仅作占位。",
        ),
        _requirement(
            "coffee_table",
            "茶几",
            "coffee_table",
            "P2",
            False,
            "placeholder_scan_only",
            ["modern_coffee_table_01"],
            env((900, 1400), (500, 800), (350, 480)),
            "可选补充。现有 CC0 石面茶几作占位。",
        ),
        _requirement(
            "lounge_chair",
            "休闲椅",
            "lounge_chair",
            "P2",
            False,
            "placeholder_scan_only",
            ["mid_century_lounge_chair"],
            env((650, 900), (750, 950), (700, 950)),
            "可选补充。现有 CC0 干邑棕皮休闲椅作占位。",
        ),
        _requirement(
            "side_table",
            "边几",
            "side_table",
            "P2",
            False,
            "placeholder_scan_only",
            ["side_table_01"],
            env((400, 650), (400, 650), (450, 650)),
            "可选补充。现有 CC0 橡木边几作占位。",
        ),
        _requirement(
            "potted_plant",
            "绿植盆栽",
            "potted_plant",
            "P2",
            False,
            "placeholder_scan_only",
            ["potted_plant_04"],
            env((120, 400), (120, 400), (200, 600)),
            "可选补充。现有 CC0 多肉盆栽作占位。",
        ),
    ]


def _build_cc0_placeholders() -> dict:
    if not MODEL_LIBRARY.is_file():
        return {}
    try:
        lib = _read_json(MODEL_LIBRARY, "CC0 模型清单")
    except AssetError:
        return {}
    out: dict[str, dict] = {}
    for model_id, model in (lib.get("models") or {}).items():
        if not isinstance(model, dict):
            continue
        gltf_rec = next(
            (f for f in model.get("files", []) if isinstance(f, dict) and f.get("kind") == "gltf"),
            None,
        )
        entry = model.get("entry")
        out[model_id] = {
            "asset_id": model_id,
            "source_type": "cc0_scan",
            "role": "placeholder_scan",
            "is_taobao": False,
            "is_real_product": False,
            "source": model.get("source", "Poly Haven"),
            "source_url": model.get("source_url"),
            "author": model.get("author"),
            "license": model.get("license", "CC0-1.0"),
            "entry": entry,
            "web_url": "/assets/" + entry if isinstance(entry, str) else None,
            "sha256": gltf_rec.get("sha256") if gltf_rec else None,
            "triangles": model.get("triangles"),
            "total_bytes": model.get("total_bytes"),
            "asset_ref": f"model_library.json#models.{model_id}",
            "note": "现有 Poly Haven CC0 写实占位模型（source_type=cc0_scan），不是淘宝/天猫商品，不代表任何在售 SKU，也不满足真实商品需求。",
        }
    return out


def _policy_text() -> dict[str, str]:
    return {
        "copyright": "淘宝/天猫店铺的商品图、详情页素材、3D 模型与摄影测量成果的版权归商家或权利人所有；CC-BY 模型仍归原作者所有，必须保留署名与许可说明。",
        "admission": "淘宝/天猫真实商品模型只有用户主动提供、并在元数据中声明有权使用（authorization_status=user_supplied_authorized）才可入库；CC0 / CC-BY 开放许可的真实资产须分别以 authorization_status=cc0 / cc_by 登记并附来源与许可证据；未提供或授权未确认时，requirements 中只保留 status=pending_user_supplied，assets 中不得出现对应条目。",
        "no_scraping": "本管线不联网、不访问也不自动抓取淘宝/天猫或任何电商站点，不下载商品图或模型。",
        "no_fabrication": "不得伪造店铺名、商品标题、SKU、商品链接、价格、授权状态、采集日期或实测数据；技术字段一律由模型文件实测得出。",
        "authorization": "所有入库资产必须提供 authorization_evidence（授权书/聊天记录/购买凭证/CC-BY 来源与许可页的文件路径+SHA-256 或说明）、license_scope（allowed_commercial_use / allowed_derivative / allowed_redistribution / territory / expires_at）、authorized_by。CC-BY 还必须在 license 中写明 CC-BY 并保留署名；只有 approved 且 render_gate.eligible=true 的条目允许进入工作台渲染；缺少任一授权材料、许可到期或被 --revoke 撤回的条目不得保持 approved。",
        "review": "导入成功仅表示自动校验通过（review_status=auto_validated）；人工核对授权凭证与外观后可用 --approve 标记 approved（同时写入 reviewed_by / reviewed_at）。approved 条目不会被本工具覆盖；--revoke 可撤回并置为 revoked，保留审计记录且不再渲染。",
        "thumbnails": "商品缩略图/图片（product_images）版权归原权利人所有：每张图片必须标注 copyright 与 license_scope，随资产复制到 product_images/ 并记录 SHA-256；未提供时为空数组，导入器不抓取任何商品图，也不得用商家图片冒充自有素材。",
        "placeholders": "cc0_placeholders 仅引用仓库已有 Poly Haven CC0 模型作写实占位（source_type=cc0_scan, is_taobao=false），不是淘宝/天猫商品，也不满足任何真实商品需求。",
    }


def _status_legend() -> dict[str, str]:
    return {
        "awaiting_user_assets": "尚未导入任何真实资产；assets 为空，仅保留需求清单与 CC0 占位引用。",
        "user_assets_registered": "至少有一个真实资产（用户授权、CC-BY 或 CC0 开放许可）通过校验并登记到 assets；请查看每条资产的 review_status。",
    }


def _initial_manifest(now: str) -> dict:
    manifest = {
        "schema": MANIFEST_SCHEMA,
        "version": 1,
        "generated_by": "scripts/import_real_asset.py",
        "importer_version": IMPORTER_VERSION,
        "updated_at": now,
        "status": "awaiting_user_assets",
        "status_legend": _status_legend(),
        "policy": _policy_text(),
        "limits": dict(DEFAULT_LIMITS),
        "counts": {},
        "web_binding": {
            "library_dir": "src/residential_design/web/assets/real_products",
            "web_base": "/assets/assets/real_products",
            "entry_url_pattern": "/assets/assets/real_products/<asset_id>/<file>",
            "workbench_note": "workbench.js 的 MODEL_LIBRARY 绑定由 lead 合入；本清单只提供 entry/web_url 与 workbench_hint，导入器不直接修改 workbench.js。",
            "render_rule": "仅当资产 status == 'approved' 且 render_gate.eligible == true 且 authorization_status != 'revoked' 且 license_scope.expires_at 未过期时才可绑定/渲染；revoked/expired/pending/auto_validated 一律不渲染，回退程序化几何；cc0_placeholders 永不视为 approved 真实商品。",
        },
        "assets": {},
        "cc0_placeholders": _build_cc0_placeholders(),
        "requirements_note": "以下为期望由用户提供真实商品模型的品类清单；status=pending_user_supplied 表示尚未提供，不代表任何具体商品、SKU、店铺或链接。expected_envelope_mm 只是规划参考尺寸范围，不是商品参数。",
        "requirements": _build_requirements(),
    }
    _refresh_manifest(manifest, now)
    return manifest


def _refresh_manifest(manifest: dict, now: str) -> None:
    """Recompute authorization status, render gate and counts.

    Downgrade rules: an approved entry missing authorization material -> pending; if license_scope.expires_at has passed -> expired;
    revoked entries stay revoked, are not re-approved and only remain as audit records. pending/expired/revoked always have
    render_gate.eligible = false.
    """
    today = now[:10]
    assets = manifest.get("assets") or {}
    for entry in assets.values():
        if not isinstance(entry, dict):
            continue
        # Restore deleted authorization field keys so downgraded pending/expired entries remain structurally complete audit records.
        for key, default in (
            ("authorization_evidence", None),
            ("license_scope", None),
            ("authorized_by", None),
            ("authorized_at", None),
            ("product_images", []),
        ):
            if key not in entry:
                entry[key] = default
        rs = entry.get("review_status")
        auth = entry.get("authorization_status")
        if rs == "revoked" or auth == "revoked":
            entry["review_status"] = "revoked"
            entry["status"] = "revoked"
            entry["render_gate"] = _render_gate(entry, today)
            continue
        missing, reasons, expired = _authorization_package_issues(entry, today)
        if expired:
            if rs != "expired":
                entry["review_status"] = "expired"
                entry["status"] = "expired"
                entry["status_reason"] = (
                    f"license_scope.expires_at={(entry.get('license_scope') or {}).get('expires_at')} 已到期"
                )
            entry.pop("pending_reason", None)
        elif missing or reasons:
            if rs in ("approved", "auto_validated", "expired"):
                entry["review_status"] = "pending"
                entry["status"] = "pending"
                entry["pending_reason"] = "授权材料不完整：" + "；".join([*missing, *reasons])
                entry.pop("reviewed_by", None)
                entry.pop("reviewed_at", None)
            entry.pop("status_reason", None)
        else:
            entry.pop("pending_reason", None)
            if rs != "expired":
                entry.pop("status_reason", None)
            entry["status"] = rs if rs in REVIEW_STATUSES else "pending"
        gate = _render_gate(entry, today)
        if entry.get("review_status") == "approved" and not gate["eligible"]:
            new_status = "expired" if gate["state"] == "expired" else "pending"
            entry["review_status"] = new_status
            entry["status"] = new_status
            entry["pending_reason"] = "；".join(gate["reasons"])
            entry.pop("reviewed_by", None)
            entry.pop("reviewed_at", None)
            gate = _render_gate(entry, today)
        entry["render_gate"] = gate
    _sync_requirements(manifest)
    by_type: dict[str, int] = {}
    for entry in assets.values():
        if isinstance(entry, dict):
            st = str(entry.get("source_type"))
            by_type[st] = by_type.get(st, 0) + 1
    reqs = manifest.get("requirements") or []
    statuses = [e.get("review_status") for e in assets.values() if isinstance(e, dict)]
    manifest["limits"] = dict(DEFAULT_LIMITS)
    manifest["counts"] = {
        "assets": len(assets),
        "approved": statuses.count("approved"),
        "auto_validated": statuses.count("auto_validated"),
        "pending": statuses.count("pending"),
        "expired": statuses.count("expired"),
        "revoked": statuses.count("revoked"),
        "render_eligible": sum(
            1
            for e in assets.values()
            if isinstance(e, dict)
            and isinstance(e.get("render_gate"), dict)
            and e["render_gate"].get("eligible") is True
        ),
        "by_source_type": dict(sorted(by_type.items())),
        "cc0_placeholders": len(manifest.get("cc0_placeholders") or {}),
        "requirements_total": len(reqs),
        "requirements_required": sum(1 for r in reqs if isinstance(r, dict) and r.get("required")),
        "requirements_pending_user_supplied": sum(
            1 for r in reqs if isinstance(r, dict) and r.get("status") == "pending_user_supplied"
        ),
    }
    manifest["status"] = "awaiting_user_assets" if not assets else "user_assets_registered"
    manifest["policy"] = _policy_text()
    manifest["status_legend"] = _status_legend()
    manifest["updated_at"] = now


def _load_manifest(path: Path) -> dict | None:
    if not path.is_file():
        return None
    data = _read_json(path, "资产清单")
    if not isinstance(data, dict) or data.get("schema") != MANIFEST_SCHEMA:
        raise AssetError(f"清单 schema 不匹配（期望 {MANIFEST_SCHEMA}）：{path}")
    if not isinstance(data.get("assets"), dict):
        raise AssetError("清单缺少 assets 对象")
    return data


def _write_manifest(path: Path, manifest: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(manifest, ensure_ascii=False, indent=2) + "\n"
    fd, tmp_name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


# ---------------------------------------------------------------------------
# Draft template (auto mode: when provenance/authorization confirmation is missing, write a draft only and do not register it)
# ---------------------------------------------------------------------------
def _draft_template(merged: dict, stem: str, analysis: dict, issue: str, today: str) -> dict:
    measured = {
        "triangles": analysis["triangles"],
        "measured_dimensions_mm": {
            "width": round(analysis["bbox_size"][0] * 1000.0, 1),
            "depth": round(analysis["bbox_size"][2] * 1000.0, 1),
            "height": round(analysis["bbox_size"][1] * 1000.0, 1),
        },
        "min_y_mm": round(analysis["bbox_min"][1] * 1000.0, 1),
        "sha256": analysis["sha256"],
        "texture_count": len(analysis["textures"]),
        "format": analysis["format"],
    }
    template: dict = {
        "_template_note": "自动模式未能确认来源/授权，未写入 manifest。请补全本文件并另存为 <模型文件名>.meta.json（与模型同目录），再重新运行 import_real_asset.py --auto。",
        "_issues": [issue],
        "_measured": measured,
        "asset_id": merged.get("asset_id") or ("user_" + _slugify(stem)),
        "source_type": merged.get("source_type"),
        "platform": merged.get("platform"),
        "shop_name": merged.get("shop_name"),
        "product_title": merged.get("product_title"),
        "sku_code": merged.get("sku_code"),
        "product_url": merged.get("product_url"),
        "price_cny": merged.get("price_cny"),
        "authorization_status": merged.get("authorization_status") or "pending",
        "authorization_note": merged.get("authorization_note") or "",
        "authorization_evidence": merged.get("authorization_evidence"),
        "license_scope": merged.get("license_scope"),
        "authorized_by": merged.get("authorized_by") or "",
        "authorized_at": merged.get("authorized_at"),
        "product_images": merged.get("product_images") or [],
        "capture_date": merged.get("capture_date") or "",
        "conversion_method": merged.get("conversion_method"),
        "unit": "mm",
        "up_axis": "+Y",
        "front_axis": merged.get("front_axis"),
        "dimensions_mm": merged.get("dimensions_mm"),
        "pivot": merged.get("pivot") or {"mode": "bottom_center", "x_mm": 0, "y_mm": 0, "z_mm": 0},
        "lod_levels": merged.get("lod_levels"),
        "license": merged.get("license") or "",
        "notes": merged.get("notes") or "",
    }
    return template


def _write_draft(
    drafts_dir: Path, stem: str, merged: dict, analysis: dict, issue: str, today: str
) -> Path:
    drafts_dir.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r"[^\w.-]+", "_", stem, flags=re.UNICODE).strip("._") or "asset"
    target = drafts_dir / f"{safe}.meta.template.json"
    template = _draft_template(merged, stem, analysis, issue, today)
    target.write_text(json.dumps(template, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return target


# ---------------------------------------------------------------------------
# Main import pipeline
# ---------------------------------------------------------------------------
def _rotation_offset(front_axis: str) -> int:
    return FRONT_ROTATION_DEG.get(front_axis, 0)


def _entries_equivalent(existing: dict, candidate: dict) -> bool:
    def stable(entry: dict) -> dict:
        return {k: v for k, v in entry.items() if k not in VOLATILE_ENTRY_KEYS}

    return stable(existing) == stable(candidate)


def _import_single(
    input_path: Path,
    meta: dict,
    *,
    defaults: dict | None,
    auto: bool,
    manifest_path: Path,
    library_dir: Path,
    drafts_dir: Path,
    limits: dict,
    dry_run: bool,
    force: bool,
    now: str,
    meta_dir: Path | None = None,
) -> dict:
    input_path = Path(input_path).resolve()
    if not input_path.is_file():
        raise AssetError(f"输入文件不存在：{input_path}")
    if input_path.suffix.lower() not in MODEL_EXTENSIONS:
        raise AssetError(f"仅支持 .glb / .gltf 输入，收到：{input_path.name}")
    source_dir = input_path.parent
    analysis = analyze_model(input_path, limits, rel_root=source_dir)
    merged: dict = {}
    if isinstance(defaults, dict):
        merged.update(defaults)
    embedded = analysis.get("embedded_meta")
    if isinstance(embedded, dict):
        merged.update(embedded)
    if isinstance(meta, dict):
        merged.update(meta)
    try:
        norm = _normalize_meta(
            merged,
            stem=input_path.stem,
            auto=auto,
            today=now[:10],
            meta_dir=meta_dir if meta_dir is not None else source_dir,
            limits=limits,
        )
    except AssetError as exc:
        if not auto:
            raise
        draft_path = None
        if not dry_run:
            draft_path = _write_draft(
                drafts_dir, input_path.stem, merged, analysis, str(exc), now[:10]
            )
        return {
            "ok": False,
            "action": "needs_metadata",
            "input": str(input_path),
            "asset_id": merged.get("asset_id") if isinstance(merged.get("asset_id"), str) else None,
            "issues": [str(exc)],
            "draft": str(draft_path) if draft_path else None,
        }
    fields = norm["fields"]
    image_sources: dict[str, Path] = norm.get("image_sources") or {}
    warnings: list[str] = list(norm["warnings"]) + list(analysis["warnings"])
    asset_id = fields["asset_id"]
    declared = fields["dimensions_mm"]

    warnings += _validate_geometry(analysis, declared, limits)
    size_mm = [round(v * 1000.0, 1) for v in analysis["bbox_size"]]
    min_mm = [round(v * 1000.0, 1) for v in analysis["bbox_min"]]
    max_mm = [round(v * 1000.0, 1) for v in analysis["bbox_max"]]
    measured = {"width": size_mm[0], "depth": size_mm[2], "height": size_mm[1]}
    dims = declared or dict(measured)
    delta = (
        {k: round(float(dims[k]) - measured[k], 1) for k in ("width", "depth", "height")}
        if declared
        else None
    )
    pivot_check = _pivot_check(analysis, fields["pivot"], limits)
    if fields["pivot"]["mode"] == "authored" and not pivot_check["aligned"]:
        warnings.append(
            f"pivot.mode=authored 且模型未落地/未居中（min_y={pivot_check['min_y_mm']} mm）；workbench 绑定时需设置 y_offset_m，或重新归一 pivot=bottom_center"
        )

    # ---- File inventory and LOD ----
    files_map: dict[str, dict] = {}

    def _add_files(an: dict, level: int) -> None:
        for rel, rec in an["files"].items():
            if not _is_safe_rel(rel):
                raise AssetError(f"资源相对路径非法：{rel!r}")
            if rel in files_map:
                if (
                    files_map[rel]["sha256"] != rec["sha256"]
                    or files_map[rel]["bytes"] != rec["bytes"]
                ):
                    raise AssetError(f"LOD 引用的资源 {rel} 与主模型同名但内容不同，请分目录存放")
                continue
            files_map[rel] = {
                "path": rel,
                "kind": rec["kind"],
                "lod_level": level,
                "bytes": rec["bytes"],
                "sha256": rec["sha256"],
            }

    primary_label = "LOD0"
    lods: list[dict] = []
    primary_lod = {
        "level": 0,
        "label": primary_label,
        "file": analysis["main_rel"],
        "triangles": analysis["triangles"],
        "bytes": analysis["bytes"],
        "sha256": analysis["sha256"],
        "primary": True,
    }
    lods.append(primary_lod)
    _add_files(analysis, 0)
    for decl in norm["lod_decls"]:
        file_value = decl.get("file")
        if not file_value:
            if decl.get("level") == 0 and decl.get("label"):
                primary_lod["label"] = decl["label"]
            continue
        lod_path = (source_dir / file_value).resolve()
        try:
            lod_path.relative_to(source_dir.resolve())
        except ValueError:
            raise AssetError(f"lod_levels[].file 必须位于主模型所在目录内：{file_value}") from None
        if lod_path == input_path or decl["level"] == 0:
            if lod_path == input_path:
                if decl.get("label"):
                    primary_lod["label"] = decl["label"]
                continue
            raise AssetError("LOD level 0 由主输入文件占用；额外 LOD 请使用 level ≥ 1")
        if not lod_path.is_file():
            raise AssetError(f"LOD 文件不存在：{file_value}")
        if any(lod["level"] == decl["level"] for lod in lods):
            raise AssetError(f"lod_levels 中 level={decl['level']} 重复")
        if lod_path.suffix.lower() not in MODEL_EXTENSIONS:
            raise AssetError(f"LOD 文件仅支持 .glb / .gltf：{file_value}")
        lod_an = analyze_model(lod_path, limits, rel_root=source_dir)
        if lod_an["triangles"] > int(limits["max_triangles"]):
            raise AssetError(
                f"LOD{decl['level']} 三角面数超过预算：{lod_an['triangles']:,} > {int(limits['max_triangles']):,}"
            )
        lods.append(
            {
                "level": decl["level"],
                "label": decl.get("label") or f"LOD{decl['level']}",
                "file": lod_an["main_rel"],
                "triangles": lod_an["triangles"],
                "bytes": lod_an["bytes"],
                "sha256": lod_an["sha256"],
                "primary": False,
            }
        )
        _add_files(lod_an, decl["level"])
    lods.sort(key=lambda r: r["level"])
    for image in fields["product_images"]:
        rel = image["path"]
        if rel in files_map:
            raise AssetError(f"商品图片路径与模型资源冲突：{rel}")
        files_map[rel] = {
            "path": rel,
            "kind": "image",
            "lod_level": 0,
            "bytes": image["bytes"],
            "sha256": image["sha256"],
        }
    files_list = sorted(files_map.values(), key=lambda r: (r["lod_level"], r["path"]))
    package_bytes = sum(int(r["bytes"]) for r in files_list)
    if package_bytes > int(limits["max_package_bytes"]):
        raise AssetError(
            f"资产包总大小超上限：{package_bytes:,} B > {int(limits['max_package_bytes']):,} B（模型+外部缓冲+贴图+LOD+商品图片）"
        )
    package_sha = _package_digest(files_list)

    entry_rel = f"assets/real_products/{asset_id}/{analysis['main_rel']}"
    entry: dict = {
        "schema": ASSET_SCHEMA,
        "asset_id": asset_id,
        "source_type": fields["source_type"],
        "is_taobao": fields["is_taobao"],
        "platform": fields["platform"],
        "shop_name": fields["shop_name"],
        "product_title": fields["product_title"],
        "sku_code": fields["sku_code"],
        "product_url": fields["product_url"],
        "price_cny": fields["price_cny"],
        "authorization_status": fields["authorization_status"],
        "authorization_note": fields["authorization_note"],
        "authorization_evidence": fields["authorization_evidence"],
        "license_scope": fields["license_scope"],
        "authorized_by": fields["authorized_by"],
        "authorized_at": fields["authorized_at"],
        "product_images": fields["product_images"],
        "capture_date": fields["capture_date"],
        "conversion_method": fields["conversion_method"],
        "unit": "mm",
        "up_axis": "+Y",
        "front_axis": fields["front_axis"],
        "dimensions_mm": {k: round(float(dims[k]), 1) for k in ("width", "depth", "height")},
        "measured_dimensions_mm": measured,
        "dimension_delta_mm": delta,
        "dimensions_source": "declared" if declared else "measured",
        "pivot": fields["pivot"],
        "pivot_check": pivot_check,
        "bbox": {
            "min_mm": min_mm,
            "max_mm": max_mm,
            "size_mm": size_mm,
            "space": "default scene world space (+Y up); glTF meters × 1000 = mm",
        },
        "lod_levels": lods,
        "triangle_count": analysis["triangles"],
        "unique_mesh_triangles": analysis["unique_mesh_triangles"],
        "texture_resolution": analysis["texture_resolution"],
        "texture_resolutions": analysis["texture_resolutions"],
        "material_slots": analysis["material_slots"],
        "license": fields["license"],
        "notes": fields["notes"],
        "status": "auto_validated",
        "review_status": "auto_validated",
        "format": analysis["format"],
        "entry": entry_rel,
        "web_url": "/assets/" + entry_rel,
        "source_filename": input_path.name,
        "sha256": analysis["sha256"],
        "bytes": analysis["bytes"],
        "package_sha256": package_sha,
        "package_bytes": package_bytes,
        "file_count": len(files_list),
        "files": files_list,
        "textures": analysis["textures"],
        "mesh_count": analysis["mesh_count"],
        "node_instances": analysis["node_instances"],
        "primitive_count": analysis["primitive_count"],
        "extensions_used": analysis["extensions_used"],
        "extensions_required": analysis["extensions_required"],
        "generator": analysis["generator"],
        "workbench_hint": {
            "rotation_offset_deg": _rotation_offset(fields["front_axis"]),
            "anchor": "bottom" if pivot_check["grounded"] else "authored",
            "fit": "use declared/measured dimensions_mm; never squash uniformly",
            "web_url": "/assets/" + entry_rel,
        },
        "bind_catalog_ids": fields.get("bind_catalog_ids", []),
        "bind_categories": fields.get("bind_categories", []),
        "warnings": warnings,
        "importer_version": IMPORTER_VERSION,
        "imported_at": now,
    }
    entry["render_gate"] = _render_gate(entry, now[:10])

    manifest = _load_manifest(manifest_path)
    if manifest is None:
        manifest = _initial_manifest(now)
    before_assets = json.dumps(manifest.get("assets") or {}, sort_keys=True, ensure_ascii=False)
    _refresh_manifest(manifest, now)
    manifest_refreshed = (
        json.dumps(manifest["assets"], sort_keys=True, ensure_ascii=False) != before_assets
    )
    assets = manifest["assets"]
    existing = assets.get(asset_id)
    if existing is not None:
        if _entries_equivalent(existing, entry):
            if manifest_refreshed:
                _write_manifest(manifest_path, manifest)
            return {
                "ok": True,
                "action": "unchanged",
                "input": str(input_path),
                "asset": existing,
                "manifest": str(manifest_path),
            }
        if existing.get("review_status") == "approved":
            raise AssetError(
                f"拒绝覆盖已审核资产 {asset_id}（review_status=approved）：内容或元数据与清单不一致。请使用新的 asset_id（如 {asset_id}_v2）登记新版本。"
            )
        if not force:
            raise AssetError(
                f"资产 {asset_id} 已存在且内容/元数据不同；未指定 --force，拒绝覆盖（已审核资产永不被覆盖）"
            )
    action = "updated" if existing is not None else "added"

    dest_root = (library_dir / asset_id).resolve()
    copy_plan: list[tuple[Path, Path, dict]] = []
    for rec in files_list:
        if rec["kind"] == "image":
            src = image_sources[rec["path"]].resolve()
        else:
            src = (source_dir / rec["path"]).resolve()
        dst = dest_root / rec["path"]
        try:
            dst.resolve().relative_to(dest_root)
        except ValueError:
            raise AssetError(f"目标路径越界：{rec['path']!r}") from None
        if dst.exists():
            if dst.resolve() == src:
                continue
            if (
                dst.is_file()
                and dst.stat().st_size == rec["bytes"]
                and _sha256_file(dst) == rec["sha256"]
            ):
                continue
            if existing is not None and existing.get("review_status") == "approved":
                raise AssetError(f"拒绝覆盖已审核资产 {asset_id} 的目标文件：{rec['path']}")
            if existing is None and not force:
                raise AssetError(f"目标目录已存在不同内容的文件：{dst}；未指定 --force 不会覆盖")
        copy_plan.append((src, dst, rec))

    if dry_run:
        return {
            "ok": True,
            "action": "dry_run",
            "would": action,
            "input": str(input_path),
            "asset": entry,
            "manifest": str(manifest_path),
            "copy_count": len(copy_plan),
        }

    for src, dst, rec in copy_plan:
        dst.parent.mkdir(parents=True, exist_ok=True)
        tmp = dst.with_name(dst.name + ".tmp-import")
        shutil.copyfile(src, tmp)
        os.replace(tmp, dst)
        if _sha256_file(dst) != rec["sha256"]:
            raise AssetError(f"复制后校验失败：{dst}")

    assets[asset_id] = entry
    _refresh_manifest(manifest, now)
    _write_manifest(manifest_path, manifest)
    return {
        "ok": True,
        "action": action,
        "input": str(input_path),
        "asset": entry,
        "manifest": str(manifest_path),
        "copied_files": len(copy_plan),
    }


def _collect_models(path: Path) -> list[Path]:
    if path.is_file():
        return [path] if path.suffix.lower() in MODEL_EXTENSIONS else []
    if not path.is_dir():
        return []
    out: list[Path] = []
    for item in sorted(path.rglob("*")):
        if not item.is_file() or item.suffix.lower() not in MODEL_EXTENSIONS:
            continue
        if item.name.startswith("_") or item.name.startswith("."):
            continue
        rel_parts = item.relative_to(path).parts[:-1]
        if any(part.startswith("_") or part.startswith(".") for part in rel_parts):
            continue
        out.append(item)
    return out


def _find_sidecar(path: Path) -> tuple[dict | None, Path | None]:
    for candidate in (
        path.with_name(path.stem + ".meta.json"),
        path.with_name(path.stem + ".json"),
    ):
        if candidate.is_file():
            data = _read_json(candidate, "sidecar 元数据")
            if not isinstance(data, dict):
                raise AssetError(f"sidecar 元数据必须是 JSON 对象：{candidate.name}")
            return data, candidate
    return None, None


def _load_meta_arg(value: str) -> tuple[dict, Path | None]:
    """Return (metadata object, directory containing the metadata file); for inline JSON the directory is None (relative paths resolve against the model directory)."""
    text = value.strip()
    base_dir: Path | None = None
    if text.startswith("{"):
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise AssetError(
                f"--meta 内联 JSON 解析失败：{exc.msg}（行 {exc.lineno} 列 {exc.colno}）"
            ) from exc
    else:
        path = Path(value).expanduser()
        if not path.is_file():
            raise AssetError(f"--meta 既不是存在的 JSON 文件也不是内联 JSON 对象：{value}")
        data = _read_json(path, "元数据文件")
        base_dir = path.resolve().parent
    if not isinstance(data, dict):
        raise AssetError("--meta 必须是 JSON 对象")
    return data, base_dir


def _lod_referenced_files(models: list[Path]) -> set[Path]:
    """When auto-scanning a directory, skip files already declared as lod_levels[].file by some sidecar."""
    skip: set[Path] = set()
    for model in models:
        try:
            meta, _ = _find_sidecar(model)
        except AssetError:
            continue
        if not isinstance(meta, dict) or not isinstance(meta.get("lod_levels"), list):
            continue
        for item in meta["lod_levels"]:
            if (
                isinstance(item, dict)
                and isinstance(item.get("file"), str)
                and item["file"].strip()
            ):
                target = (model.parent / item["file"].strip().replace("\\", "/")).resolve()
                if target != model.resolve():
                    skip.add(target)
    return skip


def _runtime_limits(args: argparse.Namespace) -> dict:
    limits = dict(DEFAULT_LIMITS)
    limits["max_model_bytes"] = int(args.max_model_bytes)
    limits["max_package_bytes"] = int(args.max_package_bytes)
    limits["max_texture_bytes"] = int(args.max_texture_bytes)
    limits["max_triangles"] = int(args.max_triangles)
    limits["max_axis_mm"] = float(args.max_axis_mm)
    return limits


def run_import(args: argparse.Namespace, limits: dict, now: str) -> dict:
    manifest_path = Path(args.manifest).expanduser().resolve()
    library_dir = Path(args.library_dir).expanduser().resolve()
    drafts_dir = (
        Path(args.drafts_dir).expanduser().resolve() if args.drafts_dir else library_dir / "_drafts"
    )
    dry_run = bool(args.dry_run)
    force = bool(args.force)
    base_meta, base_meta_dir = _load_meta_arg(args.meta) if args.meta else (None, None)

    if args.auto:
        raw_input = Path(args.input).expanduser() if args.input else library_dir / "_incoming"
        if not raw_input.exists():
            raise AssetError(
                f"自动模式的输入不存在：{raw_input}；请用 --input 指定模型文件/目录，或把模型放入 {library_dir / '_incoming'}"
            )
        if raw_input.is_file() and raw_input.suffix.lower() not in MODEL_EXTENSIONS:
            raise AssetError(f"仅支持 .glb / .gltf 输入，收到：{raw_input.name}")
        models = _collect_models(raw_input)
        if not models:
            raise AssetError(f"输入中没有找到 .glb / .gltf 模型：{raw_input}")
        lod_refs = _lod_referenced_files(models)
        results: list[dict] = []
        for model in models:
            if model.resolve() in lod_refs:
                results.append(
                    {
                        "ok": True,
                        "action": "skipped_lod",
                        "input": str(model),
                        "reason": "已被同目录 sidecar 声明为 lod_levels[].file，随主模型一并校验",
                    }
                )
                continue
            try:
                sidecar, sidecar_path = _find_sidecar(model)
                if sidecar_path is not None:
                    meta_dir = sidecar_path.parent
                elif base_meta_dir is not None:
                    meta_dir = base_meta_dir
                else:
                    meta_dir = model.parent
                result = _import_single(
                    model,
                    sidecar or {},
                    defaults=base_meta,
                    auto=True,
                    manifest_path=manifest_path,
                    library_dir=library_dir,
                    drafts_dir=drafts_dir,
                    limits=limits,
                    dry_run=dry_run,
                    force=force,
                    now=now,
                    meta_dir=meta_dir,
                )
            except AssetError as exc:
                result = {"ok": False, "action": "rejected", "input": str(model), "error": str(exc)}
            results.append(result)
        summary = {
            "total": len(results),
            "imported": sum(
                1 for r in results if r.get("ok") and r.get("action") in ("added", "updated")
            ),
            "unchanged": sum(1 for r in results if r.get("ok") and r.get("action") == "unchanged"),
            "dry_run": sum(1 for r in results if r.get("ok") and r.get("action") == "dry_run"),
            "skipped_lod": sum(1 for r in results if r.get("action") == "skipped_lod"),
            "drafts": sum(1 for r in results if r.get("action") == "needs_metadata"),
            "failed": sum(
                1 for r in results if not r.get("ok") and r.get("action") not in ("needs_metadata",)
            ),
        }
        ok = all(r.get("ok") for r in results)
        return {
            "ok": ok,
            "mode": "auto",
            "input": str(raw_input),
            "summary": summary,
            "results": results,
        }

    if not args.input:
        raise AssetError(
            "缺少 --input；或使用 --auto（可配合 --input 目录）、--validate-only、--approve、--init-manifest"
        )
    if base_meta is None:
        raise AssetError(
            "显式导入模式需要 --meta <json 文件或内联 JSON>；自动补全元数据请使用 --auto"
        )
    raw_input = Path(args.input).expanduser()
    if not raw_input.exists():
        raise AssetError(f"输入不存在：{raw_input}")
    if raw_input.is_dir():
        models = _collect_models(raw_input)
        if not models:
            raise AssetError(f"目录中没有找到 .glb / .gltf 模型：{raw_input}")
        if len(models) > 1:
            raise AssetError(
                f"目录中有 {len(models)} 个模型，显式 --meta 只能对应单个模型；多模型批量导入请使用 --auto 并给每个模型放置 <文件名>.meta.json"
            )
        model = models[0]
    else:
        if raw_input.suffix.lower() not in MODEL_EXTENSIONS:
            raise AssetError(f"仅支持 .glb / .gltf 输入，收到：{raw_input.name}")
        model = raw_input
    return _import_single(
        model,
        base_meta,
        defaults=None,
        auto=False,
        manifest_path=manifest_path,
        library_dir=library_dir,
        drafts_dir=drafts_dir,
        limits=limits,
        dry_run=dry_run,
        force=force,
        now=now,
        meta_dir=base_meta_dir if base_meta_dir is not None else model.parent,
    )


# ---------------------------------------------------------------------------
# Manifest validation (--validate-only) and manual review (--approve)
# ---------------------------------------------------------------------------
def _validate_entry(
    asset_id: str, entry: object, library_dir: Path, limits: dict, today: str
) -> list[str]:
    errs: list[str] = []
    if not isinstance(entry, dict):
        return [f"{asset_id}: 条目不是对象"]
    missing = [key for key in REQUIRED_ENTRY_FIELDS if key not in entry]
    if missing:
        errs.append(f"{asset_id}: 缺少字段 {', '.join(missing)}")
    if entry.get("schema") != ASSET_SCHEMA:
        errs.append(f"{asset_id}: schema 应为 {ASSET_SCHEMA}")
    if entry.get("asset_id") != asset_id:
        errs.append(f"{asset_id}: entry.asset_id 与键名不一致")
    if not isinstance(asset_id, str) or not re.fullmatch(r"[a-z][a-z0-9_]{2,63}", asset_id):
        errs.append(f"{asset_id}: asset_id 命名不合规")
    try:
        _validate_source_fields(entry)
    except AssetError as exc:
        errs.append(f"{asset_id}: {exc}")
    if entry.get("role") == "placeholder_scan" or entry.get("is_real_product") is False:
        errs.append(
            f"{asset_id}: CC0 占位模型（placeholder_scan）不得登记为真实商品资产，也不得 approved"
        )
    rs = entry.get("review_status")
    if rs not in REVIEW_STATUSES:
        errs.append(f"{asset_id}: review_status 非法：{rs!r}")
    if entry.get("status") != rs:
        errs.append(
            f"{asset_id}: status 与 review_status 不一致（status={entry.get('status')!r}, review_status={rs!r}）"
        )
    if rs == "approved" and (
        not isinstance(entry.get("reviewed_by"), str)
        or not entry["reviewed_by"].strip()
        or not _is_iso_date(str(entry.get("reviewed_at", ""))[:10])
    ):
        errs.append(f"{asset_id}: approved 条目缺少合法的 reviewed_by/reviewed_at")
    if rs == "revoked":
        revocation = entry.get("revocation")
        if (
            not isinstance(revocation, dict)
            or not isinstance(revocation.get("revoked_at"), str)
            or not revocation["revoked_at"].strip()
            or not isinstance(revocation.get("revoked_by"), str)
            or not revocation["revoked_by"].strip()
            or not isinstance(revocation.get("reason"), str)
            or not revocation["reason"].strip()
        ):
            errs.append(
                f"{asset_id}: revoked 条目缺少完整的审计记录 revocation（revoked_at/revoked_by/reason）"
            )
    pkg_missing, pkg_reasons, pkg_expired = _authorization_package_issues(entry, today)
    if rs in ("approved", "auto_validated"):
        for item in pkg_missing:
            errs.append(f"{asset_id}: 缺少授权材料 {item}（不得 approved）")
        for item in pkg_reasons:
            errs.append(f"{asset_id}: {item}")
    elif rs == "expired":
        if not pkg_expired and not pkg_missing and not pkg_reasons:
            errs.append(f"{asset_id}: review_status=expired 但 license_scope 并未到期")
    elif rs == "revoked":
        for item in pkg_missing:
            errs.append(f"{asset_id}: 已撤回条目缺少授权材料 {item}（审计记录不完整）")
    expected_gate = _render_gate(entry, today)
    if entry.get("render_gate") != expected_gate:
        errs.append(
            f"{asset_id}: render_gate 与当前授权状态不一致（清单 {entry.get('render_gate')!r}，应为 {expected_gate!r}）；请运行 --refresh-status"
        )
    if (
        isinstance(entry.get("authorized_at"), str)
        and entry["authorized_at"]
        and not _is_iso_date(entry["authorized_at"])
    ):
        errs.append(f"{asset_id}: authorized_at 必须为 YYYY-MM-DD 或 null")

    asset_dir = (library_dir / asset_id).resolve()
    files = entry.get("files")
    if not isinstance(files, list) or not files:
        return [*errs, f"{asset_id}: files 为空或不是数组"]
    seen: set[str] = set()
    total = 0
    valid_files: list[dict] = []
    for rec in files:
        if not isinstance(rec, dict):
            errs.append(f"{asset_id}: files 项不是对象")
            continue
        rel = rec.get("path")
        if not _is_safe_rel(rel):
            errs.append(f"{asset_id}: files 含非法路径 {rel!r}")
            continue
        if rel in seen:
            errs.append(f"{asset_id}: files 路径重复 {rel}")
            continue
        seen.add(rel)
        if rec.get("kind") not in ("model", "buffer", "texture", "image"):
            errs.append(f"{asset_id}: files[{rel}].kind 非法：{rec.get('kind')!r}")
        level = rec.get("lod_level", 0)
        if isinstance(level, bool) or not isinstance(level, int) or level < 0:
            errs.append(f"{asset_id}: files[{rel}].lod_level 非法")
        fp = asset_dir / rel
        try:
            fp.resolve().relative_to(asset_dir)
        except ValueError:
            errs.append(f"{asset_id}: 文件越出资产目录 {rel}")
            continue
        if not fp.is_file():
            errs.append(f"{asset_id}: 文件缺失 {rel}")
            continue
        actual_size = fp.stat().st_size
        if actual_size != rec.get("bytes"):
            errs.append(
                f"{asset_id}: {rel} 字节数不符（记录 {rec.get('bytes')}，实际 {actual_size}）"
            )
        actual_sha = _sha256_file(fp)
        if actual_sha != rec.get("sha256"):
            errs.append(f"{asset_id}: {rel} SHA-256 不符（文件被修改或损坏）")
        total += actual_size
        valid_files.append(rec)
    if total != entry.get("package_bytes"):
        errs.append(
            f"{asset_id}: package_bytes 与文件合计不符（记录 {entry.get('package_bytes')}，实际 {total}）"
        )
    if _package_digest(valid_files) != entry.get("package_sha256"):
        errs.append(f"{asset_id}: package_sha256 与文件清单不符")
    if isinstance(entry.get("package_bytes"), int) and entry["package_bytes"] > int(
        limits["max_package_bytes"]
    ):
        errs.append(f"{asset_id}: package_bytes 超过上限 {int(limits['max_package_bytes']):,} B")

    images = entry.get("product_images")
    if not isinstance(images, list):
        errs.append(f"{asset_id}: product_images 必须为数组")
    else:
        annotated: set[str] = set()
        for i, img in enumerate(images):
            where = f"product_images[{i}]"
            if not isinstance(img, dict):
                errs.append(f"{asset_id}: {where} 不是对象")
                continue
            ipath = img.get("path")
            if not _is_safe_rel(ipath) or not str(ipath).startswith("product_images/"):
                errs.append(f"{asset_id}: {where}.path 必须位于 product_images/ 下")
                continue
            annotated.add(str(ipath))
            match = next((r for r in files if isinstance(r, dict) and r.get("path") == ipath), None)
            if match is None or match.get("kind") != "image":
                errs.append(f"{asset_id}: {where}.path {ipath} 未在 files 中登记为 image")
            elif match.get("sha256") != img.get("sha256") or match.get("bytes") != img.get("bytes"):
                errs.append(f"{asset_id}: {where} 的 sha256/bytes 与 files 记录不一致")
            if img.get("role") not in PRODUCT_IMAGE_ROLES:
                errs.append(f"{asset_id}: {where}.role 非法：{img.get('role')!r}")
            if not isinstance(img.get("copyright"), str) or not img["copyright"].strip():
                errs.append(f"{asset_id}: {where} 缺少版权标注 copyright")
            img_missing, img_reasons, _img_expired = _license_scope_issues(
                img.get("license_scope"),
                where=f"{where}.license_scope",
                required_flags=IMAGE_REQUIRED_FLAGS,
                today=today,
            )
            for item in img_missing:
                errs.append(f"{asset_id}: {where} 缺少 {item}")
            for item in img_reasons:
                errs.append(f"{asset_id}: {where} {item}")
        for rec in files:
            if (
                isinstance(rec, dict)
                and rec.get("kind") == "image"
                and rec.get("path") not in annotated
            ):
                errs.append(
                    f"{asset_id}: files 中的图片 {rec.get('path')} 未在 product_images 中标注版权与许可范围"
                )

    src_name = entry.get("source_filename")
    entry_rel = entry.get("entry")
    expected_rel = (
        f"assets/real_products/{asset_id}/{src_name}" if isinstance(src_name, str) else None
    )
    if entry_rel != expected_rel:
        errs.append(f"{asset_id}: entry 路径应为 {expected_rel!r}")
    if entry.get("web_url") != "/assets/" + str(entry_rel):
        errs.append(f"{asset_id}: web_url 与 entry 不一致")
    if not isinstance(src_name, str) or not _is_safe_rel(src_name):
        return [*errs, f"{asset_id}: source_filename 非法"]
    primary = next(
        (
            r
            for r in files
            if isinstance(r, dict)
            and r.get("path") == src_name
            and r.get("kind") == "model"
            and r.get("lod_level") == 0
        ),
        None,
    )
    if primary is None:
        return [
            *errs,
            f"{asset_id}: files 中缺少主模型记录（kind=model, lod_level=0, path={src_name}）",
        ]
    if primary.get("sha256") != entry.get("sha256") or primary.get("bytes") != entry.get("bytes"):
        errs.append(f"{asset_id}: sha256/bytes 与主模型文件记录不一致")
    primary_path = asset_dir / src_name
    if not primary_path.is_file():
        return errs
    try:
        analysis = analyze_model(primary_path, limits, rel_root=asset_dir)
    except AssetError as exc:
        return [*errs, f"{asset_id}: 重新解析模型失败：{exc}"]
    if analysis["sha256"] != entry.get("sha256"):
        errs.append(f"{asset_id}: 主模型 SHA-256 与清单不符")
    if analysis["triangles"] != entry.get("triangle_count"):
        errs.append(
            f"{asset_id}: triangle_count 与实测不符（清单 {entry.get('triangle_count')}，实测 {analysis['triangles']}）"
        )
    if analysis["unique_mesh_triangles"] != entry.get("unique_mesh_triangles"):
        errs.append(f"{asset_id}: unique_mesh_triangles 与实测不符")
    if analysis["mesh_count"] != entry.get("mesh_count"):
        errs.append(f"{asset_id}: mesh_count 与实测不符")
    if analysis["format"] != entry.get("format"):
        errs.append(f"{asset_id}: format 与实测不符")
    if sorted(analysis["extensions_required"]) != sorted(entry.get("extensions_required") or []):
        errs.append(f"{asset_id}: extensions_required 与实测不符")
    bbox = entry.get("bbox")
    if not isinstance(bbox, dict):
        errs.append(f"{asset_id}: bbox 缺失或非法")
    else:
        exp_min = [round(v * 1000.0, 1) for v in analysis["bbox_min"]]
        exp_max = [round(v * 1000.0, 1) for v in analysis["bbox_max"]]
        exp_size = [round(v * 1000.0, 1) for v in analysis["bbox_size"]]
        for key, expected in (("min_mm", exp_min), ("max_mm", exp_max), ("size_mm", exp_size)):
            recorded = bbox.get(key)
            if (
                not isinstance(recorded, list)
                or len(recorded) != 3
                or any(
                    not isinstance(v, (int, float)) or abs(float(v) - float(e)) > 0.11
                    for v, e in zip(recorded, expected, strict=True)
                )
            ):
                errs.append(
                    f"{asset_id}: bbox.{key} 与实测不符（清单 {recorded}，实测 {expected}）"
                )
    exp_measured = {
        "width": round(analysis["bbox_size"][0] * 1000.0, 1),
        "depth": round(analysis["bbox_size"][2] * 1000.0, 1),
        "height": round(analysis["bbox_size"][1] * 1000.0, 1),
    }
    if entry.get("measured_dimensions_mm") != exp_measured:
        errs.append(
            f"{asset_id}: measured_dimensions_mm 与实测不符（清单 {entry.get('measured_dimensions_mm')}，实测 {exp_measured}）"
        )
    if entry.get("texture_resolution") != analysis["texture_resolution"]:
        errs.append(f"{asset_id}: texture_resolution 与实测不符")
    if [s.get("name") for s in entry.get("material_slots", []) if isinstance(s, dict)] != [
        s["name"] for s in analysis["material_slots"]
    ]:
        errs.append(f"{asset_id}: material_slots 与模型实测不一致")
    rec_tex = [
        (t.get("kind"), t.get("path"), t.get("sha256"))
        for t in entry.get("textures", [])
        if isinstance(t, dict)
    ]
    an_tex = [(t["kind"], t["path"], t["sha256"]) for t in analysis["textures"]]
    if rec_tex != an_tex:
        errs.append(f"{asset_id}: textures 与模型实测不一致")
    for rel, rec in analysis["files"].items():
        match = next((r for r in files if isinstance(r, dict) and r.get("path") == rel), None)
        if match is None:
            errs.append(f"{asset_id}: 模型引用的文件 {rel} 未登记在 files 中")
        elif match.get("sha256") != rec["sha256"] or match.get("kind") != rec["kind"]:
            errs.append(f"{asset_id}: 模型引用的文件 {rel} 登记信息与实测不符")
    try:
        _validate_geometry(analysis, entry.get("dimensions_mm"), limits)
    except AssetError as exc:
        errs.append(f"{asset_id}: {exc}")
    try:
        if isinstance(entry.get("pivot"), dict):
            _pivot_check(analysis, entry["pivot"], limits)
        else:
            errs.append(f"{asset_id}: pivot 非法")
    except AssetError as exc:
        errs.append(f"{asset_id}: {exc}")

    lods = entry.get("lod_levels")
    if not isinstance(lods, list) or not lods or not isinstance(lods[0], dict):
        errs.append(f"{asset_id}: lod_levels 为空或非法")
    else:
        first = lods[0]
        if (
            first.get("file") != src_name
            or first.get("level") != 0
            or first.get("triangles") != entry.get("triangle_count")
        ):
            errs.append(
                f"{asset_id}: lod_levels[0] 必须描述主模型（level=0, file={src_name}, triangles=triangle_count）"
            )
        lod_files: set[str] = set()
        for lod in lods[1:]:
            if not isinstance(lod, dict):
                errs.append(f"{asset_id}: lod_levels 项非法")
                continue
            lvl, lf = lod.get("level"), lod.get("file")
            if isinstance(lvl, bool) or not isinstance(lvl, int) or lvl < 1:
                errs.append(f"{asset_id}: 额外 LOD 的 level 必须为 ≥1 的整数")
                continue
            if not isinstance(lf, str) or lf not in seen:
                errs.append(f"{asset_id}: LOD{lvl} 文件 {lf!r} 未登记在 files 中")
                continue
            lod_files.add(lf)
            try:
                lod_an = analyze_model(asset_dir / lf, limits, rel_root=asset_dir)
            except AssetError as exc:
                errs.append(f"{asset_id}: LOD 文件 {lf} 解析失败：{exc}")
                continue
            if lod_an["triangles"] != lod.get("triangles") or lod_an["sha256"] != lod.get("sha256"):
                errs.append(f"{asset_id}: LOD{lvl} 的三角面/SHA-256 与实测不符")
            for rel, rec in lod_an["files"].items():
                match = next(
                    (r for r in files if isinstance(r, dict) and r.get("path") == rel), None
                )
                if match is None or match.get("sha256") != rec["sha256"]:
                    errs.append(f"{asset_id}: LOD{lvl} 引用的资源 {rel} 未登记或哈希不符")
        for rec in files:
            if (
                isinstance(rec, dict)
                and rec.get("kind") == "model"
                and isinstance(rec.get("lod_level"), int)
                and rec["lod_level"] > 0
                and rec.get("path") not in lod_files
            ):
                errs.append(f"{asset_id}: files 中的模型文件 {rec.get('path')} 未出现在 lod_levels")
    return errs


def validate_manifest(manifest_path: Path, library_dir: Path, limits: dict, today: str) -> dict:
    errors: list[str] = []
    warnings: list[str] = []
    try:
        manifest = _load_manifest(manifest_path)
    except AssetError as exc:
        return {"ok": False, "manifest": str(manifest_path), "errors": [str(exc)], "warnings": []}
    if manifest is None:
        return {
            "ok": False,
            "manifest": str(manifest_path),
            "errors": [f"清单不存在：{manifest_path}"],
            "warnings": [],
        }
    for key in (
        "schema",
        "version",
        "status",
        "policy",
        "limits",
        "counts",
        "assets",
        "cc0_placeholders",
        "requirements",
        "web_binding",
    ):
        if key not in manifest:
            errors.append(f"顶层缺少字段：{key}")
    policy = manifest.get("policy")
    if not isinstance(policy, dict) or not policy.get("admission") or not policy.get("no_scraping"):
        errors.append("policy 缺少版权/授权/禁止抓取声明")
    assets = manifest.get("assets") if isinstance(manifest.get("assets"), dict) else {}
    for asset_id, entry in assets.items():
        errors.extend(_validate_entry(asset_id, entry, library_dir, limits, today))
    placeholders = manifest.get("cc0_placeholders")
    if not isinstance(placeholders, dict):
        errors.append("cc0_placeholders 必须为对象")
        placeholders = {}
    for pid, ph in placeholders.items():
        if not isinstance(ph, dict):
            errors.append(f"cc0_placeholders.{pid} 不是对象")
            continue
        if ph.get("source_type") != "cc0_scan":
            errors.append(f"cc0_placeholders.{pid}: source_type 必须为 cc0_scan")
        if ph.get("is_taobao") is not False:
            errors.append(
                f"cc0_placeholders.{pid}: is_taobao 必须为 false（CC0 占位不得冒充淘宝来源）"
            )
        if ph.get("role") != "placeholder_scan":
            errors.append(f"cc0_placeholders.{pid}: role 必须为 placeholder_scan")
        if not isinstance(ph.get("license"), str) or "cc0" not in ph["license"].lower():
            errors.append(f"cc0_placeholders.{pid}: license 必须为 CC0")
        if ph.get("review_status") == "approved" or ph.get("status") == "approved":
            errors.append(f"cc0_placeholders.{pid}: CC0 占位不是 approved 真实商品")
        if pid in assets:
            errors.append(f"{pid}: 同时出现在 cc0_placeholders 与 assets 中")
    for asset_id, entry in assets.items():
        if (
            isinstance(entry, dict)
            and entry.get("source_type") == "taobao_real_product"
            and entry.get("authorization_status") not in ("user_supplied_authorized", "revoked")
        ):
            errors.append(
                f"{asset_id}: 淘宝来源资产未确认授权（authorization_status={entry.get('authorization_status')!r}）"
            )
    reqs = manifest.get("requirements")
    if not isinstance(reqs, list) or not reqs:
        errors.append("requirements 必须为非空数组")
        reqs = []
    req_ids: set[str] = set()
    for req in reqs:
        if not isinstance(req, dict) or not isinstance(req.get("requirement_id"), str):
            errors.append("requirements 项缺少 requirement_id")
            continue
        rid = req["requirement_id"]
        if rid in req_ids:
            errors.append(f"requirements 中 requirement_id 重复：{rid}")
        req_ids.add(rid)
        if req.get("status") not in ("pending_user_supplied", "supplied"):
            errors.append(f"requirements.{rid}: status 非法：{req.get('status')!r}")
        if req.get("status") == "pending_user_supplied" and req.get("placeholder_refs"):
            for ref in req["placeholder_refs"]:
                if ref not in placeholders:
                    errors.append(
                        f"requirements.{rid}: placeholder_refs 引用了不存在的占位 {ref!r}"
                    )
    expected_counts = {
        "assets": len(assets),
        "approved": sum(
            1
            for e in assets.values()
            if isinstance(e, dict) and e.get("review_status") == "approved"
        ),
        "auto_validated": sum(
            1
            for e in assets.values()
            if isinstance(e, dict) and e.get("review_status") == "auto_validated"
        ),
        "pending": sum(
            1
            for e in assets.values()
            if isinstance(e, dict) and e.get("review_status") == "pending"
        ),
        "expired": sum(
            1
            for e in assets.values()
            if isinstance(e, dict) and e.get("review_status") == "expired"
        ),
        "revoked": sum(
            1
            for e in assets.values()
            if isinstance(e, dict) and e.get("review_status") == "revoked"
        ),
        "render_eligible": sum(
            1
            for e in assets.values()
            if isinstance(e, dict)
            and isinstance(e.get("render_gate"), dict)
            and e["render_gate"].get("eligible") is True
        ),
        "cc0_placeholders": len(placeholders),
        "requirements_total": len(reqs),
        "requirements_required": sum(1 for r in reqs if isinstance(r, dict) and r.get("required")),
        "requirements_pending_user_supplied": sum(
            1 for r in reqs if isinstance(r, dict) and r.get("status") == "pending_user_supplied"
        ),
    }
    counts = manifest.get("counts") if isinstance(manifest.get("counts"), dict) else {}
    for key, expected in expected_counts.items():
        if counts.get(key) != expected:
            errors.append(f"counts.{key} 不一致（记录 {counts.get(key)!r}，应为 {expected}）")
    expected_status = "awaiting_user_assets" if not assets else "user_assets_registered"
    if manifest.get("status") != expected_status:
        errors.append(f"status 不一致（记录 {manifest.get('status')!r}，应为 {expected_status!r}）")
    return {
        "ok": not errors,
        "manifest": str(manifest_path),
        "status": manifest.get("status"),
        "assets": len(assets),
        "cc0_placeholders": len(placeholders),
        "requirements": len(reqs),
        "errors": errors,
        "warnings": warnings,
    }


def approve_asset(
    manifest_path: Path,
    library_dir: Path,
    asset_id: str,
    reviewer: str | None,
    limits: dict,
    now: str,
) -> dict:
    if not reviewer or not reviewer.strip():
        raise AssetError("--approve 需要同时提供 --reviewer <审核人>")
    manifest = _load_manifest(manifest_path)
    if manifest is None:
        raise AssetError(f"清单不存在，无法审核：{manifest_path}")
    if asset_id in (manifest.get("cc0_placeholders") or {}):
        raise AssetError(
            f"拒绝：{asset_id} 是 CC0 占位引用（placeholder_scan），不是真实商品资产，不能标记为 approved"
        )
    entry = manifest["assets"].get(asset_id)
    if not isinstance(entry, dict):
        raise AssetError(f"清单中没有资产 {asset_id}")
    today = now[:10]
    if entry.get("review_status") == "revoked" or entry.get("authorization_status") == "revoked":
        raise AssetError(
            f"拒绝：资产 {asset_id} 的授权已撤回（revoked）；需重新提供授权材料并以新的元数据重新导入后再审核"
        )
    missing, reasons, expired = _authorization_package_issues(entry, today)
    if expired or missing or reasons:
        # Missing authorization material / insufficient license scope / expired: reject approved and downgrade (pending or expired), clearing the review signature.
        if expired:
            entry["review_status"] = "expired"
            entry["status"] = "expired"
            entry["status_reason"] = "许可已到期：" + "；".join(reasons)
            entry.pop("pending_reason", None)
        else:
            entry["review_status"] = "pending"
            entry["status"] = "pending"
            entry["pending_reason"] = "授权材料不完整：" + "；".join([*missing, *reasons])
            entry.pop("status_reason", None)
        entry.pop("reviewed_by", None)
        entry.pop("reviewed_at", None)
        _refresh_manifest(manifest, now)
        _write_manifest(manifest_path, manifest)
        detail = "；".join([*[f"缺少 {m}" for m in missing], *reasons])
        raise AssetError(
            f"拒绝批准 {asset_id}：授权材料不完整或已失效，已降级为 {entry['review_status']}（{detail}）。"
            "approved 必须提供 authorization_evidence、license_scope（allowed_commercial_use=true、allowed_derivative=true、"
            "territory、expires_at 未过期）、authorized_by 与 reviewed_at。"
        )
    errs = _validate_entry(asset_id, entry, library_dir, limits, today)
    if errs:
        raise AssetError("资产未通过复核，不能标记为已审核：" + "；".join(errs[:3]))
    entry["review_status"] = "approved"
    entry["status"] = "approved"
    entry["reviewed_by"] = reviewer.strip()
    entry["reviewed_at"] = now
    entry.pop("pending_reason", None)
    entry.pop("status_reason", None)
    _refresh_manifest(manifest, now)
    _write_manifest(manifest_path, manifest)
    return {"ok": True, "action": "approved", "asset": entry, "manifest": str(manifest_path)}


def revoke_asset(
    manifest_path: Path,
    library_dir: Path,
    asset_id: str,
    reviewer: str | None,
    reason: str | None,
    limits: dict,
    now: str,
) -> dict:
    """Revoke authorization: status/review_status/authorization_status -> revoked, keep the audit record, render_gate.eligible=false."""
    if not isinstance(reason, str) or not reason.strip():
        raise AssetError("--revoke 需要同时提供 --reason <撤回原因>")
    manifest = _load_manifest(manifest_path)
    if manifest is None:
        raise AssetError(f"清单不存在，无法撤回：{manifest_path}")
    if asset_id in (manifest.get("cc0_placeholders") or {}):
        raise AssetError(
            f"{asset_id} 是 CC0 占位引用（placeholder_scan），不是已入库的真实商品资产，无需也不能撤回"
        )
    entry = manifest["assets"].get(asset_id)
    if not isinstance(entry, dict):
        raise AssetError(f"清单中没有资产 {asset_id}")
    if entry.get("review_status") == "revoked" and entry.get("authorization_status") == "revoked":
        return {
            "ok": True,
            "action": "unchanged",
            "note": "already revoked",
            "asset": entry,
            "manifest": str(manifest_path),
        }
    entry["review_status"] = "revoked"
    entry["status"] = "revoked"
    entry["authorization_status"] = "revoked"
    entry["revocation"] = {
        "revoked_at": now,
        "revoked_by": reviewer.strip()
        if isinstance(reviewer, str) and reviewer.strip()
        else "operator",
        "reason": reason.strip(),
    }
    entry.pop("pending_reason", None)
    entry.pop("status_reason", None)
    _refresh_manifest(manifest, now)
    _write_manifest(manifest_path, manifest)
    return {"ok": True, "action": "revoked", "asset": entry, "manifest": str(manifest_path)}


def refresh_status(manifest_path: Path, now: str) -> dict:
    """Re-evaluate authorization validity and render gate against the current date: expired approved -> expired, missing material -> pending."""
    manifest = _load_manifest(manifest_path)
    if manifest is None:
        raise AssetError(f"清单不存在：{manifest_path}")
    before = json.dumps(manifest.get("assets") or {}, sort_keys=True, ensure_ascii=False)
    _refresh_manifest(manifest, now)
    after = json.dumps(manifest["assets"], sort_keys=True, ensure_ascii=False)
    changed = before != after
    if changed:
        _write_manifest(manifest_path, manifest)
    return {
        "ok": True,
        "action": "refreshed" if changed else "unchanged",
        "changed": changed,
        "manifest": str(manifest_path),
        "counts": manifest["counts"],
        "assets": {
            aid: {
                "status": e.get("status"),
                "review_status": e.get("review_status"),
                "render_gate": e.get("render_gate"),
            }
            for aid, e in manifest["assets"].items()
            if isinstance(e, dict)
        },
    }


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
EPILOG = """\
示例：
  # 初始化清单（仅当清单不存在时写入初始 schema + 需求清单 + CC0 占位引用）
  python scripts/import_real_asset.py --init-manifest

  # 导入用户已获授权的淘宝商品 GLB（--dry-run 只校验不落盘）
  python scripts/import_real_asset.py --input D:\\products\\sofa.glb --meta D:\\products\\sofa.meta.json --dry-run
  python scripts/import_real_asset.py --input D:\\products\\sofa.glb --meta D:\\products\\sofa.meta.json

  # 自动模式：扫描目录，读取 <文件名>.meta.json sidecar（或 glTF asset.extras.residential_design）
  python scripts/import_real_asset.py --auto --input D:\\products\\incoming
  # 不指定 --input 时默认扫描 <library-dir>/_incoming；缺少来源/授权确认的模型只生成草稿模板，不入库
  python scripts/import_real_asset.py --auto

  # 复核清单（哈希、字节数、三角面、包围盒、贴图、授权材料/许可范围/有效期、render_gate、计数）
  python scripts/import_real_asset.py --validate-only

  # 人工核对授权凭证与外观后标记已审核（缺少 authorization_evidence / license_scope / authorized_by 会被拒绝并降级 pending）
  python scripts/import_real_asset.py --approve taobao_sofa_cloud_01 --reviewer "设计负责人"

  # 按当前日期刷新授权状态：到期的 approved → expired，材料缺失 → pending，重新计算 render_gate
  python scripts/import_real_asset.py --refresh-status

  # 撤回授权（status=revoked，render_gate.eligible=false，保留审计记录；可附 --reviewer）
  python scripts/import_real_asset.py --revoke taobao_sofa_cloud_01 --reason "商家撤回授权" --reviewer "设计负责人"
"""


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="import_real_asset.py",
        description="Residential Design v0.4.0 真实商品资产入库管线（离线；不访问淘宝/天猫；仅标准库 + 可选 Pillow）",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=EPILOG,
    )
    parser.add_argument(
        "--input",
        "-i",
        help="模型文件（.glb/.gltf）或目录；--auto 不指定时默认 <library-dir>/_incoming",
    )
    parser.add_argument("--meta", "-m", help="元数据：JSON 文件路径或内联 JSON 字符串")
    parser.add_argument(
        "--auto",
        action="store_true",
        help="自动模式：批量扫描，技术字段自动实测，描述字段来自 sidecar/extras；缺少来源或授权确认时只写草稿不入库",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="完整校验并输出规范化条目，但不复制文件、不写草稿、不改清单",
    )
    parser.add_argument(
        "--validate-only", action="store_true", help="只校验现有清单及其引用的资产文件"
    )
    parser.add_argument(
        "--approve",
        metavar="ASSET_ID",
        help="人工审核通过：强制校验授权证据/许可范围/授权人/有效期与文件哈希后置为 approved（需 --reviewer）",
    )
    parser.add_argument(
        "--revoke",
        metavar="ASSET_ID",
        help="撤回授权：status/review_status/authorization_status 置为 revoked 并保留审计记录（需 --reason）",
    )
    parser.add_argument("--reason", help="与 --revoke 一起使用的撤回原因（写入 revocation.reason）")
    parser.add_argument(
        "--refresh-status",
        action="store_true",
        help="按当前日期重算授权有效期与 render_gate：到期 approved → expired，材料缺失 → pending",
    )
    parser.add_argument(
        "--reviewer", help="与 --approve 一起使用的审核人标识；--revoke 时可选（默认 operator）"
    )
    parser.add_argument(
        "--init-manifest", action="store_true", help="清单不存在时写入初始清单；已存在则拒绝覆盖"
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="仅允许覆盖尚未审核（auto_validated）的同名条目/文件；approved 条目永不被覆盖",
    )
    parser.add_argument(
        "--manifest",
        type=Path,
        default=DEFAULT_MANIFEST,
        help=f"清单路径（默认 {DEFAULT_MANIFEST}）",
    )
    parser.add_argument(
        "--library-dir",
        type=Path,
        default=DEFAULT_LIBRARY_DIR,
        help=f"资产目录（默认 {DEFAULT_LIBRARY_DIR}）",
    )
    parser.add_argument(
        "--drafts-dir",
        type=Path,
        default=None,
        help="自动模式草稿模板目录（默认 <library-dir>/_drafts）",
    )
    parser.add_argument(
        "--max-model-bytes",
        type=int,
        default=DEFAULT_LIMITS["max_model_bytes"],
        help="单个 glb/gltf 文件字节上限",
    )
    parser.add_argument(
        "--max-package-bytes",
        type=int,
        default=DEFAULT_LIMITS["max_package_bytes"],
        help="资产包（模型+缓冲+贴图+LOD）总字节上限",
    )
    parser.add_argument(
        "--max-texture-bytes",
        type=int,
        default=DEFAULT_LIMITS["max_texture_bytes"],
        help="单张贴图字节上限",
    )
    parser.add_argument(
        "--max-triangles",
        type=int,
        default=DEFAULT_LIMITS["max_triangles"],
        help="主模型（LOD0）三角面上限",
    )
    parser.add_argument(
        "--max-axis-mm",
        type=float,
        default=DEFAULT_LIMITS["max_axis_mm"],
        help="包围盒单轴最大毫米数",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            try:
                reconfigure(encoding="utf-8")
            except Exception:
                pass
    parser = build_parser()
    args = parser.parse_args(argv)
    limits = _runtime_limits(args)
    now = _now_iso()
    try:
        # When --dry-run is called without any import/review arguments, it is equivalent to a read-only review of the existing manifest (no files written).
        dry_validate = bool(args.dry_run) and not (
            args.input
            or args.meta
            or args.auto
            or args.approve
            or args.init_manifest
            or args.revoke
            or args.refresh_status
        )
        if args.validate_only or dry_validate:
            if args.validate_only and (
                args.input
                or args.meta
                or args.auto
                or args.approve
                or args.init_manifest
                or args.revoke
                or args.refresh_status
                or args.force
            ):
                raise AssetError(
                    "--validate-only 不能与 --input/--meta/--auto/--approve/--revoke/--refresh-status/--init-manifest/--force 同时使用"
                )
            result = validate_manifest(
                Path(args.manifest).expanduser().resolve(),
                Path(args.library_dir).expanduser().resolve(),
                limits,
                now[:10],
            )
            result["mode"] = "validate_only" if args.validate_only else "dry_run_validate"
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0 if result["ok"] else 1
        if args.approve:
            if (
                args.input
                or args.meta
                or args.auto
                or args.init_manifest
                or args.revoke
                or args.refresh_status
            ):
                raise AssetError("--approve 不能与导入参数同时使用")
            result = approve_asset(
                Path(args.manifest).expanduser().resolve(),
                Path(args.library_dir).expanduser().resolve(),
                args.approve,
                args.reviewer,
                limits,
                now,
            )
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
        if args.revoke:
            if (
                args.input
                or args.meta
                or args.auto
                or args.init_manifest
                or args.approve
                or args.refresh_status
            ):
                raise AssetError("--revoke 不能与导入/审核参数同时使用")
            if not args.reason or not args.reason.strip():
                raise AssetError("--revoke 需要同时提供 --reason <撤回原因>")
            result = revoke_asset(
                Path(args.manifest).expanduser().resolve(),
                Path(args.library_dir).expanduser().resolve(),
                args.revoke,
                args.reviewer,
                args.reason,
                limits,
                now,
            )
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
        if args.refresh_status:
            if (
                args.input
                or args.meta
                or args.auto
                or args.init_manifest
                or args.approve
                or args.revoke
            ):
                raise AssetError("--refresh-status 不能与导入/审核参数同时使用")
            result = refresh_status(Path(args.manifest).expanduser().resolve(), now)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
        if args.init_manifest:
            if (
                args.input
                or args.meta
                or args.auto
                or args.approve
                or args.revoke
                or args.refresh_status
            ):
                raise AssetError("--init-manifest 不能与导入参数同时使用")
            manifest_path = Path(args.manifest).expanduser().resolve()
            if manifest_path.exists():
                raise AssetError(f"清单已存在，拒绝覆盖：{manifest_path}")
            manifest = _initial_manifest(now)
            _write_manifest(manifest_path, manifest)
            print(
                json.dumps(
                    {
                        "ok": True,
                        "action": "initialized",
                        "manifest": str(manifest_path),
                        "status": manifest["status"],
                        "counts": manifest["counts"],
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
            return 0
        result = run_import(args, limits, now)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result.get("ok") else 1
    except AssetError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False, indent=2))
        print(f"[import_real_asset] 失败：{exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
