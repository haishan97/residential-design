#!/usr/bin/env python
"""Real-browser verification of the Service Worker cache upgrade (v8 -> v9).

Two modes, both using Playwright Chromium against a running Residential Design
server and reporting only what was actually observed:

``--mode live-upgrade``
    For a deployment that still serves the OLD ``/sw.js`` when the run starts.
    1. Open a fresh browser context, load ``/``, wait until the old worker is
       active and has populated ``rd-shell-v8``.
    2. Poll the server until ``/sw.js`` reports the new cache name (e.g. the
       file was updated on disk while the context stayed open).
    3. Call ``registration.update()`` in the still-open page and wait for the new
       worker to install, skip waiting, activate, delete the old cache and claim
       clients (``controllerchange``).
    4. Compare cached assets with fresh network copies, reload, optionally reload
       offline (navigation network-first fallback).

``--mode seeded``
    For a deployment that already serves the NEW worker. Opens a fresh context,
    lets the new worker install, then manually seeds a stale
    ``rd-shell-v8`` cache, unregisters the worker and reloads. The page
    re-registers the new worker; its ``activate`` handler must delete the seeded
    old cache. This validates the cleanup logic of the currently served worker
    but does NOT exercise a real old-to-new worker byte diff.

Usage::

    python docs/performance/verify_sw_upgrade.py --mode live-upgrade \
        --out docs/performance/pwa_upgrade_live_v8_to_v9.json

    python docs/performance/verify_sw_upgrade.py --mode seeded \
        --out docs/performance/pwa_upgrade_seeded_v9.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent.parent

SNAPSHOT_JS = """async () => {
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
    const cache = await caches.open(name);
    const requests = await cache.keys();
    detail.push({ name, entries: requests.map((r) => new URL(r.url).pathname).sort() });
  }
  return {
    supported: true,
    controller: navigator.serviceWorker.controller ? navigator.serviceWorker.controller.scriptURL : null,
    activeState: reg && reg.active ? reg.active.state : null,
    activeScriptURL: reg && reg.active ? reg.active.scriptURL : null,
    installing: !!(reg && reg.installing),
    waiting: !!(reg && reg.waiting),
    cacheNames: names.slice().sort(),
    cachesDetail: detail,
    controllerChangeEvents: window.__swEvents || [],
  };
}"""

CACHED_TEXT_JS = """async ([cacheName, path]) => {
  const cache = await caches.open(cacheName);
  const response = await cache.match(path);
  if (!response) return null;
  const text = await response.text();
  return { length: text.length, text };
}"""


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base-url", default="http://127.0.0.1:8001")
    parser.add_argument("--mode", choices=("live-upgrade", "seeded"), default="live-upgrade")
    parser.add_argument("--old-cache", default="rd-shell-v8")
    parser.add_argument("--new-cache", default="rd-shell-v9")
    parser.add_argument(
        "--old-sw-snapshot",
        default=None,
        help="live-upgrade: serve this archived old sw.js to the browser via Playwright routing "
        "until the new script is live (reproducible without rolling back the server)",
    )
    parser.add_argument("--wait-seconds", type=float, default=900.0, help="live-upgrade: wait for new sw.js")
    parser.add_argument("--activate-timeout", type=float, default=45.0)
    parser.add_argument("--out", default="docs/performance/pwa_upgrade_v0.4.0.json")
    parser.add_argument("--markdown", default="docs/performance/pwa-upgrade-verification.md")
    parser.add_argument("--skip-offline", action="store_true")
    return parser.parse_args(argv)


def _resolve(path_str: str) -> Path:
    path = Path(path_str)
    return path if path.is_absolute() else REPO_ROOT / path


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def fetch_bytes(url: str, timeout: float = 30.0) -> tuple[int, bytes, dict[str, str]]:
    request = urllib.request.Request(url, headers={"Cache-Control": "no-cache", "Pragma": "no-cache"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.status, response.read(), dict(response.headers.items())


def fetch_sw(base_url: str) -> dict[str, Any]:
    status, raw, headers = fetch_bytes(base_url.rstrip("/") + "/sw.js", timeout=15)
    text = raw.decode("utf-8", errors="replace")
    match = re.search(r"""const\s+CACHE\s*=\s*["']([^"']+)["']""", text)
    shell_match = re.search(r"const\s+SHELL\s*=\s*\[(.*?)\]", text, re.DOTALL)
    shell = re.findall(r"""["']([^"']+)["']""", shell_match.group(1)) if shell_match else []
    return {
        "status": status,
        "bytes": len(raw),
        "sha256": sha256_bytes(raw),
        "cache_name": match.group(1) if match else None,
        "shell": shell,
        "cache_control": headers.get("Cache-Control") or headers.get("cache-control"),
    }


def cached_asset(page: Any, cache_name: str, path: str) -> dict[str, Any] | None:
    data = page.evaluate(CACHED_TEXT_JS, [cache_name, path])
    if data is None:
        return None
    encoded = data["text"].encode("utf-8")
    return {"length": len(encoded), "sha256": sha256_bytes(encoded)}


def compare_assets(
    page: Any, base_url: str, cache_name: str, paths: list[str]
) -> dict[str, Any]:
    results: dict[str, Any] = {}
    origin = base_url.rstrip("/")
    for path in paths:
        cached = cached_asset(page, cache_name, path)
        status, raw, _ = fetch_bytes(origin + path, timeout=30)
        network = {"length": len(raw), "sha256": sha256_bytes(raw)}
        results[path] = {
            "cached": cached,
            "network": {"status": status, **network},
            "match": bool(cached and cached["sha256"] == network["sha256"]),
        }
    return results


def add_controllerchange_listener(page: Any) -> None:
    page.evaluate(
        """() => {
          window.__swEvents = window.__swEvents || [];
          if (!window.__swListener) {
            window.__swListener = true;
            navigator.serviceWorker.addEventListener('controllerchange', () => {
              window.__swEvents.push({ type: 'controllerchange', at: performance.now() });
            });
          }
        }"""
    )


def wait_for(page: Any, predicate: Any, timeout_s: float, interval_s: float = 0.2) -> tuple[bool, Any]:
    deadline = time.monotonic() + timeout_s
    last = None
    while time.monotonic() < deadline:
        last = page.evaluate(SNAPSHOT_JS)
        if predicate(last):
            return True, last
        time.sleep(interval_s)
    return False, last


def offline_reload_check(context: Any, page: Any) -> dict[str, Any]:
    result: dict[str, Any] = {"attempted": True}
    try:
        context.set_offline(True)
        try:
            page.reload(wait_until="domcontentloaded", timeout=20000)
            page.wait_for_timeout(800)
            result["reload_ok"] = True
            result["title"] = page.title()
            result["controller"] = page.evaluate(
                "() => navigator.serviceWorker.controller ? navigator.serviceWorker.controller.scriptURL : null"
            )
            result["body_text_length"] = page.evaluate("() => document.body ? document.body.innerText.length : 0")
        except Exception as exc:
            result["reload_ok"] = False
            result["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        context.set_offline(False)
    return result


def run_seeded_cleanup(page: Any, old_cache: str, new_cache: str, timeout_s: float) -> dict[str, Any]:
    """Seed a stale old cache, unregister the worker, reload and observe activate()."""
    seeded = page.evaluate(
        """async ([oldCache]) => {
          const cache = await caches.open(oldCache);
          await cache.put('/', new Response('<!doctype html><title>stale v8 shell</title>', {
            headers: { 'Content-Type': 'text/html; charset=utf-8' },
          }));
          await cache.put('/assets/app.js', new Response('/* stale v8 app.js */', {
            headers: { 'Content-Type': 'application/javascript' },
          }));
          const reg = await navigator.serviceWorker.getRegistration();
          const unregistered = reg ? await reg.unregister() : false;
          return { unregistered, names: (await caches.keys()).slice().sort() };
        }""",
        [old_cache],
    )
    before_reload = page.evaluate(SNAPSHOT_JS)
    page.reload(wait_until="domcontentloaded", timeout=60000)
    try:
        page.wait_for_load_state("load", timeout=15000)
    except Exception:
        pass
    ok, state = wait_for(
        page,
        lambda s: bool(s)
        and new_cache in (s.get("cacheNames") or [])
        and old_cache not in (s.get("cacheNames") or [])
        and s.get("activeState") == "activated"
        and bool(s.get("controller")),
        timeout_s,
    )
    return {
        "seeded": seeded,
        "before_reload": before_reload,
        "after_reload": state,
        "cleanup_ok": ok,
    }


def run(args: argparse.Namespace) -> int:
    try:
        from playwright.sync_api import sync_playwright
    except Exception as exc:
        print(f"Playwright is required: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2

    base_url = args.base_url.rstrip("/")
    report: dict[str, Any] = {
        "schema": "residential-design/pwa-upgrade-verification/v1",
        "mode": args.mode,
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "generated_at_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "base_url": base_url,
        "old_cache": args.old_cache,
        "new_cache": args.new_cache,
        "checks": {},
        "passed": False,
    }
    console_errors: list[str] = []
    page_errors: list[str] = []

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            headless=True,
            args=[
                "--use-gl=angle",
                "--use-angle=swiftshader",
                "--enable-unsafe-swiftshader",
                "--ignore-gpu-blocklist",
            ],
        )
        report["browser_version"] = browser.version
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        page = context.new_page()
        page.on("pageerror", lambda exc: page_errors.append(str(exc)))
        page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
        try:
            server_sw_at_start = fetch_sw(base_url)
            report["server_sw_at_start"] = server_sw_at_start
            sw_at_start: dict[str, Any] = server_sw_at_start
            route_state: dict[str, bool] | None = None
            if args.mode == "live-upgrade" and args.old_sw_snapshot:
                snapshot_path = _resolve(args.old_sw_snapshot)
                snapshot_text = snapshot_path.read_text(encoding="utf-8")
                snapshot_bytes = snapshot_text.encode("utf-8")
                snapshot_cache = re.search(r"""const\s+CACHE\s*=\s*["']([^"']+)["']""", snapshot_text)
                snapshot_shell = re.search(r"const\s+SHELL\s*=\s*\[(.*?)\]", snapshot_text, re.DOTALL)
                sw_at_start = {
                    "source": "old_sw_snapshot (Playwright route)",
                    "path": str(snapshot_path),
                    "status": 200,
                    "bytes": len(snapshot_bytes),
                    "sha256": sha256_bytes(snapshot_bytes),
                    "cache_name": snapshot_cache.group(1) if snapshot_cache else None,
                    "shell": re.findall(r"""["']([^"']+)["']""", snapshot_shell.group(1)) if snapshot_shell else [],
                    "cache_control": "no-cache",
                }
                if sw_at_start["cache_name"] != args.old_cache:
                    raise RuntimeError(
                        f"snapshot {snapshot_path} declares {sw_at_start['cache_name']}, expected {args.old_cache}"
                    )
                report["old_sw_snapshot"] = sw_at_start
                route_state = {"serve_old": True}

                def _sw_route(route: Any) -> None:
                    if route_state and route_state["serve_old"]:
                        route.fulfill(
                            status=200,
                            content_type="application/javascript",
                            headers={"Service-Worker-Allowed": "/", "Cache-Control": "no-cache"},
                            body=snapshot_text,
                        )
                    else:
                        route.continue_()

                context.route("**/sw.js", _sw_route)
            report["sw_served_at_start"] = sw_at_start
            print(f"[pwa] mode={args.mode} browser gets sw cache={sw_at_start.get('cache_name')} sha={sw_at_start['sha256'][:12]} server has={server_sw_at_start.get('cache_name')}", flush=True)

            response = page.goto(base_url + "/", wait_until="load", timeout=60000)
            report["initial_http_status"] = response.status if response else None
            ready = page.evaluate(
                """async () => {
                  const reg = await Promise.race([
                    navigator.serviceWorker.ready,
                    new Promise((resolve) => setTimeout(() => resolve(null), 20000)),
                  ]);
                  return !!(reg && reg.active);
                }"""
            )
            report["checks"]["initial_sw_ready"] = bool(ready)
            # Wait until clients.claim() has made the page controlled.
            claimed, _ = wait_for(page, lambda s: bool(s and s.get("controller")), 15.0)
            report["checks"]["initial_page_controlled"] = claimed
            add_controllerchange_listener(page)

            if args.mode == "live-upgrade":
                installed_old, before = wait_for(
                    page,
                    lambda s: bool(s)
                    and args.old_cache in (s.get("cacheNames") or [])
                    and s.get("activeState") == "activated"
                    and bool(s.get("controller")),
                    20.0,
                )
                report["before"] = before
                report["checks"]["old_cache_installed_and_active"] = bool(
                    installed_old and sw_at_start.get("cache_name") == args.old_cache
                )
                print(f"[pwa] before: caches={before.get('cacheNames') if before else None} active={before.get('activeState') if before else None}", flush=True)

                # Hold the context open until the server starts serving the new worker script.
                wait_started = time.monotonic()
                changed = False
                sw_now: dict[str, Any] = sw_at_start
                while time.monotonic() - wait_started < args.wait_seconds:
                    try:
                        sw_now = fetch_sw(base_url)
                    except Exception as exc:  # transient while files are being written
                        print(f"[pwa] poll error: {type(exc).__name__}: {exc}", flush=True)
                        time.sleep(1.0)
                        continue
                    if sw_now.get("cache_name") == args.new_cache:
                        changed = True
                        break
                    time.sleep(0.4)
                report["waited_for_new_sw_s"] = round(time.monotonic() - wait_started, 1)
                report["sw_served_after_change"] = sw_now
                report["checks"]["server_switched_to_new_cache"] = changed
                if not changed:
                    report["error"] = (
                        f"server did not serve {args.new_cache} within {args.wait_seconds}s "
                        f"(still {sw_now.get('cache_name')})"
                    )
                    return finish(report, args, console_errors, page_errors)
                if route_state is not None:
                    # Stop serving the archived v8 script: the update check now reaches the live v9.
                    route_state["serve_old"] = False
                    report["checks"]["old_worker_served_from_snapshot_route"] = True

                # Trigger an update check from the old controlled page.
                t_update = time.monotonic()
                try:
                    page.evaluate(
                        """async () => {
                          const reg = await navigator.serviceWorker.getRegistration();
                          if (reg) await reg.update();
                          return true;
                        }"""
                    )
                    report["update_call_ok"] = True
                except Exception as exc:
                    report["update_call_ok"] = False
                    report["update_call_error"] = f"{type(exc).__name__}: {exc}"

                def upgraded(state: Any) -> bool:
                    if not state:
                        return False
                    names = state.get("cacheNames") or []
                    return (
                        args.new_cache in names
                        and args.old_cache not in names
                        and state.get("activeState") == "activated"
                        and bool(state.get("controller"))
                        and bool(state.get("controllerChangeEvents"))
                    )

                ok, after = wait_for(page, upgraded, args.activate_timeout)
                report["update_to_activation_s"] = round(time.monotonic() - t_update, 2)
                report["after_update"] = after
                report["checks"]["old_cache_deleted"] = bool(
                    after and args.old_cache not in (after.get("cacheNames") or [])
                )
                report["checks"]["new_cache_present"] = bool(
                    after and args.new_cache in (after.get("cacheNames") or [])
                )
                report["checks"]["new_worker_activated"] = bool(after and after.get("activeState") == "activated")
                report["checks"]["controllerchange_fired"] = bool(
                    after and after.get("controllerChangeEvents")
                )
                report["checks"]["upgrade_settled"] = bool(ok)
                shell = sw_now.get("shell") or []
                new_entries = next(
                    (item.get("entries", []) for item in (after or {}).get("cachesDetail", []) if item.get("name") == args.new_cache),
                    [],
                )
                report["new_cache_entries"] = new_entries
                report["checks"]["new_cache_contains_shell"] = bool(shell) and set(shell).issubset(set(new_entries))
                print(f"[pwa] after update: caches={after.get('cacheNames') if after else None} events={after.get('controllerChangeEvents') if after else None} took={report['update_to_activation_s']}s", flush=True)

                # The upgraded page should now be able to reload through the new worker.
                # DOMContentLoaded is the pass criterion; the load event is recorded separately
                # because async GLTF/texture decoding can delay it on SwiftShader.
                reload_info: dict[str, Any] = {"domcontentloaded_ok": False, "load_ok": False}
                try:
                    page.reload(wait_until="domcontentloaded", timeout=60000)
                    reload_info["domcontentloaded_ok"] = True
                except Exception as exc:
                    reload_info["error"] = f"{type(exc).__name__}: {exc}"
                try:
                    page.wait_for_load_state("load", timeout=30000)
                    reload_info["load_ok"] = True
                except Exception as exc:
                    reload_info["load_error"] = f"{type(exc).__name__}: {exc}"
                page.wait_for_timeout(1500)
                report["reload"] = reload_info
                reload_state = page.evaluate(SNAPSHOT_JS)
                report["after_reload"] = {
                    **reload_state,
                    "title": page.title(),
                    "html_bytes": page.evaluate("() => document.documentElement.outerHTML.length"),
                    "reload": reload_info,
                }
                report["checks"]["reloaded_page_controlled"] = bool(
                    reload_info["domcontentloaded_ok"] and reload_state.get("controller")
                )
                report["checks"]["caches_after_reload_only_new"] = (
                    reload_state.get("cacheNames") == [args.new_cache]
                )
                report["checks"]["page_title_ok"] = "Residential Design" in (page.title() or "")
                report["cached_vs_network"] = compare_assets(
                    page,
                    base_url,
                    args.new_cache,
                    ["/", "/plugins", "/assets/app.js", "/assets/workbench.js", "/assets/styles.css"],
                )
                report["checks"]["cached_assets_match_network"] = all(
                    item["match"] for item in report["cached_vs_network"].values()
                )
                if not args.skip_offline:
                    report["offline_reload"] = offline_reload_check(context, page)
                    report["checks"]["offline_reload_ok"] = bool(
                        report["offline_reload"].get("reload_ok")
                        and "Residential Design" in (report["offline_reload"].get("title") or "")
                    )
            else:  # seeded mode
                installed_new, before = wait_for(
                    page,
                    lambda s: bool(s)
                    and args.new_cache in (s.get("cacheNames") or [])
                    and args.old_cache not in (s.get("cacheNames") or [])
                    and s.get("activeState") == "activated"
                    and bool(s.get("controller")),
                    25.0,
                )
                report["before"] = before
                report["checks"]["new_worker_initially_active"] = bool(installed_new)
                seeded = run_seeded_cleanup(page, args.old_cache, args.new_cache, args.activate_timeout)
                report["seeded_cleanup"] = seeded
                report["after_reload"] = {
                    **(seeded.get("after_reload") or {}),
                    "title": page.title(),
                }
                report["checks"]["old_cache_seeded_before_reload"] = (
                    args.old_cache in (seeded["before_reload"].get("cacheNames") or [])
                )
                after_reload = seeded.get("after_reload") or {}
                report["checks"]["old_cache_deleted"] = bool(
                    after_reload and args.old_cache not in (after_reload.get("cacheNames") or [])
                )
                report["checks"]["new_cache_present"] = bool(
                    after_reload and args.new_cache in (after_reload.get("cacheNames") or [])
                )
                report["checks"]["new_worker_reactivated_and_claimed"] = bool(
                    seeded.get("cleanup_ok") and after_reload.get("controller")
                )
                report["checks"]["caches_after_reload_only_new"] = (
                    after_reload.get("cacheNames") == [args.new_cache]
                )
                report["cached_vs_network"] = compare_assets(
                    page,
                    base_url,
                    args.new_cache,
                    ["/", "/assets/app.js", "/assets/workbench.js", "/assets/styles.css"],
                )
                report["checks"]["cached_assets_match_network"] = all(
                    item["match"] for item in report["cached_vs_network"].values()
                )
                if not args.skip_offline:
                    report["offline_reload"] = offline_reload_check(context, page)
                    report["checks"]["offline_reload_ok"] = bool(
                        report["offline_reload"].get("reload_ok")
                        and "Residential Design" in (report["offline_reload"].get("title") or "")
                    )
        except Exception as exc:
            report["error"] = f"{type(exc).__name__}: {exc}"
        finally:
            context.close()
            browser.close()
    return finish(report, args, console_errors, page_errors)


def finish(report: dict[str, Any], args: argparse.Namespace, console_errors: list[str], page_errors: list[str]) -> int:
    report["console_errors"] = console_errors[:30]
    report["page_errors"] = page_errors[:30]
    checks = report.get("checks", {})
    required = [key for key, value in checks.items() if isinstance(value, bool)]
    report["passed"] = bool(required) and all(checks[key] for key in required) and "error" not in report
    out_path = _resolve(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    md_path = _resolve(args.markdown)
    md_path.parent.mkdir(parents=True, exist_ok=True)
    md_path.write_text(render_markdown(report), encoding="utf-8")
    print(f"[pwa] passed={report['passed']} checks={json.dumps(checks, ensure_ascii=False)}", flush=True)
    print(f"[pwa] wrote {out_path}", flush=True)
    print(f"[pwa] wrote {md_path}", flush=True)
    return 0 if report["passed"] else 1


def _mark(value: Any) -> str:
    return "✅ 通过" if value is True else ("❌ 未通过" if value is False else "—")


def render_markdown(report: dict[str, Any]) -> str:
    checks = report.get("checks", {})
    mode = report.get("mode")
    lines = ["# PWA 旧缓存升级验证（Service Worker）", ""]
    lines.append(f"- 生成时间：{report.get('generated_at', '—')}（UTC {report.get('generated_at_utc', '—')}）")
    lines.append(f"- 目标：`{report.get('base_url')}`　浏览器：Chromium {report.get('browser_version', '—')}（headless，Playwright 驱动）")
    lines.append(f"- 模式：`{mode}`　旧缓存：`{report.get('old_cache')}`　新缓存：`{report.get('new_cache')}`")
    lines.append(f"- 总结论：**{'通过' if report.get('passed') else '未通过'}**")
    lines.append("")
    if mode == "live-upgrade":
        lines.append("## 场景说明")
        lines.append("")
        if report.get("old_sw_snapshot"):
            lines.append(
                "真实浏览器旧→新升级（可重复运行）：脚本通过 Playwright `context.route(\"**/sw.js\")` 把存档的旧版 v8 脚本"
                "（`docs/performance/sw_v8_snapshot.js`，与升级前 8001 实际下发的 v8 字节一致，sha256 见下）提供给全新 context；"
                "等浏览器真正安装并激活 v8 worker、写入 `rd-shell-v8` 后，解除路由拦截，在旧页面内调用 "
                "`registration.update()` 让浏览器从 8001 拉取当前 v9 脚本，观察新 worker 安装、`skipWaiting()`、激活、"
                "清理旧 cache、`clients.claim()` 触发 `controllerchange`，最后 reload 并校验缓存资源内容与离线回退。"
                "这验证的是真实浏览器的 Service Worker 字节差异更新与缓存迁移；旧脚本由路由提供而非由当前服务器下发。"
            )
        else:
            lines.append(
                "真实旧→新升级（服务器实时切换）：脚本先在仍下发 v8 `sw.js` 的 8001 服务上打开全新 context，等旧 worker 激活并写入 "
                "`rd-shell-v8`；随后保持同一页面不关闭，轮询服务器直到 `/sw.js` 变为 v9（期间由外部更新磁盘上的 sw.js），"
                "再在旧页面内调用 `registration.update()`，观察新 worker 安装、`skipWaiting()`、激活、清理旧 cache、"
                "`clients.claim()` 触发 `controllerchange`，最后 reload 并校验缓存资源内容与离线回退。"
            )
    else:
        lines.append("## 场景说明")
        lines.append("")
        lines.append(
            "最终产物复验（seeded 模式）：服务器已直接下发 v9。脚本在全新 context 中让 v9 安装激活后，"
            "手动写入一个带陈旧内容的 `rd-shell-v8` cache，再 `registration.unregister()` 并 reload，"
            "让页面重新注册当前下发的 v9 worker，验证其 `activate` 会删除手动构造的旧 cache。"
            "该模式不构成真实的 v8→v9 worker 字节差异升级，真实升级见 live-upgrade 报告。"
        )
    lines.append("")
    lines.append("## 检查项")
    lines.append("")
    lines += ["| 检查项 | 结果 |", "| --- | --- |"]
    for key, value in checks.items():
        lines.append(f"| `{key}` | {_mark(value)} |")
    lines.append("")
    sw_start = report.get("sw_served_at_start") or {}
    sw_after = report.get("sw_served_after_change") or {}
    if sw_start:
        lines.append("## 升级涉及的 sw.js")
        lines.append("")
        start_label = "升级前浏览器加载的旧脚本（存档快照）" if report.get("old_sw_snapshot") else "开始（服务器下发）"
        lines.append(f"- {start_label}：`CACHE = \"{sw_start.get('cache_name')}\"`，{sw_start.get('bytes')} B，sha256 `{sw_start.get('sha256')}`")
        if report.get("old_sw_snapshot") and report.get("server_sw_at_start"):
            server_start = report["server_sw_at_start"]
            lines.append(
                f"- 开始时会话服务器实际下发：`CACHE = \"{server_start.get('cache_name')}\"`，sha256 `{server_start.get('sha256')}`"
                "（浏览器经路由拿到旧快照，未直接使用它）"
            )
        if sw_after:
            after_label = "解除路由后 update() 拉取到的新脚本" if report.get("old_sw_snapshot") else "变更后"
            lines.append(f"- {after_label}：`CACHE = \"{sw_after.get('cache_name')}\"`，{sw_after.get('bytes')} B，sha256 `{sw_after.get('sha256')}`")
        lines.append(f"- `Cache-Control`：`{sw_start.get('cache_control')}`（no-cache 使浏览器每次导航/更新检查都能拿到新脚本）")
        lines.append("")
    before = report.get("before") or {}
    lines.append("## 观测快照")
    lines.append("")
    rows = [
        ["升级前 caches", f"`{before.get('cacheNames')}`"],
        ["升级前 active state", str(before.get("activeState"))],
        ["升级前 controller", f"`{before.get('controller')}`"],
        ["升级后 caches（update 后）", f"`{(report.get('after_update') or {}).get('cacheNames')}`"],
        ["升级后 controllerchange 事件", str((report.get("after_update") or {}).get("controllerChangeEvents"))],
        ["update → 激活耗时 (s)", str(report.get("update_to_activation_s", "—"))],
        ["服务器切换等待 (s)", str(report.get("waited_for_new_sw_s", "—"))],
        ["reload 后 caches", f"`{(report.get('after_reload') or {}).get('cacheNames')}`"],
        ["reload 后页面标题", str((report.get("after_reload") or {}).get("title"))],
        ["reload 事件", str((report.get("reload") or (report.get("after_reload") or {}).get("reload")) or "—")],
    ]
    if report.get("seeded_cleanup"):
        seeded = report["seeded_cleanup"]
        rows.insert(3, ["手动构造旧 cache 后 / reload 前 caches", f"`{seeded.get('seeded', {}).get('names')}`"])
        rows.insert(4, ["unregister 结果", str(seeded.get("seeded", {}).get("unregistered"))])
    lines += ["| 项目 | 观测值 |", "| --- | --- |"] + [f"| {a} | {b} |" for a, b in rows]
    lines.append("")
    entries = report.get("new_cache_entries") or ((report.get("after_reload") or {}).get("cachesDetail") or [{}])[0].get("entries")
    if entries:
        lines.append(f"新缓存条目（{len(entries)} 项）：" + "、".join(f"`{item}`" for item in entries))
        lines.append("")
    cached = report.get("cached_vs_network") or {}
    if cached:
        lines.append("## 缓存内容 vs 网络最新内容")
        lines.append("")
        lines.append("| 资源 | 缓存大小 (B) | 网络大小 (B) | 内容一致 | 缓存 sha256（前 16 位） |")
        lines.append("| --- | --- | --- | --- | --- |")
        for path, item in cached.items():
            cached_info = item.get("cached") or {}
            network_info = item.get("network") or {}
            lines.append(
                f"| `{path}` | {cached_info.get('length', '—')} | {network_info.get('length', '—')} | "
                f"{'✅' if item.get('match') else '❌'} | `{str(cached_info.get('sha256', ''))[:16]}` |"
            )
        lines.append("")
        lines.append("> 网络侧为脚本用 `Cache-Control: no-cache` 直接向服务器取回的当前字节；缓存侧为页面 `caches.match()` 读出的内容。")
        lines.append("")
    offline = report.get("offline_reload") or {}
    if offline.get("attempted"):
        lines.append("## 离线回退（导航 network-first → 缓存兜底）")
        lines.append("")
        lines.append(
            f"- `context.set_offline(True)` 后 `page.reload()`：reload_ok={offline.get('reload_ok')}，"
            f"标题=`{offline.get('title', '—')}`，controller=`{offline.get('controller', '—')}`。"
        )
        if offline.get("error"):
            lines.append(f"- 错误：`{offline['error']}`")
        lines.append("- 说明：离线时后端 `/v1` API 不可用，页面可能显示离线/请求失败提示或 console error，这是预期行为；检查点是页面外壳能从缓存加载。")
        lines.append("")
    if report.get("error"):
        lines.append(f"## 错误\n\n`{report['error']}`\n")
    if report.get("console_errors") or report.get("page_errors"):
        lines.append("## 页面错误记录")
        lines.append("")
        lines.append(f"- pageerror：{len(report.get('page_errors') or [])} 条；console.error：{len(report.get('console_errors') or [])} 条（离线回退阶段 API 失败属预期）。")
        for item in (report.get("page_errors") or [])[:5]:
            lines.append(f"  - `{item}`")
        for item in (report.get("console_errors") or [])[:5]:
            lines.append(f"  - `{item}`")
        lines.append("")
    lines.append("## 复现")
    lines.append("")
    lines.append("```powershell")
    snapshot_flag = " --old-sw-snapshot docs/performance/sw_v8_snapshot.js" if mode == "live-upgrade" else ""
    lines.append(
        f"python docs/performance/verify_sw_upgrade.py --mode {mode} --base-url {report.get('base_url')}"
        f"{snapshot_flag} --out {args_out_placeholder(mode)}"
    )
    lines.append("```")
    lines.append("")
    lines.append("- `live-upgrade` 推荐配合 `--old-sw-snapshot docs/performance/sw_v8_snapshot.js`：用 Playwright 路由把存档的 v8 脚本提供给浏览器，解除拦截后 `registration.update()` 从当前服务器拉取 v9，可随时重复；不传该参数时脚本会等待当前服务器从旧 `CACHE` 切换为新 `CACHE`（`--wait-seconds`）。")
    lines.append("- `seeded` 可在任意已下发 v9 的环境重复运行，用于回归 `activate` 清理逻辑。")
    lines.append("")
    return "\n".join(lines) + "\n"


def args_out_placeholder(mode: str) -> str:
    return "docs/performance/pwa_upgrade_live_v8_to_v9.json" if mode == "live-upgrade" else "docs/performance/pwa_upgrade_seeded_v9.json"


if __name__ == "__main__":
    raise SystemExit(run(parse_args()))
