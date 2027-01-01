from pathlib import Path

import pytest

from residential_design.blender import (
    _collect_render_images,
    _render_variant,
    blender_info,
    find_blender_executable,
)
from residential_design.config import Settings


def test_find_installed_blender_52():
    executable = find_blender_executable(Settings())
    if Path(r"C:\Program Files\Blender Foundation\Blender 5.2\blender.exe").is_file():
        assert executable is not None
        assert executable.name.lower() == "blender.exe"


def test_blender_info_is_safe_and_structured():
    info = blender_info(Settings())
    assert info.native_worker == "blender_background"
    assert isinstance(info.available, bool)
    if info.available:
        assert info.executable
        assert info.version and info.version.startswith("Blender ")


@pytest.mark.asyncio
async def test_render_preview_reports_missing_binary_without_throwing(tmp_path):
    settings = Settings(blender_executable=tmp_path / "missing-blender.exe")
    from residential_design.preview import build_preview
    from residential_design.models import ProjectSpec, ProjectContext

    preview = build_preview(ProjectSpec(source_text="test", project_context=ProjectContext(area_min_m2=90)))
    from residential_design.blender import render_preview
    result = await render_preview(preview, settings, tmp_path / "output")
    assert result.ok is False
    assert "not found" in (result.error or "")


def test_render_images_are_labeled_by_camera_id_not_filename_sort(tmp_path):
    from residential_design.models import ProjectContext, ProjectSpec
    from residential_design.preview import build_preview

    preview = build_preview(
        ProjectSpec(
            source_text="test",
            project_context=ProjectContext(area_min_m2=90),
        )
    )
    image_path = tmp_path / "render.png"
    image_path.touch()
    (tmp_path / "render-camera_overview.png").touch()
    (tmp_path / "render-camera_human_2.png").touch()

    images = _collect_render_images(preview, image_path)

    assert [(image.id, image.label) for image in images] == [
        ("camera_human_1", "客厅人眼视角"),
        ("camera_human_2", "卧室人眼视角"),
        ("camera_overview", "全屋鸟瞰"),
    ]


def test_render_request_supports_weather_light_groups_and_quality():
    from residential_design.models import BlenderRenderRequest

    request = BlenderRenderRequest(
        weather="night",
        daylight=False,
        ceiling_lights=True,
        accent_lights=False,
        quality="final",
    )

    assert request.model_dump() == {
        "weather": "night",
        "daylight": False,
        "ceiling_lights": True,
        "accent_lights": False,
        "quality": "final",
        "engine": "eevee",
        "transparent_walls": False,
        "show_floor_slab": True,
        "sun_elevation_deg": None,
        "sun_azimuth_deg": None,
    }
    assert _render_variant(request) == "night-final-solid-slab-0c0"
