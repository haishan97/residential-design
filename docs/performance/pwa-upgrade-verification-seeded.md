# PWA 旧缓存升级验证（Service Worker）

- 生成时间：2026-12-22T08:25:02+08:00（UTC 2026-12-22T00:25:02+00:00）
- 目标：`http://127.0.0.1:8001`　浏览器：Chromium 151.0.7922.34（headless，Playwright 驱动）
- 模式：`seeded`　旧缓存：`rd-shell-v8`　新缓存：`rd-shell-v9`
- 总结论：**通过**

## 场景说明

最终产物复验（seeded 模式）：服务器已直接下发 v9。脚本在全新 context 中让 v9 安装激活后，手动写入一个带陈旧内容的 `rd-shell-v8` cache，再 `registration.unregister()` 并 reload，让页面重新注册当前下发的 v9 worker，验证其 `activate` 会删除手动构造的旧 cache。该模式不构成真实的 v8→v9 worker 字节差异升级，真实升级见 live-upgrade 报告。

## 检查项

| 检查项 | 结果 |
| --- | --- |
| `initial_sw_ready` | ✅ 通过 |
| `initial_page_controlled` | ✅ 通过 |
| `new_worker_initially_active` | ✅ 通过 |
| `old_cache_seeded_before_reload` | ✅ 通过 |
| `old_cache_deleted` | ✅ 通过 |
| `new_cache_present` | ✅ 通过 |
| `new_worker_reactivated_and_claimed` | ✅ 通过 |
| `caches_after_reload_only_new` | ✅ 通过 |
| `cached_assets_match_network` | ✅ 通过 |
| `offline_reload_ok` | ✅ 通过 |

## 升级涉及的 sw.js

- 开始（服务器下发）：`CACHE = "rd-shell-v9"`，4837 B，sha256 `839adb9272bd972dc95cc5bb6b5b3727e5bc64cf35b83201bc19437bec182297`
- `Cache-Control`：`no-cache`（no-cache 使浏览器每次导航/更新检查都能拿到新脚本）

## 观测快照

| 项目 | 观测值 |
| --- | --- |
| 升级前 caches | `['rd-shell-v9']` |
| 升级前 active state | activated |
| 升级前 controller | `http://127.0.0.1:8001/sw.js` |
| 手动构造旧 cache 后 / reload 前 caches | `['rd-shell-v8', 'rd-shell-v9']` |
| unregister 结果 | True |
| 升级后 caches（update 后） | `None` |
| 升级后 controllerchange 事件 | None |
| update → 激活耗时 (s) | — |
| 服务器切换等待 (s) | — |
| reload 后 caches | `['rd-shell-v9']` |
| reload 后页面标题 | 住宅设计工作台 |
| reload 事件 | — |

新缓存条目（17 项）：`/`、`/assets/app.js`、`/assets/icons/apple-touch-icon.png`、`/assets/icons/icon-192.png`、`/assets/icons/icon-512.png`、`/assets/icons/icon-maskable-512.png`、`/assets/icons/icon.svg`、`/assets/manifest.webmanifest`、`/assets/styles.css`、`/assets/vendor/BufferGeometryUtils.js`、`/assets/vendor/GLTFLoader.js`、`/assets/vendor/OrbitControls.js`、`/assets/vendor/lucide.min.js`、`/assets/vendor/three.core.min.js`、`/assets/vendor/three.module.js`、`/assets/workbench.js`、`/plugins`

## 缓存内容 vs 网络最新内容

| 资源 | 缓存大小 (B) | 网络大小 (B) | 内容一致 | 缓存 sha256（前 16 位） |
| --- | --- | --- | --- | --- |
| `/` | 32084 | 32084 | ✅ | `02a022c878cea863` |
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
python docs/performance/verify_sw_upgrade.py --mode seeded --base-url http://127.0.0.1:8001 --out docs/performance/pwa_upgrade_seeded_v9.json
```

- `live-upgrade` 推荐配合 `--old-sw-snapshot docs/performance/sw_v8_snapshot.js`：用 Playwright 路由把存档的 v8 脚本提供给浏览器，解除拦截后 `registration.update()` 从当前服务器拉取 v9，可随时重复；不传该参数时脚本会等待当前服务器从旧 `CACHE` 切换为新 `CACHE`（`--wait-seconds`）。
- `seeded` 可在任意已下发 v9 的环境重复运行，用于回归 `activate` 清理逻辑。

