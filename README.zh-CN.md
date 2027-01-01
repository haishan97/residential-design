# Residential Design

[English](README.md) | **简体中文**

自然语言驱动的住宅设计工作台。一句话需求，生成可审查的平面图、可交互的三维住宅与路径追踪渲染图。

![Cycles 路径追踪客厅](docs/showcase/assets/03_cycles_final_living.png)

<sub>计算机生成图像（Blender 5.2，Cycles GPU，1600×1024），非实景照片。</sub>

## 特性

- **三种输入**：文字需求、户型图、商品型号或品类。
- **一份场景数据**：CAD 图纸、WebGL 预览与 Blender 原生渲染共用同一份 Scene IR。
- **确定性内核**：规则检查、输入护栏、布局编译与持续自动保存，全部由 Python 引擎完成。
- **自建智能体运行时**：对话即工作台操作。内核（外接 LLM）只提议带类型的操作（新增 / 移动 / 旋转 / 删除 / 换材质 / 项目条件），自研运行时负责规划 → 执行 → 观察 → 修复 → 提交的循环、碰撞与规范校验、分层压缩记忆（一个项目一个对话，上下文大小由策略决定而非轮数）；过程面板逐步可审计。详见 [docs/architecture/agent-runtime.md](docs/architecture/agent-runtime.md)。
- **可选的智能体适配**：外接语义智能体作为无状态推理内核；视觉与搜索连接器可插拔。
- **原生渲染**：EEVEE Next 快速预览，Cycles GPU 路径追踪输出成图。
- **资产流水线**：CC0 家具与 PBR 地板、带许可门禁的真实商品入库、自动化穿模审计。
- **双语毛玻璃界面**：工作台、插件页与远程素材页支持中英文切换；统一圆角令牌的毛玻璃设计系统；项目以“当前方案 + 自动保存 + 时间快照”持续演进，不显示项目版本号。
- **程序化家具**：可选 DeepSeek 视觉 → 白名单参数 → 本机 Blender 生成 GLB 与预览，写入运行时资产库并同时供 WebGL 与 Blender 原生渲染使用（明确标注为近似模型）。
- **云端 3DGS 网关**：自托管 provider 适配层，含加密暂存、签名下载与厂商适配模板，为后续摄影测量服务预留接入。
- **本地优先**：离线演示使用确定性 mock 适配器，无需 API Key。

## 架构

![架构图](docs/showcase/assets/architecture.zh.png)

| 层 | 职责 | 关键模块 |
| --- | --- | --- |
| 输入 | 文字需求、户型图、商品型号 | `agents.py`、`vision.py`、`plugins/` |
| 智能体运行时 | 操作协议、工具注册表、分层记忆、规划-执行-修复循环、可调策略 | `agent/ops.py`、`agent/tools.py`、`agent/memory.py`、`agent/runtime.py`、`agent/policy.py` |
| 确定性引擎 | 澄清、默认值、规则检查、布局与几何编译、版本化 | `rules.py`、`guard.py`、`preview.py`、`store.py` |
| CAD 工作台 | 平面与水电视图、图层、测量、DXF / PDF、A3 图纸 | `web/app.js`、`cad.py` |
| WebGL 工作台 | 交互三维、PBR 地板、接触阴影、glTF 家具 | `web/workbench.js` |
| Blender Worker | EEVEE Next 与 Cycles GPU 渲染、glTF 摆放 | `blender_worker.py` |
| 资产流水线 | 模型库、地板库、真实商品入库与渲染门禁 | `web/assets/`、`import_real_asset.py`、`real-products-gate.js` |
| 选品 | 商品快照、搜索连接器、建模请求 | `sourcing.py`、`plugins/builtin/brand_sourcing.py` |
| 质量 | 穿模审计、测试、smoke 检查、发布构建 | `audit_clipping.py`、`tests/`、`build_release.py` |

## 快速开始

### Windows

1. 安装 Python 3.11。
2. 双击 `start.bat`。
3. 打开 <http://127.0.0.1:8000/>。

启动脚本检测到 `.env` 中配置了 `DESIGN_SEMANTIC_AGENT_API_KEY` 时使用外接语义智能体；否则自动回退到离线确定性 mock 适配器。

接入外接语义智能体：复制 `.env.example` 为 `.env`，填写 `DESIGN_SEMANTIC_AGENT_*`，然后双击 `start.bat` 或运行：

```powershell
.\scripts\start.ps1
```

