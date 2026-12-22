# Residential Design v0.3.0 性能基准：首屏、资源体积与 WebGL 帧时间

- 运行标签：v0.3.0 / `baseline_v0.3.0`　生成时间：2026-12-22T08:11:30+08:00　目标：`http://127.0.0.1:8001`
- 生成方式：`scripts/perf_benchmark.py` 自动采集并渲染（数值为实测，未手工修饰）
> **口径提示**：本基准运行在 **headless Chromium + SwiftShader（CPU 软件光栅化）** 下，帧率数字只用于同环境回归对比，**不代表真实 GPU 上的性能结论**。

## 1. 结论摘要

- **首页 `/`**：FCP 196.0 ms，DOMContentLoaded 251.4 ms，Load 251.8 ms；文档 transferSize 32,384 B（31.6 KiB）；资源 24 个，transfer 合计 2,556,421 B（2.44 MiB）（静态 1,457,831 B（1.39 MiB），API 1,098,590 B（1.05 MiB））。
- **插件页 `/plugins`**：FCP 120.0 ms，DOMContentLoaded 10.5 ms，Load 25.2 ms；文档 transferSize 72,528 B（70.8 KiB）；资源 3 个，transfer 合计 4,720 B（4.6 KiB）（静态 0 B，API 4,720 B（4.6 KiB））。
- **首页静态资源构成**：JS 1,359,655 B（1.30 MiB）、CSS 98,176 B（95.9 KiB）、图片 0 B、3D 模型 0 B、字体 0 B、数据 0 B。
- **WebGL 工作台**：Objects 460 / Tris 137,230；120 帧平均帧间隔 **316.79 ms（≈3.16 FPS）**，P95 **634.13 ms**，P99 650.0 ms，最大 650 ms；渲染器 `ANGLE (Google, Vulkan 1.3.0 (SwiftShader Device (Subzero) (0x0000C0DE)), SwiftShader driver)`（软件渲染：是）。
- **对照**：about:blank 的 rAF 平均 16.67 ms（≈60.0 FPS），说明 headless 本身可跑满 ~60Hz，首页慢帧来自页面渲染负载。
- **运行期错误**：首页 page error 0 / console error 0 / 失败请求 0；插件页 page error 0 / console error 0 / 失败请求 0。
- **Service Worker**：运行期间服务器下发 `CACHE = "rd-shell-v8"`（sha256 `bdbd0488970e…`，2202 B，SHELL 10 项）；首页页面内 `caches.keys()` = `['rd-shell-v8']`。

## 2. 测试环境

| 项目 | 值 |
| --- | --- |
| 运行标签 / 版本 | baseline_v0.3.0 / v0.3.0 |
| 生成时间（本地） | 2026-12-22T08:11:30+08:00 |
| 生成时间（UTC） | 2026-12-22T00:11:30+00:00 |
| 目标地址 | `http://127.0.0.1:8001` |
| 浏览器 | Chromium 151.0.7922.34（headless=True） |
| Playwright | 1.62.0 |
| Python | 3.11.7 |
| 操作系统 / 架构 | Windows-10-10.0.26200-SP0 / AMD64 |
| CPU | 逻辑核 32；AMD64 Family 25 Model 97 Stepping 2, AuthenticAMD |
| 视口 / DPR | 1440×900 / 1 |
| 渲染器（WebGL） | `ANGLE (Google, Vulkan 1.3.0 (SwiftShader Device (Subzero) (0x0000C0DE)), SwiftShader driver)` |
| 渲染器供应商 | `Google Inc. (Google)` |
| 是否软件渲染 | 是（SwiftShader/ANGLE，CPU 光栅化） |
| Chromium 启动参数 | `--use-gl=angle --use-angle=swiftshader --enable-unsafe-swiftshader --ignore-gpu-blocklist` |
| rAF 采样 | 预热 8 帧（不计入统计）后采样 120 个帧间隔；场景就绪后额外静置 1500 ms |
| about:blank rAF 对照 | 平均 16.67 ms，P95 16.7 ms，≈60.0 FPS |
| 总耗时 | 58.3 s |

## 3. 首屏导航与资源体积

### 3.1 首页 `/`

