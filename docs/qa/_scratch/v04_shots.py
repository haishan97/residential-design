"""v0.4.0 QA temperature-guarded Playwright evidence capture (flagship project only).

Reads %LOCALAPPDATA%/dsh-cpu-temp/latest.json before every heavy stage:
  >= 65 C -> sleep 15 s and re-read;  > 70 C -> stop further heavy stages.
One browser, one page at a time; contexts are closed between stages.
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "docs" / "qa" / "v0.4.0"
OUT.mkdir(parents=True, exist_ok=True)
BASE = "http://127.0.0.1:8001"
FLAGSHIP = "prj_d049d31606214521a987262739fca210"
TEMP_FILE = Path(os.environ["LOCALAPPDATA"]) / "dsh-cpu-temp" / "latest.json"


def temp() -> float | None:
    try:
        raw = TEMP_FILE.read_text(encoding="utf-8", errors="ignore")
        match = re.search(r'"Core \(Tctl/Tdie\)":\s*([0-9.]+)', raw)
        return float(match.group(1)) if match else None
    except OSError:
        return None


report: dict = {"base_url": BASE, "project_id": FLAGSHIP, "stages": {}, "problems": [], "temps": []}


class TooHot(RuntimeError):
    pass


def guard(stage: str) -> float | None:
    reading = temp()
    report["temps"].append({"stage": stage, "temp": reading, "at": time.strftime("%H:%M:%S")})
    if reading is not None and reading >= 65:
        time.sleep(15)
        reading = temp()
        report["temps"].append({"stage": stage + ":after-wait", "temp": reading, "at": time.strftime("%H:%M:%S")})
    if reading is not None and reading > 70:
        raise TooHot(f"{stage}: {reading}C > 70C")
    return reading


def cool(seconds: float = 5.0) -> None:
    time.sleep(seconds)


def new_page(browser, viewport):
    context = browser.new_context(viewport=viewport, locale="zh-CN", device_scale_factor=1)
    page = context.new_page()
    bucket = {"console": [], "pageerrors": [], "failed_requests": [], "http_errors": []}
    page.on("console", lambda m: bucket["console"].append({"type": m.type, "text": m.text[:300]}) if m.type in ("error", "warning") else None)
    page.on("pageerror", lambda e: bucket["pageerrors"].append(str(e)[:500]))
    page.on("requestfailed", lambda r: bucket["failed_requests"].append({"url": r.url, "failure": r.failure}))
    page.on("response", lambda r: bucket["http_errors"].append({"url": r.url, "status": r.status}) if r.status >= 400 else None)
    return context, page, bucket


def shot(page, name: str) -> None:
    page.screenshot(path=str(OUT / name), timeout=90000, animations="disabled")


def text(page, selector: str) -> str:
    return page.evaluate("(s) => (document.querySelector(s)?.textContent || '').replace(/\\s+/g, ' ').trim().slice(0, 400)", selector)


with sync_playwright() as p:
    browser = p.chromium.launch(headless=True, args=["--enable-unsafe-swiftshader", "--use-angle=swiftshader", "--ignore-gpu-blocklist", "--disable-gpu-sandbox"])
    try:
        # ---------- stage 1: flagship CAD (light) ----------
        try:
            guard("cad")
            context, page, bucket = new_page(browser, {"width": 1440, "height": 900})
            page.goto(BASE + "/", wait_until="networkidle", timeout=60000)
            page.wait_for_timeout(2500)
            active = page.evaluate("() => document.querySelector('#project-list .project-item.active')?.dataset?.project || null")
            if active != FLAGSHIP:
                page.click(f'[data-project="{FLAGSHIP}"]', timeout=8000)
                page.wait_for_timeout(2500)
            data = page.evaluate(
                """() => {
                    const q = (s) => document.querySelector(s);
                    const t = (s) => (q(s)?.textContent || '').replace(/\\s+/g, ' ').trim().slice(0, 300);
                    return {
                        title: document.title, projectTitle: t('#project-title'), projectStatus: t('#project-status'),
                        activeProject: q('#project-list .project-item.active')?.dataset?.project || null,
                        projectItems: [...document.querySelectorAll('#project-list .project-item')].map(e => (e.textContent || '').replace(/\\s+/g, ' ').trim().slice(0, 60)),
                        versionChip: t('#app-version'), previewUpdated: t('#preview-updated'),
                        cadDrawingChildren: q('#drawing')?.children?.length || 0, cadLayerCount: t('#cad-layer-count'), cadStatus: t('#cad-status'),
                        messageCount: t('#message-count'), messages: document.querySelectorAll('#messages > *').length,
                        processSummary: t('#process-summary'), qualityScore: t('#quality-score'),
                        scrollWidth: document.documentElement.scrollWidth, innerWidth: window.innerWidth,
                        bodyBg: getComputedStyle(document.body).backgroundColor,
                    };
                }"""
            )
            shot(page, "01_flagship_cad_1440.png")
            report["stages"]["cad"] = {"ok": True, "data": data, "events": bucket}
            context.close()
        except TooHot as exc:
            report["stages"]["cad"] = {"ok": False, "skipped": str(exc)}
        except Exception as exc:  # noqa: BLE001
            report["problems"].append(f"cad: {type(exc).__name__}: {exc}")
            report["stages"]["cad"] = {"ok": False, "error": str(exc)}
        cool(4)

        # ---------- stage 2: flagship Blender with GLTF assets (heavy) ----------
        try:
            guard("blender")
            context, page, bucket = new_page(browser, {"width": 1440, "height": 900})
            page.goto(BASE + "/", wait_until="networkidle", timeout=60000)
            page.wait_for_timeout(2000)
            active = page.evaluate("() => document.querySelector('#project-list .project-item.active')?.dataset?.project || null")
            if active != FLAGSHIP:
                page.click(f'[data-project="{FLAGSHIP}"]', timeout=8000)
                page.wait_for_timeout(2000)
            page.click('[data-workspace="blender"]', timeout=10000)
            assets_settled = True
            try:
                page.wait_for_function(
                    "() => { const el = document.querySelector('#assets-status'); return el && !el.hidden && /已就绪|回退|程序化/.test(el.textContent || ''); }",
                    timeout=45000,
                )
            except Exception:  # noqa: BLE001
                assets_settled = False
            page.wait_for_timeout(3000)
            data = page.evaluate(
                """() => {
                    const q = (s) => document.querySelector(s);
                    const t = (s) => (q(s)?.textContent || '').replace(/\\s+/g, ' ').trim().slice(0, 300);
                    const a = q('#assets-status');
                    return {
                        projectTitle: t('#project-title'), workspaceHidden: { cad: q('#cad-workspace')?.hidden, blender: q('#blender-workspace')?.hidden },
                        blenderStatus: t('#blender-status'), sceneStats: t('#scene-stats'), assetsStatus: t('#assets-status'),
                        assetsHidden: a?.hidden ?? null, assetsState: a?.dataset?.state || null, assetsSource: a?.dataset?.source || null,
                        assetsTitle: a?.title || '', cameraOptions: document.querySelectorAll('#blender-camera-view option').length,
                        canvas: (() => { const c = q('#blender-canvas'); const r = c?.getBoundingClientRect(); return r ? { w: Math.round(r.width), h: Math.round(r.height) } : null; })(),
                        scrollWidth: document.documentElement.scrollWidth, innerWidth: window.innerWidth,
                    };
                }"""
            )
            shot(page, "02_flagship_blender_assets_1440.png")
            report["stages"]["blender"] = {"ok": True, "assets_settled": assets_settled, "data": data, "events": bucket}
            context.close()
        except TooHot as exc:
            report["stages"]["blender"] = {"ok": False, "skipped": str(exc)}
        except Exception as exc:  # noqa: BLE001
            report["problems"].append(f"blender: {type(exc).__name__}: {exc}")
            report["stages"]["blender"] = {"ok": False, "error": str(exc)}
        cool(6)

        # ---------- stage 3: settings + vision agent card + probe (light) ----------
        try:
            guard("settings")
            context, page, bucket = new_page(browser, {"width": 1440, "height": 900})
            page.goto(BASE + "/", wait_until="networkidle", timeout=60000)
            page.wait_for_timeout(1800)
            active = page.evaluate("() => document.querySelector('#project-list .project-item.active')?.dataset?.project || null")
            if active != FLAGSHIP:
                page.click(f'[data-project="{FLAGSHIP}"]', timeout=8000)
                page.wait_for_timeout(1800)
            page.click("#open-settings", timeout=10000)
            page.wait_for_selector("#settings-dialog[open]", timeout=8000)
            page.wait_for_function("() => { const el = document.querySelector('#vision-status-text'); return el && el.textContent && !el.textContent.includes('读取中'); }", timeout=10000)
            page.wait_for_timeout(800)
            before = page.evaluate(
                """() => { const q = (s) => document.querySelector(s); const t = (s) => (q(s)?.textContent || '').replace(/\\s+/g, ' ').trim(); return { version: t('#app-version'), visionState: q('#vision-card')?.dataset?.state || null, visionStatus: t('#vision-status-text'), visionFields: t('#vision-fields'), visionFootnote: t('#vision-card .vision-footnote'), probeResult: t('#vision-probe-result'), dialogOpen: q('#settings-dialog')?.open ?? null }; }"""
            )
            page.click("#vision-probe", timeout=8000)
            try:
                page.wait_for_function("() => (document.querySelector('#vision-probe-result')?.textContent || '').trim().length > 0", timeout=12000)
            except Exception:  # noqa: BLE001
                report["problems"].append("settings: vision probe result did not appear within 12s")
            page.wait_for_timeout(700)
            after = page.evaluate(
                """() => { const q = (s) => document.querySelector(s); const t = (s) => (q(s)?.textContent || '').replace(/\\s+/g, ' ').trim(); return { visionState: q('#vision-card')?.dataset?.state || null, visionStatus: t('#vision-status-text'), probeResult: t('#vision-probe-result'), probeTone: q('#vision-probe-result')?.dataset?.tone || null, probeDisabled: q('#vision-probe')?.disabled ?? null, dialogOpen: q('#settings-dialog')?.open ?? null }; }"""
            )
            page.locator("#vision-card").scroll_into_view_if_needed()
            page.wait_for_timeout(500)
            shot(page, "03_flagship_settings_vision_disabled_1440.png")
            report["stages"]["settings"] = {"ok": True, "before": before, "after": after, "events": bucket}
            context.close()
        except TooHot as exc:
            report["stages"]["settings"] = {"ok": False, "skipped": str(exc)}
        except Exception as exc:  # noqa: BLE001
            report["problems"].append(f"settings: {type(exc).__name__}: {exc}")
            report["stages"]["settings"] = {"ok": False, "error": str(exc)}
        cool(3)

        # ---------- stage 4: plugins v0.4.0 (light) ----------
        try:
            guard("plugins")
            context, page, bucket = new_page(browser, {"width": 1440, "height": 900})
            page.goto(BASE + "/plugins", wait_until="networkidle", timeout=60000)
            page.wait_for_timeout(2000)
            data = page.evaluate(
                """() => { const q = (s) => document.querySelector(s); const t = (s) => (q(s)?.textContent || '').replace(/\\s+/g, ' ').trim().slice(0, 200); return { title: document.title, pluginCount: t('#plugin-count'), pluginItems: document.querySelectorAll('#plugin-list > *').length, licenseTotal: t('#license-total'), updateCurrent: t('#update-current'), updateLatest: t('#update-latest'), apiStatus: t('#api-status-text'), bodyBg: getComputedStyle(document.body).backgroundColor, scrollWidth: document.documentElement.scrollWidth, innerWidth: window.innerWidth }; }"""
            )
            shot(page, "04_plugins_v040_1440.png")
            report["stages"]["plugins"] = {"ok": True, "data": data, "events": bucket}
            context.close()
        except TooHot as exc:
            report["stages"]["plugins"] = {"ok": False, "skipped": str(exc)}
        except Exception as exc:  # noqa: BLE001
            report["problems"].append(f"plugins: {type(exc).__name__}: {exc}")
            report["stages"]["plugins"] = {"ok": False, "error": str(exc)}
        cool(3)

        # ---------- stage 5: mobile flagship (light) ----------
        try:
            guard("mobile")
            context, page, bucket = new_page(browser, {"width": 390, "height": 844})
            page.goto(BASE + "/", wait_until="networkidle", timeout=60000)
            page.wait_for_timeout(2200)
            active = page.evaluate("() => document.querySelector('#project-list .project-item.active')?.dataset?.project || null")
            if active != FLAGSHIP:
                page.evaluate("(id) => document.querySelector(`[data-project=\"${id}\"]`)?.click()", FLAGSHIP)
                page.wait_for_timeout(2000)
            data = page.evaluate(
                """() => { const q = (s) => document.querySelector(s); const t = (s) => (q(s)?.textContent || '').replace(/\\s+/g, ' ').trim().slice(0, 200); return { projectTitle: t('#project-title'), projectStatus: t('#project-status'), messageCount: t('#message-count'), appVersion: t('#app-version'), scrollWidth: document.documentElement.scrollWidth, innerWidth: window.innerWidth, scrollHeight: document.documentElement.scrollHeight, innerHeight: window.innerHeight, bodyBg: getComputedStyle(document.body).backgroundColor }; }"""
            )
            shot(page, "05_flagship_mobile_390.png")
            report["stages"]["mobile"] = {"ok": True, "data": data, "events": bucket}
            context.close()
        except TooHot as exc:
            report["stages"]["mobile"] = {"ok": False, "skipped": str(exc)}
        except Exception as exc:  # noqa: BLE001
            report["problems"].append(f"mobile: {type(exc).__name__}: {exc}")
            report["stages"]["mobile"] = {"ok": False, "error": str(exc)}
    finally:
        browser.close()

report["final_temp"] = temp()
(OUT / "ui_refresh.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps(report, ensure_ascii=False, indent=1))
