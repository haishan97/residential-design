# PWA 旧缓存升级验证（Service Worker）

- 生成时间：2026-12-22T08:24:41+08:00（UTC 2026-12-22T00:24:41+00:00）
- 目标：`http://127.0.0.1:8001`　浏览器：Chromium 151.0.7922.34（headless，Playwright 驱动）
- 模式：`live-upgrade`　旧缓存：`rd-shell-v8`　新缓存：`rd-shell-v9`
- 总结论：**通过**

## 场景说明

真实浏览器旧→新升级（可重复运行）：脚本通过 Playwright `context.route("**/sw.js")` 把存档的旧版 v8 脚本（`docs/performance/sw_v8_snapshot.js`，与升级前 8001 实际下发的 v8 字节一致，sha256 见下）提供给全新 context；等浏览器真正安装并激活 v8 worker、写入 `rd-shell-v8` 后，解除路由拦截，在旧页面内调用 `registration.update()` 让浏览器从 8001 拉取当前 v9 脚本，观察新 worker 安装、`skipWaiting()`、激活、清理旧 cache、`clients.claim()` 触发 `controllerchange`，最后 reload 并校验缓存资源内容与离线回退。这验证的是真实浏览器的 Service Worker 字节差异更新与缓存迁移；旧脚本由路由提供而非由当前服务器下发。

## 检查项

| 检查项 | 结果 |
| --- | --- |
| `initial_sw_ready` | ✅ 通过 |
| `initial_page_controlled` | ✅ 通过 |
| `old_cache_installed_and_active` | ✅ 通过 |
| `server_switched_to_new_cache` | ✅ 通过 |
| `old_worker_served_from_snapshot_route` | ✅ 通过 |
| `old_cache_deleted` | ✅ 通过 |
| `new_cache_present` | ✅ 通过 |
| `new_worker_activated` | ✅ 通过 |
| `controllerchange_fired` | ✅ 通过 |
| `upgrade_settled` | ✅ 通过 |
| `new_cache_contains_shell` | ✅ 通过 |
| `reloaded_page_controlled` | ✅ 通过 |
| `caches_after_reload_only_new` | ✅ 通过 |
| `page_title_ok` | ✅ 通过 |
| `cached_assets_match_network` | ✅ 通过 |
| `offline_reload_ok` | ✅ 通过 |

## 升级涉及的 sw.js

- 升级前浏览器加载的旧脚本（存档快照）：`CACHE = "rd-shell-v8"`，2202 B，sha256 `bdbd0488970e1a5c7951cdf029171c02878d7939ef7cf34313651d984af1eb19`
- 开始时会话服务器实际下发：`CACHE = "rd-shell-v9"`，sha256 `839adb9272bd972dc95cc5bb6b5b3727e5bc64cf35b83201bc19437bec182297`（浏览器经路由拿到旧快照，未直接使用它）
- 解除路由后 update() 拉取到的新脚本：`CACHE = "rd-shell-v9"`，4837 B，sha256 `839adb9272bd972dc95cc5bb6b5b3727e5bc64cf35b83201bc19437bec182297`
- `Cache-Control`：`no-cache`（no-cache 使浏览器每次导航/更新检查都能拿到新脚本）

## 观测快照

| 项目 | 观测值 |
| --- | --- |
| 升级前 caches | `['rd-shell-v8']` |
| 升级前 active state | activated |
| 升级前 controller | `http://127.0.0.1:8001/sw.js` |
| 升级后 caches（update 后） | `['rd-shell-v9']` |
| 升级后 controllerchange 事件 | [{'type': 'controllerchange', 'at': 2801.2000000476837}] |
| update → 激活耗时 (s) | 3.17 |
| 服务器切换等待 (s) | 0.4 |
| reload 后 caches | `['rd-shell-v9']` |
| reload 后页面标题 | 住宅设计工作台 |
| reload 事件 | {'domcontentloaded_ok': True, 'load_ok': True} |

新缓存条目（17 项）：`/`、`/assets/app.js`、`/assets/icons/apple-touch-icon.png`、`/assets/icons/icon-192.png`、`/assets/icons/icon-512.png`、`/assets/icons/icon-maskable-512.png`、`/assets/icons/icon.svg`、`/assets/manifest.webmanifest`、`/assets/styles.css`、`/assets/vendor/BufferGeometryUtils.js`、`/assets/vendor/GLTFLoader.js`、`/assets/vendor/OrbitControls.js`、`/assets/vendor/lucide.min.js`、`/assets/vendor/three.core.min.js`、`/assets/vendor/three.module.js`、`/assets/workbench.js`、`/plugins`

## 缓存内容 vs 网络最新内容

| 资源 | 缓存大小 (B) | 网络大小 (B) | 内容一致 | 缓存 sha256（前 16 位） |
| --- | --- | --- | --- | --- |
| `/` | 32084 | 32084 | ✅ | `02a022c878cea863` |
| `/plugins` | 72228 | 72228 | ✅ | `9e5f32214593f6da` |
| `/assets/app.js` | 124133 | 124133 | ✅ | `fa5a6d8e789570f6` |
| `/assets/workbench.js` | 142707 | 142707 | ✅ | `b66461c48a7993e8` |
| `/assets/styles.css` | 97876 | 97876 | ✅ | `365330ed00c5a8c6` |

> 网络侧为脚本用 `Cache-Control: no-cache` 直接向服务器取回的当前字节；缓存侧为页面 `caches.match()` 读出的内容。

## 离线回退（导航 network-first → 缓存兜底）

- `context.set_offline(True)` 后 `page.reload()`：reload_ok=True，标题=`住宅设计工作台`，controller=`http://127.0.0.1:8001/sw.js`。
- 说明：离线时后端 `/v1` API 不可用，页面可能显示离线/请求失败提示或 console error，这是预期行为；检查点是页面外壳能从缓存加载。

## 页面错误记录

- pageerror：0 条；console.error：2 条（离线回退阶段 API 失败属预期）。
  - `Failed to load resource: net::ERR_INTERNET_DISCONNECTED`
  - `Failed to load resource: net::ERR_INTERNET_DISCONNECTED`

## 复现

```powershell
python docs/performance/verify_sw_upgrade.py --mode live-upgrade --base-url http://127.0.0.1:8001 --old-sw-snapshot docs/performance/sw_v8_snapshot.js --out docs/performance/pwa_upgrade_live_v8_to_v9.json
```

- `live-upgrade` 推荐配合 `--old-sw-snapshot docs/performance/sw_v8_snapshot.js`：用 Playwright 路由把存档的 v8 脚本提供给浏览器，解除拦截后 `registration.update()` 从当前服务器拉取 v9，可随时重复；不传该参数时脚本会等待当前服务器从旧 `CACHE` 切换为新 `CACHE`（`--wait-seconds`）。
- `seeded` 可在任意已下发 v9 的环境重复运行，用于回归 `activate` 清理逻辑。

