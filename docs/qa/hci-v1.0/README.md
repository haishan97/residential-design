# HCI v1.0 双语视觉基线（ZX-HCI-UI-001 A10）

本目录归档人机交互部前端双语 + 毛玻璃改版的验收截图与探针指标。

## 六张主基线（中 / 英 × 三视口）

| 视口 | 中文 | English |
| --- | --- | --- |
| 1440×900 | `workbench-zh-1440x900.png` | `workbench-en-1440x900.png` |
| 1280×800 | `workbench-zh-1280x800.png` | `workbench-en-1280x800.png` |
| 390×844 | `workbench-zh-390x844.png` | `workbench-en-390x844.png` |

## 辅助证据（`extra/`）

- `settings-zh-1440x900.png` / `settings-en-1440x900.png`：设置弹窗语言行、外接智能体只读状态
- `plugins-zh-1440x900.png` / `plugins-en-1440x900.png`：插件工作台双语与毛玻璃收口
- `remote-assets-zh-1440x900.png` / `remote-assets-en-1440x900.png`：远程素材页双语与深色玻璃舞台

## 指标

`metrics.json`：每张图的 `lang`、`title`、`scrollWidth/innerWidth`、可见 `backdrop-filter` 层数、语言入口数、`rawKeys`（应为空）、实际 WebGL 渲染器；以及 `pageErrors`。

- 渲染器：`ANGLE (NVIDIA, NVIDIA GeForce GTX 1070 Direct3D11 vs_5_0 ps_5_0, D3D11)`，headless GPU 渲染。
- 所有截图 `overflow=false`、`rawKeys=[]`、`pageErrors=[]`。
- 主工作台桌面可见模糊层 4 层、移动端 1 层；插件页 4 层；远程素材页 6 层（均 ≤6）。

## 复现

```powershell
# 先启动本地隔离预览服务（示例端口 8031），再串行执行：
python scripts\capture_hci_shots.py --base http://127.0.0.1:8031
```

脚本遵守 `ZX-HCI-OPS-001`：单浏览器、GPU D3D11、串行页面、每语言只冷启动一次。

说明：截图中的项目名称、对话正文、过程轨迹历史摘要等属于后端/用户原始数据，按规范 §8.3 原样展示；界面框架、标签、按钮、状态与错误包装均随语言切换。

## 性能实测

- [performance.md](performance.md)：A7 帧率与 Lighthouse 实测记录。稳态 CAD 60.2 fps、Blender 60.2 fps；交互拖拽合成指针探针 17.5–44.9 fps，未达 ≥50 fps 目标，交互性能与 Lighthouse 仍待 QA 在真实显示环境复核。
