#!/usr/bin/env python3
"""Public-release hygiene audit for Residential Design.

Run before pushing a public release or opening the repository to the public:

    python scripts/public_release_audit.py

The audit is read-only and uses only the standard library. It inspects the
files Git would publish (tracked + untracked-but-not-ignored) and fails when
it finds local secrets, runtime data, third-party reference material, personal
paths, or brand-owned assets that are not cleared for redistribution.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

REQUIRED_FILES = (
    "LICENSE",
    "NOTICE",
    "THIRD_PARTY_NOTICES.md",
    "README.md",
    "CONTRIBUTING.md",
    "SECURITY.md",
)

FORBIDDEN_PREFIXES = (
    "测试/",
    "backups/",
    "incoming/",
    "data/runtime/",
    "tmp/",
    "output/",
    "dist/",
    "out/",
    "ops/",
    ".venv/",
    ".hypothesis/",
    ".mimosa/",
    ".playwright-cli/",
    ".v2c/",
    ".video_agent/",
)
FORBIDDEN_SUFFIXES = (".db", ".db-wal", ".db-shm", ".keystore", ".rar", ".7z", ".pptx", ".pem", ".p12")
BINARY_SUFFIXES = (
    ".png", ".jpg", ".jpeg", ".webp", ".gif", ".ico", ".docx", ".pdf", ".zip", ".glb", ".gltf",
    ".bin", ".woff", ".woff2", ".ttf", ".jar", ".apk", ".class", ".dex", ".so", ".dll", ".exe",
)

SECRET_PATTERNS = (
    ("provider token", re.compile(r"\b(?:sk|gho|ghp|github_pat|tvly|serper|xai|gsk|brv)[-_][A-Za-z0-9_\-]{16,}")),
    ("bearer token", re.compile(r"Bearer\s+[A-Za-z0-9_\-\.]{20,}")),
    ("assigned secret", re.compile(r"(?i)(api[_-]?key|token|secret|password)\s*[:=]\s*[\"'][A-Za-z0-9_\-\.]{16,}[\"']")),
)
_LOCAL_USER = "861" + "80"  # assembled at runtime so this scanner never flags itself
PERSONAL_PATTERNS = (
    re.compile(r"C:[\\/]+Users[\\/]+" + _LOCAL_USER, re.I),
    re.compile(r"pytest-of-" + _LOCAL_USER, re.I),
)


def _run_git(*args: str) -> str:
    completed = subprocess.run(
        ["git", "-C", str(ROOT), *args], capture_output=True, text=True, encoding="utf-8", errors="replace"
    )
    if completed.returncode != 0:
        raise RuntimeError(completed.stderr.strip() or f"git {' '.join(args)} failed")
    return completed.stdout


def candidate_files() -> list[str]:
    try:
        output = _run_git("ls-files", "-z", "-co", "--exclude-standard")
    except Exception as exc:  # pragma: no cover - git missing
        raise SystemExit(f"public_release_audit: git is required ({exc})") from exc
    return sorted({item for item in output.split("\0") if item})


def _read_text(path: Path) -> str | None:
    if path.suffix.lower() in BINARY_SUFFIXES or not path.is_file():
        return None
    try:
        return path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return None


def check_required(errors: list[str]) -> None:
    for name in REQUIRED_FILES:
        if not (ROOT / name).is_file():
            errors.append(f"missing required public-release file: {name}")


def check_paths(files: list[str], errors: list[str]) -> None:
    for rel in files:
        lowered = rel.lower()
        if rel == ".env" or (rel.startswith(".env.") and rel != ".env.example"):
            errors.append(f"secret environment file would be published: {rel}")
        if any(rel.startswith(prefix) for prefix in FORBIDDEN_PREFIXES):
            errors.append(f"forbidden local/runtime path would be published: {rel}")
        if lowered.endswith(FORBIDDEN_SUFFIXES):
            errors.append(f"forbidden file type would be published: {rel}")


def check_text(files: list[str], errors: list[str], notes: list[str]) -> None:
    for rel in files:
        text = _read_text(ROOT / rel)
        if text is None:
            continue
        for pattern in PERSONAL_PATTERNS:
            if pattern.search(text):
                errors.append(f"personal Windows user path in {rel}")
                break
        if rel.startswith("tests/"):
            continue  # obviously fake provider tokens are part of the redaction tests
        for label, pattern in SECRET_PATTERNS:
            match = pattern.search(text)
            if match:
                errors.append(f"possible {label} in {rel}: {match.group(0)[:12]}…")
        if rel == "scripts/public_release_audit.py":
            continue
    notes.append("secret scan skipped tests/ fixtures (fake provider tokens used by redaction tests)")


def check_real_product_library(errors: list[str], notes: list[str]) -> None:
    library_path = ROOT / "src" / "residential_design" / "data" / "real_product_library.json"
    if not library_path.is_file():
        notes.append("real_product_library.json not present; skipped brand-asset redistribution check")
        return
    try:
        library = json.loads(library_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        errors.append(f"real_product_library.json is not valid JSON: {exc}")
        return
    assets = library.get("assets") or {}
    today = date.today().isoformat()
    for asset_id, entry in assets.items():
        scope = entry.get("license_scope") or {}
        status = entry.get("status")
        auth = entry.get("authorization_status")
        source_type = entry.get("source_type")
        if auth == "revoked" or status == "revoked":
            continue  # audit-only tombstone, never rendered and contains no model payload
        problems: list[str] = []
        if status != "approved" or (entry.get("review_status") not in {"approved", "revoked"}):
            problems.append("not approved")
        if scope.get("allowed_commercial_use") is not True or scope.get("allowed_derivative") is not True:
            problems.append("commercial use / derivative not both allowed")
        if not entry.get("authorization_evidence"):
            problems.append("authorization_evidence missing")
        license_text = str(entry.get("license") or "")
        if auth == "cc_by" and source_type == "cc_by_model":
            # CC BY 4.0: redistribution is allowed with attribution; no expiry.
            if scope.get("allowed_redistribution") is not True:
                problems.append("CC BY asset must allow redistribution")
            if not re.search(r"CC[ -]?BY|Creative Commons Attribution", license_text, re.I):
                problems.append("license text must name CC BY / Creative Commons Attribution")
            if not str(entry.get("authorized_by") or "").strip():
                problems.append("attribution (authorized_by / copyright holder) missing")
            if "\u00a9" not in license_text and "(c)" not in license_text.lower() and "copyright" not in license_text.lower():
                problems.append("license text must carry the copyright/attribution notice")
            if not entry.get("product_url"):
                problems.append("source product URL missing for attribution")
        elif auth == "user_supplied_authorized":
            if scope.get("allowed_redistribution") is not True:
                problems.append("license_scope.allowed_redistribution is not true")
            expires = str(scope.get("expires_at") or "")
            if not expires or expires < today:
                problems.append("license expired or missing expires_at")
        else:
            problems.append(f"authorization_status {auth!r} is not cleared for public redistribution")
        if problems:
            errors.append(f"brand asset {asset_id!r} cannot be redistributed publicly: {'; '.join(problems)}")
    if not assets:
        notes.append("real product asset library is empty (awaiting authorized user assets) — nothing brand-owned is bundled")
    # Bundled real-product payloads are allowed only inside an approved asset directory
    # whose manifest entry passed the redistribution checks above.
    cleared = set()
    for asset_id, entry in assets.items():
        if entry.get("status") == "approved" and entry.get("authorization_status") in {"cc_by", "user_supplied_authorized"}:
            cleared.add(asset_id)
    real_dir = ROOT / "src" / "residential_design" / "web" / "assets" / "real_products"
    if real_dir.exists():
        stray = []
        for path in real_dir.rglob("*"):
            if not path.is_file():
                continue
            asset_dir = path.relative_to(real_dir).parts[0]
            if asset_dir not in cleared:
                stray.append(str(path.relative_to(real_dir)))
        if stray:
            errors.append(f"files under web/assets/real_products not covered by an approved, redistributable asset: {', '.join(stray[:5])}")
    # CC BY assets must carry attribution in the public notice file.
    notice_path = ROOT / "THIRD_PARTY_NOTICES.md"
    notice = notice_path.read_text(encoding="utf-8", errors="ignore") if notice_path.is_file() else ""
    for asset_id, entry in assets.items():
        cc_by_approved = entry.get("authorization_status") == "cc_by" and entry.get("status") == "approved"
        if cc_by_approved and (asset_id not in notice or not re.search(r"CC[ -]?BY", notice, re.I)):
            errors.append(f"CC BY asset {asset_id!r} lacks attribution in THIRD_PARTY_NOTICES.md")


def check_brand_catalog(errors: list[str], notes: list[str]) -> None:
    catalog_path = ROOT / "src" / "residential_design" / "data" / "brand_catalog.json"
    if not catalog_path.is_file():
        return
    try:
        catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        errors.append(f"brand_catalog.json is not valid JSON: {exc}")
        return
    items = catalog.get("items") or []
    with_images = [item.get("id") for item in items if item.get("image_urls")]
    if with_images:
        errors.append(f"brand catalog entries carry image URLs (must stay text-only): {with_images[:3]}")
    bad_status = sorted({str(item.get("asset_status")) for item in items} - {"not_modeled", "reference_3d_model_page"})
    if bad_status:
        errors.append(f"brand catalog declares unexpected asset_status values: {bad_status}")
    if not catalog.get("authorization_notice"):
        errors.append("brand_catalog.json is missing authorization_notice")
    notes.append(f"brand catalog: {len(items)} public text-only reference snapshots, 0 images, 0 models")


def main() -> int:
    errors: list[str] = []
    notes: list[str] = []
    files = candidate_files()
    check_required(errors)
    check_paths(files, errors)
    check_text(files, errors, notes)
    check_real_product_library(errors, notes)
    check_brand_catalog(errors, notes)
    print(f"public_release_audit: inspected {len(files)} publishable files")
    for note in notes:
        print(f"  note: {note}")
    if errors:
        print(f"FAIL — {len(errors)} issue(s):")
        for error in errors:
            print(f"  - {error}")
        return 1
    print("PASS — no secrets, runtime data, personal paths or unlicensed brand assets would be published")
    return 0


if __name__ == "__main__":
    sys.exit(main())
