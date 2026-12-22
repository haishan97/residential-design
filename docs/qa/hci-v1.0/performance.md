# HCI A7 性能实测记录（前端工作台）

- 日期：2026-12-22
- 环境：Windows，Playwright Chromium headless，`--use-angle=d3d11 --enable-gpu --ignore-gpu-blocklist`
- GPU：`ANGLE (NVIDIA, NVIDIA GeForce GTX 1070 (0x00001B81) Direct3D11 vs_5_0 ps_5_0, D3D11)`
- 视口：1440×900，DPR 1，`service_workers=block`
- 数据：本机运行时示例项目（郑州中原壹号院 319 大平层），WebGL 模型加载 `10/10`、`0 failed`，场景 `300` 个可选对象
- 方法：页面加载并稳定 8 s 后用 `requestAnimationFrame` 计数 5 s；重任务串行，测试期间 CPU 52–54°C；未并行运行 pytest、Blender 或其它浏览器

## 1. 稳态帧率

| 视图 | 采样窗口 | 帧数 | 帧率 | 目标 | 结论 |
| --- | --- | ---: | ---: | --- | --- |
| CAD 工作台（页面加载后前 5 s，含初始化） | 5.0 s | 228 | 45.5 fps | ≥55 fps | 启动预热期，不计稳态 |
| CAD 工作台（稳定后） | 5.0 s | 301 | 60.2 fps | ≥55 fps | 达标 |
| CAD 工作台（稳定后复测） | 5.0 s | 301 | 60.0 fps | ≥55 fps | 达标 |
| Blender 工作台（模型 10/10 加载完成并稳定后） | 5.0 s | 301 | 60.2 fps | ≥50 fps | 达标 |
| Blender 工作台（从 3D 切回 CAD 后） | 5.0 s | 301 | 60.2 fps | ≥55 fps | 达标 |

说明：页面刚加载的前 5 s 包含项目数据拉取、字体/图标初始化、模型请求与首次编译，CAD 帧率会短时降到 45 fps 左右，稳定后恢复到 60 fps。

## 2. 交互拖拽帧率（未签署）

在页面内合成 `PointerEvent` 做 4 s 连续拖拽并同时用 `requestAnimationFrame` 计数，结果随起始位置与相机运动变化较大：

| 拖拽起点 | 采样窗口 | 帧数 | 帧率 | 相机位移 |
| --- | --- | ---: | ---: | ---: |
| 视口左上区域（约 60,60） | 6.18 s | 108 | 17.5 fps | 2.20 |
| 视口中部（约 700,300） | 4.01 s | 180 | 44.9 fps | 5.27 |

- 两项均低于 HCI 规范 A7 的“WebGL 工作台交互 ≥50 fps”。
- 该数据来自 headless Chromium 的合成指针事件，与真实鼠标/触控输入、真实显示器 vsync 存在差异；合成事件在 rAF 回调内派发，可能额外放大主线程开销，因此**不作为真实交互性能的最终结论**，但也**不能据此判定交互帧率达标**。
- 结论：A7 的“同屏模糊层 ≤6、无远程字体/CDN、降级规则”等静态约束已通过；稳态 rAF 帧率达标；**交互拖拽帧率与 Lighthouse 尚未通过验收**，需 QA 在真实显示环境复测。

## 2.1 交互拖拽优化（2026-12-23）

- 优化：`workbench.js` 在画布 `pointerdown` 期间暂停 `renderer.shadowMap.autoUpdate`（阴影只依赖静态灯光与几何，不依赖相机），在 `pointerup` / `pointercancel` / `blur` 时恢复并置 `needsUpdate = true` 刷新一次；`destroy()` 同步移除监听。静止画质不变。
- 优化后同一环境、同一起点（视口内约 500,300）连续拖拽 4 s 的实测：

| 阶段 | 帧率 | 说明 |
| --- | ---: | --- |
| 第 1 次拖拽（页面加载后首次） | 30.1 fps | 首次转到新视角的着色器/纹理预热开销 |
| 第 2 次拖拽（预热 2 s + 1 次拖拽后） | 59.3 fps | 达到 ≥50 fps 目标 |
| 第 3 次拖拽 | 60.1 fps | 达标 |
| 第 4 次拖拽 | 60.2 fps | 达标 |

- 优化前同起点（约 700,300）为 44.9 fps，优化后为 60.1 fps；多点起点测试中多数达到 51.5–60.2 fps，仅首次/个别起点仍出现 16–30 fps 的预热或重视角开销。
- 优化后静止帧率仍为 CAD 60.2 fps、Blender 60.2 fps；松开指针后 `shadowMap.autoUpdate === true` 已断言。
- 结论更新：**稳态交互拖拽已达到 ≥50 fps（59.3–60.2 fps）**；首次拖拽预热期仍可能低于目标，属于待真实设备 QA 复核的剩余项；Lighthouse 仍未测。

## 2.2 首次拖拽预热复测（2026-12-23，未改变结论）

- 复测多次新开页面后的第 1–3 次拖拽：第 1 次常见 17.7–30.1 fps（主线程出现 2 s 级停顿），第 2 次 44.7–59.3 fps，第 3 次起稳定 60.1–60.3 fps；`dragAsset` 为空的纯 OrbitControls 拖拽也会出现该预热停顿，不是家具拖拽专属问题。
- 尝试在模型加载完成后调用一次 `renderer.compile(scene, camera)` 预编译材质：首次拖拽停顿未稳定消失，且一次复测首轮仅 23.5 fps（2 s 窗口实际耗时 4.86 s），因此**已回退该试验，未合入代码**。
- 判断：停顿更可能来自首次转到新视角时的纹理上传/管线状态切换，而非仅着色器编译；需在真实 GPU/浏览器上用 DevTools Performance 采样定位，当前不宣称首次拖拽达标。

## 3. Lighthouse

当前环境未安装 Lighthouse CLI，且未从网络下载安装；本轮**未执行** Lighthouse Performance 测量，不填报推测分数。待 QA 在目标机器执行并补充记录。

## 4. 复现

```powershell
# 启动本地隔离预览（示例端口 8020）
$env:DESIGN_AGENT_MODE="mock"
$env:DESIGN_DATABASE_PATH="E:\residential-design\data\runtime\residential-design.db"
$env:DESIGN_USER_ASSET_PATH="E:\residential-design\data\runtime\user_assets.json"
.\.venv\Scripts\python.exe -m uvicorn residential_design.api:app --app-dir src --host 127.0.0.1 --port 8020

# 使用 Playwright（anaconda 环境）打开 http://127.0.0.1:8020/?lang=zh-CN
# 等待 #memory-grid .memory-item 出现后稳定 8 s，在页面内以 requestAnimationFrame 计数 5 s
```
