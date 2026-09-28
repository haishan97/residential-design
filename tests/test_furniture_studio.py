"""Furniture studio endpoint tests: transform overlays, wall paint, custom furniture."""
from __future__ import annotations

import io
import struct
import zlib

import httpx
import pytest

from residential_design.api import (
    app,
    get_connection,
    get_provider,
    get_settings,
    get_store,
)


def png_bytes(width: int = 8, height: int = 8) -> bytes:
    """Smallest valid single-IDAT PNG (dark gray RGB pixels)."""
    raw = b"".join(b"\x00" + bytes((60, 60, 66)) * width for _ in range(height))

    def chunk(kind: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + kind
            + data
            + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
        )

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(
            b"IHDR",
            struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0),
        )
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )


@pytest.fixture()
async def client(monkeypatch, tmp_path):
    monkeypatch.setenv("DESIGN_PROVIDER_MODE", "mock")
    monkeypatch.setenv("DESIGN_DATABASE_PATH", str(tmp_path / "furniture.db"))
    get_settings.cache_clear()
    get_connection.cache_clear()
    get_provider.cache_clear()
    get_store.cache_clear()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://test", timeout=60
    ) as session:
        yield session
    get_settings.cache_clear()
    get_connection.cache_clear()
    get_provider.cache_clear()
    get_store.cache_clear()


async def create_project(client: httpx.AsyncClient) -> str:
    response = await client.post(
        "/v1/projects",
        json={"text": "90平方米新房，层高2.8米，封闭厨房，一个卫生间在东侧"},
    )
    assert response.status_code == 201
    return response.json()["spec"]["project_id"]


def find_asset(preview: dict, category: str) -> dict:
    matches = [
        asset for asset in preview["render"]["assets"] if asset["category"] == category
    ]
    assert matches, f"no {category} in {[(a['category'], a['id']) for a in preview['render']['assets']]}"
    return matches[0]


async def test_catalog_has_electronics_and_finishes(client):
    catalog = (await client.get("/v1/catalog/assets")).json()
    assets = {item["id"]: item for item in catalog["assets"]}
    assert "tv_wall_65" in assets and "ac_wall_mounted" in assets
    sofa = assets["sofa_3seat_modern"]
    assert "mat_leather_black" in sofa["finish_options"]
    materials = {item["id"] for item in catalog["materials"]}
    assert {"mat_leather_black", "mat_paint_sage"} <= materials


async def test_wall_ac_and_tv_are_placed_in_living_room(client):
    project_id = await create_project(client)
    preview = (await client.get(f"/v1/projects/{project_id}/preview")).json()
    categories = {asset["category"] for asset in preview["render"]["assets"]}
    assert {"tv", "tv_cabinet", "ac"} <= categories


