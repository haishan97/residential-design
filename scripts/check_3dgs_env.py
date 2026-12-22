#!/usr/bin/env python3
"""Probe the local machine for 3D Gaussian Splatting training readiness.

Read-only. Run with any Python 3.11+ interpreter:

    python scripts/check_3dgs_env.py

Checks: NVIDIA GPU and compute capability, CUDA toolkit (nvcc), MSVC C++
build tools, and a CUDA-enabled PyTorch. Mainstream 3DGS rasterizers
(gsplat, diff-gaussian-rasterization) require compute capability >= 7.0
plus a working CUDA compiler toolchain.
"""

from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path

MIN_COMPUTE = 7.0


def run(cmd: list[str], timeout: int = 20) -> tuple[int, str]:
    try:
        completed = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
        return completed.returncode, (completed.stdout + completed.stderr).strip()
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 1, str(exc)


def probe_gpu() -> dict:
    info: dict = {"name": None, "compute_capability": None, "memory_mib": None}
    smi = shutil.which("nvidia-smi")
    if not smi:
        info["error"] = "nvidia-smi not found"
        return info
    code, out = run([smi, "--query-gpu=name,compute_cap,memory.total", "--format=csv,noheader,nounits"])
    if code != 0 or not out:
        info["error"] = out or "nvidia-smi failed"
        return info
    first = out.splitlines()[0]
    parts = [p.strip() for p in first.split(",")]
    if len(parts) >= 3:
        info["name"] = parts[0]
        try:
            info["compute_capability"] = float(parts[1])
        except ValueError:
            info["compute_capability"] = None
        try:
            info["memory_mib"] = int(float(parts[2]))
        except ValueError:
            info["memory_mib"] = None
    return info


def probe_toolchain() -> dict:
    nvcc = shutil.which("nvcc")
    cl = shutil.which("cl")
    toolkit = Path(r"C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA")
    vs_roots = [
        Path(r"C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools"),
        Path(r"C:\Program Files\Microsoft Visual Studio\2022\Community"),
        Path(r"C:\Program Files\Microsoft Visual Studio\2022\Professional"),
    ]
    return {
        "nvcc": nvcc,
        "cuda_toolkit_dirs": sorted(p.name for p in toolkit.glob("*")) if toolkit.is_dir() else [],
        "cl": cl,
        "vs_build_tools": any(p.is_dir() for p in vs_roots),
    }


def probe_torch() -> dict:
    info: dict = {"installed": False, "version": None, "cuda_version": None, "cuda_available": False, "device": None}
    if importlib.util.find_spec("torch") is None:
        return info
    try:
        import torch  # type: ignore[import-not-found]
    except Exception as exc:  # pragma: no cover - broken install
        info["error"] = str(exc)
        return info
    info.update(
        installed=True,
        version=getattr(torch, "__version__", None),
        cuda_version=getattr(torch.version, "cuda", None),
        cuda_available=bool(torch.cuda.is_available()),
    )
    if info["cuda_available"]:
        info["device"] = torch.cuda.get_device_name(0)
    return info


def evaluate(gpu: dict, toolchain: dict, torch_info: dict) -> dict:
    blockers: list[str] = []
    cap = gpu.get("compute_capability")
    if cap is None:
        blockers.append("未检测到可用的 NVIDIA GPU（nvidia-smi 无输出）。")
    elif cap < MIN_COMPUTE:
        blockers.append(f"GPU 计算能力 {cap} 低于主流 3DGS 光栅化器要求的 {MIN_COMPUTE}（需 Volta / RTX 20 系及以上）。")
    if not toolchain.get("nvcc") and not toolchain.get("cuda_toolkit_dirs"):
        blockers.append("未安装 CUDA Toolkit（缺 nvcc）。")
    if not toolchain.get("cl") and not toolchain.get("vs_build_tools"):
        blockers.append("未安装 MSVC C++ 编译工具（Visual Studio Build Tools，缺 cl.exe）。")
    if not torch_info.get("installed"):
        blockers.append("当前 Python 环境未安装 PyTorch。")
    elif not torch_info.get("cuda_available"):
        blockers.append("已安装的 PyTorch 不支持 CUDA（CPU 版）。")
    if gpu.get("memory_mib") is not None and gpu["memory_mib"] < 8192:
        blockers.append("显存低于 8 GB，训练容易 OOM。")
    return {"ready": not blockers, "blockers": blockers, "min_compute_capability": MIN_COMPUTE}


def main() -> int:
    gpu = probe_gpu()
    toolchain = probe_toolchain()
    torch_info = probe_torch()
    verdict = evaluate(gpu, toolchain, torch_info)
    report = {"gpu": gpu, "toolchain": toolchain, "torch": torch_info, "verdict": verdict, "python": sys.executable}
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if verdict["ready"] else 2


if __name__ == "__main__":
    sys.exit(main())
