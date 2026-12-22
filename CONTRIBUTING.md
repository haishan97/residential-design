# 贡献指南（Contributing）

感谢你愿意参与Residential Design！这是一个本地优先（local-first）的住宅智能设计工作台：**AI 只做语义理解，几何、规则、版本和渲染由确定性引擎产出**。我们欢迎代码、文档、测试、CC0/已授权素材和真实使用反馈。

## 快速开始（开发环境）

```powershell
# 1) 创建虚拟环境并安装 [dev,cad] 依赖（需要 Python 3.11）
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev,cad]"

# 2) 运行测试与静态检查（无需任何 API Key）
.\.venv\Scripts\python.exe -m ruff check src tests
.\.venv\Scripts\python.exe -m pytest -q

# 3) 离线启动（mock 语义模式，不联网、不需要密钥）
$env:DESIGN_AGENT_MODE = "mock"
.\.venv\Scripts\python.exe -m uvicorn residential_design.api:app --app-dir src --host 127.0.0.1 --port 8000
# 打开 http://127.0.0.1:8000/
```

- 默认配置（`DESIGN_AGENT_MODE=external`）需要你**自己的**外部语义智能体平台凭据（`.env` 中的 `DESIGN_SEMANTIC_AGENT_*`）。没有凭据时请使用 `mock` 或 `scripts\start.ps1 -Mock` / 根目录的 `start.bat`。
- 原生 Blender 渲染需要本机安装 Blender 5.2+（`DESIGN_BLENDER_EXECUTABLE` 或自动探测）；未安装时其余功能不受影响。
- 详细开发说明见 [docs/development-manual.md](docs/development-manual.md)。

## 提交前检查

1. `ruff check src tests scripts` 通过；
2. `pytest -q` 全量通过（当前基线 547 passed）；
3. 改动涉及界面/渲染时，附上截图或成图证据（放到 `docs/qa/` 并在 PR 描述中说明）；
4. 不要提交 `.env`、真实 API Key/Token、`data/runtime/`、`tmp/`、`output/`、`dist/`、`backups/`、`incoming/` 或任何个人数据。

## 素材与合规（重要）

- **只接收可证明授权的素材**：CC0 / CC BY / 已获书面授权的厂商模型或贴图。真实商品资产必须通过 `scripts/import_real_asset.py` 入库，并带 `authorization_evidence`、`license_scope`、`authorized_by` 等字段；未批准（`approved`）或授权过期/撤回的资产不会被渲染。
- **不要提交**任何品牌商品图、品牌 Logo、品牌 3D 模型、付费课程/样板间资料或来源不明的贴图；`测试/` 等本地参考资料目录已被 `.gitignore` 排除，也不应出现在 PR 中。
- 文档/演示中提及品牌时仅作**指名性引用**（说明兼容或参考对象），不得暗示合作、代言或授权；详见 [docs/legal/public-release-compliance.md](docs/legal/public-release-compliance.md)。
- 新增第三方代码或素材时，同步更新 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) 与 `src/residential_design/data/model_library.json` / `asset_licenses.json` 等清单。

## 设计约束

- **确定性**：AI 输出只允许是受 Pydantic Schema 约束的意图 JSON，不得直接生成坐标或修改规格；
- **单一事实源**：CAD 平面、WebGL 三维与 Blender 原生渲染消费同一份 Scene IR（`preview.py` → `workbench.js` / `blender_worker.py`）；
- **不伪造**：缺失素材、缺失 provider、缺失模型时明确标注"待建模 / needs_provider / 占位"，不得用猜测数据补位；
- **热管理**：渲染/测试等重任务串行执行，CPU 超过 70°C 时停止并冷却（见 `docs/rendering/realism-plan.md`）。

## 提交信息

推荐 Conventional Commits 前缀：`feat:`、`fix:`、`docs:`、`test:`、`chore:`、`refactor:`。PR 请描述：改了什么、为什么、如何验证、是否涉及素材授权变化。

## 行为准则

参与本项目即表示同意遵守 [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md)。