async def test_transform_overlay_moves_rotates_and_repaints(client):
    project_id = await create_project(client)
    preview = (await client.get(f"/v1/projects/{project_id}/preview")).json()
    sofa = find_asset(preview, "sofa")
    original_position = dict(sofa["position"])

    # Backward move (away from the coffee table) is a legal free spot.
    response = await client.patch(
        f"/v1/projects/{project_id}/furniture/{sofa['id']}/transform",
        json={"position_y_mm": original_position["y_mm"] - 500},
    )
    assert response.status_code == 200

    updated = (await client.get(f"/v1/projects/{project_id}/preview")).json()
    moved = find_asset(updated, "sofa")
    assert moved["position"]["y_mm"] == original_position["y_mm"] - 500

    # Stacking the sofa onto the coffee table must be rejected.
    coffee = find_asset(updated, "table")
    stacked = await client.patch(
        f"/v1/projects/{project_id}/furniture/{sofa['id']}/transform",
        json={"position_x_mm": coffee["position"]["x_mm"], "position_y_mm": coffee["position"]["y_mm"]},
    )
    assert stacked.status_code == 409
    assert stacked.json()["detail"]["code"] == "FOOTPRINT_CONFLICT"
    assert stacked.json()["detail"]["conflicts_with"] == coffee["id"]

    finish = await client.patch(
        f"/v1/projects/{project_id}/furniture/{sofa['id']}/transform",
        json={"finish_material_id": "mat_leather_black"},
    )
    assert finish.status_code == 200
    repainted = (await client.get(f"/v1/projects/{project_id}/preview")).json()
    assert find_asset(repainted, "sofa")["material_id"] == "mat_leather_black"

    # Custom hex colors are accepted too.
    hex_response = await client.patch(
        f"/v1/projects/{project_id}/furniture/{sofa['id']}/transform",
        json={"finish_material_id": "#8B4513"},
    )
    assert hex_response.status_code == 200
    hex_preview = (await client.get(f"/v1/projects/{project_id}/preview")).json()
    assert find_asset(hex_preview, "sofa")["material_id"] == "#8B4513"

    reset = await client.delete(
        f"/v1/projects/{project_id}/furniture/{sofa['id']}/transform"
    )
    assert reset.status_code == 200
    assert reset.json()["reset"] is True
    restored = (await client.get(f"/v1/projects/{project_id}/preview")).json()
    restored_sofa = find_asset(restored, "sofa")
    assert restored_sofa["position"] == original_position
    assert restored_sofa["rotation_deg"] == 180  # initial layout faces the TV wall


async def test_unknown_finish_rejected(client):
    project_id = await create_project(client)
    preview = (await client.get(f"/v1/projects/{project_id}/preview")).json()
    sofa = find_asset(preview, "sofa")
    response = await client.patch(
        f"/v1/projects/{project_id}/furniture/{sofa['id']}/transform",
        json={"finish_material_id": "not_a_material"},
    )
    assert response.status_code == 422


async def test_wall_paint_overlay(client):
    project_id = await create_project(client)
    response = await client.post(
        f"/v1/projects/{project_id}/walls/finish",
        json={"color_hex": "#b4bfa8"},
    )
    assert response.status_code == 200
    assert response.json()["wall_color_hex"] == "#B4BFA8"
    preview = (await client.get(f"/v1/projects/{project_id}/preview")).json()
    assert preview["render"]["wall_color_hex"] == "#B4BFA8"


async def test_custom_furniture_from_reference_image(client):
    project_id = await create_project(client)
    files = {"image": ("sofa.jpg", io.BytesIO(png_bytes()), "image/png")}
    data = {"width_mm": "2200", "depth_mm": "950", "height_mm": "780", "name": "奶油风三人位"}
    response = await client.post(
        f"/v1/projects/{project_id}/furniture/custom", data={**data}, files=files
    )
    assert response.status_code == 201
    record = response.json()
    assert record["name"] == "奶油风三人位"
    assert record["category"] == "sofa"
    assert record["width_mm"] == 2200
    assert record["params"]["cushion_count"] == 3

    preview = (await client.get(f"/v1/projects/{project_id}/preview")).json()
    custom = [
        asset
        for asset in preview["render"]["assets"]
        if asset["provenance"] == "custom_match"
    ]
    assert custom and custom[0]["label"] == "奶油风三人位"
    assert custom[0]["custom_params"]["category"] == "sofa"

    # Drag the custom piece, verify persistence through the overlay path.
    asset_id = custom[0]["id"]
    original_x = custom[0]["position"]["x_mm"]
    moved = await client.patch(
        f"/v1/projects/{project_id}/furniture/{asset_id}/transform",
        json={"position_x_mm": original_x + 300},
    )
    assert moved.status_code == 200
    after = (await client.get(f"/v1/projects/{project_id}/preview")).json()
    after_custom = next(item for item in after["render"]["assets"] if item["id"] == asset_id)
    assert after_custom["position"]["x_mm"] == original_x + 300
    # Extraction provenance is recorded for auditability.
    assert custom[0]["custom_params"]["extraction_source"] == "mock"


