"""Fetch CC0 PBR texture sets (ambientCG) for the furniture material families.

Downloads the 1K-JPG bundles of the chosen sets, extracts the maps the
renderers need and lays them out in the project's own convention:

    web/assets/pbr/<item_id>/diff.jpg      sRGB   base colour
    web/assets/pbr/<item_id>/nor_gl.jpg    linear tangent-space normal (OpenGL)
    web/assets/pbr/<item_id>/rough.jpg     linear roughness
    web/assets/pbr/<item_id>/ao.jpg        linear ambient occlusion (optional)
    web/assets/pbr/<item_id>/metal.jpg     linear metalness (optional)

Every downloaded archive goes to its own fresh directory first (downloaded
files are untrusted until unpacked).  The manifest that references these sets
is ``src/residential_design/data/pbr_library.json``; keep the ``source`` /
``license`` fields there in sync with what this script prints.

Only the ambientCG hosts are fetchable (the API and its file CDN), each hop
resolved to a public address, at most three redirects — the zip URLs come from
the API response and hop to the CDN, so per-hop validation is what keeps this
script from being pointed at an internal service.

Usage::

    python tools/fetch_pbr_sets.py [--force]
"""
from __future__ import annotations

import argparse
import ipaddress
import json
import shutil
import socket
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

API = "https://ambientcg.com/api/v2/full_json"
# The API and the download endpoint live on ambientcg.com; the file download
# redirects (302) to ambientCG's own CDN, which is why the CDN is listed too.
_ALLOWED_HOSTS = {"ambientcg.com", "acg-download.struffelproductions.com"}
_MAX_HOPS = 3
OUT_ROOT = Path(__file__).resolve().parent.parent / "src" / "residential_design" / "web" / "assets" / "pbr"

# item_id -> (query, pinned asset id).  Diffuse + normal + roughness are
# required; the optional maps are extracted when the set ships them and wired
# only then.  The pinned ids keep the manifest reproducible.
FAMILIES: dict[str, tuple[str, str]] = {
    "pbr_fabric_linen": ("fabric weave", "Fabric019"),
    "pbr_leather_grain": ("leather", "Leather037"),
    "pbr_plaster_paint": ("plaster", "PaintedPlaster017"),
    "pbr_metal_brushed": ("brushed metal", "Metal009"),
}

# ambientCG's 1K-JPG bundles keep every map at the archive root as
# "<assetId>_1K-JPG_<Map>.jpg" (not inside a folder).
MAP_SUFFIXES = {
    "diff": "Color",
    "nor_gl": "NormalGL",
    "rough": "Roughness",
    "ao": "AmbientOcclusion",
    "metal": "Metalness",
}
REQUIRED_MAPS = ("diff", "nor_gl", "rough")


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise urllib.error.HTTPError(newurl, code, "redirects disabled", headers, fp)


_OPENER = urllib.request.build_opener(_NoRedirects)


def _require_public_host(hostname: str) -> None:
    infos = socket.getaddrinfo(hostname, 443, type=socket.SOCK_STREAM)
    for info in infos:
        address = ipaddress.ip_address(info[4][0])
        if not address.is_global or address.is_loopback or address.is_link_local:
            raise ValueError(f"{hostname} resolves to a non-public address ({address})")


def _fetch(url: str, *, timeout: float):
    """Open ``url`` only when every hop is https on the allow-listed public hosts."""
    current = url
    for _hop in range(_MAX_HOPS + 1):
        parsed = urllib.parse.urlparse(current)
        if parsed.scheme != "https" or parsed.hostname not in _ALLOWED_HOSTS:
            raise ValueError(f"refusing to fetch {current!r}: host not allow-listed")
        _require_public_host(parsed.hostname)
        request = urllib.request.Request(
            current,
            headers={"User-Agent": "residential-design-pbr-fetch/1.0 (https://github.com/haishan97/residential-design)"},
        )
        try:
            return _OPENER.open(request, timeout=timeout)
        except urllib.error.HTTPError as exc:
            location = exc.headers.get("Location") if exc.code in (301, 302, 303, 307, 308) else None
            if location is None:
                raise
            current = urllib.parse.urljoin(current, location)
    raise ValueError(f"too many redirects fetching {url!r}")


def _http_json(url: str) -> dict:
    with _fetch(url, timeout=30) as response:
        return json.loads(response.read().decode("utf-8"))


def _pick_asset(query: str, prefer: str | None) -> tuple[str, str] | None:
    """The pinned asset if it ships a 1K-JPG bundle, else the first one that does.

    ``zipContent`` is not filled in by the API, so whether a bundle carries the
    wanted maps is only known after unpacking; the caller checks for missing
    maps afterwards.
    """
    payload = _http_json(f"{API}?type=Material&include=downloadData&limit=10&q={urllib.parse.quote(query)}")
    fallback: tuple[str, str] | None = None
    for asset in payload.get("foundAssets", []):
        asset_id = asset.get("assetId")
        if not asset_id:
            continue
        zip_url = None
        for folder in (asset.get("downloadFolders") or {}).values():
            for category in (folder.get("downloadFiletypeCategories") or {}).values():
                for download in category.get("downloads") or []:
                    if download.get("attribute") != "1K-JPG":
                        continue
                    zip_url = download.get("downloadLink") or download.get("fullDownloadPath")
        if not zip_url:
            continue
        if prefer and asset_id == prefer:
            return asset_id, zip_url
        fallback = fallback or (asset_id, zip_url)
    return fallback


def _download_and_extract(asset_id: str, zip_url: str, out_dir: Path) -> dict[str, int]:
    staging = Path(tempfile.mkdtemp(prefix="rd_pbr_dl_"))
    try:
        archive = staging / "set.zip"
        with _fetch(zip_url, timeout=120) as response, archive.open("wb") as sink:
            shutil.copyfileobj(response, sink)
        with zipfile.ZipFile(archive) as bundle:
            for name in bundle.namelist():
                if name.endswith("/"):
                    continue
                for kind, suffix in MAP_SUFFIXES.items():
                    if Path(name).name == f"{asset_id}_1K-JPG_{suffix}.jpg":
                        out_dir.mkdir(parents=True, exist_ok=True)
                        with bundle.open(name) as source, (out_dir / f"{kind}.jpg").open("wb") as sink:
                            shutil.copyfileobj(source, sink)
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    return {path.name: path.stat().st_size for path in sorted(out_dir.glob("*.jpg"))}


def fetch(force: bool) -> int:
    for item_id, (query, prefer) in FAMILIES.items():
        out_dir = OUT_ROOT / item_id
        if not force and (out_dir / "diff.jpg").is_file():
            print(f"[skip] {item_id} already present")
            continue
        picked = _pick_asset(query, prefer)
        if picked is None:
            print(f"[miss] {item_id}: no 1K-JPG bundle found", file=sys.stderr)
            return 1
        asset_id, zip_url = picked
        sizes = _download_and_extract(asset_id, zip_url, out_dir)
        got = {path.name.split(".")[0] for path in out_dir.glob("*.jpg")}
        missing = set(REQUIRED_MAPS) - got
        if missing:
            print(f"[fail] {item_id}: missing maps {sorted(missing)}", file=sys.stderr)
            return 1
        print(json.dumps({"item": item_id, "source": "ambientCG", "license": "CC0 1.0", "asset_id": asset_id, "maps": sorted(got), "bytes": sizes}, ensure_ascii=False))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--force", action="store_true", help="re-download even if the set exists")
    return fetch(parser.parse_args().force)


if __name__ == "__main__":
    raise SystemExit(main())