### 手动启动

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev,cad]"
$env:DESIGN_AGENT_MODE = "mock"
.\.venv\Scripts\python.exe -m uvicorn residential_design.api:app --app-dir src --host 127.0.0.1 --port 8000
```

### Docker

```powershell
docker compose up --build
```

## 渲染成图

| Cycles GPU · 客厅 | Cycles GPU · 餐区 |
| --- | --- |
| ![客厅](docs/showcase/assets/03_cycles_final_living.png) | ![餐区](docs/showcase/assets/04_cycles_final_dining.png) |

| Cycles GPU · 卧室 | Cycles GPU · 鸟瞰 |
| --- | --- |
| ![卧室](docs/showcase/assets/05_cycles_final_bedroom.png) | ![鸟瞰](docs/showcase/assets/06_cycles_final_overview.png) |

![插件工作台](docs/showcase/assets/02_plugins.png)

## 关键代码

带行号的完整导读见 [docs/showcase/key-code.md](docs/showcase/key-code.md)。

| 领域 | 入口 |
| --- | --- |
| 真实商品渲染门禁 | `web/real-products-gate.js` · `isRealProductEligible` |
| 工作台模型绑定 | `web/workbench.js` · `loadRealProductBindings`、`resolveModelBinding` |
| 入库与授权校验 | `scripts/import_real_asset.py` · `_render_gate`、`_normalize_meta` |
| Blender glTF 摆放 | `blender_worker.py` · `_place_gltf`、`try_add_gltf_vignette` |
| Cycles 配置 | `blender_worker.py` · `configure_cycles` |
| 品牌选品 | `sourcing.py` · `search_candidates`、`ModelingRequestStore` |
| 穿模审计 | `scripts/audit_clipping.py` · `audit_preview` |
| 场景编译 | `preview.py` · `build_preview` |

```js
// src/residential_design/web/real-products-gate.js
export function isRealProductEligible(entry, today) {
  if (!entry || typeof entry !== "object") return false;
  const day = typeof today === "string" && today ? today : new Date().toISOString().slice(0, 10);
  const expires = expiresAt(entry);
  const gate = entry.render_gate;
  if (!gate || gate.eligible !== true) return false;
  if (entry.status !== "approved" || entry.review_status !== "approved") return false;
  if (entry.authorization_status === "revoked" || entry.revocation != null) return false;
  if (expires != null && String(expires) < day) return false;
  const url = entry.web_url;
  if (typeof url !== "string" || !url.startsWith(REAL_PRODUCT_PREFIX)) return false;
  if (url.includes("..")) return false;
  return true;
}
```

## 项目结构

```text
residential-design/
├── start.bat                     Windows 启动脚本（离线演示）
├── src/residential_design/
│   ├── api.py                    FastAPI 应用 · 74 条路由
│   ├── agents.py · vision.py     语义与视觉适配器
│   ├── rules.py · guard.py       规则检查与输入护栏
│   ├── preview.py                Scene IR 编译器
│   ├── blender.py · blender_worker.py
│   ├── sourcing.py · plugins/    品牌选品与插件
│   ├── web/                      工作台、PWA、本地 three.js、CC0 资产
│   └── data/                     资产、地板、品牌与商品清单
├── scripts/                      入库、审计、发布、smoke、基准测试
├── tests/                        pytest 测试集
├── docs/                         架构、QA、指南、合规
├── platforms/                    桌面与移动外壳
└── LICENSE · NOTICE · THIRD_PARTY_NOTICES.md · CITATION.cff
```

## 测试

```powershell
.\.venv\Scripts\python.exe -m ruff check src tests scripts
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe scripts\public_release_audit.py
```

- pytest 609 条用例全部通过。
- GitHub Actions 在每次 push 与 pull request 时运行静态检查、公开审计与测试。
- `scripts/public_release_audit.py` 检查密钥、运行数据、个人路径与未清权品牌资产。

## 文档

- [关键代码导读](docs/showcase/key-code.md)
- [v0.4.0 发布说明](docs/product/release-notes-v0.4.0.md)
- [v0.4.0 验收报告](docs/qa/acceptance-report-v0.4.0.md)
- [写实方案与实测](docs/rendering/realism-plan.md)
- [资产库](docs/assets/README.md)
- [真实商品资产规范](docs/assets/real-product-asset-spec.md)
- [公开合规评估](docs/legal/public-release-compliance.md)
- [Git 上手指南](docs/onboarding/git-beginner-guide.zh-CN.md)
- [开发手册](docs/development-manual.md)
- [贡献指南](CONTRIBUTING.md) · [安全策略](SECURITY.md) · [行为准则](CODE_OF_CONDUCT.md)

## 资产与许可

- 代码与文档：Apache License 2.0，见 [LICENSE](LICENSE) 与 [NOTICE](NOTICE)。
- 第三方模型、贴图与库：MIT、ISC、CC0 或 CC BY 4.0，详见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。CC BY 资产须保留署名与修改说明，再分发时一并保留声明。
- 品牌名称与商品数据仅作事实性引用，不代表任何合作、赞助或背书。
- 真实商品资产须通过许可与授权检查、人工审核后方可入库；许可不允许再分发的资产不进入本仓库。
- 渲染图为计算机生成示意图；设计结果须由具备资质的专业人员复核。

## 致谢

- **Poly Haven** 及模型与贴图作者：Vibrant Nordic、Kuutti Siitonen、Amin、Patrik Pangerl、James Ray Cock、Dimitrios Savva、Jenelle van Heerden、Sergej Majboroda、Rob Tuytel、Amal Kumar。
- **three.js** 贡献者（MIT）。
- **Lucide** 图标（ISC）。
- **Khronos Group**：glTF 规范与示例资产。
- **Blender Foundation**：EEVEE Next 与 Cycles。
- **FastAPI**、**Starlette**、**Uvicorn**、**Pydantic**、**HTTPX**、**Pillow**、**Shapely**、**ReportLab**、**ezdxf**、**pytest**、**ruff**、**Hypothesis** 及维护者。

## 引用

使用 [CITATION.cff](CITATION.cff)，或引用仓库地址。

## 许可

[Apache License 2.0](LICENSE) © Residential Design contributors。