async def test_custom_furniture_rotation_survives_drag(client):
    """Move to an open strip, rotate, then drag: rotation must survive."""
    project_id = await create_project(client)
    files = {"image": ("sofa.jpg", io.BytesIO(png_bytes()), "image/png")}
    data = {"width_mm": "600", "depth_mm": "600", "height_mm": "650", "name": "单人凳"}
    response = await client.post(
        f"/v1/projects/{project_id}/furniture/custom", data=data, files=files
    )
    assert response.status_code == 201
    preview = (await client.get(f"/v1/projects/{project_id}/preview")).json()
    custom = next(
        item
        for item in preview["render"]["assets"]
        if item["provenance"] == "custom_match"
    )
    asset_id = custom["id"]

    # The living room's bottom band (y≈400, x 3000–3800) is clear of every
    # auto-placed piece for the deterministic 90㎡ mock layout.
    moved = await client.patch(
        f"/v1/projects/{project_id}/furniture/{asset_id}/transform",
        json={"position_x_mm": 3_000, "position_y_mm": 400},
    )
    assert moved.status_code == 200

    rotated = await client.patch(
        f"/v1/projects/{project_id}/furniture/{asset_id}/transform",
        json={"rotation_deg": 45},
    )
    assert rotated.status_code == 200
    rotated_preview = (await client.get(f"/v1/projects/{project_id}/preview")).json()
    rotated_custom = next(
        item for item in rotated_preview["render"]["assets"] if item["id"] == asset_id
    )
    assert rotated_custom["rotation_deg"] == 45
    assert rotated_custom["position"]["y_mm"] == 400

    nudged = await client.patch(
        f"/v1/projects/{project_id}/furniture/{asset_id}/transform",
        json={"position_x_mm": 3_800},
    )
    assert nudged.status_code == 200
    assert nudged.json()["rotation_deg"] == 45
    final = (await client.get(f"/v1/projects/{project_id}/preview")).json()
    final_custom = next(
        item for item in final["render"]["assets"] if item["id"] == asset_id
    )
    assert final_custom["rotation_deg"] == 45
    assert final_custom["position"]["x_mm"] == 3_800


async def test_custom_furniture_rejects_bad_upload(client):
    project_id = await create_project(client)
    files = {"image": ("evil.exe", io.BytesIO(b"MZ\x90\x00"), "application/octet-stream")}
    response = await client.post(
        f"/v1/projects/{project_id}/furniture/custom",
        data={"width_mm": "1200", "depth_mm": "600", "height_mm": "750"},
        files=files,
    )
    assert response.status_code == 422


async def test_render_archive_groups_by_spec_version(client, tmp_path):
    """The renders endpoint lists the current version and archives older ones."""
    project_id = await create_project(client)
    preview = (await client.get(f"/v1/projects/{project_id}/preview")).json()
    views = preview["render"]["camera_views"]
    assert views, "expected designed camera views"
    blender_root = tmp_path / "blender" / project_id
    current = blender_root / "v1"
    archived = blender_root / "v2"
    current.mkdir(parents=True)
    archived.mkdir(parents=True)
    for directory, marker in ((current, "v1"), (archived, "v2")):
        for index, view in enumerate(views):
            name = "render.png" if index == 0 else f"render-{view['id']}.png"
            (directory / name).write_bytes(
                bytes([0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A]) + marker.encode()
            )
    renders = (await client.get(f"/v1/projects/{project_id}/blender/renders")).json()
    assert renders["spec_version"] == 1
    assert len(renders["images"]) == len(views)
    versions = {int(group["spec_version"]): group["images"] for group in renders["versions"]}
    assert 2 in versions
    assert len(versions[2]) == len(views)
    # download URLs must carry the correct version segment.
    assert "/renders/v2/" in versions[2][0]["download_url"]
    assert "/renders/v1/" in renders["images"][0]["download_url"]