| 指标 | 基线 | 当前（v0.3.0 / `baseline_v0.3.0`） | 变化（当前 − 基线） |
| --- | --- | --- | --- |
| HTTP 状态 | — | 200 | — |
| DOMContentLoaded (ms) | — | 251.4 | — |
| Load (ms) | — | 251.8 | — |
| FCP (ms) | — | 196.0 | — |
| LCP (ms) | — | 4,524.0 | — |
| CLS | — | 0.1651 | — |
| 导航文档 transferSize (B) | — | 32,384 B（31.6 KiB） | — |
| 导航文档 encodedBodySize (B) | — | 32,084 B（31.3 KiB） | — |
| 资源请求数 | — | 24 | — |
| 资源 transferSize 合计 (B) | — | 2,556,421 B（2.44 MiB） | — |
| 资源 encodedBodySize 合计 (B) | — | 2,549,221 B（2.43 MiB） | — |
| 静态资源请求数 | — | 7 | — |
| 静态资源 transferSize (B) | — | 1,457,831 B（1.39 MiB） | — |
| 静态资源 encodedBodySize (B) | — | 1,455,731 B（1.39 MiB） | — |
| API 响应请求数 | — | 17 | — |
| API 响应 transferSize (B) | — | 1,098,590 B（1.05 MiB） | — |
| 其中 JS（transfer，静态） | — | 1,359,655 B（1.30 MiB） | — |
| 其中 CSS（transfer，静态） | — | 98,176 B（95.9 KiB） | — |
| 其中图片（transfer，静态） | — | 0 B | — |
| 其中 3D 模型（transfer，静态） | — | 0 B | — |
| 其中字体（transfer，静态） | — | 0 B | — |
| 其中数据文件（transfer，静态） | — | 0 B | — |
| 其中其他静态资源（transfer） | — | 0 B | — |

> 字节口径：`transferSize` 含响应头，`encodedBodySize` 为传输体大小（未压缩时即明文大小）。API 响应指 `/v1/`、`/health`、`/docs`、`/openapi`、`/downloads/` 路径，其余计入静态资源；`/v1/.../renders/*.png` 这类由 API 返回的效果图归入 API。每次页面采集均使用全新浏览器上下文，首屏资源不受旧缓存影响（Service Worker 在加载过程中注册，可能已接管部分后续请求）。

**资源分类明细（当前）**

| 类别 | 请求数 | transferSize (B) | encodedBodySize (B) | decodedBodySize (B) | 占 encoded 合计 |
| --- | --- | --- | --- | --- | --- |
| JS 脚本 | 6 | 1,359,655 | 1,357,855 | 1,357,855 | 53.3% |
| API 响应（/v1 等，不经 SW 缓存） | 17 | 1,098,590 | 1,093,490 | 1,093,490 | 42.9% |
| CSS 样式 | 1 | 98,176 | 97,876 | 97,876 | 3.8% |

**最大资源 Top 12（当前，按 encodedBodySize 降序）**

| # | 资源路径 | 类别 | initiatorType | transferSize (B) | encodedBodySize (B) | duration (ms) |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | `/v1/projects/prj_9f752736e5e24a74ac7bf25…-solid-slab-dca-camera_human_2.png` | API 响应（/v1 等，不经 SW 缓存） | img | 1,013,389 | 1,013,089 | 137.2 |
| 2 | `/assets/vendor/three.core.min.js` | JS 脚本 | script | 380,674 | 380,374 | 3.5 |
| 3 | `/assets/vendor/lucide.min.js` | JS 脚本 | script | 358,096 | 357,796 | 11.3 |
| 4 | `/assets/vendor/three.module.js` | JS 脚本 | script | 339,136 | 338,836 | 5.5 |
| 5 | `/assets/app.js` | JS 脚本 | script | 124,385 | 124,085 | 9.5 |
| 6 | `/assets/workbench.js` | JS 脚本 | script | 118,361 | 118,061 | 3.3 |
| 7 | `/assets/styles.css` | CSS 样式 | link | 98,176 | 97,876 | 8.7 |
| 8 | `/v1/projects/prj_9f752736e5e24a74ac7bf25fb2e179e7/preview` | API 响应（/v1 等，不经 SW 缓存） | fetch | 39,779 | 39,479 | 144.4 |
| 9 | `/assets/vendor/OrbitControls.js` | JS 脚本 | script | 39,003 | 38,703 | 3.4 |
| 10 | `/v1/catalog/assets` | API 响应（/v1 等，不经 SW 缓存） | fetch | 10,717 | 10,417 | 266.3 |
| 11 | `/v1/cases` | API 响应（/v1 等，不经 SW 缓存） | fetch | 9,770 | 9,470 | 2.2 |
| 12 | `/v1/projects/prj_9f752736e5e24a74ac7bf25fb2e179e7/memory` | API 响应（/v1 等，不经 SW 缓存） | fetch | 6,671 | 6,371 | 8.3 |

