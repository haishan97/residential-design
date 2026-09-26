from __future__ import annotations

import asyncio
import json
import os
import re
import subprocess
import tempfile
import shutil
from pathlib import Path

from .config import Settings
from .models import (
    BlenderRenderImage,
    BlenderRenderRequest,
    BlenderRenderResult,
    BlenderSystemInfo,
    ProjectPreview,
)


DEFAULT_WINDOWS_PATHS = (
    Path(r"C:\Program Files\Blender Foundation\Blender 5.2\blender.exe"),
    Path(r"C:\Program Files\Blender Foundation\Blender 4.3\blender.exe"),
)


def find_blender_executable(settings: Settings) -> Path | None:
    # An explicit path is authoritative: a typo should report unavailable
    # instead of silently selecting a different Blender installation.
    explicit = settings.blender_executable or (Path(os.environ["BLENDER_EXECUTABLE"]) if os.environ.get("BLENDER_EXECUTABLE") else None)
    if explicit is not None:
        return explicit.expanduser().resolve() if explicit.expanduser().is_file() else None
    candidates: list[Path] = []
    for name in ("blender.exe", "blender"):
        found = _which(name)
        if found:
            candidates.append(found)
    candidates.extend(DEFAULT_WINDOWS_PATHS)
    for candidate in candidates:
        if candidate.is_file():
            return candidate.resolve()
    return None


def _which(name: str) -> Path | None:
    try:
        completed = subprocess.run(
            ["where.exe", name], capture_output=True, text=True, timeout=2,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    first = next((line.strip() for line in completed.stdout.splitlines() if line.strip()), None)
    return Path(first) if first else None


def blender_info(settings: Settings) -> BlenderSystemInfo:
    executable = find_blender_executable(settings)
    if executable is None:
        return BlenderSystemInfo(available=False, executable=None, version=None)
    try:
        completed = subprocess.run(
            [str(executable), "--version"], capture_output=True, text=True,
            encoding="utf-8", errors="replace",
            timeout=8, check=False,
        )
        version = next((line.strip() for line in completed.stdout.splitlines() if line.startswith("Blender ")), None)
    except (OSError, subprocess.SubprocessError):
        version = None
    return BlenderSystemInfo(available=True, executable=str(executable), version=version)


async def render_preview(
    preview: ProjectPreview,
    settings: Settings,
    output_root: Path,
    render_options: BlenderRenderRequest | None = None,
) -> BlenderRenderResult:
    executable = find_blender_executable(settings)
    if executable is None:
        return BlenderRenderResult(
            ok=False, project_id=preview.project_id, spec_version=preview.spec_version,
            error="Blender executable not found; set DESIGN_BLENDER_EXECUTABLE or install Blender.",
        )
    output_dir = output_root / _safe_id(preview.project_id) / f"v{preview.spec_version}"
    output_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".json", prefix="preview-", dir=output_dir,
        encoding="utf-8", delete=False,
    ) as handle:
        payload = preview.model_dump(mode="json")
        payload["render_options"] = (
            render_options or BlenderRenderRequest()
        ).model_dump(mode="json")
        json.dump(payload, handle, ensure_ascii=False)
        input_path = Path(handle.name)
    options = render_options or BlenderRenderRequest()
    variant = _render_variant(options)
    blend_path = output_dir / f"scene-{variant}.blend"
    image_path = output_dir / f"render-{variant}.png"
    script_path = Path(__file__).with_name("blender_worker.py")
    if any(ord(character) > 127 for character in str(script_path)):
        ascii_script = Path(tempfile.gettempdir()) / "residential_design_blender_worker.py"
        shutil.copyfile(script_path, ascii_script)
        script_path = ascii_script
    command = [
        str(executable), "--background", "--python", str(script_path), "--",
        str(input_path), str(blend_path), str(image_path),
    ]
    try:
        completed = await asyncio.to_thread(
            subprocess.run, command, capture_output=True, text=True,
            encoding="utf-8", errors="replace",
            timeout=settings.blender_render_timeout_seconds, check=False,
        )
    except subprocess.TimeoutExpired:
        return BlenderRenderResult(
            ok=False, project_id=preview.project_id, spec_version=preview.spec_version,
            executable=str(executable), error="Blender render timed out.",
        )
    finally:
        input_path.unlink(missing_ok=True)
    if completed.returncode != 0 or not blend_path.is_file() or not image_path.is_file():
        tail = (completed.stderr or completed.stdout or "Blender worker failed").strip().splitlines()
        return BlenderRenderResult(
            ok=False, project_id=preview.project_id, spec_version=preview.spec_version,
            executable=str(executable), error=" ".join(tail[-4:])[:1000],
        )
    images = _collect_render_images(preview, image_path)
    return BlenderRenderResult(
        ok=True, project_id=preview.project_id, spec_version=preview.spec_version,
        executable=str(executable), blend_path=str(blend_path), image_path=str(image_path),
        images=images,
    )


def _collect_render_images(
    preview: ProjectPreview, image_path: Path
) -> list[BlenderRenderImage]:
    rendered = [image_path, *sorted(
        candidate
        for candidate in image_path.parent.glob(f"{image_path.stem}-*.png")
        if candidate.is_file()
    )]
    views_by_id = {view.id: view for view in preview.render.camera_views}
    images: list[BlenderRenderImage] = []
    for index, path in enumerate(rendered):
        if index == 0 and preview.render.camera_views:
            view = preview.render.camera_views[0]
            view_id, label = view.id, view.label
        else:
            view_id = path.stem.removeprefix(f"{image_path.stem}-")
            view = views_by_id.get(view_id)
            label = view.label if view else f"效果图 {index + 1}"
        images.append(
            BlenderRenderImage(id=view_id, label=label, path=str(path))
        )
    return images


def _safe_id(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]", "_", value)[:80] or "project"


def _render_variant(options: BlenderRenderRequest) -> str:
    lights = "".join(
        (
            "d" if options.daylight else "-",
            "c" if options.ceiling_lights else "-",
            "a" if options.accent_lights else "-",
        )
    ).replace("-", "0")
    return "-".join(
        (
            options.weather,
            options.quality,
            "xray" if options.transparent_walls else "solid",
            "slab" if options.show_floor_slab else "noslab",
            lights,
        )
    )
