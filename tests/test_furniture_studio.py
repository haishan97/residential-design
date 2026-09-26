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

    response = await client.patch(
        f"/v1/projects/{project_id}/furniture/{sofa['id']}/transform",
        json={"position_x_mm": original_position["x_mm"] + 500, "rotation_deg": 45},
    )
    assert response.status_code == 200

    updated = (await client.get(f"/v1/projects/{project_id}/preview")).json()
    moved = find_asset(updated, "sofa")
    assert moved["position"]["x_mm"] == original_position["x_mm"] + 500
    assert moved["rotation_deg"] == 45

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
    assert restored_sofa["rotation_deg"] == 0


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

    # Rotation then position-only drag: the rotation must survive.
    rotated = await client.patch(
        f"/v1/projects/{project_id}/furniture/{asset_id}/transform",
        json={"rotation_deg": 90},
    )
    assert rotated.status_code == 200
    rotated_preview = (await client.get(f"/v1/projects/{project_id}/preview")).json()
    rotated_custom = next(
        item for item in rotated_preview["render"]["assets"] if item["id"] == asset_id
    )
    assert rotated_custom["rotation_deg"] == 90

    nudged = await client.patch(
        f"/v1/projects/{project_id}/furniture/{asset_id}/transform",
        json={"position_x_mm": original_x + 350},
    )
    assert nudged.status_code == 200
    assert nudged.json()["rotation_deg"] == 90
    final = (await client.get(f"/v1/projects/{project_id}/preview")).json()
    final_custom = next(item for item in final["render"]["assets"] if item["id"] == asset_id)
    assert final_custom["rotation_deg"] == 90
    assert final_custom["position"]["x_mm"] == original_x + 350


async def test_custom_furniture_rejects_bad_upload(client):
    project_id = await create_project(client)
    files = {"image": ("evil.exe", io.BytesIO(b"MZ\x90\x00"), "application/octet-stream")}
    response = await client.post(
        f"/v1/projects/{project_id}/furniture/custom",
        data={"width_mm": "1200", "depth_mm": "600", "height_mm": "750"},
        files=files,
    )
    assert response.status_code == 422
