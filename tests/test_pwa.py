"""Static + in-process contract tests for the v0.4.0 PWA service worker.

No network access is required: every assertion reads files under
``src/residential_design/web`` or calls the FastAPI app through httpx's
in-process ASGI transport.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import httpx
import pytest

WEB_ROOT = Path(__file__).resolve().parent.parent / "src" / "residential_design" / "web"
SW_PATH = WEB_ROOT / "sw.js"
CACHE_PATTERN = re.compile(r"""const\s+CACHE\s*=\s*["'](rd-shell-v(\d+))["']""")
MODEL_SUFFIXES = {".glb", ".gltf", ".bin", ".hdr", ".exr", ".ktx2", ".draco", ".obj", ".fbx", ".usdz"}
TEXTURE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp"}
EXTERNAL_CDN_HOSTS = (
    "cdn.jsdelivr.net",
    "jsdelivr.net",
    "unpkg.com",
    "cdnjs.cloudflare.com",
    "fonts.googleapis.com",
    "fonts.gstatic.com",
    "ajax.googleapis.com",
    "code.jquery.com",
    "cdn.bootcdn.net",
    "staticfile.org",
)
EXPECTED_VENDOR_MODULES = {
    "/assets/vendor/lucide.min.js",
    "/assets/vendor/three.module.js",
    "/assets/vendor/three.core.min.js",
    "/assets/vendor/OrbitControls.js",
    "/assets/vendor/GLTFLoader.js",
    "/assets/vendor/BufferGeometryUtils.js",
}


def _sw_source() -> str:
    return SW_PATH.read_text(encoding="utf-8")


def _strip_js_comments(source: str) -> str:
    source = re.sub(r"/\*.*?\*/", "", source, flags=re.DOTALL)
    return re.sub(r"(?m)^\s*//.*$", "", source)


def _cache_name(source: str) -> tuple[str, int]:
    match = CACHE_PATTERN.search(source)
    assert match, "sw.js must declare `const CACHE = \"rd-shell-vN\"`"
    return match.group(1), int(match.group(2))


def _shell_entries(source: str) -> list[str]:
    match = re.search(r"const\s+SHELL\s*=\s*\[(.*?)\]", _strip_js_comments(source), re.DOTALL)
    assert match, "sw.js must declare a SHELL array"
    return re.findall(r"""["']([^"']+)["']""", match.group(1))


def _listener_block(source: str, event: str) -> str:
    """Return the exact callback body of ``self.addEventListener("<event>", ...)``."""
    pattern = re.compile(rf"""self\.addEventListener\(\s*["']{re.escape(event)}["']""")
    match = pattern.search(source)
    assert match, f"missing {event} listener"
    opening = source.find("{", match.end())
    assert opening != -1, f"missing callback body for {event}"
    depth = 0
    for position in range(opening, len(source)):
        char = source[position]
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return source[match.start() : position + 1]
    raise AssertionError(f"unbalanced braces in {event} listener")


def _function_block(source: str, name: str) -> str:
    match = re.search(rf"(?:async\s+)?function\s+{re.escape(name)}\s*\([^)]*\)\s*\{{", source)
    assert match, f"missing function {name}"
    start = match.start()
    index = source.index("{", match.end() - 1)
    depth = 0
    for position in range(index, len(source)):
        char = source[position]
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return source[start : position + 1]
    raise AssertionError(f"unbalanced braces in {name}")


def _shell_to_disk_path(entry: str) -> Path | None:
    if entry == "/":
        return WEB_ROOT / "index.html"
    if entry == "/plugins":
        return WEB_ROOT / "plugins.html"
    if entry.startswith("/assets/"):
        relative = entry[len("/assets/") :]
        if ".." in Path(relative).parts or relative.startswith("/"):
            return None
        return WEB_ROOT / relative
    return None


def _read_html(name: str) -> str:
    return (WEB_ROOT / name).read_text(encoding="utf-8")


def _importmap(html: str) -> dict[str, str]:
    match = re.search(
        r"""<script[^>]+type=["']importmap["'][^>]*>(.*?)</script>""", html, flags=re.DOTALL | re.IGNORECASE
    )
    if not match:
        return {}
    return dict(json.loads(match.group(1)).get("imports", {}))


def _static_import_specifiers(js_source: str) -> set[str]:
    cleaned = _strip_js_comments(js_source)
    pattern = re.compile(
        r"""(?:^|[;}\n])\s*(?:import|export)\s+(?:[^;"']*?\s+from\s+)?["']([^"']+)["']"""
    )
    dynamic = re.compile(r"""\bimport\s*\(\s*["']([^"']+)["']\s*\)""")
    return set(pattern.findall(cleaned)) | set(dynamic.findall(cleaned))


def _resolve_module(specifier: str, importer_path: str, imports: dict[str, str]) -> str | None:
    """Resolve an import specifier to a site path ("/assets/...") or None if external/bare."""
    if specifier.startswith(("http://", "https://", "//")):
        raise AssertionError(f"external module import {specifier!r} in {importer_path}")
    if specifier in imports:
        target = imports[specifier]
        assert target.startswith("/") and not target.startswith("//"), target
        return target
    if specifier.startswith("/"):
        return specifier
    if specifier.startswith("./") or specifier.startswith("../"):
        base = Path(importer_path).parent
        joined = (base / specifier).as_posix()
        # Normalise ".." segments in the posix path.
        parts: list[str] = []
        for part in joined.split("/"):
            if part in ("", "."):
                continue
            if part == "..":
                if parts:
                    parts.pop()
            else:
                parts.append(part)
        return "/" + "/".join(parts)
    return None


# --------------------------------------------------------------------------- #
# Cache version and lifecycle
# --------------------------------------------------------------------------- #
def test_cache_name_is_bumped_beyond_v8():
    source = _sw_source()
    cache_name, version = _cache_name(source)
    assert cache_name == f"rd-shell-v{version}"
    assert version >= 9, f"cache must be bumped past v8, got {cache_name}"
    assert 'CACHE = "rd-shell-v8"' not in source
    assert "rd-shell-v8" not in source


def test_install_precaches_shell_then_skips_waiting():
    block = _listener_block(_sw_source(), "install")
    assert "event.waitUntil(" in block
    assert re.search(r"caches\s*\.open\(CACHE\)", block)
    assert re.search(r"cache\.addAll\(", block)
    assert "SHELL" in block
    assert re.search(r"self\.skipWaiting\(\)", block)
    assert block.index("addAll") < block.index("skipWaiting")


def test_activate_deletes_every_stale_cache_then_claims_clients():
    block = _listener_block(_sw_source(), "activate")
    assert "event.waitUntil(" in block
    assert re.search(r"caches\s*\.keys\(\)", block)
    assert re.search(r"key\s*!==\s*CACHE", block), "activate must keep only the current CACHE"
    assert re.search(r"caches\.delete\(\s*key\s*\)", block)
    assert re.search(r"self\.clients\.claim\(\)", block)
    assert block.index("caches.delete") < block.index("clients.claim")


def test_skip_waiting_message_hook_is_optional_and_safe():
    block = _listener_block(_sw_source(), "message")
    assert "SKIP_WAITING" in block
    assert re.search(r"self\.skipWaiting\(\)", block)
    assert "event.waitUntil" not in block


# --------------------------------------------------------------------------- #
# SHELL integrity
# --------------------------------------------------------------------------- #
def test_shell_entries_are_local_unique_and_actually_exist():
    entries = _shell_entries(_sw_source())
    assert entries, "SHELL must not be empty"
    assert len(entries) == len(set(entries)), "SHELL must not contain duplicates"
    for entry in entries:
        assert entry.startswith("/"), f"SHELL entry must be root-relative: {entry}"
        assert not entry.startswith("//"), f"SHELL entry must not be protocol-relative: {entry}"
        assert "://" not in entry and " " not in entry, entry
        disk_path = _shell_to_disk_path(entry)
        assert disk_path is not None, f"unmapped SHELL entry: {entry}"
        assert disk_path.is_file(), f"SHELL entry {entry} maps to missing file {disk_path}"
        assert disk_path.stat().st_size > 0, f"SHELL entry {entry} is empty"


def test_shell_contains_core_app_files():
    entries = set(_shell_entries(_sw_source()))
    required = {
        "/",
        "/plugins",
        "/assets/styles.css",
        "/assets/app.js",
        "/assets/workbench.js",
        "/assets/manifest.webmanifest",
        "/assets/icons/icon.svg",
        "/assets/icons/icon-192.png",
        "/assets/icons/icon-512.png",
        "/assets/icons/icon-maskable-512.png",
    }
    assert required <= entries, f"SHELL missing core entries: {sorted(required - entries)}"


def test_shell_precaches_local_vendor_runtime_modules():
    entries = set(_shell_entries(_sw_source()))
    for module in sorted(EXPECTED_VENDOR_MODULES):
        disk_path = _shell_to_disk_path(module)
        assert disk_path is not None and disk_path.is_file(), f"vendor module missing on disk: {module}"
        assert module in entries, f"vendor runtime module should be precached for offline use: {module}"


def test_shell_never_precaches_gltf_models_or_textures():
    for entry in _shell_entries(_sw_source()):
        assert not entry.startswith("/assets/models/"), f"models are runtime-cached, not precached: {entry}"
        suffix = Path(entry).suffix.lower()
        assert suffix not in MODEL_SUFFIXES, f"model data must not be in SHELL: {entry}"
        if "/models/" in entry or "/textures/" in entry:
            assert suffix not in TEXTURE_SUFFIXES, f"model textures must not be in SHELL: {entry}"


def test_entry_pages_only_reference_local_precached_assets():
    entries = set(_shell_entries(_sw_source()))
    for page_name in ("index.html", "plugins.html"):
        html = _read_html(page_name)
        assert "<base" not in html.lower(), f"{page_name} must not use <base>"
        for tag_match in re.finditer(r"<(script|link)\b[^>]*>", html, flags=re.IGNORECASE):
            tag = tag_match.group(0)
            for attr in ("src", "href"):
                value_match = re.search(rf"""\b{attr}\s*=\s*["']([^"']+)["']""", tag, flags=re.IGNORECASE)
                if not value_match:
                    continue
                value = value_match.group(1).strip()
                if value.startswith("/assets/"):
                    disk_path = _shell_to_disk_path(value.split("?", 1)[0].split("#", 1)[0])
                    assert disk_path is not None and disk_path.is_file(), (
                        f"{page_name} references missing asset {value}"
                    )
                    assert value in entries, f"{page_name} references {value} which is not precached in SHELL"
        imports = _importmap(html)
        for specifier, target in imports.items():
            assert target.startswith("/assets/"), f"{page_name} importmap {specifier} must be local: {target}"
            disk_path = _shell_to_disk_path(target)
            assert disk_path is not None and disk_path.is_file(), f"importmap target missing: {target}"
            assert target in entries, f"importmap target not precached: {target}"


def test_js_module_graph_inside_shell_is_complete():
    """Every local module reachable from app.js / workbench.js must exist and be precached."""
    entries = set(_shell_entries(_sw_source()))
    imports = _importmap(_read_html("index.html"))
    assert "three" in imports and imports["three"].startswith("/assets/"), "three must be mapped locally"

    queue: list[tuple[str, str]] = [
        ("/assets/app.js", "index.html"),
        ("/assets/workbench.js", "index.html"),
    ]
    seen: set[str] = set()
    while queue:
        site_path, importer = queue.pop()
        if site_path in seen:
            continue
        seen.add(site_path)
        disk_path = _shell_to_disk_path(site_path)
        assert disk_path is not None and disk_path.is_file(), f"{importer} imports missing module {site_path}"
        if site_path.startswith("/assets/"):
            assert site_path in entries, f"module {site_path} (imported by {importer}) is not precached in SHELL"
        for specifier in _static_import_specifiers(disk_path.read_text(encoding="utf-8")):
            resolved = _resolve_module(specifier, site_path, imports)
            if resolved is not None and resolved.startswith("/assets/"):
                queue.append((resolved, site_path))


def test_manifest_icons_exist_and_are_precached():
    manifest = json.loads(_read_html("manifest.webmanifest"))
    assert manifest["start_url"] == "/"
    assert manifest["scope"] == "/"
    entries = set(_shell_entries(_sw_source()))
    icons = list(manifest.get("icons", []))
    for shortcut in manifest.get("shortcuts", []):
        icons.extend(shortcut.get("icons", []))
    assert icons, "manifest must declare icons"
    for icon in icons:
        src = icon["src"]
        assert src.startswith("/assets/"), f"manifest icon must be local: {src}"
        disk_path = _shell_to_disk_path(src)
        assert disk_path is not None and disk_path.is_file(), f"manifest icon missing on disk: {src}"
        assert src in entries, f"manifest icon not precached: {src}"


# --------------------------------------------------------------------------- #
# Fetch strategies and API exclusion
# --------------------------------------------------------------------------- #
def test_api_routes_are_explicitly_excluded_from_the_worker():
    source = _strip_js_comments(_sw_source())
    api_block = _function_block(source, "isApi")
    for marker in ("/v1/", "/health", "/downloads/", "/docs", "/openapi"):
        assert f'"{marker}"' in api_block or f"'{marker}'" in api_block, f"isApi must cover {marker}"
    assert api_block.count("startsWith") >= 4
    assert "cache" not in api_block.lower(), "isApi must only classify URLs"

    fetch_block = _listener_block(source, "fetch")
    assert re.search(r"request\.method\s*!==\s*[\"']GET[\"']", fetch_block)
    assert re.search(r"url\.origin\s*!==\s*self\.location\.origin", fetch_block)
    assert re.search(r"if\s*\(\s*isApi\(url\)\s*\)\s*return\s*;", fetch_block)
    respond_positions = [match.start() for match in re.finditer(r"event\.respondWith\(", fetch_block)]
    assert len(respond_positions) == 2, "fetch handler should respondWith only navigate + static branches"
    api_guard = fetch_block.index("if (isApi(url)) return;")
    assert api_guard < respond_positions[0], "API guard must run before any respondWith"
    assert "caches.open" not in fetch_block and "cache.put" not in fetch_block


def test_navigation_is_network_first_with_cached_shell_fallback():
    source = _strip_js_comments(_sw_source())
    fetch_block = _listener_block(source, "fetch")
    assert re.search(r"request\.mode\s*===\s*[\"']navigate[\"']", fetch_block)
    assert "networkFirst(request)" in fetch_block
    block = _function_block(source, "networkFirst")
    try_index = block.index("try {")
    fetch_index = block.index("await fetch(request)")
    catch_index = block.index("catch (error)")
    assert try_index < fetch_index < catch_index
    assert "response.clone()" in block and "cache.put(request, copy)" in block
    assert "caches.match(request" in block[catch_index:]
    assert 'caches.match("/")' in block[catch_index:]
    assert 'caches.match("/plugins")' in block[catch_index:]
    assert "throw error" in block[catch_index:]


def test_static_assets_use_stale_while_revalidate():
    source = _strip_js_comments(_sw_source())
    fetch_block = _listener_block(source, "fetch")
    assert "staleWhileRevalidate(event, request)" in fetch_block
    block = _function_block(source, "staleWhileRevalidate")
    assert re.search(r"await\s+cache\.match\(request\)", block)
    assert "fetch(request)" in block
    assert "cache.put(request, copy)" in block
    assert "response.clone()" in block
    cached_branch = block[block.index("if (cached)") :]
    assert "event.waitUntil(" in cached_branch
    assert "return cached;" in cached_branch
    assert "return network;" in block
    # Only cache successful, same-origin basic 200 responses.
    guard = _function_block(source, "isCacheable")
    assert "response.ok" in guard and "response.status === 200" in guard
    assert 'response.type === "basic"' in guard


def test_worker_source_has_no_external_urls():
    source = _sw_source()
    assert "http://" not in source and "https://" not in source
    assert "//cdn" not in source


# --------------------------------------------------------------------------- #
# No external CDN dependency in the app shell
# --------------------------------------------------------------------------- #
def test_app_shell_has_no_external_cdn_dependencies():
    for name in ("index.html", "plugins.html", "styles.css", "app.js", "workbench.js", "sw.js"):
        text = (WEB_ROOT / name).read_text(encoding="utf-8").lower()
        for host in EXTERNAL_CDN_HOSTS:
            assert host not in text, f"{name} references external CDN host {host}"

    for page_name in ("index.html", "plugins.html"):
        html = _read_html(page_name)
        for value in re.findall(r"""\b(?:src|href)\s*=\s*["']([^"']+)["']""", html, flags=re.IGNORECASE):
            value = value.strip().lower()
            assert not value.startswith(("http://", "https://", "//")), f"{page_name} loads external URL {value}"
        for target in _importmap(html).values():
            assert target.startswith("/") and not target.startswith("//"), f"{page_name} importmap is not local"

    css = (WEB_ROOT / "styles.css").read_text(encoding="utf-8")
    for url_match in re.finditer(r"""url\(\s*["']?([^"')]+)""", css):
        target = url_match.group(1).strip().lower()
        assert not target.startswith(("http://", "https://", "//")), f"styles.css loads external URL {target}"
    for import_match in re.finditer(r"""@import\s+(?:url\()?["']?([^"');]+)""", css):
        target = import_match.group(1).strip().lower()
        assert not target.startswith(("http://", "https://", "//")), f"styles.css @import external {target}"

    for name in ("app.js", "workbench.js", "sw.js"):
        js_source = _strip_js_comments((WEB_ROOT / name).read_text(encoding="utf-8"))
        for specifier in _static_import_specifiers(js_source):
            assert not specifier.startswith(("http://", "https://", "//")), f"{name} imports external {specifier}"


# --------------------------------------------------------------------------- #
# Served worker (in-process ASGI, no real network)
# --------------------------------------------------------------------------- #
@pytest.mark.asyncio
async def test_served_service_worker_matches_disk_and_sets_headers():
    from residential_design.api import app

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        worker = await client.get("/sw.js")
        assert worker.status_code == 200
        assert "application/javascript" in worker.headers["content-type"]
        assert worker.headers.get("cache-control") == "no-cache"
        assert worker.headers.get("service-worker-allowed") == "/"
        assert worker.text == SW_PATH.read_text(encoding="utf-8")
        cache_name, version = _cache_name(worker.text)
        assert version >= 9 and cache_name != "rd-shell-v8"

        for entry in _shell_entries(worker.text):
            if entry in ("/", "/plugins"):
                continue
            response = await client.get(entry)
            assert response.status_code == 200, f"SHELL entry {entry} is not served"