### 3.2 插件页 `/plugins`

| 指标 | 基线 | 当前（v0.3.0 / `baseline_v0.3.0`） | 变化（当前 − 基线） |
| --- | --- | --- | --- |
| HTTP 状态 | — | 200 | — |
| DOMContentLoaded (ms) | — | 10.5 | — |
| Load (ms) | — | 25.2 | — |
| FCP (ms) | — | 120.0 | — |
| LCP (ms) | — | 136.0 | — |
| CLS | — | 0.0156 | — |
| 导航文档 transferSize (B) | — | 72,528 B（70.8 KiB） | — |
| 导航文档 encodedBodySize (B) | — | 72,228 B（70.5 KiB） | — |
| 资源请求数 | — | 3 | — |
| 资源 transferSize 合计 (B) | — | 4,720 B（4.6 KiB） | — |
| 资源 encodedBodySize 合计 (B) | — | 3,820 B（3.7 KiB） | — |
| 静态资源请求数 | — | 0 | — |
| 静态资源 transferSize (B) | — | 0 B | — |
| 静态资源 encodedBodySize (B) | — | 0 B | — |
| API 响应请求数 | — | 3 | — |
| API 响应 transferSize (B) | — | 4,720 B（4.6 KiB） | — |
| 其中 JS（transfer，静态） | — | 0 B | — |
| 其中 CSS（transfer，静态） | — | 0 B | — |
| 其中图片（transfer，静态） | — | 0 B | — |
| 其中 3D 模型（transfer，静态） | — | 0 B | — |
| 其中字体（transfer，静态） | — | 0 B | — |
| 其中数据文件（transfer，静态） | — | 0 B | — |
| 其中其他静态资源（transfer） | — | 0 B | — |

> 字节口径：`transferSize` 含响应头，`encodedBodySize` 为传输体大小（未压缩时即明文大小）。API 响应指 `/v1/`、`/health`、`/docs`、`/openapi`、`/downloads/` 路径，其余计入静态资源；`/v1/.../renders/*.png` 这类由 API 返回的效果图归入 API。每次页面采集均使用全新浏览器上下文，首屏资源不受旧缓存影响（Service Worker 在加载过程中注册，可能已接管部分后续请求）。

**资源分类明细（当前）**

| 类别 | 请求数 | transferSize (B) | encodedBodySize (B) | decodedBodySize (B) | 占 encoded 合计 |
| --- | --- | --- | --- | --- | --- |
| API 响应（/v1 等，不经 SW 缓存） | 3 | 4,720 | 3,820 | 3,820 | 100.0% |

**最大资源 Top 12（当前，按 encodedBodySize 降序）**

| # | 资源路径 | 类别 | initiatorType | transferSize (B) | encodedBodySize (B) | duration (ms) |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | `/v1/plugins` | API 响应（/v1 等，不经 SW 缓存） | fetch | 3,563 | 3,263 | 26.9 |
| 2 | `/v1/system/update?current=0.4.0&platform=web` | API 响应（/v1 等，不经 SW 缓存） | fetch | 615 | 315 | 4.2 |
| 3 | `/v1/licenses/summary` | API 响应（/v1 等，不经 SW 缓存） | fetch | 542 | 242 | 2.6 |

## 4. WebGL 工作台场景与帧时间

