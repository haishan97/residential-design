#!/usr/bin/env python
"""Performance benchmark for the Residential Design web shell.

Measures, with headless Playwright Chromium forced onto the SwiftShader software
rasteriser:

* navigation timing (DOMContentLoaded / load / transferSize / encodedBodySize) and
  paint timings (FCP, LCP when available) for ``/`` and ``/plugins``;
* resource timing volume, grouped by category (js / css / image / model / font /
  other static / api), with response headers (Content-Encoding, Cache-Control);
* the Blender WebGL workbench: scene Objects / Tris text, WebGL renderer string
  and 120 requestAnimationFrame intervals (mean / p95 / estimated FPS);
* page errors, console errors and failed requests.

Outputs a machine-readable JSON report and a Chinese Markdown summary. An earlier
JSON report can be passed with ``--baseline`` to render a baseline/current diff.

Typical usage (from the repository root)::

    python scripts/perf_benchmark.py --label baseline_v0.3.0 --version v0.3.0 \
        --out docs/performance/baseline_v0.3.0.json \
        --markdown docs/performance/baseline_v0.3.0.md

    python scripts/perf_benchmark.py --label final_v0.4.0 --version v0.4.0 \
        --baseline docs/performance/baseline_v0.3.0.json \
        --out docs/performance/perf_v0.4.0.json \
        --markdown docs/performance/v0.4.0-benchmark.md

Requires the ``playwright`` Python package and an installed Chromium. The project
``.venv`` does not ship Playwright; the interpreter that has it (on the reference
machine: the Anaconda ``python``) can be used, or ``playwright`` can be installed
into the venv.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import statistics
import sys
import time
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

REPO_ROOT = Path(__file__).resolve().parent.parent

LAUNCH_ARGS = [
    "--use-gl=angle",
    "--use-angle=swiftshader",
    "--enable-unsafe-swiftshader",
    "--ignore-gpu-blocklist",
]

PAGES = [("/", "home"), ("/plugins", "plugins")]

# Injected before any page script: capture WebGL context facts (renderer string),
# LCP / CLS / long tasks. Purely observational, never changes rendering.
INIT_SCRIPT = r"""
(() => {
  window.__perf = { gl: [], lcp: null, cls: 0, longTasks: [] };
  try {
    const origGetContext = HTMLCanvasElement.prototype.getContext;
    HTMLCanvasElement.prototype.getContext = function (type, ...args) {
      const ctx = origGetContext.call(this, type, ...args);
      if (ctx && /webgl/i.test(String(type))) {
        try {
          const ext = ctx.getExtension("WEBGL_debug_renderer_info");
          window.__perf.gl.push({
            contextType: String(type),
            vendor: ext ? ctx.getParameter(ext.UNMASKED_VENDOR_WEBGL) : ctx.getParameter(ctx.VENDOR),
            renderer: ext ? ctx.getParameter(ext.UNMASKED_RENDERER_WEBGL) : ctx.getParameter(ctx.RENDERER),
            version: ctx.getParameter(ctx.VERSION),
          });
        } catch (err) {
          window.__perf.gl.push({ contextType: String(type), error: String(err) });
        }
      }
      return ctx;
    };
  } catch (err) { window.__perf.glError = String(err); }
  try {
    new PerformanceObserver((list) => {
      for (const entry of list.getEntries()) {
        window.__perf.lcp = {
          startTime: entry.startTime,
          size: entry.size,
          element: entry.element ? entry.element.tagName : null,
        };
      }
    }).observe({ type: "largest-contentful-paint", buffered: true });
  } catch (err) { window.__perf.lcpError = String(err); }
  try {
    new PerformanceObserver((list) => {
      for (const entry of list.getEntries()) {
        if (!entry.hadRecentInput) window.__perf.cls += entry.value;
      }
    }).observe({ type: "layout-shift", buffered: true });
  } catch (err) { window.__perf.clsError = String(err); }
  try {
    new PerformanceObserver((list) => {
      for (const entry of list.getEntries()) {
        window.__perf.longTasks.push({ start: entry.startTime, duration: entry.duration });
      }
    }).observe({ type: "longtask", buffered: true });
  } catch (err) { window.__perf.longTaskError = String(err); }
  // v0.4.0 workbench reports GLTF loading progress on window as a CustomEvent.
  try {
    window.addEventListener("rd:assets-status", (event) => {
      window.__perf.modelStatus = event.detail || null;
    });
  } catch (err) { window.__perf.modelStatusError = String(err); }
})();
"""

EMPTY_HIDDEN_JS = """() => {
  const empty = document.querySelector('#blender-empty');
  if (!empty) return true;
  return empty.classList.contains('hidden') || empty.hidden ||
    getComputedStyle(empty).display === 'none' || getComputedStyle(empty).visibility === 'hidden';
}"""

SCENE_STATE_JS = """() => {
  const statusEl = document.querySelector('#blender-status');
  const statsEl = document.querySelector('#scene-stats');
  const empty = document.querySelector('#blender-empty');
  const ws = document.querySelector('#blender-workspace');
  const canvas = document.querySelector('#blender-canvas');
  const status = statusEl ? statusEl.textContent.trim() : '';
  const stats = statsEl ? statsEl.textContent.trim() : '';
  const emptyHidden = !empty || empty.classList.contains('hidden') || empty.hidden ||
    getComputedStyle(empty).display === 'none' || getComputedStyle(empty).visibility === 'hidden';
  const workspaceVisible = !ws || (!ws.hidden && getComputedStyle(ws).display !== 'none');
  const objectsMatch = /Objects\\s*([\\d,]+)/i.exec(stats);
  const trisMatch = /Tris\\s*([\\d,]+)/i.exec(stats);
  const objects = objectsMatch ? Number(objectsMatch[1].replace(/,/g, '')) : null;
  const triangles = trisMatch ? Number(trisMatch[1].replace(/,/g, '')) : null;
  let readyFlag = null;
  if (typeof window.__workbenchReady === 'boolean') readyFlag = window.__workbenchReady;
  const wb = window.__workbench || window.workbench;
  if (readyFlag === null && wb && typeof wb === 'object') {
    for (const key of ['ready', 'sceneReady', 'assetsReady', 'isReady']) {
      if (typeof wb[key] === 'boolean') { readyFlag = wb[key]; break; }
    }
  }
  const sized = !!canvas && canvas.width > 0 && canvas.height > 0;
  const hasScene = (objects !== null && objects > 0) || /就绪|ready/i.test(status);
  const perf = window.__perf || {};
  const ms = perf.modelStatus || null;
  const modelSettled = !ms || ((ms.pending || 0) === 0 && ((ms.total || 0) === 0 || (ms.loaded || 0) + (ms.failed || 0) >= (ms.total || 0)));
  return {
    status, stats, emptyHidden, workspaceVisible, objects, triangles,
    canvas: canvas ? {
      width: canvas.width, height: canvas.height,
      clientWidth: canvas.clientWidth, clientHeight: canvas.clientHeight,
    } : null,
    assetsSource: document.body ? document.body.dataset.assetsSource || null : null,
    modelStatus: ms,
    modelSettled,
    readyFlag, ready: workspaceVisible && emptyHidden && sized && hasScene && modelSettled && readyFlag !== false,
  };
}"""

SAMPLE_FRAMES_JS = """async (opts) => {
  const run = (count) => new Promise((resolve) => {
    const out = [];
    let prev = null;
    let done = false;
    const finish = (timedOut) => {
      if (done) return;
      done = true;
      clearTimeout(timer);
      resolve({ samples: out, timedOut });
    };
    const timer = setTimeout(() => finish(true), opts.maxWaitMs);
    const step = (t) => {
      if (done) return;
      if (prev !== null) out.push(t - prev);
      prev = t;
      if (out.length >= count) { finish(false); return; }
      requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  });
  const started = performance.now();
  const warm = opts.warmup > 0 ? await run(opts.warmup) : { samples: [], timedOut: false };
  const main = await run(opts.frames);
  return {
    warmup_samples_ms: warm.samples,
    warmup_timed_out: warm.timedOut,
    samples_ms: main.samples,
    timed_out: main.timedOut,
    wall_ms: performance.now() - started,
    visibility_state: document.visibilityState,
    viewport: { width: window.innerWidth, height: window.innerHeight, dpr: window.devicePixelRatio },
  };
}"""

COLLECT_JS = """() => {
  const nav = performance.getEntriesByType('navigation')[0];
  const paints = performance.getEntriesByType('paint').map((e) => ({ name: e.name, startTime: e.startTime }));
  const resources = performance.getEntriesByType('resource').map((e) => ({
    name: e.name,
    initiatorType: e.initiatorType,
    startTime: e.startTime,
    duration: e.duration,
    transferSize: e.transferSize,
    encodedBodySize: e.encodedBodySize,
    decodedBodySize: e.decodedBodySize,
    nextHopProtocol: e.nextHopProtocol || null,
    renderBlockingStatus: e.renderBlockingStatus || null,
  }));
  const perf = window.__perf || {};
  const wb = window.__workbench || window.workbench;
  return {
    navigation: nav ? nav.toJSON() : null,
    paints,
    resources,
    lcp: perf.lcp || null,
    cls: perf.cls || 0,
    longTasks: perf.longTasks || [],
    gl: perf.gl || [],
    modelStatus: perf.modelStatus || null,
    hasWorkbenchGlobal: !!wb,
    workbenchGlobalKeys: wb && typeof wb === 'object' ? Object.keys(wb).slice(0, 40) : [],
    workbenchReadyFlag: typeof window.__workbenchReady === 'boolean' ? window.__workbenchReady : null,
    visibilityState: document.visibilityState,
    hardware: {
      hardwareConcurrency: navigator.hardwareConcurrency || null,
      deviceMemory: navigator.deviceMemory || null,
      devicePixelRatio: window.devicePixelRatio || null,
      userAgent: navigator.userAgent,
    },
  };
}"""

SW_INFO_JS = """async () => {
  if (!('serviceWorker' in navigator)) return { supported: false };
  let reg = null;
  try {
    reg = await Promise.race([
      navigator.serviceWorker.ready,
      new Promise((resolve) => setTimeout(() => resolve(null), 10000)),
    ]);
  } catch (err) { reg = null; }
  if (!reg) {
    try { reg = await navigator.serviceWorker.getRegistration(); } catch (err) { reg = null; }
  }
  const names = await caches.keys();
  const detail = [];
  for (const name of names) {
    try {
      const cache = await caches.open(name);
      const requests = await cache.keys();
      detail.push({ name, entries: requests.map((r) => new URL(r.url).pathname) });
    } catch (err) { detail.push({ name, error: String(err) }); }
  }
  return {
    supported: true,
    controller: navigator.serviceWorker.controller ? navigator.serviceWorker.controller.scriptURL : null,
    activeState: reg && reg.active ? reg.active.state : null,
    activeScriptURL: reg && reg.active ? reg.active.scriptURL : null,
    installing: !!(reg && reg.installing),
    waiting: !!(reg && reg.waiting),
    cacheNames: names,
    cachesDetail: detail,
  };
}"""

CATEGORY_LABELS = {
    "js": "JS 脚本",
    "css": "CSS 样式",
    "image": "图片（静态）",
    "model": "3D 模型/贴图数据",
    "font": "字体",
    "data": "数据（静态 JSON/Manifest）",
    "other_static": "其他静态资源",
    "api": "API 响应（/v1 等，不经 SW 缓存）",
}

MODEL_SUFFIXES = {".glb", ".gltf", ".bin", ".hdr", ".exr", ".ktx2", ".draco", ".obj", ".fbx", ".usdz"}
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg", ".ico", ".avif", ".bmp"}
FONT_SUFFIXES = {".woff", ".woff2", ".ttf", ".otf", ".eot"}

MS_NAV_KEYS = (
    "startTime",
    "duration",
    "redirectStart",
    "redirectEnd",
    "fetchStart",
    "domainLookupStart",
    "domainLookupEnd",
    "connectStart",
    "connectEnd",
    "secureConnectionStart",
    "requestStart",
    "responseStart",
    "responseEnd",
    "domInteractive",
    "domContentLoadedEventStart",
    "domContentLoadedEventEnd",
    "loadEventStart",
    "loadEventEnd",
    "workerStart",
)


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base-url", default="http://127.0.0.1:8001", help="target origin")
    parser.add_argument("--label", default="current", help="run label stored in the report")
    parser.add_argument("--version", default="v0.4.0", help="product version label")
    parser.add_argument("--out", default="docs/performance/perf_v0.4.0.json", help="JSON output path")
    parser.add_argument(
        "--markdown", default="docs/performance/v0.4.0-benchmark.md", help="Markdown output path"
    )
    parser.add_argument("--baseline", default=None, help="earlier JSON report used for comparison")
    parser.add_argument("--frames", type=int, default=120, help="number of rAF intervals to sample")
    parser.add_argument("--warmup-frames", type=int, default=8, help="rAF frames discarded before sampling")
    parser.add_argument("--viewport-width", type=int, default=1440)
    parser.add_argument("--viewport-height", type=int, default=900)
    parser.add_argument("--nav-timeout-ms", type=int, default=60000)
    parser.add_argument("--scene-timeout-ms", type=int, default=45000)
    parser.add_argument("--sampling-timeout-ms", type=int, default=240000)
    parser.add_argument("--stable-ms", type=int, default=700, help="stats text must stay unchanged this long")
    parser.add_argument("--settle-ms", type=int, default=1500, help="extra wait after the scene is ready")
    parser.add_argument("--network-idle-ms", type=int, default=5000)
    parser.add_argument("--no-markdown", action="store_true")
    return parser.parse_args(argv)


def _resolve(path_str: str) -> Path:
    path = Path(path_str)
    return path if path.is_absolute() else REPO_ROOT / path


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def percentile(sorted_values: list[float], pct: float) -> float | None:
    """Linear-interpolated percentile (same definition as numpy's default)."""
    if not sorted_values:
        return None
    if len(sorted_values) == 1:
        return sorted_values[0]
    rank = (len(sorted_values) - 1) * pct / 100.0
    low = int(rank)
    high = min(low + 1, len(sorted_values) - 1)
    weight = rank - low
    return sorted_values[low] * (1 - weight) + sorted_values[high] * weight


def summarize_samples(samples: list[float]) -> dict[str, Any]:
    if not samples:
        return {"count": 0}
    ordered = sorted(samples)
    mean = statistics.fmean(samples)
    return {
        "count": len(samples),
        "mean_ms": round(mean, 2),
        "median_ms": round(percentile(ordered, 50) or 0.0, 2),
        "p95_ms": round(percentile(ordered, 95) or 0.0, 2),
        "p99_ms": round(percentile(ordered, 99) or 0.0, 2),
        "min_ms": round(ordered[0], 2),
        "max_ms": round(ordered[-1], 2),
        "stdev_ms": round(statistics.pstdev(samples), 2) if len(samples) > 1 else 0.0,
        "estimated_fps": round(1000.0 / mean, 2) if mean > 0 else None,
        "estimated_fps_p95": round(1000.0 / (percentile(ordered, 95) or 1.0), 2),
        "long_frames_gt_33ms": sum(1 for value in samples if value > 33.4),
        "long_frames_gt_100ms": sum(1 for value in samples if value > 100.0),
    }


def categorize(path: str, initiator_type: str) -> str:
    """Group a resource URL into a coarse category (API traffic kept separate)."""
    if path.startswith(("/v1/", "/health", "/docs", "/openapi", "/downloads/")):
        return "api"
    # Bundled GLTF models, .bin buffers and their textures live under .../models/.
    if "/models/" in path:
        return "model"
    suffix = Path(path).suffix.lower()
    if suffix in {".js", ".mjs"}:
        return "js"
    if suffix == ".css":
        return "css"
    if suffix in MODEL_SUFFIXES:
        return "model"
    if suffix in IMAGE_SUFFIXES:
        return "image"
    if suffix in FONT_SUFFIXES:
        return "font"
    if suffix in {".json", ".webmanifest"}:
        return "data"
    if initiator_type in {"fetch", "xmlhttprequest"}:
        return "api"
    return "other_static"


def is_software_renderer(renderer: str | None) -> bool:
    text = (renderer or "").lower()
    return any(token in text for token in ("swiftshader", "llvmpipe", "softpipe", "software"))


def fetch_served_sw(base_url: str) -> dict[str, Any]:
    """Fetch /sw.js from the server (no browser cache) and record its identity."""
    url = base_url.rstrip("/") + "/sw.js"
    try:
        request = urllib.request.Request(url, headers={"Cache-Control": "no-cache"})
        with urllib.request.urlopen(request, timeout=15) as response:
            raw = response.read()
            headers = dict(response.headers.items())
        text = raw.decode("utf-8", errors="replace")
        match = re.search(r"""const\s+CACHE\s*=\s*["']([^"']+)["']""", text)
        shell_match = re.search(r"const\s+SHELL\s*=\s*\[(.*?)\]", text, re.DOTALL)
        shell = re.findall(r"""["']([^"']+)["']""", shell_match.group(1)) if shell_match else []
        return {
            "url": url,
            "status": 200,
            "bytes": len(raw),
            "sha256": hashlib.sha256(raw).hexdigest(),
            "cache_name": match.group(1) if match else None,
            "shell": shell,
            "cache_control": headers.get("Cache-Control") or headers.get("cache-control"),
        }
    except Exception as exc:  # pragma: no cover - diagnostic path
        return {"url": url, "error": f"{type(exc).__name__}: {exc}"}


def _header_subset(headers: dict[str, str]) -> dict[str, Any]:
    lowered = {key.lower(): value for key, value in headers.items()}
    return {
        "content_type": lowered.get("content-type"),
        "content_encoding": lowered.get("content-encoding"),
        "cache_control": lowered.get("cache-control"),
        "etag": lowered.get("etag"),
        "last_modified": lowered.get("last-modified"),
        "server": lowered.get("server"),
        "content_length": lowered.get("content-length"),
    }


# --------------------------------------------------------------------------- #
# Collection
# --------------------------------------------------------------------------- #
def collect_control(browser: Any, frames: int, warmup: int) -> dict[str, Any]:
    """rAF cadence on an empty page: shows whether headless itself is throttled."""
    context = browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        page.goto("about:blank")
        result = page.evaluate(
            SAMPLE_FRAMES_JS, {"frames": frames, "warmup": warmup, "maxWaitMs": 60000}
        )
        summary = summarize_samples(result["samples_ms"])
        summary["warmup_mean_ms"] = (
            round(statistics.fmean(result["warmup_samples_ms"]), 2)
            if result["warmup_samples_ms"]
            else None
        )
        summary["wall_ms"] = round(result["wall_ms"], 1)
        summary["timed_out"] = result["timed_out"]
        return summary
    finally:
        context.close()


def collect_page(browser: Any, base_url: str, path: str, args: argparse.Namespace) -> dict[str, Any]:
    from playwright.sync_api import Error as PlaywrightError

    origin = base_url.rstrip("/")
    url = origin + path
    viewport = {"width": args.viewport_width, "height": args.viewport_height}
    context = browser.new_context(viewport=viewport, device_scale_factor=1)
    page = context.new_page()
    page.set_default_timeout(args.nav_timeout_ms)

    errors: dict[str, list[Any]] = {"page_errors": [], "console_errors": [], "request_failures": []}
    responses: dict[str, dict[str, Any]] = {}

    def on_page_error(exc: Any) -> None:
        errors["page_errors"].append(str(exc))

    def on_console(msg: Any) -> None:
        if msg.type == "error":
            errors["console_errors"].append(msg.text)

    def on_request_failed(request: Any) -> None:
        errors["request_failures"].append({"url": request.url, "failure": request.failure})

    def on_response(response: Any) -> None:
        try:
            headers = response.headers
            responses[response.url] = {
                "status": response.status,
                "from_service_worker": bool(response.from_service_worker),
                **_header_subset(headers),
            }
        except Exception:  # pragma: no cover - response already disposed
            pass

    page.on("pageerror", on_page_error)
    page.on("console", on_console)
    page.on("requestfailed", on_request_failed)
    page.on("response", on_response)
    context.add_init_script(INIT_SCRIPT)

    entry: dict[str, Any] = {
        "path": path,
        "url": url,
        "viewport": viewport,
        "phases_ms": {},
    }
    try:
        t_start = time.perf_counter()
        response = page.goto(url, wait_until="load", timeout=args.nav_timeout_ms)
        t_load = time.perf_counter()
        entry["http_status"] = response.status if response else None
        entry["document_response"] = (
            {"status": response.status, "from_service_worker": bool(response.from_service_worker),
             **_header_subset(response.headers)}
            if response
            else None
        )
        entry["phases_ms"]["goto_to_load"] = round((t_load - t_start) * 1000, 1)

        if path == "/":
            entry.update(_collect_home_scene(page, args, t_load))
            entry["phases_ms"].update(entry.pop("_scene_phases"))
            try:
                long_tasks_before = page.evaluate("() => (window.__perf && window.__perf.longTasks) || []")
            except PlaywrightError:
                long_tasks_before = []
            entry["long_tasks_before_sampling"] = _summarize_long_tasks(long_tasks_before)

            sample = page.evaluate(
                SAMPLE_FRAMES_JS,
                {"frames": args.frames, "warmup": args.warmup_frames, "maxWaitMs": args.sampling_timeout_ms},
            )
            warm_summary = summarize_samples(sample["warmup_samples_ms"])
            frame_summary = summarize_samples(sample["samples_ms"])
            frame_summary.update(
                {
                    "frames_requested": args.frames,
                    "warmup_frames": args.warmup_frames,
                    "warmup_mean_ms": warm_summary.get("mean_ms"),
                    "warmup_max_ms": warm_summary.get("max_ms"),
                    "warmup_first_frame_ms": (
                        round(sample["warmup_samples_ms"][0], 2) if sample["warmup_samples_ms"] else None
                    ),
                    "timed_out": sample["timed_out"],
                    "sampling_wall_ms": round(sample["wall_ms"], 1),
                    "visibility_state": sample["visibility_state"],
                    "viewport": sample["viewport"],
                    "samples_ms": [round(value, 2) for value in sample["samples_ms"]],
                    "renderer": entry["scene"].get("renderer"),
                    "is_software_renderer": is_software_renderer(entry["scene"].get("renderer")),
                }
            )
            entry["frames"] = frame_summary
        else:
            # Let async plugin/catalog fetches settle briefly; never fail the run on idle timeout.
            try:
                page.wait_for_load_state("networkidle", timeout=args.network_idle_ms)
            except PlaywrightError:
                pass
            time.sleep(0.3)
    finally:
        # Snapshots are taken before closing; failures above still close the context.
        try:
            snapshot = page.evaluate(COLLECT_JS)
            sw_info = page.evaluate(SW_INFO_JS)
        except PlaywrightError:
            snapshot, sw_info = None, None
        context.close()

    if snapshot is None:
        entry["snapshot_error"] = True
        return entry

    entry["navigation"] = _clean_navigation(snapshot.get("navigation"))
    entry["paints"] = _clean_paints(snapshot.get("paints"), snapshot.get("lcp"))
    entry["cls"] = round(snapshot.get("cls") or 0.0, 5)
    entry["long_tasks_total"] = _summarize_long_tasks(snapshot.get("longTasks") or [])
    entry["visibility_state"] = snapshot.get("visibilityState")
    entry["resources"] = _clean_resources(snapshot.get("resources") or [], responses)
    entry["errors"] = errors
    entry["service_worker"] = sw_info or {"supported": False}
    if path == "/" and entry.get("scene") is not None:
        entry["scene"]["workbench_global"] = snapshot.get("hasWorkbenchGlobal")
        entry["scene"]["workbench_global_keys"] = snapshot.get("workbenchGlobalKeys")
        entry["scene"]["workbench_ready_flag"] = snapshot.get("workbenchReadyFlag")
        entry["scene"]["model_status_final"] = snapshot.get("modelStatus")
    return entry


def _summarize_long_tasks(tasks: list[dict[str, Any]]) -> dict[str, Any]:
    durations = [float(task.get("duration", 0)) for task in tasks]
    return {
        "count": len(durations),
        "total_ms": round(sum(durations), 1),
        "max_ms": round(max(durations), 1) if durations else 0.0,
    }


def _clean_navigation(nav: dict[str, Any] | None) -> dict[str, Any] | None:
    if not nav:
        return None
    cleaned: dict[str, Any] = {}
    for key in MS_NAV_KEYS:
        if key in nav and isinstance(nav[key], (int, float)):
            cleaned[key] = round(float(nav[key]), 2)
    for key in ("transferSize", "encodedBodySize", "decodedBodySize", "redirectCount"):
        if key in nav:
            cleaned[key] = int(nav[key] or 0)
    for key in ("nextHopProtocol", "type"):
        if key in nav:
            cleaned[key] = nav[key]
    return cleaned


def _clean_paints(paints: list[dict[str, Any]], lcp: dict[str, Any] | None) -> dict[str, Any]:
    by_name = {item["name"]: round(float(item["startTime"]), 2) for item in paints}
    return {
        "first_paint_ms": by_name.get("first-paint"),
        "fcp_ms": by_name.get("first-contentful-paint"),
        "lcp_ms": round(float(lcp["startTime"]), 2) if lcp and "startTime" in lcp else None,
        "lcp_element": lcp.get("element") if lcp else None,
        "lcp_size": lcp.get("size") if lcp else None,
    }


def _static_disk_bytes(site_path: str) -> int | None:
    """Exact file size for /assets/* served from this checkout (fallback when timing reports 0)."""
    clean = site_path.split("?", 1)[0]
    if not clean.startswith("/assets/"):
        return None
    relative = clean[len("/assets/") :]
    if not relative or ".." in Path(relative).parts:
        return None
    candidate = REPO_ROOT / "src" / "residential_design" / "web" / relative
    try:
        return candidate.stat().st_size if candidate.is_file() else None
    except OSError:
        return None


def _clean_resources(raw: list[dict[str, Any]], responses: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Aggregate resource timing.

    When a response is produced by the Service Worker (or a cached clone), Chromium
    reports ``transferSize`` (and sometimes ``encodedBodySize``) as 0. For those
    entries ``size_bytes`` falls back to the exact on-disk file size of the local
    ``/assets/*`` file, so byte volumes stay comparable; the raw timing fields are
    preserved untouched next to it.
    """
    items: list[dict[str, Any]] = []
    by_category: dict[str, dict[str, int]] = {}
    sum_fields = ("count", "transfer_bytes", "encoded_bytes", "decoded_bytes", "size_bytes", "sw_count")

    def blank() -> dict[str, int]:
        return dict.fromkeys(sum_fields, 0)

    for entry in raw:
        parsed = urlparse(entry["name"])
        path = parsed.path + (f"?{parsed.query}" if parsed.query else "")
        category = categorize(parsed.path, entry.get("initiatorType") or "")
        transfer = int(entry.get("transferSize") or 0)
        encoded = int(entry.get("encodedBodySize") or 0)
        decoded = int(entry.get("decodedBodySize") or 0)
        response_info = responses.get(entry["name"], {})
        from_sw = bool(response_info.get("from_service_worker"))
        disk_bytes = _static_disk_bytes(path) if category != "api" else None
        content_length_raw = response_info.get("content_length")
        try:
            content_length = int(content_length_raw) if content_length_raw is not None else None
        except (TypeError, ValueError):
            content_length = None
        if encoded > 0:
            size_bytes = encoded
            size_source = "encodedBodySize"
        elif disk_bytes is not None:
            size_bytes = disk_bytes
            size_source = "local_file_size"
        elif content_length is not None:
            size_bytes = content_length
            size_source = "content_length"
        elif transfer > 0:
            size_bytes = transfer
            size_source = "transferSize"
        else:
            size_bytes = 0
            size_source = "unknown"
        item = {
            "path": path,
            "initiator_type": entry.get("initiatorType"),
            "category": category,
            "start_ms": round(float(entry.get("startTime") or 0), 2),
            "duration_ms": round(float(entry.get("duration") or 0), 2),
            "transfer_bytes": transfer,
            "encoded_bytes": encoded,
            "decoded_bytes": decoded,
            "disk_bytes": disk_bytes,
            "content_length": content_length,
            "size_bytes": size_bytes,
            "size_source": size_source,
            "next_hop_protocol": entry.get("nextHopProtocol"),
            "render_blocking_status": entry.get("renderBlockingStatus"),
            "status": response_info.get("status"),
            "from_service_worker": from_sw,
            "content_encoding": response_info.get("content_encoding"),
            "cache_control": response_info.get("cache_control"),
        }
        items.append(item)
        target = by_category.setdefault(category, blank())
        target["count"] += 1
        target["transfer_bytes"] += transfer
        target["encoded_bytes"] += encoded
        target["decoded_bytes"] += decoded
        target["size_bytes"] += size_bytes
        target["sw_count"] += int(from_sw)

    def total() -> dict[str, int]:
        result = blank()
        for item in items:
            result["count"] += 1
            result["transfer_bytes"] += item["transfer_bytes"]
            result["encoded_bytes"] += item["encoded_bytes"]
            result["decoded_bytes"] += item["decoded_bytes"]
            result["size_bytes"] += item["size_bytes"]
            result["sw_count"] += int(bool(item["from_service_worker"]))
        return result

    overall = total()
    api = dict(by_category.get("api", blank()))
    static_total = {key: overall[key] - api[key] for key in sum_fields}
    model_items = [item for item in items if item["category"] == "model"]
    model_ids = sorted(
        {
            match.group(1)
            for item in model_items
            if (match := re.search(r"/models/([^/]+)/", item["path"]))
        }
    )
    model_kinds: dict[str, dict[str, int]] = {
        "gltf": {"count": 0, "size_bytes": 0},
        "bin": {"count": 0, "size_bytes": 0},
        "texture": {"count": 0, "size_bytes": 0},
        "other": {"count": 0, "size_bytes": 0},
    }
    for item in model_items:
        suffix = Path(item["path"].split("?", 1)[0]).suffix.lower()
        if suffix in {".gltf", ".glb"}:
            kind = "gltf"
        elif suffix == ".bin":
            kind = "bin"
        elif suffix in IMAGE_SUFFIXES:
            kind = "texture"
        else:
            kind = "other"
        model_kinds[kind]["count"] += 1
        model_kinds[kind]["size_bytes"] += item["size_bytes"]
    model_summary = {
        "request_count": len(model_items),
        "size_bytes": sum(item["size_bytes"] for item in model_items),
        "distinct_models": model_ids,
        "distinct_model_count": len(model_ids),
        "by_kind": model_kinds,
        "from_service_worker": sum(int(bool(item["from_service_worker"])) for item in model_items),
    }
    return {
        "total": overall,
        "static": static_total,
        "api": api,
        "by_category": {name: by_category[name] for name in sorted(by_category)},
        "size_basis": "size_bytes = encodedBodySize if >0 else local file size (for /assets/*) else Content-Length else transferSize",
        "model": model_summary,
        "items": items,
    }


def _collect_home_scene(page: Any, args: argparse.Namespace, t_load: float) -> dict[str, Any]:
    from playwright.sync_api import Error as PlaywrightError

    phases: dict[str, float] = {}
    scene: dict[str, Any] = {"workspace_switched": False, "switch_method": None, "ready": False}

    # 1) Wait for #blender-empty to hide (preview compiled) or time out.
    empty_hidden = True
    try:
        page.wait_for_function(EMPTY_HIDDEN_JS, timeout=args.scene_timeout_ms)
    except PlaywrightError:
        empty_hidden = False
    scene["empty_hidden"] = empty_hidden
    phases["load_to_empty_hidden"] = round((time.perf_counter() - t_load) * 1000, 1)

    # 2) Switch to the Blender workspace through a semantic locator, never coordinates.
    tab = page.get_by_role("tab", name="Blender 工作台")
    method = "role=tab[name=Blender 工作台]"
    if tab.count() == 0:
        tab = page.locator("[data-workspace='blender']")
        method = "css=[data-workspace='blender']"
    if tab.count() == 0:
        tab = page.get_by_text("Blender 工作台", exact=True)
        method = "text=Blender 工作台"
    if tab.count() > 0:
        try:
            tab.first.click(timeout=15000)
            scene["workspace_switched"] = True
            scene["switch_method"] = method
        except PlaywrightError as exc:
            scene["switch_error"] = str(exc)
    else:
        scene["switch_error"] = "Blender 工作台 tab not found"
    t_switch = time.perf_counter()
    phases["load_to_workspace_switch"] = round((t_switch - t_load) * 1000, 1)

    # 3) Let async asset fetches settle, then wait for a stable, non-empty scene.
    try:
        page.wait_for_load_state("networkidle", timeout=args.network_idle_ms)
    except PlaywrightError:
        pass

    deadline = time.monotonic() + args.scene_timeout_ms / 1000.0
    state: dict[str, Any] = {}
    last_stats: str | None = None
    stable_since: float | None = None
    ready_reason = "timeout"
    while time.monotonic() < deadline:
        try:
            state = page.evaluate(SCENE_STATE_JS)
        except PlaywrightError as exc:
            ready_reason = f"evaluate-error: {exc}"
            break
        if state.get("ready"):
            if state.get("stats") == last_stats and stable_since is not None:
                if (time.monotonic() - stable_since) * 1000 >= args.stable_ms:
                    ready_reason = "dom-ready+stats-stable"
                    break
            else:
                last_stats = state.get("stats")
                stable_since = time.monotonic()
        else:
            last_stats = None
            stable_since = None
        time.sleep(0.15)
    t_ready = time.perf_counter()
    phases["workspace_switch_to_scene_ready"] = round((t_ready - t_switch) * 1000, 1)
    phases["load_to_scene_ready"] = round((t_ready - t_load) * 1000, 1)
    scene.update(state)
    scene["ready_reason"] = ready_reason
    scene["ready"] = bool(state.get("ready")) and ready_reason.startswith("dom-ready")
    scene["settle_ms"] = args.settle_ms
    if args.settle_ms > 0:
        time.sleep(args.settle_ms / 1000.0)

    gl = page.evaluate("() => (window.__perf && window.__perf.gl) || []")
    scene["gl_contexts"] = gl
    primary = next((item for item in gl if item.get("renderer")), gl[0] if gl else None)
    scene["gl"] = primary
    scene["renderer"] = primary.get("renderer") if primary else None
    scene["renderer_vendor"] = primary.get("vendor") if primary else None
    scene["is_software_renderer"] = is_software_renderer(scene["renderer"])
    return {"scene": scene, "_scene_phases": phases}


# --------------------------------------------------------------------------- #
# Report assembly
# --------------------------------------------------------------------------- #
def build_report(
    args: argparse.Namespace,
    browser_version: str,
    playwright_version: str,
    pages: dict[str, Any],
    control: dict[str, Any],
    sw_served: dict[str, Any],
    elapsed_s: float,
) -> dict[str, Any]:
    home = pages.get("/", {})
    scene = home.get("scene") or {}
    frames = home.get("frames") or {}
    hardware = {}
    try:
        hardware = {
            "hardware_concurrency": None,
            "cpu_identifier": os.environ.get("PROCESSOR_IDENTIFIER"),
            "logical_cpus": os.cpu_count(),
        }
    except Exception:  # pragma: no cover
        pass
    now_local = datetime.now().astimezone()
    home_resources = home.get("resources") or {}
    gltf_assets = {
        "source": scene.get("assetsSource"),
        "status": scene.get("modelStatus"),
        **(home_resources.get("model") or {}),
    }
    return {
        "schema": "residential-design/perf-benchmark/v1",
        "meta": {
            "label": args.label,
            "version": args.version,
            "generated_at": now_local.isoformat(timespec="seconds"),
            "generated_at_utc": datetime.now(UTC).isoformat(timespec="seconds"),
            "base_url": args.base_url,
            "duration_s": round(elapsed_s, 1),
            "viewport": {"width": args.viewport_width, "height": args.viewport_height},
            "device_scale_factor": 1,
            "headless": True,
            "launch_args": LAUNCH_ARGS,
            "browser_version": browser_version,
            "playwright_version": playwright_version,
            "python_version": platform.python_version(),
            "platform": platform.platform(),
            "machine": platform.machine(),
            **hardware,
            "renderer": {
                "vendor": scene.get("renderer_vendor"),
                "renderer": scene.get("renderer"),
                "is_software": bool(scene.get("is_software_renderer")),
                "note": "SwiftShader/ANGLE 为 CPU 软件光栅化，不代表真实 GPU 帧率",
            },
            "frames_requested": args.frames,
            "warmup_frames": args.warmup_frames,
            "settle_ms": args.settle_ms,
            "sw_served": sw_served,
        },
        "control_raf": control,
        "pages": pages,
        "gltf_assets": gltf_assets,
        "webgl": {
            **frames,
            "status_text": scene.get("status"),
            "stats_text": scene.get("stats"),
            "objects": scene.get("objects"),
            "triangles": scene.get("triangles"),
            "ready": scene.get("ready"),
            "ready_reason": scene.get("ready_reason"),
            "renderer": scene.get("renderer"),
            "is_software_renderer": scene.get("is_software_renderer"),
            "canvas": scene.get("canvas"),
            "assets_source": scene.get("assetsSource"),
            "model_status": scene.get("modelStatus"),
        },
    }


# --------------------------------------------------------------------------- #
# Markdown rendering
# --------------------------------------------------------------------------- #
def fmt_bytes(value: Any) -> str:
    if value is None:
        return "—"
    number = float(value)
    if abs(number) >= 1024 * 1024:
        return f"{int(number):,} B（{number / 1024 / 1024:.2f} MiB）"
    if abs(number) >= 1024:
        return f"{int(number):,} B（{number / 1024:.1f} KiB）"
    return f"{int(number):,} B"


def fmt_num(value: Any, digits: int = 1, unit: str = "") -> str:
    if value is None:
        return "—"
    if isinstance(value, bool):
        return "是" if value else "否"
    if isinstance(value, (int, float)):
        return f"{value:,.{digits}f}{unit}"
    return str(value)


def fmt_delta(cur: Any, base: Any, kind: str = "num", digits: int = 1) -> str:
    if cur is None or base is None:
        return "—"
    diff = float(cur) - float(base)
    pct = f" ({diff / float(base) * 100:+.1f}%)" if float(base) else ""
    if kind == "bytes":
        return f"{diff:+,.0f} B{pct}"
    if kind == "int":
        return f"{diff:+,.0f}{pct}"
    return f"{diff:+,.{digits}f}{pct}"


def _dig(data: Any, *keys: str, default: Any = None) -> Any:
    current = data
    for key in keys:
        if not isinstance(current, dict):
            return default
        current = current.get(key)
        if current is None:
            return default
    return current


def _page_metrics(page_data: dict[str, Any]) -> dict[str, Any]:
    nav = page_data.get("navigation") or {}
    paints = page_data.get("paints") or {}
    res = page_data.get("resources") or {}
    by_cat = res.get("by_category") or {}
    sw = page_data.get("service_worker") or {}

    def pick(data: dict[str, Any] | None, *keys: str) -> int:
        """Read the first available numeric field (keeps old baseline JSON readable)."""
        data = data or {}
        for key in keys:
            value = data.get(key)
            if value is not None:
                return int(value)
        return 0

    def cat(name: str) -> int:
        data = by_cat.get(name) or {}
        return pick(data, "size_bytes", "encoded_bytes", "transfer_bytes")

    total = res.get("total") or {}
    static = res.get("static") or {}
    api = res.get("api") or {}

    return {
        "http_status": page_data.get("http_status"),
        "dcl_ms": nav.get("domContentLoadedEventEnd"),
        "load_ms": nav.get("loadEventEnd"),
        "fcp_ms": paints.get("fcp_ms"),
        "lcp_ms": paints.get("lcp_ms"),
        "cls": page_data.get("cls"),
        "nav_transfer": nav.get("transferSize"),
        "nav_encoded": nav.get("encodedBodySize"),
        "res_count": pick(total, "count"),
        "res_transfer": pick(total, "transfer_bytes"),
        "res_encoded": pick(total, "encoded_bytes"),
        "res_size": pick(total, "size_bytes", "encoded_bytes", "transfer_bytes"),
        "sw_served_count": pick(total, "sw_count"),
        "static_count": pick(static, "count"),
        "static_transfer": pick(static, "transfer_bytes"),
        "static_encoded": pick(static, "encoded_bytes"),
        "static_size": pick(static, "size_bytes", "encoded_bytes", "transfer_bytes"),
        "api_count": pick(api, "count"),
        "api_transfer": pick(api, "transfer_bytes"),
        "api_encoded": pick(api, "encoded_bytes"),
        "api_size": pick(api, "size_bytes", "encoded_bytes", "transfer_bytes"),
        "js_size": cat("js"),
        "css_size": cat("css"),
        "image_size": cat("image"),
        "model_size": cat("model"),
        "font_size": cat("font"),
        "data_size": cat("data"),
        "other_size": cat("other_static"),
        "sw_cache_names": sw.get("cacheNames"),
        "sw_cache_entries": [len(item.get("entries", [])) for item in sw.get("cachesDetail", [])],
    }


def _metric_rows(cur: dict[str, Any], base: dict[str, Any] | None) -> list[tuple[str, str, str, str]]:
    rows: list[tuple[str, str, str, str]] = []

    def add(label: str, key: str, formatter: Any, kind: str = "num", digits: int = 1) -> None:
        cur_val = cur.get(key)
        base_val = base.get(key) if base else None
        rows.append(
            (
                label,
                formatter(base_val) if base else "—",
                formatter(cur_val),
                fmt_delta(cur_val, base_val, kind, digits) if base else "—",
            )
        )

    add("HTTP 状态", "http_status", lambda v: "—" if v is None else str(v), "int")
    add("DOMContentLoaded (ms)", "dcl_ms", lambda v: fmt_num(v, 1), "num")
    add("Load (ms)", "load_ms", lambda v: fmt_num(v, 1), "num")
    add("FCP (ms)", "fcp_ms", lambda v: fmt_num(v, 1), "num")
    add("LCP (ms)", "lcp_ms", lambda v: fmt_num(v, 1), "num")
    add("CLS", "cls", lambda v: fmt_num(v, 4), "num", 4)
    add("导航文档 transferSize (B)", "nav_transfer", lambda v: fmt_bytes(v), "bytes")
    add("导航文档 encodedBodySize (B)", "nav_encoded", lambda v: fmt_bytes(v), "bytes")
    add("资源请求数", "res_count", lambda v: fmt_num(v, 0), "int")
    add("资源 transferSize 合计 (B)", "res_transfer", lambda v: fmt_bytes(v), "bytes")
    add("资源 encodedBodySize 合计 (B)", "res_encoded", lambda v: fmt_bytes(v), "bytes")
    add("资源有效体积合计 (B)", "res_size", lambda v: fmt_bytes(v), "bytes")
    add("经 Service Worker 返回的资源数", "sw_served_count", lambda v: fmt_num(v, 0), "int")
    add("静态资源请求数", "static_count", lambda v: fmt_num(v, 0), "int")
    add("静态资源有效体积 (B)", "static_size", lambda v: fmt_bytes(v), "bytes")
    add("API 响应请求数", "api_count", lambda v: fmt_num(v, 0), "int")
    add("API 响应有效体积 (B)", "api_size", lambda v: fmt_bytes(v), "bytes")
    add("其中 JS（有效体积，静态）", "js_size", lambda v: fmt_bytes(v), "bytes")
    add("其中 CSS（有效体积，静态）", "css_size", lambda v: fmt_bytes(v), "bytes")
    add("其中图片（有效体积，静态）", "image_size", lambda v: fmt_bytes(v), "bytes")
    add("其中 3D 模型/贴图（有效体积，静态）", "model_size", lambda v: fmt_bytes(v), "bytes")
    add("其中字体（有效体积，静态）", "font_size", lambda v: fmt_bytes(v), "bytes")
    add("其中数据文件（有效体积，静态）", "data_size", lambda v: fmt_bytes(v), "bytes")
    add("其中其他静态资源（有效体积）", "other_size", lambda v: fmt_bytes(v), "bytes")
    return rows


def _markdown_table(headers: list[str], rows: list[list[str]]) -> list[str]:
    lines = ["| " + " | ".join(headers) + " |", "| " + " | ".join("---" for _ in headers) + " |"]
    for row in rows:
        lines.append("| " + " | ".join(str(cell).replace("|", "\\|") for cell in row) + " |")
    return lines


def _top_items(page_data: dict[str, Any], limit: int = 12) -> list[list[str]]:
    items = list(_dig(page_data, "resources", "items", default=[]) or [])
    items.sort(
        key=lambda item: (
            item.get("size_bytes") or item.get("encoded_bytes") or item.get("transfer_bytes") or 0
        ),
        reverse=True,
    )
    rows: list[list[str]] = []
    for rank, item in enumerate(items[:limit], start=1):
        path = item.get("path") or ""
        shown = path if len(path) <= 78 else path[:40] + "…" + path[-34:]
        rows.append(
            [
                str(rank),
                f"`{shown}`",
                CATEGORY_LABELS.get(item.get("category", ""), item.get("category", "")),
                str(item.get("initiator_type") or "—"),
                fmt_num(item.get("size_bytes", item.get("encoded_bytes", 0)), 0),
                fmt_num(item.get("transfer_bytes"), 0),
                fmt_num(item.get("encoded_bytes"), 0),
                fmt_num(item.get("duration_ms"), 1),
            ]
        )
    return rows


def _render_analysis(report: dict[str, Any], baseline: dict[str, Any] | None) -> list[str]:
    lines: list[str] = []
    home = report["pages"].get("/", {})
    webgl = report["webgl"]
    control = report.get("control_raf") or {}
    res = home.get("resources") or {}
    items = res.get("items") or []
    static_items = [item for item in items if item.get("category") != "api"]
    api_items = [item for item in items if item.get("category") == "api"]
    static_total = int(
        (res.get("static") or {}).get("size_bytes")
        or (res.get("static") or {}).get("encoded_bytes")
        or 0
    )

    def size_of(item: dict[str, Any]) -> int:
        return int(item.get("size_bytes") or item.get("encoded_bytes") or item.get("transfer_bytes") or 0)

    top_static = sorted(static_items, key=size_of, reverse=True)

    # 1) Transfer / payload
    if top_static and static_total:
        parts = [
            f"`{item['path']}` {fmt_num(size_of(item) / 1024, 1)} KiB"
            f"（{size_of(item) / static_total * 100:.1f}%）"
            for item in top_static[:4]
        ]
        lines.append(
            f"- **静态资源体积集中在少数文件**：首页静态资源有效体积合计 "
            f"{fmt_bytes(static_total)}，前四大为 " + "、".join(parts) + "。"
        )
    js_cat = _dig(res, "by_category", "js", default={}) or {}
    js_size = int(js_cat.get("size_bytes") or js_cat.get("encoded_bytes") or 0)
    if static_total and js_size:
        lines.append(
            f"- **JS 占静态资源大头**：JS 有效体积 {fmt_bytes(js_size)}，占静态资源的 "
            f"{js_size / static_total * 100:.1f}%。"
        )
    model_cat = _dig(res, "by_category", "model", default={}) or {}
    model_size = int(model_cat.get("size_bytes") or model_cat.get("encoded_bytes") or 0)
    if static_total and model_size:
        lines.append(
            f"- **GLTF 模型与贴图成为第二大静态负载**：模型/贴图有效体积 {fmt_bytes(model_size)}，占静态资源的 "
            f"{model_size / static_total * 100:.1f}%（{model_cat.get('count', 0)} 个请求）；这些文件经 Service Worker "
            "运行时缓存返回时 Resource Timing 的 transferSize 为 0，因此以 `encodedBodySize`/本地文件大小回退计量。"
        )
    static_with_resp = [item for item in static_items if item.get("status")]
    uncompressed = [item for item in static_with_resp if not item.get("content_encoding")]
    if static_with_resp:
        uncompressed_bytes = sum(item.get("encoded_bytes") or 0 for item in uncompressed)
        if uncompressed:
            lines.append(
                f"- **静态资源未启用传输压缩**：{len(uncompressed)}/{len(static_with_resp)} 个静态响应没有 "
                f"`Content-Encoding`，涉及 {fmt_bytes(uncompressed_bytes)} 明文体积；响应头也未见 "
                f"`Cache-Control`（见下方资源明细/响应头采集）。"
            )
        else:
            lines.append(
                f"- **传输压缩已生效**：{len(static_with_resp) - len(uncompressed)}/{len(static_with_resp)} "
                f"个静态响应带 `Content-Encoding`。"
            )
    if api_items:
        api_total = int(
            (res.get("api") or {}).get("size_bytes")
            or (res.get("api") or {}).get("encoded_bytes")
            or 0
        )
        largest = max(api_items, key=size_of)
        lines.append(
            f"- **API 响应是运行时主要流量**：首页共 {len(api_items)} 个 `/v1` 请求，有效体积合计 "
            f"{fmt_bytes(api_total)}；最大单条 `{largest['path']}` 为 "
            f"{fmt_bytes(size_of(largest))}（{largest.get('initiator_type')}）。"
            "这些请求按设计不进入 Service Worker 缓存。"
        )

    # 2) WebGL frame pacing
    mean_ms = webgl.get("mean_ms")
    p95_ms = webgl.get("p95_ms")
    if mean_ms:
        ratio = (p95_ms or 0) / mean_ms
        control_mean = control.get("mean_ms")
        lines.append(
            f"- **WebGL 软件渲染是帧率主瓶颈**：Blender 工作台 Objects {webgl.get('objects')} / Tris "
            f"{fmt_num(webgl.get('triangles'), 0)}，{webgl.get('count')} 个 rAF 帧间隔平均 {mean_ms} ms"
            f"（≈{webgl.get('estimated_fps')} FPS），P95 {p95_ms} ms（≈{webgl.get('estimated_fps_p95')} FPS），"
            f"最大 {webgl.get('max_ms')} ms，P95/均值 = {ratio:.2f}；超过 100 ms 的长帧 "
            f"{webgl.get('long_frames_gt_100ms')}/{webgl.get('count')} 个。"
        )
        if control_mean:
            lines.append(
                f"- **headless 并非节流源**：同一浏览器 about:blank 对照的 rAF 平均帧间隔 "
                f"{control_mean} ms（≈{control.get('estimated_fps')} FPS），说明首页的慢帧来自页面自身"
                "（SwiftShader 软件光栅化 + 场景绘制/阴影），而不是 headless 把 rAF 限制在低帧率。"
            )
        lines.append(
            f"- **渲染器为软件实现**：`{webgl.get('renderer')}`。SwiftShader 在 CPU 上执行光栅化，"
            "该 FPS 只能用于同一环境下的回归对比，**不能外推为真实 GPU 上的用户体验帧率**。"
        )

    # 3) Baseline comparison
    if baseline:
        base_home = baseline.get("pages", {}).get("/", {})
        base_metrics = _page_metrics(base_home)
        cur_metrics = _page_metrics(home)
        base_webgl = baseline.get("webgl", {})
        parts: list[str] = []
        for key, label in (
            ("dcl_ms", "DOMContentLoaded"),
            ("load_ms", "Load"),
            ("fcp_ms", "FCP"),
        ):
            if cur_metrics.get(key) is not None and base_metrics.get(key) is not None:
                parts.append(
                    f"{label} {fmt_num(base_metrics[key])} → {fmt_num(cur_metrics[key])} ms"
                    f"（{fmt_delta(cur_metrics[key], base_metrics[key])} ms）"
                )
        if cur_metrics.get("static_encoded") and base_metrics.get("static_encoded"):
            parts.append(
                f"静态资源 encoded {fmt_bytes(base_metrics['static_encoded'])} → "
                f"{fmt_bytes(cur_metrics['static_encoded'])}（{fmt_delta(cur_metrics['static_encoded'], base_metrics['static_encoded'], 'bytes')}）"
            )
        if cur_metrics.get("api_encoded") is not None and base_metrics.get("api_encoded") is not None:
            parts.append(
                f"API encoded {fmt_bytes(base_metrics['api_encoded'])} → {fmt_bytes(cur_metrics['api_encoded'])}"
            )
        if base_webgl.get("mean_ms") and webgl.get("mean_ms"):
            parts.append(
                f"WebGL 平均帧间隔 {base_webgl['mean_ms']} → {webgl['mean_ms']} ms、P95 "
                f"{base_webgl.get('p95_ms')} → {webgl.get('p95_ms')} ms、估算 FPS "
                f"{base_webgl.get('estimated_fps')} → {webgl.get('estimated_fps')}"
            )
        if base_webgl.get("objects") is not None and webgl.get("objects") is not None:
            parts.append(
                f"Objects {base_webgl.get('objects')} → {webgl.get('objects')}、Tris "
                f"{fmt_num(base_webgl.get('triangles'), 0)} → {fmt_num(webgl.get('triangles'), 0)}"
            )
        if parts:
            lines.append(
                f"- **对比基线 `{baseline.get('meta', {}).get('label', 'baseline')}`**：" + "；".join(parts) + "。"
            )
        lines.append(
            "- **对比解读注意**：两次运行均为单次、同机、同 headless + SwiftShader 配置。基线在 8001 仍下发 "
            "v0.3.0 的 `sw.js`（v8）时采集；采集时刻磁盘上的 app.js/styles 已开始被并行修改，因此基线静态字节"
            "可能略高于纯 v0.3.0 发行包。当前值包含并行合入的 UX、GLTF 资产与后端改动；机器负载、项目状态与"
            "资产数量差异都会影响毫秒级指标，字节数、Objects/Tris 为确定性指标。"
        )
    return lines


def _render_suggestions(report: dict[str, Any]) -> list[str]:
    webgl = report["webgl"]
    home = report["pages"].get("/", {})
    res = home.get("resources") or {}
    items = res.get("items") or []
    def size_of(item: dict[str, Any]) -> int:
        return int(item.get("size_bytes") or item.get("encoded_bytes") or item.get("transfer_bytes") or 0)

    top_static = sorted(
        (item for item in items if item.get("category") != "api"),
        key=size_of,
        reverse=True,
    )
    model_cat = _dig(res, "by_category", "model", default={}) or {}
    model_bytes = int(model_cat.get("size_bytes") or model_cat.get("encoded_bytes") or 0)
    suggestions: list[str] = []
    fps = webgl.get("estimated_fps")
    suggestions.append(
        "**P0 · WebGL 按需渲染与降载**：当前软件渲染下估算 "
        f"{fps if fps is not None else '—'} FPS（P95 {webgl.get('p95_ms', '—')} ms）。建议："
        "① 仅在相机变化（OrbitControls `change`）/场景变更/窗口尺寸变化时重绘，静止时停掉常驻 rAF；"
        "② CAD 工作台激活或页面 `visibilitychange` 为 hidden 时暂停 Blender 渲染循环；"
        "③ 降低阴影开销（缩小 shadow map 分辨率或静止时关闭阴影）、`antialias`/`preserveDrawingBuffer` "
        "按需开启；④ 自适应 pixelRatio 上限（如 ≤1.5）并在帧时间超预算时自动降级；"
        "⑤ 合并重复几何、使用 InstancedMesh 降低 draw call。真实 GPU 上仍需复测后再定最终阈值。"
    )
    suggestions.append(
        "**P0 · 启用传输压缩与静态缓存头**：基准中静态响应无 `Content-Encoding`、无 `Cache-Control`。"
        "建议在 FastAPI/反向代理层启用 gzip/brotli（JS/CSS/HTML/JSON/SVG 收益最大），并为 `/assets/*` "
        "设置长缓存 + ETag（带内容哈希或版本查询参数时可 `immutable`）；`/sw.js` 保持 `no-cache` 以便及时更新。"
    )
    if top_static:
        names = "、".join(f"`{item['path']}`（{fmt_num(size_of(item) / 1024, 1)} KiB）" for item in top_static[:3])
        suggestions.append(
            f"**P1 · 削减首屏 JS 体积**：最大静态资源为 {names}。建议："
            "① `workbench.js` 及其 three.js 依赖改为切到 Blender 工作台时再动态 `import()`，首屏只加载 CAD/对话所需代码；"
            "② 图标库按需引入或内联实际用到的 SVG，避免整包 `lucide.min.js`；"
            "③ 检查 three 的 module/core 双份产物是否必须同时下发，生产使用压缩构建并预压缩（`.br`/`.gz`）。"
        )
    if model_bytes:
        suggestions.append(
            f"**P1 · 3D 模型资产优化**：本次静态 3D 模型/贴图有效体积合计 {fmt_bytes(model_bytes)}"
            f"（{model_cat.get('count', 0)} 个请求，当前为 1k `.gltf` + `.bin` + JPG 贴图）。建议："
            "① 几何使用 Draco/meshopt 压缩、贴图转 KTX2/Basis 或 WebP；② 只加载当前镜头/房间可见的模型，"
            "其余按需懒加载；③ 贴图尺寸按用途分级（远景 512、近景 1k），加载完成前保留程序化占位，失败回退；"
            "④ 把模型加载进度纳入就绪判定，避免首屏与场景切换被大文件阻塞。"
        )
    else:
        suggestions.append(
            "**P1 · 3D 模型资产（预留）**：当前首页未观察到静态模型文件请求。接入真实 GLTF 资产后，建议使用 "
            "Draco/meshopt 几何压缩与 KTX2 纹理、按需懒加载、程序化回退，并把模型字节纳入本基准的 "
            "`3D 模型` 分类持续跟踪；GLB/贴图不要放进 Service Worker 预缓存清单，改为运行时缓存。"
        )
    api_items = [item for item in items if item.get("category") == "api"]
    if api_items:
        largest = max(api_items, key=size_of)
        if size_of(largest) > 200 * 1024:
            suggestions.append(
                f"**P1 · 收敛 API 响应与效果图体积**：最大 API 响应 `{largest['path']}` 为 "
                f"{fmt_bytes(size_of(largest))}。建议效果图按图库可见性懒加载，提供缩略图/WebP/AVIF "
                "多尺寸版本，列表接口只返回元数据；首屏并行的 `/v1` 请求可合并或延后非关键项（catalog、workflow、"
                "quality、variants 等），减少主线程解析与排队。"
            )
    suggestions.append(
        "**P1 · PWA 缓存与更新策略（v0.4.0 已落地）**：`rd-shell-v9` 预缓存核心页面、样式、应用脚本、图标与"
        "本地 vendor 库；导航请求 network-first 并在失败时回退缓存；静态资源 stale-while-revalidate（先回缓存、"
        "后台拉新并写回）；install 时 `skipWaiting`，activate 清理旧版本 cache 后 `clients.claim`；"
        "支持 `postMessage({type:'SKIP_WAITING'})` 手动触发接管。注意：大体积模型/贴图不要放进 SHELL 预缓存；"
        "`/v1`、`/health`、`/downloads`、`/docs`、`/openapi` 永不缓存。"
    )
    suggestions.append(
        "**P2 · 建立性能预算与真实 GPU 复测**：把 `docs/performance/perf_v0.4.0.json` 作为回归基线，在 CI 或发布前"
        "重复运行本脚本对比 DCL/FCP、静态字节、模型字节与 P95 帧间隔；另在带真实 GPU 的桌面 Chromium 上跑一轮"
        "（去掉 `--use-angle=swiftshader`），给出用户侧帧率结论。"
    )
    return suggestions


def render_markdown(report: dict[str, Any], baseline: dict[str, Any] | None) -> str:
    meta = report["meta"]
    pages = report["pages"]
    webgl = report["webgl"]
    control = report.get("control_raf") or {}
    base_meta = (baseline or {}).get("meta", {})
    cur_label = f"{meta['version']} / `{meta['label']}`"
    base_label = f"{base_meta.get('version', 'baseline')} / `{base_meta.get('label', 'baseline')}`" if baseline else None
    base_pages = (baseline or {}).get("pages", {})
    base_webgl = (baseline or {}).get("webgl", {})

    lines: list[str] = []
    lines.append(f"# Residential Design {meta['version']} 性能基准：首屏、资源体积与 WebGL 帧时间")
    lines.append("")
    lines.append(f"- 运行标签：{cur_label}　生成时间：{meta['generated_at']}　目标：`{meta['base_url']}`")
    if baseline:
        lines.append(f"- 对比基线：{base_label}（生成于 {base_meta.get('generated_at', '—')}）")
    lines.append("- 生成方式：`scripts/perf_benchmark.py` 自动采集并渲染（数值为实测，未手工修饰）")
    lines.append(
        "> **口径提示**：本基准运行在 **headless Chromium + SwiftShader（CPU 软件光栅化）** 下，"
        "帧率数字只用于同环境回归对比，**不代表真实 GPU 上的性能结论**。"
    )
    lines.append("")

    # ---- 1. Summary
    lines.append("## 1. 结论摘要")
    lines.append("")
    for path, title in (("/", "首页 `/`"), ("/plugins", "插件页 `/plugins`")):
        page_data = pages.get(path, {})
        m = _page_metrics(page_data)
        if not page_data or page_data.get("navigation") is None:
            lines.append(f"- {title}：采集失败（无 navigation timing）。")
            continue
        lines.append(
            f"- **{title}**：FCP {fmt_num(m['fcp_ms'])} ms，DOMContentLoaded {fmt_num(m['dcl_ms'])} ms，"
            f"Load {fmt_num(m['load_ms'])} ms；文档 transferSize {fmt_bytes(m['nav_transfer'])}；"
            f"资源 {m['res_count']} 个，有效体积合计 {fmt_bytes(m['res_size'])}"
            f"（静态 {fmt_bytes(m['static_size'])}，API {fmt_bytes(m['api_size'])}；"
            f"{m['sw_served_count']} 个经 Service Worker 返回）。"
        )
    home_m = _page_metrics(pages.get("/", {}))
    lines.append(
        f"- **首页静态资源构成（有效体积）**：JS {fmt_bytes(home_m['js_size'])}、CSS {fmt_bytes(home_m['css_size'])}、"
        f"图片 {fmt_bytes(home_m['image_size'])}、3D 模型/贴图 {fmt_bytes(home_m['model_size'])}、"
        f"字体 {fmt_bytes(home_m['font_size'])}、数据 {fmt_bytes(home_m['data_size'])}。"
    )
    if webgl.get("count"):
        lines.append(
            f"- **WebGL 工作台**：Objects {webgl.get('objects')} / Tris {fmt_num(webgl.get('triangles'), 0)}；"
            f"{webgl['count']} 帧平均帧间隔 **{webgl['mean_ms']} ms（≈{webgl['estimated_fps']} FPS）**，"
            f"P95 **{webgl['p95_ms']} ms**，P99 {webgl['p99_ms']} ms，最大 {webgl['max_ms']} ms；"
            f"渲染器 `{webgl.get('renderer')}`（软件渲染：{'是' if webgl.get('is_software_renderer') else '否'}）。"
            "**SwiftShader 软件渲染的 FPS 仅作同环境相对基线，不代表真实 GPU 性能。**"
        )
        gltf = report.get("gltf_assets") or {}
        gltf_status = gltf.get("status") or {}
        if gltf.get("request_count"):
            kinds = gltf.get("by_kind") or {}

            def _kind(name: str, field: str) -> int:
                return int((kinds.get(name) or {}).get(field, 0))

            lines.append(
                f"- **GLTF 真实资产**：source=`{gltf_status.get('source') or gltf.get('source')}`，"
                f"loaded {gltf_status.get('loaded')}/{gltf_status.get('total')}，failed {gltf_status.get('failed')}，"
                f"pending {gltf_status.get('pending')}；去重模型 {gltf.get('distinct_model_count')} 个"
                f"（{', '.join(gltf.get('distinct_models') or [])}）；资源请求 {gltf.get('request_count')} 个、"
                f"有效体积 {fmt_bytes(gltf.get('size_bytes'))} = `.gltf` {fmt_bytes(_kind('gltf', 'size_bytes'))}"
                f"（{_kind('gltf', 'count')} 个）+ `.bin` {fmt_bytes(_kind('bin', 'size_bytes'))}"
                f"（{_kind('bin', 'count')} 个）+ 贴图 {fmt_bytes(_kind('texture', 'size_bytes'))}"
                f"（{_kind('texture', 'count')} 个）；其中 {gltf.get('from_service_worker', 0)} 个经 Service Worker 返回。"
            )
        if control.get("mean_ms"):
            lines.append(
                f"- **对照**：about:blank 的 rAF 平均 {control.get('mean_ms')} ms（≈{control.get('estimated_fps')} FPS），"
                "说明 headless 本身可跑满 ~60Hz，首页慢帧来自页面渲染负载。"
            )
    err_home = pages.get("/", {}).get("errors") or {}
    err_plugins = pages.get("/plugins", {}).get("errors") or {}
    lines.append(
        f"- **运行期错误**：首页 page error {len(err_home.get('page_errors', []))} / console error "
        f"{len(err_home.get('console_errors', []))} / 失败请求 {len(err_home.get('request_failures', []))}；"
        f"插件页 page error {len(err_plugins.get('page_errors', []))} / console error "
        f"{len(err_plugins.get('console_errors', []))} / 失败请求 {len(err_plugins.get('request_failures', []))}。"
    )
    sw_served = meta.get("sw_served") or {}
    lines.append(
        f"- **Service Worker**：运行期间服务器下发 `CACHE = \"{sw_served.get('cache_name')}\"`（sha256 "
        f"`{str(sw_served.get('sha256', ''))[:12]}…`，{sw_served.get('bytes', '—')} B，SHELL {len(sw_served.get('shell') or [])} 项）；"
        f"首页页面内 `caches.keys()` = `{home_m.get('sw_cache_names')}`。"
    )
    if baseline:
        base_home = _page_metrics(base_pages.get("/", {}))
        parts: list[str] = []
        for key, label in (("fcp_ms", "FCP"), ("dcl_ms", "DOMContentLoaded"), ("load_ms", "Load")):
            if base_home.get(key) is not None and home_m.get(key) is not None:
                parts.append(f"{label} {fmt_num(base_home[key])} → {fmt_num(home_m[key])} ms")
        if base_home.get("static_size") is not None:
            parts.append(
                f"首页静态资源有效体积 {fmt_bytes(base_home['static_size'])} → {fmt_bytes(home_m['static_size'])}"
            )
        if base_home.get("api_size") is not None:
            parts.append(
                f"API 响应有效体积 {fmt_bytes(base_home['api_size'])} → {fmt_bytes(home_m['api_size'])}"
            )
        if base_webgl.get("mean_ms") and webgl.get("mean_ms"):
            parts.append(
                f"WebGL 平均帧间隔 {base_webgl['mean_ms']} → {webgl['mean_ms']} ms（{base_webgl.get('estimated_fps')} → {webgl.get('estimated_fps')} FPS）、"
                f"P95 {base_webgl.get('p95_ms')} → {webgl.get('p95_ms')} ms"
            )
        if base_webgl.get("objects") is not None and webgl.get("objects") is not None:
            parts.append(
                f"Objects {base_webgl.get('objects')} → {webgl.get('objects')}、Tris "
                f"{fmt_num(base_webgl.get('triangles'), 0)} → {fmt_num(webgl.get('triangles'), 0)}"
            )
        lines.append("- **与基线对比（首页）**：" + "；".join(parts) + "。")
    lines.append("")

    # ---- 2. Environment
    lines.append("## 2. 测试环境")
    lines.append("")
    env_rows = [
        ["运行标签 / 版本", f"{meta['label']} / {meta['version']}"],
        ["生成时间（本地）", meta["generated_at"]],
        ["生成时间（UTC）", meta["generated_at_utc"]],
        ["目标地址", f"`{meta['base_url']}`"],
        ["浏览器", f"Chromium {meta['browser_version']}（headless={meta['headless']}）"],
        ["Playwright", meta["playwright_version"]],
        ["Python", meta["python_version"]],
        ["操作系统 / 架构", f"{meta['platform']} / {meta['machine']}"],
        ["CPU", f"逻辑核 {meta.get('logical_cpus')}；{meta.get('cpu_identifier') or 'PROCESSOR_IDENTIFIER 未提供'}"],
        ["视口 / DPR", f"{meta['viewport']['width']}×{meta['viewport']['height']} / {meta['device_scale_factor']}"],
        ["渲染器（WebGL）", f"`{meta['renderer'].get('renderer')}`"],
        ["渲染器供应商", f"`{meta['renderer'].get('vendor')}`"],
        ["是否软件渲染", "是（SwiftShader/ANGLE，CPU 光栅化）" if meta["renderer"].get("is_software") else "否"],
        ["Chromium 启动参数", "`" + " ".join(meta["launch_args"]) + "`"],
        ["rAF 采样", f"预热 {meta['warmup_frames']} 帧（不计入统计）后采样 {meta['frames_requested']} 个帧间隔；场景就绪后额外静置 {meta['settle_ms']} ms"],
        ["about:blank rAF 对照", f"平均 {control.get('mean_ms', '—')} ms，P95 {control.get('p95_ms', '—')} ms，≈{control.get('estimated_fps', '—')} FPS"],
        ["总耗时", f"{meta['duration_s']} s"],
    ]
    lines += _markdown_table(["项目", "值"], env_rows)
    lines.append("")

    # ---- 3. Navigation and resources
    lines.append("## 3. 首屏导航与资源体积")
    lines.append("")
    for path, title in (("/", "3.1 首页 `/`"), ("/plugins", "3.2 插件页 `/plugins`")):
        page_data = pages.get(path, {})
        lines.append(f"### {title}")
        lines.append("")
        if not page_data or page_data.get("navigation") is None:
            lines.append("采集失败：无 navigation timing。")
            lines.append("")
            continue
        cur_metrics = _page_metrics(page_data)
        base_metrics = _page_metrics(base_pages.get(path, {})) if baseline else None
        headers = ["指标", f"基线（{base_label}）" if baseline else "基线", f"当前（{cur_label}）", "变化（当前 − 基线）"]
        lines += _markdown_table(headers, [list(row) for row in _metric_rows(cur_metrics, base_metrics)])
        lines.append("")
        lines.append(
            "> 字节口径：`transferSize` 含响应头，`encodedBodySize` 为传输体大小（未压缩时即明文大小）。"
            "经 Service Worker 返回（或命中缓存）的资源，Chromium 会把 `transferSize`（有时连同 `encodedBodySize`）报为 0；"
            "因此表格中的**有效体积**取 `encodedBodySize`（>0 时），否则取本地 `/assets/*` 对应文件的精确字节数，"
            "再否则取 `Content-Length` / `transferSize`。原始 timing 字段在 JSON 的 `resources.items[]` 中原样保留。"
            "API 响应指 `/v1/`、`/health`、`/docs`、`/openapi`、`/downloads/` 路径，其余计入静态资源；"
            "`/v1/.../renders/*.png` 这类由 API 返回的效果图归入 API。每次页面采集均使用全新浏览器上下文，"
            "首屏资源不受旧缓存影响（Service Worker 在加载过程中注册并 claim，可能已接管模型等后续请求）。"
        )
        lines.append("")
        lines.append("**资源分类明细（当前）**")
        lines.append("")
        cat_rows = []
        by_cat = _dig(page_data, "resources", "by_category", default={}) or {}
        total_effective = int(
            _dig(page_data, "resources", "total", "size_bytes", default=0)
            or _dig(page_data, "resources", "total", "encoded_bytes", default=0)
            or 0
        )

        def _cat_size(entry: dict[str, Any]) -> int:
            return int(entry.get("size_bytes") or entry.get("encoded_bytes") or entry.get("transfer_bytes") or 0)

        for name in sorted(by_cat, key=lambda key: _cat_size(by_cat[key]), reverse=True):
            data = by_cat[name]
            size_value = _cat_size(data)
            share = f"{size_value / total_effective * 100:.1f}%" if total_effective else "—"
            cat_rows.append(
                [
                    CATEGORY_LABELS.get(name, name),
                    str(data.get("count", 0)),
                    fmt_num(size_value, 0),
                    fmt_num(data.get("transfer_bytes", 0), 0),
                    fmt_num(data.get("encoded_bytes", 0), 0),
                    share,
                    str(data.get("sw_count", "—")),
                ]
            )
        lines += _markdown_table(
            ["类别", "请求数", "有效体积 (B)", "transferSize (B)", "encodedBodySize (B)", "占有效体积合计", "经 SW 返回数"],
            cat_rows,
        )
        lines.append("")
        top_rows = _top_items(page_data, limit=12)
        if top_rows:
            lines.append("**最大资源 Top 12（当前，按有效体积降序）**")
            lines.append("")
            lines += _markdown_table(
                [
                    "#",
                    "资源路径",
                    "类别",
                    "initiatorType",
                    "有效体积 (B)",
                    "transferSize (B)",
                    "encodedBodySize (B)",
                    "duration (ms)",
                ],
                top_rows,
            )
            lines.append("")
        else:
            lines.append("（无资源记录）")
            lines.append("")

    # ---- 4. WebGL
    lines.append("## 4. WebGL 工作台场景与帧时间")
    lines.append("")
    home_page = pages.get("/", {})
    scene = home_page.get("scene") or {}
    if webgl.get("count"):
        lines.append(
            f"- 工作区切换：`{'成功' if scene.get('workspace_switched') else '失败'}`（定位方式 `{scene.get('switch_method')}`，"
            f"不使用固定坐标）；`#blender-empty` 隐藏：{'是' if scene.get('empty_hidden') else '否/超时'}。"
        )
        lines.append(
            f"- 场景就绪：{'是' if scene.get('ready') else '否'}（`{scene.get('ready_reason')}`）；"
            f"`#blender-status`：`{scene.get('status')}`；`#scene-stats`：`{scene.get('stats')}`。"
        )
        canvas = scene.get("canvas") or {}
        lines.append(
            f"- Canvas 绘制缓冲：{canvas.get('width')}×{canvas.get('height')} px（CSS {canvas.get('clientWidth')}×{canvas.get('clientHeight')}）；"
            f"WebGL 上下文 {len(scene.get('gl_contexts') or [])} 个；页面可见性 `{webgl.get('visibility_state')}`。"
        )
        model_status = webgl.get("model_status")
        if model_status:
            lines.append(
                f"- GLTF 资产管线状态：source=`{model_status.get('source')}`，loaded={model_status.get('loaded')}/"
                f"{model_status.get('total')}，failed={model_status.get('failed')}，pending={model_status.get('pending')}；"
                f"`document.body.dataset.assetsSource`=`{webgl.get('assets_source')}`。"
            )
        else:
            lines.append(
                f"- GLTF 资产管线状态：未观察到 `rd:assets-status` 事件（`assetsSource`=`{webgl.get('assets_source')}`）；"
                "场景为程序化几何或页面版本未上报资产状态。"
            )
        gltf = report.get("gltf_assets") or {}
        if gltf.get("request_count"):
            kinds = gltf.get("by_kind") or {}
            lines.append(
                f"- GLTF 模型数量与大小：去重模型 **{gltf.get('distinct_model_count')}** 个"
                f"（{', '.join('`' + name + '`' for name in (gltf.get('distinct_models') or []))}）；"
                f"`.gltf` {kinds.get('gltf', {}).get('count', 0)} 个 / {fmt_bytes(kinds.get('gltf', {}).get('size_bytes', 0))}、"
                f"`.bin` {kinds.get('bin', {}).get('count', 0)} 个 / {fmt_bytes(kinds.get('bin', {}).get('size_bytes', 0))}、"
                f"贴图 {kinds.get('texture', {}).get('count', 0)} 个 / {fmt_bytes(kinds.get('texture', {}).get('size_bytes', 0))}；"
                f"合计 {gltf.get('request_count')} 个请求 / {fmt_bytes(gltf.get('size_bytes'))}（有效体积口径）。"
            )
        lines.append(
            f"- 首帧/预热：预热 {webgl.get('warmup_frames')} 帧平均 {webgl.get('warmup_mean_ms')} ms、最大 "
            f"{webgl.get('warmup_max_ms')} ms（仅作参考，不计入下方 120 帧统计）；采样实际耗时 "
            f"{webgl.get('sampling_wall_ms')} ms，超时={webgl.get('timed_out')}。"
        )
        lines.append("")
        frame_rows = [
            ["采样帧间隔数", str(webgl.get("count")), str(base_webgl.get("count", "—")) if baseline else "—"],
            ["平均帧间隔 mean (ms)", str(webgl.get("mean_ms")), str(base_webgl.get("mean_ms", "—")) if baseline else "—"],
            ["中位数 median (ms)", str(webgl.get("median_ms")), str(base_webgl.get("median_ms", "—")) if baseline else "—"],
            ["P95 (ms)", str(webgl.get("p95_ms")), str(base_webgl.get("p95_ms", "—")) if baseline else "—"],
            ["P99 (ms)", str(webgl.get("p99_ms")), str(base_webgl.get("p99_ms", "—")) if baseline else "—"],
            ["最小 / 最大 (ms)", f"{webgl.get('min_ms')} / {webgl.get('max_ms')}", f"{base_webgl.get('min_ms', '—')} / {base_webgl.get('max_ms', '—')}" if baseline else "—"],
            ["标准差 stdev (ms)", str(webgl.get("stdev_ms")), str(base_webgl.get("stdev_ms", "—")) if baseline else "—"],
            ["估算 FPS（1000 / mean）", str(webgl.get("estimated_fps")), str(base_webgl.get("estimated_fps", "—")) if baseline else "—"],
            ["估算 FPS（1000 / P95）", str(webgl.get("estimated_fps_p95")), str(base_webgl.get("estimated_fps_p95", "—")) if baseline else "—"],
            ["长帧 > 33.4 ms（<30 FPS）", f"{webgl.get('long_frames_gt_33ms')} / {webgl.get('count')}", f"{base_webgl.get('long_frames_gt_33ms', '—')} / {base_webgl.get('count', '—')}" if baseline else "—"],
            ["长帧 > 100 ms（严重卡顿）", f"{webgl.get('long_frames_gt_100ms')} / {webgl.get('count')}", f"{base_webgl.get('long_frames_gt_100ms', '—')} / {base_webgl.get('count', '—')}" if baseline else "—"],
            ["Objects", str(webgl.get("objects")), str(base_webgl.get("objects", "—")) if baseline else "—"],
            ["Tris", fmt_num(webgl.get("triangles"), 0), fmt_num(base_webgl.get("triangles", 0), 0) if baseline else "—"],
            ["渲染器", f"`{webgl.get('renderer')}`", f"`{base_webgl.get('renderer', '—')}`" if baseline else "—"],
        ]
        lines += _markdown_table(["指标", "当前", f"基线（{base_label}）" if baseline else "基线"], frame_rows)
        lines.append("")
        lines.append(
            "> 采样方法：`page.evaluate` 内用 `requestAnimationFrame` 连续记录时间戳，相邻差值即帧间隔；"
            "预热若干帧后统计 120 个间隔的均值、分位数与长帧占比。rAF 回调与页面自身渲染循环同处主线程，"
            "间隔包含脚本执行、WebGL 命令提交与合成等待，是“用户可见帧节奏”的近似，而不是 GPU 纯渲染耗时。"
        )
        lines.append("")
        raw = webgl.get("samples_ms") or []
        if raw:
            compact = ", ".join(f"{value:.1f}" for value in raw)
            lines.append("<details><summary>原始 120 帧间隔（ms，按采样顺序）</summary>")
            lines.append("")
            lines.append("```text")
            lines.append(compact)
            lines.append("```")
            lines.append("</details>")
            lines.append("")
    else:
        lines.append("未采集到帧数据（WebGL 场景未就绪或采样超时）。")
        lines.append("")

    # ---- 5. Bottleneck analysis
    lines.append("## 5. 瓶颈分析")
    lines.append("")
    lines += _render_analysis(report, baseline)
    lines.append("")

    # ---- 6. Suggestions
    lines.append("## 6. 优化建议")
    lines.append("")
    for index, suggestion in enumerate(_render_suggestions(report), start=1):
        lines.append(f"{index}. {suggestion}")
    lines.append("")

    # ---- 7. Reproduction
    lines.append("## 7. 复现方法与口径")
    lines.append("")
    lines.append("```powershell")
    lines.append("# 依赖：playwright 1.62 + Chromium（本机 .venv 未装 Playwright，以下用已装它的 Anaconda Python）")
    lines.append("python scripts/perf_benchmark.py --base-url http://127.0.0.1:8001 `")
    lines.append("  --label baseline_v0.3.0 --version v0.3.0 `")
    lines.append("  --out docs/performance/baseline_v0.3.0.json --markdown docs/performance/baseline_v0.3.0.md")
    lines.append("")
    lines.append("python scripts/perf_benchmark.py --base-url http://127.0.0.1:8001 `")
    lines.append(f"  --label {meta['label']} --version {meta['version']} `")
    lines.append("  --baseline docs/performance/baseline_v0.3.0.json `")
    lines.append(f"  --out docs/performance/{_out_name(report)} --markdown docs/performance/{_md_name(report)}")
    lines.append("```")
    lines.append("")
    lines.append("- 脚本默认值：`--frames 120`、`--warmup-frames 8`、视口 1440×900、DPR 1、`--settle-ms 1500`。")
    lines.append("- 每个页面使用独立浏览器上下文；首页采集顺序：`goto(load)` → 等 `#blender-empty` 隐藏 → 点击“Blender 工作台” → 等场景就绪且 `#scene-stats` 稳定 → 静置 → rAF 采样 → 快照导航/资源/错误。")
    lines.append("- 若其他 Python 解释器运行：先 `pip install playwright==1.62.0` 并 `playwright install chromium`，或直接使用已安装 Playwright 的解释器；`.venv\\Scripts\\python.exe` 仅运行 ruff/pytest。")
    lines.append("")

    # ---- 8. Limits
    lines.append("## 8. 结论边界与限制")
    lines.append("")
    lines.append("1. **SwiftShader 软件渲染 ≠ 真实 GPU**：本环境 WebGL 由 CPU 软件光栅化，FPS 与帧间隔只用于同环境回归对比，不能作为真实显卡上的性能结论；需要用户侧帧率时请在带硬件 GPU 的桌面 Chromium 上复测。")
    lines.append("2. **单次运行**：每页仅采集一次（无多轮置信区间），毫秒级指标会随机器负载波动；字节数、对象数、三角形数为确定性指标。")
    lines.append("3. **环回网络**：目标为 `127.0.0.1` 本机服务，网络传输耗时不能代表公网/局域网；本基准关注字节体积与主线程/渲染耗时。")
    lines.append("4. **首屏为新上下文首次加载**：Service Worker 在加载过程中注册，首次导航与多数资源未经 SW 缓存，故首屏数字偏“冷启动”；重复访问命中缓存后的表现未在本表单独统计。")
    lines.append("5. **rAF 口径**：帧间隔包含主线程脚本、渲染提交与合成节奏；headless 的合成器与有头浏览器可能存在差异。about:blank 对照仅说明当前浏览器实例的空载 rAF 上限。")
    lines.append("6. **采集时并发改动**：v0.4.0 的 UX/GLTF/后端由其他成员并行合入，当前版本数字反映采集时刻的磁盘资源与旗舰项目状态；基线在 8001 下发 v0.3.0 `sw.js`（v8）期间采集，当时部分前端文件已开始被并行修改。")
    lines.append("")
    return "\n".join(lines) + "\n"


def _out_name(report: dict[str, Any]) -> str:
    return str(report.get("_out_name", "perf_v0.4.0.json"))


def _md_name(report: dict[str, Any]) -> str:
    return str(report.get("_md_name", "v0.4.0-benchmark.md"))


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #
def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        import importlib.metadata as importlib_metadata

        from playwright.sync_api import sync_playwright

        playwright_version = importlib_metadata.version("playwright")
    except Exception as exc:
        print(
            "Playwright is required: install it into the running interpreter "
            "(pip install playwright==1.62.0 && playwright install chromium). "
            f"Import error: {type(exc).__name__}: {exc}",
            file=sys.stderr,
        )
        return 2

    started = time.perf_counter()
    print(f"[perf] target={args.base_url} label={args.label} version={args.version}", flush=True)
    sw_served = fetch_served_sw(args.base_url)
    print(f"[perf] served /sw.js cache={sw_served.get('cache_name')} bytes={sw_served.get('bytes')}", flush=True)

    pages: dict[str, Any] = {}
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True, args=LAUNCH_ARGS)
        try:
            browser_version = browser.version
            print(f"[perf] chromium {browser_version} (headless, SwiftShader args)", flush=True)
            control = collect_control(browser, args.frames, args.warmup_frames)
            print(f"[perf] control rAF mean={control.get('mean_ms')} ms fps={control.get('estimated_fps')}", flush=True)
            for path, name in PAGES:
                print(f"[perf] collecting {path} ...", flush=True)
                page_data = collect_page(browser, args.base_url, path, args)
                pages[path] = page_data
                m = _page_metrics(page_data)
                print(
                    f"[perf] {path}: status={m['http_status']} dcl={m['dcl_ms']} ms load={m['load_ms']} ms "
                    f"fcp={m['fcp_ms']} ms resources={m['res_count']} static={fmt_bytes(m['static_size'])} "
                    f"api={fmt_bytes(m['api_size'])}",
                    flush=True,
                )
                if name == "home" and page_data.get("frames"):
                    frames = page_data["frames"]
                    print(
                        f"[perf] webgl: objects={page_data['scene'].get('objects')} tris={page_data['scene'].get('triangles')} "
                        f"mean={frames.get('mean_ms')} ms p95={frames.get('p95_ms')} ms fps={frames.get('estimated_fps')} "
                        f"errors={len(page_data['errors']['page_errors'])}+{len(page_data['errors']['console_errors'])}",
                        flush=True,
                    )
        finally:
            browser.close()

    elapsed = time.perf_counter() - started
    report = build_report(args, browser_version, playwright_version, pages, control, sw_served, elapsed)
    out_path = _resolve(args.out)
    md_path = _resolve(args.markdown)
    report["_out_name"] = out_path.name
    report["_md_name"] = md_path.name
    baseline = None
    if args.baseline:
        baseline_path = _resolve(args.baseline)
        baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
        report["meta"]["baseline_path"] = str(baseline_path.relative_to(REPO_ROOT)) if baseline_path.is_relative_to(REPO_ROOT) else str(baseline_path)
        report["meta"]["baseline_label"] = baseline.get("meta", {}).get("label")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if not args.no_markdown:
        markdown = render_markdown(report, baseline)
        md_path.parent.mkdir(parents=True, exist_ok=True)
        md_path.write_text(markdown, encoding="utf-8")
    print(f"[perf] wrote {out_path}", flush=True)
    if not args.no_markdown:
        print(f"[perf] wrote {md_path}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
