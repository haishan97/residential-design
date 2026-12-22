"""Capture the ZX-HCI-UI-001 bilingual visual baselines (A10).

Six primary baselines: zh-CN / en-US x 1440x900, 1280x800, 390x844 for the
main workbench. Supporting evidence (not part of the six): settings dialog,
plugins page and remote assets page.

Resource discipline (ZX-HCI-OPS-001):
  * one browser, launched with the hardware GPU backend (ANGLE D3D11);
  * strictly sequential pages; each language loads the workbench once and
    resizes the same page for the three viewports (no repeated cold loads);
  * never forces SwiftShader software rendering.

Run against a local preview server:
    python scripts\\capture_hci_shots.py --base http://127.0.0.1:8031
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "docs" / "qa" / "hci-v1.0"
GPU_ARGS = ["--use-angle=d3d11", "--enable-gpu", "--ignore-gpu-blocklist"]
VIEWPORTS = [(1440, 900), (1280, 800), (390, 844)]
LANGS = [("zh", "zh-CN"), ("en", "en-US")]
READY = (
    "() => document.querySelectorAll('#memory-grid .memory-item').length > 0 && "
    "document.querySelector('#message-count') && "
    "!/^(0|0\\s)/.test(document.querySelector('#message-count').textContent.trim()) && "
    "document.querySelector('#drawing') && document.querySelector('#drawing').children.length > 0"
)
RENDERER_JS = """() => { const c = document.createElement('canvas');
  const gl = c.getContext('webgl2') || c.getContext('webgl'); if (!gl) return 'NO_WEBGL';
  const ext = gl.getExtension('WEBGL_debug_renderer_info');
  return ext ? gl.getParameter(ext.UNMASKED_RENDERER_WEBGL) : gl.getParameter(gl.RENDERER); }"""

PROBE = """
() => {
  const blurred = [...document.querySelectorAll('*')].filter((el) => {
    const s = getComputedStyle(el);
    const v = s.backdropFilter || s.webkitBackdropFilter || 'none';
    return v && v !== 'none' && el.offsetParent !== null;
  });
  const root = getComputedStyle(document.documentElement);
  return {
    lang: document.documentElement.lang,
    title: document.title,
    scrollWidth: document.documentElement.scrollWidth,
    innerWidth: window.innerWidth,
    blurredVisible: blurred.length,
    blurredSelectors: blurred.slice(0, 12).map((el) => el.tagName.toLowerCase() + (el.id ? '#' + el.id : '') + (el.className && typeof el.className === 'string' ? '.' + el.className.trim().split(/\\s+/).slice(0, 2).join('.') : '')),
    pressedLocales: [...document.querySelectorAll('[data-locale-switch] [aria-pressed="true"]')].map((b) => b.dataset.locale),
    localeSwitchCount: document.querySelectorAll('[data-locale-switch]').length,
    glass1: root.getPropertyValue('--glass-1').trim(),
    radiusLg: root.getPropertyValue('--radius-lg').trim(),
    bodyFont: getComputedStyle(document.body).fontFamily.slice(0, 80),
    rawKeys: [...document.querySelectorAll('body *')].filter(e => e.children.length === 0 && /^[a-z][a-zA-Z]*\\.[a-z0-9]+\\.[a-zA-Z0-9_.]+$/.test((e.textContent || '').trim())).slice(0, 10).map(e => e.textContent.trim()),
  };
}
"""


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:8031")
    parser.add_argument("--out", default=str(OUT))
    args = parser.parse_args()
    out = Path(args.out)
    extra = out / "extra"
    out.mkdir(parents=True, exist_ok=True)
    extra.mkdir(parents=True, exist_ok=True)
    metrics: list[dict] = []
    errors: list[str] = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, args=GPU_ARGS)
        for code, locale in LANGS:
            ctx = browser.new_context(viewport={"width": 1440, "height": 900}, locale=locale, device_scale_factor=1, service_workers="block")
            page = ctx.new_page()
            page.on("pageerror", lambda e, n=f"workbench-{code}": errors.append(f"{n}: {str(e)[:240]}"))
            page.goto(f"{args.base}/?lang={code}", wait_until="domcontentloaded", timeout=60000)
            page.wait_for_function(READY, timeout=120000)
            page.wait_for_timeout(1800)
            renderer = page.evaluate(RENDERER_JS)
            print("renderer:", renderer)
            for width, height in VIEWPORTS:
                page.set_viewport_size({"width": width, "height": height})
                page.wait_for_timeout(900)
                probe = page.evaluate(PROBE)
                name = f"workbench-{code}-{width}x{height}.png"
                page.screenshot(path=str(out / name), timeout=60000, animations="disabled")
                metrics.append({"shot": name, "viewport": f"{width}x{height}", "locale": locale, "renderer": renderer, **probe})
                print(name, probe["lang"], probe["title"], "overflow=", probe["scrollWidth"] > probe["innerWidth"], "blur=", probe["blurredVisible"], "rawKeys=", probe["rawKeys"][:3])
            # Supporting evidence: settings dialog at desktop size.
            page.set_viewport_size({"width": 1440, "height": 900})
            page.wait_for_timeout(500)
            page.click("#open-settings", timeout=10000)
            page.wait_for_timeout(900)
            page.screenshot(path=str(extra / f"settings-{code}-1440x900.png"), timeout=60000, animations="disabled")
            page.keyboard.press("Escape")
            page.wait_for_timeout(300)
            ctx.close()

        for path, label, wait_selector in [
            ("/plugins", "plugins", "#plugin-list button.plugin"),
            ("/assets/remote-assets.html", "remote-assets", "#asset-list button.asset"),
        ]:
            for code, locale in LANGS:
                ctx = browser.new_context(viewport={"width": 1440, "height": 900}, locale=locale, device_scale_factor=1, service_workers="block")
                page = ctx.new_page()
                page.on("pageerror", lambda e, n=f"{label}-{code}": errors.append(f"{n}: {str(e)[:240]}"))
                page.goto(f"{args.base}{path}?lang={code}", wait_until="domcontentloaded", timeout=60000)
                try:
                    page.wait_for_selector(wait_selector, timeout=20000)
                except Exception as exc:
                    errors.append(f"{label}-{code}: wait {wait_selector} failed: {str(exc)[:120]}")
                page.wait_for_timeout(1800)
                probe = page.evaluate(PROBE)
                page.screenshot(path=str(extra / f"{label}-{code}-1440x900.png"), timeout=60000, animations="disabled")
                metrics.append({"shot": f"{label}-{code}-1440x900.png", "viewport": "1440x900", "locale": locale, "renderer": renderer, **probe})
                print("extra", label, code, page.title(), page.evaluate("document.documentElement.lang"), "rawKeys=", probe["rawKeys"][:3])
                ctx.close()
        browser.close()
    (out / "metrics.json").write_text(json.dumps({"metrics": metrics, "pageErrors": errors}, ensure_ascii=False, indent=2), encoding="utf-8")
    print("page errors:", errors)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