- 工作区切换：`成功`（定位方式 `role=tab[name=Blender 工作台]`，不使用固定坐标）；`#blender-empty` 隐藏：是。
- 场景就绪：是（`dom-ready+stats-stable`）；`#blender-status`：`场景就绪 · 门窗校核 7/7 · 2900 mm 层高`；`#scene-stats`：`Objects 460 · Tris 137,230`。
- Canvas 绘制缓冲：474×657 px（CSS 474×657）；WebGL 上下文 1 个；页面可见性 `visible`。
- 首帧/预热：预热 8 帧平均 247.9 ms、最大 333.4 ms（仅作参考，不计入下方 120 帧统计）；采样实际耗时 40389.2 ms，超时=False。

| 指标 | 当前 | 基线 |
| --- | --- | --- |
| 采样帧间隔数 | 120 | — |
| 平均帧间隔 mean (ms) | 316.79 | — |
| 中位数 median (ms) | 316.7 | — |
| P95 (ms) | 634.13 | — |
| P99 (ms) | 650.0 | — |
| 最小 / 最大 (ms) | 16.6 / 650 | — |
| 标准差 stdev (ms) | 135.5 | — |
| 估算 FPS（1000 / mean） | 3.16 | — |
| 估算 FPS（1000 / P95） | 1.58 | — |
| 长帧 > 33.4 ms（<30 FPS） | 111 / 120 | — |
| 长帧 > 100 ms（严重卡顿） | 108 / 120 | — |
| Objects | 460 | — |
| Tris | 137,230 | — |
| 渲染器 | `ANGLE (Google, Vulkan 1.3.0 (SwiftShader Device (Subzero) (0x0000C0DE)), SwiftShader driver)` | — |

> 采样方法：`page.evaluate` 内用 `requestAnimationFrame` 连续记录时间戳，相邻差值即帧间隔；预热若干帧后统计 120 个间隔的均值、分位数与长帧占比。rAF 回调与页面自身渲染循环同处主线程，间隔包含脚本执行、WebGL 命令提交与合成等待，是“用户可见帧节奏”的近似，而不是 GPU 纯渲染耗时。

<details><summary>原始 120 帧间隔（ms，按采样顺序）</summary>

```text
316.8, 333.3, 333.2, 16.7, 300.0, 316.7, 316.6, 283.3, 366.7, 316.7, 300.0, 316.6, 333.3, 283.4, 49.9, 316.7, 333.3, 316.7, 316.6, 333.3, 300.0, 16.7, 300.0, 333.3, 650.0, 33.3, 316.6, 316.7, 316.7, 333.3, 316.7, 333.3, 316.6, 16.7, 649.9, 316.7, 316.6, 333.4, 350.0, 300.0, 316.6, 650.0, 316.7, 316.6, 650.0, 333.3, 283.4, 49.9, 633.3, 316.7, 333.3, 316.6, 316.8, 333.2, 316.7, 316.6, 333.3, 316.7, 616.6, 50.1, 316.6, 316.6, 316.7, 333.4, 316.6, 316.6, 333.4, 350.0, 333.2, 316.7, 316.7, 650.0, 283.3, 33.3, 333.3, 650.0, 333.4, 333.3, 333.3, 316.6, 316.7, 333.3, 316.6, 316.7, 16.7, 299.9, 633.3, 16.7, 333.3, 316.7, 333.3, 333.4, 349.9, 333.4, 333.2, 300.1, 583.2, 16.8, 266.6, 300.0, 300.0, 16.6, 566.6, 300.1, 283.2, 300.0, 283.3, 283.4, 283.3, 283.3, 283.4, 283.3, 283.4, 583.2, 283.3, 283.3, 300.1, 283.2, 283.4, 283.4
```
</details>

## 5. 瓶颈分析

