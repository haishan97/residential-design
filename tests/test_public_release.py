"""Public-release hygiene contract for Residential Design."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_public_release_audit_passes_on_repository():
    completed = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "public_release_audit.py")],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=ROOT,
        timeout=120,
        check=False,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert "PASS" in completed.stdout
    assert "brand catalog: 21 public text-only reference snapshots, 0 images, 0 models" in completed.stdout


def test_license_notices_and_gitignore_cover_public_release_requirements():
    license_text = (ROOT / "LICENSE").read_text(encoding="utf-8")
    assert "Apache License" in license_text and "Version 2.0" in license_text
    notices = (ROOT / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
    for needle in ("wayfair_mercer41_frankie_velvet_sofa", "CC BY 4.0", "Eric Chadwick", "Wayfair, LLC", "three.js", "Poly Haven", "Lucide"):
        assert needle in notices, needle
    gitignore = (ROOT / ".gitignore").read_text(encoding="utf-8")
    for pattern in ("测试/", "backups/", "incoming/", "data/runtime/", "dist/", "*.keystore"):
        assert pattern in gitignore, pattern
    for required in ("NOTICE", "CONTRIBUTING.md", "SECURITY.md", "CODE_OF_CONDUCT.md", "CITATION.cff"):
        assert (ROOT / required).is_file(), required
