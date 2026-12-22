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
- 结论：A7 的“同屏模糊层 ≤6、无远程字体/CDN、降级规则”等静态约束已通过；稳态 rAF 帧率达标；**交互拖拽帧率与 Lighthouse 尚未通过验收**，需 QA 在真实显示环境复测；如实测仍低于目标，建议对 OrbitControls 拖拽期间的渲染路径做专项优化（如降低拖拽期阴影刷新频率、减少每帧重复上传、限制高开销后处理）。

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
