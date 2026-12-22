# 本机 3DGS（Gaussian Splatting）训练环境与 Provider 对接说明

> 适用：v0.4.0。本文说明 `capture-to-asset` 插件的 3DGS provider 需要什么服务、本机需要满足什么条件，以及当前实测结果。

## 1. 3DGS 是什么

3D Gaussian Splatting 针对**单个物体或场景**做优化：用一组 3D 高斯（位置、尺度、旋转、不透明度、球谐颜色系数）表示物体，通过可微光栅化器反向传播梯度拟合多角度照片。它不是一个通用的"小神经网络"；需要多视角照片（最好带相机位姿，通常先用 COLMAP 等做 SfM）和 CUDA 光栅化扩展（`gsplat`、`diff-gaussian-rasterization` 等）。前馈网络变体（pixelSplat、MVSplat 等）是另一条路线，本项目未实现。

## 2. Provider 契约（`capture-to-asset` 插件）

配置 `DESIGN_GAUSSIAN_PROVIDER_URL` 后，插件会向该地址发送：

```http
POST <DESIGN_GAUSSIAN_PROVIDER_URL>
Authorization: Bearer <DESIGN_GAUSSIAN_PROVIDER_TOKEN>   # 可选
Content-Type: application/json

{
  "photos": ["data:image/jpeg;base64,...", "..."],
  "name": "用户上传的布艺沙发",
  "width_mm": 2200, "depth_mm": 950, "height_mm": 800
}
```

期望返回：

```json
{
  "glb_url": "https://public.example.com/models/sofa.glb",
  "license": "User-Provided-1.0",
  "point_count": 250000,
  "confidence": 0.85,
  "attribution": "用户拍摄照片，本机 3DGS 重建",
  "commercial_use": true,
  "redistributable": false
}
```

- `glb_url` 必须是公网 http(s) 地址（`validate_public_http_url` 会拒绝 localhost / 私有地址）；本地服务需要把产物放到可公开访问的地址，或改为受控的本地通道。
- 未配置 provider 时，插件返回 `capture-placeholder` / `placeholder-capture`，并提示"占位结果不是高斯模型"，不会伪造真实资产。
- `DESIGN_GAUSSIAN_PROVIDER_URL` 同时会让选品侧的建模请求登记为 `method=3dgs, provider=gaussian_provider`（仅登记，不发送任务）。

## 3. 本机训练环境要求

| 项 | 要求 |
| --- | --- |
| GPU | NVIDIA，Compute Capability **≥ 7.0**（Volta / RTX 20 系及以上）；显存 ≥ 8 GB，建议 12 GB+ |
| 驱动 | 支持所用 CUDA 版本的 NVIDIA 驱动 |
| CUDA Toolkit | 12.x，含 `nvcc` |
| C++ 编译工具 | Visual Studio 2022 Build Tools（MSVC `cl.exe`，用于编译 gsplat / 光栅化扩展） |
| PyTorch | CUDA 版（`torch.cuda.is_available() == True`） |
| Python | 3.11 |
| 数据 | 每个物体 20–100 张多角度照片（环绕、均匀光照、无遮挡），建议先用 COLMAP 求相机位姿 |

一键自检：

```powershell
python scripts\check_3dgs_env.py
```

返回码 0 表示就绪；返回码 2 表示存在阻塞项，JSON 中 `verdict.blockers` 列出缺什么。

## 4. 当前本机实测（2026-12-22）

| 检查项 | 结果 |
| --- | --- |
| GPU | NVIDIA GeForce GTX 1070，8 GB，Compute Capability **6.1** |
| CUDA Toolkit / nvcc | 未安装 |
| MSVC / VS Build Tools | 未安装 |
| PyTorch（conda） | `2.6.0+cpu`，CUDA 不可用 |
| gsplat | PyPI 可下载，但为 `py3-none-any`，CUDA 源码需本机用 nvcc + MSVC JIT 编译 |

结论：**当前机器不满足 3DGS 训练条件**（主要阻塞：GPU 计算能力 6.1 < 7.0、缺 CUDA Toolkit、缺 MSVC、PyTorch 为 CPU 版）。`scripts/check_3dgs_env.py` 返回 2。

## 5. 可选路径

1. **升级 GPU**（RTX 20 系及以上，建议 ≥ 12 GB 显存）并安装 CUDA Toolkit 12.x、VS 2022 Build Tools、CUDA 版 PyTorch；随后可安装 `gsplat`（或 nerfstudio / 官方 gaussian-splatting），用多视角照片训练并导出 GLB，再包一层 HTTP 服务实现上面的 provider 契约。
2. **在现有 GTX 1070 上尝试**：需先安装 CUDA Toolkit、VS Build Tools、CUDA 版 PyTorch（数 GB，部分步骤需要管理员权限）；即使安装完成，6.1 低于主流光栅化器要求，成功率不确定。
3. **云端 3DGS / 摄影测量服务**：按其 API 完成重建，再用一个小适配服务转成上面的 provider 响应。
4. **不使用 3DGS**：保持 `DESIGN_GAUSSIAN_PROVIDER_URL` 为空；用户上传照片 + 尺寸后登记为 `placeholder-capture` 或建模请求（`needs_provider`），交资产部处理。当前 CC0 扫描模型 + PBR + Cycles 的写实链路不受影响。