- **静态资源体积集中在少数库文件**：首页静态资源 encodedBodySize 合计 1,455,731 B（1.39 MiB），前四大为 `/assets/vendor/three.core.min.js` 371.5 KiB（26.1%）、`/assets/vendor/lucide.min.js` 349.4 KiB（24.6%）、`/assets/vendor/three.module.js` 330.9 KiB（23.3%）、`/assets/app.js` 121.2 KiB（8.5%）。
- **JS 占静态资源大头**：JS encodedBodySize 1,357,855 B（1.29 MiB），占静态资源的 93.3%。
- **静态资源未启用传输压缩**：7/7 个静态响应没有 `Content-Encoding`，涉及 1,455,731 B（1.39 MiB） 明文体积；响应头也未见 `Cache-Control`（见下方资源明细/响应头采集）。
- **API 响应是运行时主要流量**：首页共 17 个 `/v1` 请求，encodedBodySize 合计 1,093,490 B（1.04 MiB）；最大单条 `/v1/projects/prj_9f752736e5e24a74ac7bf25fb2e179e7/blender/renders/v1/render-sunny-standard-solid-slab-dca-camera_human_2.png` 为 1,013,089 B（989.3 KiB）（img）。这些请求按设计不进入 Service Worker 缓存。
- **WebGL 软件渲染是帧率主瓶颈**：Blender 工作台 Objects 460 / Tris 137,230，120 个 rAF 帧间隔平均 316.79 ms（≈3.16 FPS），P95 634.13 ms（≈1.58 FPS），最大 650 ms，P95/均值 = 2.00；超过 100 ms 的长帧 108/120 个。
- **headless 并非节流源**：同一浏览器 about:blank 对照的 rAF 平均帧间隔 16.67 ms（≈60.0 FPS），说明首页的慢帧来自页面自身（SwiftShader 软件光栅化 + 场景绘制/阴影），而不是 headless 把 rAF 限制在低帧率。
- **渲染器为软件实现**：`ANGLE (Google, Vulkan 1.3.0 (SwiftShader Device (Subzero) (0x0000C0DE)), SwiftShader driver)`。SwiftShader 在 CPU 上执行光栅化，该 FPS 只能用于同一环境下的回归对比，**不能外推为真实 GPU 上的用户体验帧率**。

## 6. 优化建议

1. **P0 · WebGL 按需渲染与降载**：当前软件渲染下估算 3.16 FPS（P95 634.13 ms）。建议：① 仅在相机变化（OrbitControls `change`）/场景变更/窗口尺寸变化时重绘，静止时停掉常驻 rAF；② CAD 工作台激活或页面 `visibilitychange` 为 hidden 时暂停 Blender 渲染循环；③ 降低阴影开销（缩小 shadow map 分辨率或静止时关闭阴影）、`antialias`/`preserveDrawingBuffer` 按需开启；④ 自适应 pixelRatio 上限（如 ≤1.5）并在帧时间超预算时自动降级；⑤ 合并重复几何、使用 InstancedMesh 降低 draw call。真实 GPU 上仍需复测后再定最终阈值。
2. **P0 · 启用传输压缩与静态缓存头**：基准中静态响应无 `Content-Encoding`、无 `Cache-Control`。建议在 FastAPI/反向代理层启用 gzip/brotli（JS/CSS/HTML/JSON/SVG 收益最大），并为 `/assets/*` 设置长缓存 + ETag（带内容哈希或版本查询参数时可 `immutable`）；`/sw.js` 保持 `no-cache` 以便及时更新。
3. **P1 · 削减首屏 JS 体积**：最大静态资源为 `/assets/vendor/three.core.min.js`（371.5 KiB）、`/assets/vendor/lucide.min.js`（349.4 KiB）、`/assets/vendor/three.module.js`（330.9 KiB）。建议：① `workbench.js` 及其 three.js 依赖改为切到 Blender 工作台时再动态 `import()`，首屏只加载 CAD/对话所需代码；② 图标库按需引入或内联实际用到的 SVG，避免整包 `lucide.min.js`；③ 检查 three 的 module/core 双份产物是否必须同时下发，生产使用压缩构建并预压缩（`.br`/`.gz`）。
4. **P1 · 3D 模型资产（预留）**：当前首页未观察到静态模型文件请求。接入真实 GLTF 资产后，建议使用 Draco/meshopt 几何压缩与 KTX2 纹理、按需懒加载、程序化回退，并把模型字节纳入本基准的 `3D 模型` 分类持续跟踪；GLB/贴图不要放进 Service Worker 预缓存清单，改为运行时缓存。
5. **P1 · 收敛 API 响应与效果图体积**：最大 API 响应 `/v1/projects/prj_9f752736e5e24a74ac7bf25fb2e179e7/blender/renders/v1/render-sunny-standard-solid-slab-dca-camera_human_2.png` 为 1,013,089 B（989.3 KiB）。建议效果图按图库可见性懒加载，提供缩略图/WebP/AVIF 多尺寸版本，列表接口只返回元数据；首屏并行的 `/v1` 请求可合并或延后非关键项（catalog、workflow、quality、variants 等），减少主线程解析与排队。
6. **P1 · PWA 缓存与更新策略（v0.4.0 已落地）**：`rd-shell-v9` 预缓存核心页面、样式、应用脚本、图标与本地 vendor 库；导航请求 network-first 并在失败时回退缓存；静态资源 stale-while-revalidate（先回缓存、后台拉新并写回）；install 时 `skipWaiting`，activate 清理旧版本 cache 后 `clients.claim`；支持 `postMessage({type:'SKIP_WAITING'})` 手动触发接管。注意：大体积模型/贴图不要放进 SHELL 预缓存；`/v1`、`/health`、`/downloads`、`/docs`、`/openapi` 永不缓存。
7. **P2 · 建立性能预算与真实 GPU 复测**：把 `docs/performance/perf_v0.4.0.json` 作为回归基线，在 CI 或发布前重复运行本脚本对比 DCL/FCP、静态字节、模型字节与 P95 帧间隔；另在带真实 GPU 的桌面 Chromium 上跑一轮（去掉 `--use-angle=swiftshader`），给出用户侧帧率结论。

