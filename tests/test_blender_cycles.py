from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from residential_design.blender import _render_timeout, _render_variant
from residential_design.models import BlenderRenderRequest

ROOT = Path(__file__).resolve().parents[1]
WORKER = ROOT / "src" / "residential_design" / "blender_worker.py"
BLENDER = ROOT / "src" / "residential_design" / "blender.py"


def test_render_request_defaults_to_eevee_and_accepts_cycles():
    assert BlenderRenderRequest().engine == "eevee"
    cycles = BlenderRenderRequest(engine="cycles", quality="standard")
    assert cycles.engine == "cycles"
    payload = cycles.model_dump(mode="json")
    assert payload["engine"] == "cycles"
    assert payload["weather"] == "sunny" and payload["quality"] == "standard"
    with pytest.raises(ValidationError):
        BlenderRenderRequest(engine="octane")


def test_cycles_renders_get_their_own_variant_namespace():
    eevee = _render_variant(BlenderRenderRequest())
    cycles = _render_variant(BlenderRenderRequest(engine="cycles"))
    assert eevee == "sunny-standard-solid-slab-dca"
    assert cycles == "sunny-standard-solid-slab-dca-cycles"
    assert _render_variant(BlenderRenderRequest(engine="cycles", quality="final")).endswith("-cycles")


def test_worker_configures_cycles_gpu_with_denoise_and_falls_back():
    source = WORKER.read_text(encoding="utf-8")
    assert "def configure_cycles(scene, final_quality):" in source
    block = source[source.index("def configure_cycles(") : source.index("def configure_scene(")]
    assert 'scene.render.engine = "CYCLES"' in block
    assert 'for backend in ("OPTIX", "CUDA"):' in block
    assert 'cycles.device = "GPU"' in block
    assert '"use_denoising", True' in block
    assert '"OPENIMAGEDENOISE"' in block
    assert "except Exception:" in block
    configure = source[source.index("def configure_scene(") : source.index("def configure_scene(") + 700]
    assert 'os.environ.get("DESIGN_BLENDER_ENGINE")' in configure
    assert 'if engine == "cycles":\n        configure_cycles(scene, final_quality)' in configure
    assert 'scene.render.engine = "BLENDER_EEVEE_NEXT"' in configure


def test_render_payload_forwards_engine_to_worker():
    source = BLENDER.read_text(encoding="utf-8")
    assert 'payload["render_options"] = options.model_dump(mode="json")' in source
    assert "BlenderRenderRequest" in source


def test_cycles_renders_get_a_longer_timeout_budget():
    from types import SimpleNamespace

    settings = SimpleNamespace(blender_render_timeout_seconds=120.0)
    assert _render_timeout(settings, BlenderRenderRequest()) == 120.0
    assert _render_timeout(settings, BlenderRenderRequest(engine="cycles")) == 300.0
    assert _render_timeout(settings, BlenderRenderRequest(engine="cycles", quality="final")) == 600.0
    generous = SimpleNamespace(blender_render_timeout_seconds=900.0)
    assert _render_timeout(generous, BlenderRenderRequest(engine="cycles", quality="final")) == 900.0
    assert "timeout=_render_timeout(settings, options), check=False," in BLENDER.read_text(encoding="utf-8")
