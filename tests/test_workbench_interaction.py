from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKBENCH = ROOT / "src" / "residential_design" / "web" / "workbench.js"


def test_workbench_pauses_shadow_refresh_during_pointer_interaction() -> None:
    source = WORKBENCH.read_text(encoding="utf-8")
    assert "this.interacting = false;" in source
    assert "this.renderer.shadowMap.autoUpdate = false;" in source
    assert "this.renderer.shadowMap.autoUpdate = true;" in source
    assert "this.renderer.shadowMap.needsUpdate = true;" in source
    assert 'canvas.addEventListener("pointerdown", this.beginInteraction);' in source
    assert 'window.addEventListener("pointerup", this.endInteraction);' in source
    assert 'window.addEventListener("pointercancel", this.endInteraction);' in source
    assert 'window.addEventListener("blur", this.endInteraction);' in source
    assert 'this.canvas.removeEventListener("pointerdown", this.beginInteraction);' in source
    assert 'window.removeEventListener("pointerup", this.endInteraction);' in source
    # Idle rendering keeps shadows enabled; the optimization only applies while
    # the pointer is held down.
    assert "this.renderer.shadowMap.enabled = true;" in source
    assert 'this.frame = requestAnimationFrame(this.animate);' in source
