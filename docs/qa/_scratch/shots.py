"""QA scratch: Playwright visual/DOM inspection of the running 8001 service.

Run with the Anaconda interpreter that ships Playwright:
    E:\\anaconda3\\python.exe docs/qa/_scratch/shots.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[3]
SHOTS = ROOT / "docs" / "qa" / "screenshots"
EVIDENCE = ROOT / "docs" / "qa" / "evidence"
SHOTS.mkdir(parents=True, exist_ok=True)
EVIDENCE.mkdir(parents=True, exist_ok=True)
BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8001"
TAG = sys.argv[2] if len(sys.argv) > 2 else "ux"

report: dict = {"base_url": BASE, "pages": {}, "problems": []}


def new_page(browser, viewport, locale="zh-CN"):
    context = browser.new_context(viewport=viewport, locale=locale, device_scale_factor=1)
    page = context.new_page()
    bucket = {"console": [], "pageerrors": [], "failed_requests": [], "http_errors": []}
    page.on("console", lambda m: bucket["console"].append({"type": m.type, "text": m.text[:400]}) if m.type in ("error", "warning") else None)
    page.on("pageerror", lambda e: bucket["pageerrors"].append(str(e)[:600]))
    page.on("requestfailed", lambda r: bucket["failed_requests"].append({"url": r.url, "failure": r.failure}))
    page.on("response", lambda r: bucket["http_errors"].append({"url": r.url, "status": r.status}) if r.status >= 400 else None)
    return context, page, bucket


def shot(page, name):
    """Screenshot with a generous timeout: software WebGL keeps the compositor busy."""
    page.screenshot(path=str(SHOTS / name), timeout=90000, animations="disabled")


def describe(page):
    return page.evaluate(
        """() => {
            const q = (sel) => document.querySelector(sel);
            const visible = (sel) => { const el = q(sel); if (!el) return null; const r = el.getBoundingClientRect(); const cs = getComputedStyle(el); return r.width > 0 && r.height > 0 && cs.visibility !== 'hidden' && cs.display !== 'none'; };
            const text = (sel) => (q(sel)?.textContent || '').replace(/\\s+/g, ' ').trim().slice(0, 160);
            return {
                title: document.title,
                projectTitle: text('#project-title'),
                projectStatus: text('#project-status'),
                projectCount: document.querySelectorAll('#project-list [data-project]').length,
                activeProject: q('#project-list .project-item.active')?.dataset?.project || null,
                workspaceHidden: { cad: q('#cad-workspace')?.hidden, blender: q('#blender-workspace')?.hidden },
                cadVisible: visible('#cad-stage'),
                drawingChildren: q('#drawing')?.children?.length || 0,
                drawingMarkupLength: q('#drawing')?.innerHTML?.length || 0,
                cadLayerCount: text('#cad-layer-count'),
                cadStatus: text('#cad-status'),
                blenderCanvasVisible: visible('#blender-canvas'),
                blenderEmptyHidden: q('#blender-empty')?.classList?.contains('hidden') ?? null,
                blenderStatus: text('#blender-status'),
                sceneStats: text('#scene-stats'),
                cameraOptions: document.querySelectorAll('#blender-camera-view option').length,
                renderCount: text('#render-count'),
                assetCount: text('#asset-count'),
                qualityScore: text('#quality-score'),
                settingsOpen: q('#settings-dialog')?.open ?? null,
                agentInfoText: text('#agent-info'),
                toast: text('#toast-stack'),
                bodyBg: getComputedStyle(document.body).backgroundColor,
                scrollWidth: document.documentElement.scrollWidth,
                innerWidth: window.innerWidth,
                scrollHeight: document.documentElement.scrollHeight,
                innerHeight: window.innerHeight,
            };
        }"""
    )


with sync_playwright() as p:
    browser = p.chromium.launch(
        headless=True,
        args=["--enable-unsafe-swiftshader", "--use-angle=swiftshader", "--ignore-gpu-blocklist", "--disable-gpu-sandbox"],
    )
    try:
        # ---------------- desktop ----------------
        context, page, bucket = new_page(browser, {"width": 1440, "height": 900})
        steps = {}
        try:
            page.goto(BASE + "/", wait_until="networkidle", timeout=45000)
            page.wait_for_timeout(2500)
            steps["cad"] = describe(page)
            shot(page, f"{TAG}_01_cad_workspace.png")
            # CAD water/electrical view for MEP overlay evidence
            mep_button = page.query_selector('[data-cad-view="mep"], [data-view="mep"]')
            steps["cadMepButton"] = bool(mep_button)
            if mep_button:
                mep_button.click()
                page.wait_for_timeout(1200)
                steps["cad_mep"] = describe(page)
                shot(page, f"{TAG}_02_cad_mep.png")
        except Exception as exc:  # noqa: BLE001
            report["problems"].append(f"CAD step failed: {type(exc).__name__}: {exc}")

        try:
            page.click('[data-workspace="blender"]', timeout=10000)
            page.wait_for_timeout(5000)
            steps["blender"] = describe(page)
            shot(page, f"{TAG}_03_blender_workspace.png")
            # cycle through the second camera view if the select is present
            options = page.eval_on_selector_all("#blender-camera-view option", "els => els.map(e => e.value)")
            steps["cameraOptions"] = options
            if len(options) >= 2:
                page.select_option("#blender-camera-view", options[1])
                page.wait_for_timeout(2500)
                shot(page, f"{TAG}_04_blender_camera2.png")
        except Exception as exc:  # noqa: BLE001
            report["problems"].append(f"Blender step failed: {type(exc).__name__}: {exc}")

        try:
            page.click('[data-workspace="cad"]', timeout=10000)
            page.wait_for_timeout(600)
            page.click("#open-settings", timeout=10000)
            page.wait_for_selector("#settings-dialog[open]", timeout=8000)
            page.wait_for_timeout(1200)
            steps["settings"] = describe(page)
            shot(page, f"{TAG}_05_settings_dialog.png")
            rules_tab = page.query_selector('[data-settings-tab="rules"]')
            if rules_tab:
                rules_tab.click()
                page.wait_for_timeout(600)
                shot(page, f"{TAG}_06_settings_rules.png")
            page.keyboard.press("Escape")
            page.wait_for_timeout(400)
            steps["settingsClosed"] = page.evaluate("() => !document.querySelector('#settings-dialog')?.open")
        except Exception as exc:  # noqa: BLE001
            report["problems"].append(f"Settings step failed: {type(exc).__name__}: {exc}")

        report["pages"]["main_desktop"] = {"dom": steps, "events": bucket}
        context.close()

        # ---------------- plugins page ----------------
        context, page, bucket = new_page(browser, {"width": 1440, "height": 900})
        try:
            page.goto(BASE + "/plugins", wait_until="networkidle", timeout=45000)
            page.wait_for_timeout(2000)
            dom = page.evaluate(
                """() => {
                    const q = (s) => document.querySelector(s);
                    const text = (s) => (q(s)?.textContent || '').replace(/\\s+/g, ' ').trim().slice(0, 200);
                    return {
                        title: document.title,
                        pluginCount: text('#plugin-count'),
                        pluginItems: document.querySelectorAll('#plugin-list > *').length,
                        licenseTotal: text('#license-total'),
                        apiStatus: text('#api-status-text'),
                        bodyBg: getComputedStyle(document.body).backgroundColor,
                        scrollWidth: document.documentElement.scrollWidth,
                        innerWidth: window.innerWidth,
                    };
                }"""
            )
            shot(page, f"{TAG}_07_plugins.png")
            report["pages"]["plugins"] = {"dom": dom, "events": bucket}
        except Exception as exc:  # noqa: BLE001
            report["problems"].append(f"Plugins step failed: {type(exc).__name__}: {exc}")
        context.close()

        # ---------------- mobile ----------------
        context, page, bucket = new_page(browser, {"width": 390, "height": 844})
        try:
            page.goto(BASE + "/", wait_until="networkidle", timeout=45000)
            page.wait_for_timeout(2500)
            mobile = describe(page)
            shot(page, f"{TAG}_08_mobile_main.png")
            report["pages"]["main_mobile"] = {"dom": mobile, "events": bucket}
        except Exception as exc:  # noqa: BLE001
            report["problems"].append(f"Mobile step failed: {type(exc).__name__}: {exc}")
        context.close()
    finally:
        browser.close()

(EVIDENCE / f"{TAG}_inspection.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps(report, ensure_ascii=False, indent=1)[:9000])
