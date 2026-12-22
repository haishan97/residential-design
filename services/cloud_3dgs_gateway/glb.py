from __future__ import annotations

import io
import json
import struct
import zipfile
from dataclasses import dataclass


class GlbError(ValueError):
    pass


@dataclass(frozen=True)
class GlbInfo:
    byte_size: int
    triangles: int
    mesh_count: int
    generator: str | None


def inspect_glb(data: bytes, *, max_bytes: int, max_triangles: int) -> GlbInfo:
    """Validate a GLB (glTF 2.0 binary) container and count mesh triangles."""

    if len(data) < 20:
        raise GlbError("GLB too short")
    if len(data) > max_bytes:
        raise GlbError("GLB exceeds size limit")
    magic, version, total_length = struct.unpack_from("<4sII", data, 0)
    if magic != b"glTF" or version != 2:
        raise GlbError("not a glTF 2.0 binary")
    if total_length != len(data):
        raise GlbError("GLB length header mismatch")
    chunk_length, chunk_type = struct.unpack_from("<II", data, 12)
    if chunk_type != 0x4E4F534A or chunk_length == 0 or 20 + chunk_length > len(data):
        raise GlbError("GLB JSON chunk missing or malformed")
    try:
        document = json.loads(data[20 : 20 + chunk_length].decode("utf-8").rstrip("\x00 "))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise GlbError("GLB JSON chunk is not valid JSON") from exc
    if not isinstance(document, dict):
        raise GlbError("GLB JSON root must be an object")
    asset = document.get("asset")
    if not isinstance(asset, dict) or not str(asset.get("version", "")).startswith("2."):
        raise GlbError("GLB asset.version is not 2.x")

    accessors = document.get("accessors") or []
    if not isinstance(accessors, list):
        raise GlbError("GLB accessors are malformed")
    meshes = document.get("meshes") or []
    if not isinstance(meshes, list):
        raise GlbError("GLB meshes are malformed")
    triangles = 0
    for mesh in meshes:
        if not isinstance(mesh, dict):
            raise GlbError("GLB mesh entry is malformed")
        primitives = mesh.get("primitives") or []
        if not isinstance(primitives, list):
            raise GlbError("GLB primitives are malformed")
        for primitive in primitives:
            if not isinstance(primitive, dict):
                raise GlbError("GLB primitive entry is malformed")
            mode = primitive.get("mode", 4)
            if mode != 4:
                continue
            attributes = primitive.get("attributes") or {}
            if "indices" in primitive:
                index = primitive.get("indices")
            elif isinstance(attributes, dict):
                index = attributes.get("POSITION")
            else:
                index = None
            if not isinstance(index, int) or isinstance(index, bool):
                raise GlbError("GLB primitive has no usable vertex/index accessor")
            if index < 0 or index >= len(accessors):
                raise GlbError("GLB accessor index out of range")
            accessor = accessors[index]
            if not isinstance(accessor, dict):
                raise GlbError("GLB accessor entry is malformed")
            count = accessor.get("count")
            if not isinstance(count, int) or isinstance(count, bool) or count < 0:
                raise GlbError("GLB accessor count is malformed")
            triangles += count // 3
            if triangles > max_triangles:
                raise GlbError("GLB exceeds triangle budget")
    generator = asset.get("generator")
    return GlbInfo(
        byte_size=len(data),
        triangles=triangles,
        mesh_count=len(meshes),
        generator=str(generator) if isinstance(generator, str) else None,
    )


def extract_glb_from_zip(archive: bytes, *, max_member_bytes: int) -> bytes:
    """Extract the first GLB member from a vendor ZIP without trusting its size header."""

    try:
        with zipfile.ZipFile(io.BytesIO(archive)) as bundle:
            candidates = [
                info
                for info in bundle.infolist()
                if not info.is_dir()
                and info.filename.lower().endswith(".glb")
                and not info.filename.startswith("__MACOSX/")
            ]
            if not candidates:
                raise GlbError("vendor archive contains no GLB")
            candidates.sort(key=lambda info: (-info.file_size, info.filename))
            info = candidates[0]
            if info.file_size <= 0 or info.file_size > max_member_bytes:
                raise GlbError("vendor GLB member exceeds size limit")
            with bundle.open(info) as handle:
                data = handle.read(max_member_bytes + 1)
            if len(data) > max_member_bytes:
                raise GlbError("vendor GLB member exceeds size limit")
            return data
    except zipfile.BadZipFile as exc:
        raise GlbError("vendor archive is not a valid ZIP") from exc
