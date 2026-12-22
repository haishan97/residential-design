from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import shutil
import subprocess
import tempfile
import uuid
from pathlib import Path

from .config import Settings
from .models import (
    BlenderRenderImage,
    BlenderRenderRequest,
    BlenderRenderResult,
    BlenderSystemInfo,
    ProjectPreview,
)

logger = logging.getLogger(__name__)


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
    found = shutil.which(name)
    return Path(found) if found else None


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
    options = render_options or BlenderRenderRequest()
    variant = _render_variant(options)
    blend_path = output_dir / f"scene-{variant}.blend"
    image_path = output_dir / f"render-{variant}.png"
    # Render into an isolated staging directory and only promote complete
    # outputs into the version directory on success, so a failed render can
    # never present stale files from a previous attempt as a fresh result.
    staging_dir = Path(tempfile.mkdtemp(prefix="render-", dir=output_dir))
    staging_blend = staging_dir / blend_path.name
    staging_image = staging_dir / image_path.name
    script_path = Path(__file__).with_name("blender_worker.py")
    ascii_script: Path | None = None
    if any(ord(character) > 127 for character in str(script_path)):
        # Blender rejects worker scripts under non-ASCII install paths; give
        # each render its own ASCII-named copy so concurrent renders cannot
        # race the shared temp file against a starting Blender process.
        ascii_script = Path(tempfile.gettempdir()) / f"rd_blender_worker_{uuid.uuid4().hex}.py"
        shutil.copyfile(script_path, ascii_script)
        script_path = ascii_script
    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".json", prefix="preview-", dir=staging_dir,
        encoding="utf-8", delete=False,
    ) as handle:
        payload = preview.model_dump(mode="json")
        payload["render_options"] = options.model_dump(mode="json")
        model_root = (
            settings.procedural_model_root.expanduser().resolve()
            if settings.procedural_model_root is not None
            else settings.user_asset_path.expanduser().resolve().parent / "procedural_models"
        )
        payload["runtime_assets"] = {
            "user_asset_path": str(settings.user_asset_path),
            "procedural_model_root": str(model_root),
        }
        json.dump(payload, handle, ensure_ascii=False)
        input_path = Path(handle.name)
    command = [
        str(executable), "--background", "--python", str(script_path), "--",
        str(input_path), str(staging_blend), str(staging_image),
    ]
    try:
        try:
            completed = await asyncio.to_thread(
                subprocess.run, command, capture_output=True, text=True,
                encoding="utf-8", errors="replace",
                timeout=_render_timeout(settings, options), check=False,
            )
        except subprocess.TimeoutExpired:
            _discard_variant_outputs(output_dir, variant)
            return BlenderRenderResult(
                ok=False, project_id=preview.project_id, spec_version=preview.spec_version,
                executable=str(executable), error="Blender render timed out.",
            )
        if completed.returncode != 0 or not staging_blend.is_file() or not staging_image.is_file():
            logger.error(
                "Blender render failed for %s v%s variant=%s returncode=%s\n%s",
                preview.project_id, preview.spec_version, variant, completed.returncode,
                (completed.stderr or completed.stdout or "").strip()[-4000:],
            )
            _discard_variant_outputs(output_dir, variant)
            tail = (completed.stderr or completed.stdout or "Blender worker failed").strip().splitlines()
            return BlenderRenderResult(
                ok=False, project_id=preview.project_id, spec_version=preview.spec_version,
                executable=str(executable), error=" ".join(tail[-4:])[:1000],
            )
        _promote_render_outputs(staging_dir, output_dir, blend_path.name, image_path.name)
    finally:
        input_path.unlink(missing_ok=True)
        if ascii_script is not None:
            ascii_script.unlink(missing_ok=True)
        shutil.rmtree(staging_dir, ignore_errors=True)
    images = _collect_render_images(preview, image_path)
    return BlenderRenderResult(
        ok=True, project_id=preview.project_id, spec_version=preview.spec_version,
        executable=str(executable), blend_path=str(blend_path), image_path=str(image_path),
        images=images,
    )


def _discard_variant_outputs(output_dir: Path, variant: str) -> None:
    blend_path = output_dir / f"scene-{variant}.blend"
    blend_path.unlink(missing_ok=True)
    for stale in output_dir.glob(f"render-{variant}*.png"):
        stale.unlink(missing_ok=True)


def _promote_render_outputs(
    staging_dir: Path, output_dir: Path, blend_name: str, image_name: str
) -> None:
    # Drop previous per-view renders first so a render with fewer camera views
    # cannot leave stale view images behind for the glob to pick up.
    for stale in output_dir.glob(f"{Path(image_name).stem}-*.png"):
        stale.unlink(missing_ok=True)
    os.replace(staging_dir / blend_name, output_dir / blend_name)
    for rendered in sorted(staging_dir.glob("*.png")):
        os.replace(rendered, output_dir / rendered.name)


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
    parts = [
        options.weather,
        options.quality,
        "xray" if options.transparent_walls else "solid",
        "slab" if options.show_floor_slab else "noslab",
        lights,
    ]
    # Cycles stills are slower path-traced finals: keep them in their own
    # variant namespace so they never overwrite the EEVEE preview renders.
    if getattr(options, "engine", "eevee") == "cycles":
        parts.append("cycles")
    return "-".join(parts)


def _render_timeout(settings, options: BlenderRenderRequest) -> float:
    """Wall-clock budget for one Blender run.

    EEVEE renders finish in ~15 s; Cycles stills are path-traced and take
    roughly 50 s (standard) to several minutes (final), so they get a larger
    floor while a configured larger timeout is always honoured.
    """
    timeout = float(settings.blender_render_timeout_seconds)
    if getattr(options, "engine", "eevee") == "cycles":
        timeout = max(timeout, 600.0 if options.quality == "final" else 300.0)
    return timeout