## 7. 复现方法与口径

```powershell
# 依赖：playwright 1.62 + Chromium（本机 .venv 未装 Playwright，以下用已装它的 Anaconda Python）
python scripts/perf_benchmark.py --base-url http://127.0.0.1:8001 `
  --label baseline_v0.3.0 --version v0.3.0 `
  --out docs/performance/baseline_v0.3.0.json --markdown docs/performance/baseline_v0.3.0.md

python scripts/perf_benchmark.py --base-url http://127.0.0.1:8001 `
  --label baseline_v0.3.0 --version v0.3.0 `
  --baseline docs/performance/baseline_v0.3.0.json `
  --out docs/performance/baseline_v0.3.0.json --markdown docs/performance/baseline_v0.3.0.md
```

- 脚本默认值：`--frames 120`、`--warmup-frames 8`、视口 1440×900、DPR 1、`--settle-ms 1500`。
- 每个页面使用独立浏览器上下文；首页采集顺序：`goto(load)` → 等 `#blender-empty` 隐藏 → 点击“Blender 工作台” → 等场景就绪且 `#scene-stats` 稳定 → 静置 → rAF 采样 → 快照导航/资源/错误。
- 若其他 Python 解释器运行：先 `pip install playwright==1.62.0` 并 `playwright install chromium`，或直接使用已安装 Playwright 的解释器；`.venv\Scripts\python.exe` 仅运行 ruff/pytest。

## 8. 结论边界与限制

1. **SwiftShader 软件渲染 ≠ 真实 GPU**：本环境 WebGL 由 CPU 软件光栅化，FPS 与帧间隔只用于同环境回归对比，不能作为真实显卡上的性能结论；需要用户侧帧率时请在带硬件 GPU 的桌面 Chromium 上复测。
2. **单次运行**：每页仅采集一次（无多轮置信区间），毫秒级指标会随机器负载波动；字节数、对象数、三角形数为确定性指标。
3. **环回网络**：目标为 `127.0.0.1` 本机服务，网络传输耗时不能代表公网/局域网；本基准关注字节体积与主线程/渲染耗时。
4. **首屏为新上下文首次加载**：Service Worker 在加载过程中注册，首次导航与多数资源未经 SW 缓存，故首屏数字偏“冷启动”；重复访问命中缓存后的表现未在本表单独统计。
5. **rAF 口径**：帧间隔包含主线程脚本、渲染提交与合成节奏；headless 的合成器与有头浏览器可能存在差异。about:blank 对照仅说明当前浏览器实例的空载 rAF 上限。
6. **采集时并发改动**：v0.4.0 的 UX/GLTF/后端由其他成员并行合入，当前版本数字反映采集时刻的磁盘资源与旗舰项目状态；基线为 v0.3.0 运行服务在改动合入前采集。

