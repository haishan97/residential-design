# 公开前的合规评估与措施（v0.4.0）

> 文档编号：ZX-LEGAL-001 · 版本 v1.0 · 日期 2026-12-22 · 编写：项目组（工程视角，非法律意见）· **建议提交法务部复核**
> 适用：把 `github.com/haishan97/residential-design` 从私有改为公开、以及后续宣传物料发布。

## 1. 结论摘要

| 结论 | 内容 |
| --- | --- |
| ✅ 可以公开 | 全部源代码、测试、文档、QA 截图（含公开检索快照界面）、7 个 Poly Haven CC0 家具模型、6 套 Poly Haven CC0 PBR 贴图、本地 vendor 的 three.js（MIT）与 Lucide（ISC）、Apache-2.0 许可与 NOTICE/致谢 |
| ⛔ 不得进入公开仓库 | `.env` 与任何真实密钥；`data/runtime/`（运行时数据库、项目数据）；`backups/`；`incoming/`（待审素材）；`dist/`；以及**本地 `测试/` 目录**（约 3.6 GB 第三方付费样板间资料） |
| ⚠️ 仅作参考、不随仓库分发 | 品牌公开检索快照 `brand_catalog.json`（21 条，无图片、无模型）；`flooring_library.json` 的 `brand_references`（7 条文字规格） |
| ✅ 已入库并可公开（须署名） | 资产部 2026-12-22 11:05 入库的首个真实商品模型 `wayfair_mercer41_frankie_velvet_sofa`（Khronos GlamVelvetSofa，Wayfair Mercer41 沙发，**CC BY 4.0**，© 2021 Wayfair, LLC / Eric Chadwick）：已批准、可再分发，`THIRD_PARTY_NOTICES.md` §2.3 保留完整署名与修改说明；**宣传物料仍不使用** |
| ⚠️ 尚未到位、到位后需单独审核 | 其余真实商品 3D 模型（淘宝/京东等）与**品牌地板实物贴图**：未取得书面授权并通过入库门禁前，不进入公开仓库、不用于宣传物料 |
| 🧑‍⚖️ 法务审核 | **需要**（见第 6 节）。开源许可证只解决代码的版权授权，不覆盖商标、第三方素材、宣传用语与隐私 |

## 2. 现状盘点（2026-12-22，公开前）

### 2.1 仓库内已有的第三方内容

| 内容 | 数量 / 位置 | 许可 | 是否需署名 | 处理 |
| --- | --- | --- | --- | --- |
| three.js r179（含 OrbitControls、GLTFLoader、BufferGeometryUtils） | `src/residential_design/web/vendor/` | MIT | 是（保留版权与许可文本） | `THIRD_PARTY_NOTICES.md` 已收录完整 MIT 文本与本地改动说明 |
| Lucide 0.468 图标 | `web/vendor/lucide.min.js` | ISC | 是 | 已收录完整 ISC 文本 |
| Poly Haven 家具模型 | 7 个 / 38 文件 / 12,035,828 B | CC0 1.0 | 否（自愿致谢） | `THIRD_PARTY_NOTICES.md` 列出每个模型作者与来源；`model_library.json` 记录逐文件 SHA-256 |
| Poly Haven 地板/石材 PBR 贴图 | 6 套 / 24 张 1k JPEG | CC0 1.0 | 否（自愿致谢） | 同上，列出素材名与作者 |
| Khronos glTF Sample Assets | 不随仓库分发，仅运行时从 jsDelivr 加载 | CC0 / CC BY 4.0 | CC BY 需署名 | `remote_assets.json` 与 `THIRD_PARTY_NOTICES.md` 已署名（Wayfair / Khronos） |
| 项目自有图标、界面、文档、截图 | `web/icons/`、`docs/` 等 | 随项目 Apache-2.0 | — | 自有产出 |

### 2.2 品牌相关的仓库内容（重点）

| 内容 | 位置 | 性质 | 风险判断 | 处理 |
| --- | --- | --- | --- | --- |
| 品牌商品公开检索快照（21 条：家具 13 / 地板 8） | `src/residential_design/data/brand_catalog.json` | 公开可见的名称、型号、规格、价格、来源 URL；**无商品图、无 3D 模型**；每条 `authorization_status=public_reference_only`，文件头含 `notice / authorization_notice / usage_policy` | 指名性引用公开事实，风险较低；但价格/库存有时效性，不得暗示合作或授权 | 保留作为技术演示数据；README 与文档加免责声明；宣传物料不展示具体品牌与价格 |
| 地板品牌参考规格（7 条） | `flooring_library.json → brand_references` | 仅品牌、系列、型号、规格文字；**没有品牌实物贴图**，6 套贴图全部为 CC0 | 低 | 保留；文档注明"参考规格、贴图待授权替换" |
| QA 截图 `docs/qa/v0.4.0/06_plugins_brand_sourcing_1440.png` | `docs/qa/` | 界面演示，含"源氏木语 / H314R01 / ¥1,045 / 顾家"等公开快照文字 | 低–中（公开事实的界面呈现） | 保留为 QA 证据，**但列入宣传禁用素材**；如法务认为不妥可替换为脱敏截图 |
| 对接单（Word/PDF/MD）中的品牌示例 | `handoff/assets/` | 授权字段填写示例，含品牌名/型号 | 低 | 保留；宣传物料不整页展示对接单 |
| 文档/评审记录中的品牌名 | `docs/` | 讨论与验收记录 | 低 | 保留；统一免责声明 |

### 2.3 真实商品资产库（关键结论，2026-12-22 11:05 更新）

- `src/residential_design/data/real_product_library.json`：`status = user_assets_registered`，`assets = 1`（`render_eligible = 1`），另有 7 个 CC0 占位引用；`requirements_pending_user_supplied = 13`。
- 唯一入库资产：**`wayfair_mercer41_frankie_velvet_sofa`**（Khronos glTF Sample Assets `GlamVelvetSofa`，Wayfair 商品 Mercer41 Frankie Velvet 86" Recessed Arm Sofa Bed，SKU MCRF6337）。
  - 许可：**CC BY 4.0**（© 2021 Wayfair, LLC；模型作者 Eric Chadwick）；`authorization_status = cc_by`，`source_type = cc_by_model`，`allowed_commercial_use / allowed_derivative / allowed_redistribution = true`，`expires_at = null`（CC BY 为永久许可，无到期日）。
  - 衍生修改：默认面料设为 Champagne；移除 `KHR_materials_variants` 与展示用 Key Light；几何/贴图未改，重新打包为 GLB。已按 CC BY 要求注明。
  - 门禁：`approved`、`render_gate.eligible = true`、`reviewed_by = real-assets-lead`；绑定 `sofa_3seat_modern`，WebGL 与 Blender 均已实测生效（见 `docs/qa/real-assets-alignment/`）。
  - 公开处理：**可以随仓库公开**，前提是 `THIRD_PARTY_NOTICES.md` §2.3 的版权声明、许可链接、修改说明随仓库/发行包保留；`scripts/public_release_audit.py` 已把它纳入自动校验。
- 其余真实商品（淘宝/京东等）与品牌地板实物贴图：**目前不在仓库内**；后续必须经 `scripts/import_real_asset.py` 入库（授权证据、许可范围、到期日、授权人、人工 `--approve`），且只有 `status=approved + render_gate.eligible` 才会被 WebGL/Blender 渲染。资产部若制作了其他品牌资产，在确认许可前不得提交。
- **重要**：`license_scope.allowed_redistribution` 决定该资产能否随开源仓库再分发。CC BY 4.0 允许再分发（须署名）；若品牌授权仅限"内部使用/效果图展示"（`allowed_redistribution = false`），则该资产只能留在本地 `incoming/` 或私有库，**不得提交到公开仓库**。
- **宣传口径**：按项目负责人要求，资产部制作的其他品牌资产（包括上述 Wayfair 沙发）**不进入宣传视频/海报**；`handoff/publicity/assets/` 只收录入库前（纯 CC0/程序化场景）的渲染成图与界面截图。当前工作台旗舰项目已绑定 Wayfair 沙发，**请勿直接录屏当前工作台作为宣传素材**，除非先撤回真实资产或使用隔离的 CC0 演示环境。

### 2.4 本地存在但不进公开仓库的内容（风险源）

| 本地路径 | 内容 | 处理 | 建议 |
| --- | --- | --- | --- |
| `测试/`（约 3.6 GB，143 个文件） | 第三方付费样板间资料（设计公司/开发商名称、PPT、效果图、施工图、官方摄影、RAR 压缩包等） | `.gitignore` 已排除；未提交、未随包分发 | **不要**再放进项目目录；建议移出并加密归档；严禁用于演示/宣传/训练/二次分发 |
| `backups/`（约 1.5 MB） | 本地 SQLite 备份（含项目/对话数据） | `.gitignore` 已排除 | 保留在本机，不进仓库、不进宣传 |
| `data/runtime/`（约 94 MB） | 运行时数据库、Blender 渲染缓存、上传资产、选品请求等 | `.gitignore` 已排除 | 公开演示前清除或脱敏；不上传 |
| `incoming/` | 外部回传素材（含未审授权证据） | `.gitignore` 已排除 | 仅本机；审核后再决定是否入库 |
| `.env` | 真实 API Key / 平台凭据 | `.gitignore` 已排除；历史提交从未包含 | 永不提交；轮换周期管理 |
| `dist/`（约 104 MB） | 发布构建产物 | `.gitignore` 已排除 | 用 GitHub Releases 附件分发，不提交进仓库 |
| `tmp/`、`output/`、`.venv/`、缓存 | 临时/本地环境 | 已排除 | — |

## 3. 已落地的合规措施

### 3.1 仓库与许可

- 新增根目录 `LICENSE`（**Apache License 2.0**，含专利授权与商标条款）、`NOTICE`、更新 `THIRD_PARTY_NOTICES.md`（MIT/ISC 全文、CC0 逐项署名、Khronos CC BY 署名、依赖清单、致谢）；
- `README.md` 增加"资产与合规"章节与免责声明；新增 `CONTRIBUTING.md`、`SECURITY.md`、`CODE_OF_CONDUCT.md`、`CITATION.cff`；
- `.gitignore` 增加 `测试/`、`backups/`、`incoming/`、`out/`、`ops/`、`.hypothesis/`、`*.rar`、`*.7z`、`*.pptx`、`*.keystore` 等规则；
- 清理 QA 证据日志中的个人 Windows 用户名路径（替换为 `C:/Users/user`）；
- 新增 `scripts/public_release_audit.py`：公开前自动扫描（禁用目录/文件、密钥样式、个人路径、品牌资产再分发条件、必需许可文件），可接入 CI；
- 仓库历史审计：全部 20 个历史提交只包含 `.env.example`（占位），从未提交 `.env`、数据库、密钥、测试资料或品牌资产。

### 3.2 代码层面的"合规即门禁"

- **授权强制**：`import_real_asset.py` 要求 `authorization_evidence`（文件路径 + SHA-256 或文字说明）、`license_scope.allowed_commercial_use / allowed_derivative`、`authorized_by`、`authorized_at`、`license`；淘宝/天猫真实商品仅接受 `authorization_status=user_supplied_authorized`；未通过则拒绝入库。
- **渲染门禁**：`_render_gate()`（后端）与 `isRealProductEligible()`（前端）双重判定：仅 `approved + eligible + 未过期 + 未撤回 + URL 在受控目录` 才渲染；过期/撤回自动回退 CC0/程序化。
- **不泄露审计字段**：`GET /v1/assets/real-products` 剥离 `authorization_evidence`、`authorized_by`、`reviewed_by`、`product_images`。
- **品牌数据最小化**：快照只有公开文字事实，`image_urls` 全部为空，`asset_status` 仅 `not_modeled` / `reference_3d_model_page`；不抓取受限页面、不下载平台模型。
- **不伪造**：无厂商模型/3DGS provider 时明确 `needs_provider`/`待建模`，不生成假模型。

### 3.3 文档与宣传

- `handoff/publicity/` 提供《宣传部演示视频与宣传物料素材对接清单》，含**禁用素材清单**（品牌资产、品牌选品结果截图、`测试/` 资料、真实授权书、`.env` 等）；
- `handoff/publicity/assets/` 只放已确认可公开的素材（CC0 渲染成图、界面截图、对比图、架构图）。

### 3.4 事件响应（Takedown）

如任何权利人认为本项目误用了其素材：请通过 GitHub 仓库 Issue 或私密渠道联系维护者，我们将在确认后 **7 个工作日内**下架/替换相关内容并保留处理记录。联系方式以仓库主页维护者信息为准（不在文档中写死个人邮箱/手机号）。

## 4. 素材合规分级（给资产部/宣传部共用）

| 级别 | 定义 | 例子 | 能否进公开仓库 | 能否进宣传物料 |
| --- | --- | --- | --- | --- |
| **A 可公开** | 自有产出；CC0；或书面授权明确允许商用、衍生、**再分发** | 本项目代码/截图；Poly Haven 模型与贴图；自拍自建模型 | ✅ 可以（保留证据） | ✅ 可以（按致谢要求署名） |
| **B 仅内部/仅成品展示** | 授权允许内部使用/效果图展示，但**不允许再分发**（`allowed_redistribution=false`） | 多数品牌方给的厂商模型/贴图；仅限本项目的授权素材 | ❌ 不得提交（只留本地 `incoming/` 或私有库） | ⚠️ 仅在授权明确覆盖"对外宣传/展示"时可用，需法务确认 |
| **C 禁用** | 来源不明；品牌未授权；付费/盗版资料；其他品牌资产 | 本地 `测试/` 全部内容；未授权下载的品牌模型/商品图/贴图 | ❌ | ❌ 严禁 |

## 5. 公开前检查清单（已执行 / 可复核）

- [x] 无 `.env`、无真实 API Key/Token（扫描 + 历史审计）
- [x] 无 `测试/`、`backups/`、`incoming/`、`data/runtime/`、`dist/`、`tmp/`、`*.keystore` 被提交
- [x] 无个人路径/个人账号信息（QA 日志已脱敏）
- [x] `real_product_library.json` 仅含 1 个已批准的 CC BY 4.0 资产（Wayfair 沙发），署名/修改说明已写入 `THIRD_PARTY_NOTICES.md` §2.3；`web/assets/real_products/` 仅含该资产文件；无未授权品牌资产
- [x] LICENSE / NOTICE / THIRD_PARTY_NOTICES / 致谢齐全
- [x] 品牌数据仅有公开文字快照（无图片、无模型）并带免责声明
- [x] `scripts/public_release_audit.py` 通过
- [x] 全量测试通过（554 passed）、ruff 通过（`src`、`tests` 与发布相关脚本）
- [ ] 法务部复核（建议在首次宣传物料发布前完成）

## 6. 建议提交法务部审核的事项

> 开源 ≠ 免审。开源许可证只处理代码的版权与专利授权；以下问题仍需法务判断：

1. **许可选择**：是否同意代码以 Apache-2.0 发布、文档随项目许可；是否需要为品牌素材单独制定 CLA/贡献者许可协议。
2. **商标与指名性使用**：`brand_catalog.json` 中的品牌名称、型号、价格、来源 URL 是否可保留；"品牌选品"功能展示真实品牌名/价格是否需额外免责声明；是否需要在 UI 显著位置标注"非官方、仅供参考、不构成授权或合作"。
3. **宣传物料**：宣传部视频/海报能否出现品牌名、品牌选品结果界面（当前建议：**不出现**，见宣传清单）；如确需出现，请确认使用方式。
4. **资产部授权书模板**：现有 `handoff/assets/` 要求 `allowed_commercial_use / allowed_derivative / allowed_redistribution / territory / expires_at / authorized_by / authorization_evidence` 是否足够；对开源仓库而言，只有 `allowed_redistribution=true` 的素材才能随仓库公开——建议在授权书中明确区分"内部使用/宣传展示/开源再分发"。
5. **第三方素材**：Poly Haven CC0、three.js MIT、Lucide ISC、Khronos CC BY 4.0 的署名与使用方式是否合规；`THIRD_PARTY_NOTICES.md` 是否满足要求。
6. **外部智能体平台与智能体**：`` 中平台地址、APPID、模型名、提示词的公开是否获得平台/学校许可；是否需要脱敏。
7. **宣传用语**：避免"最先进/第一/完全替代设计师/100% 真实"等绝对化或误导性表述；应注明"AI 辅助设计，结果需专业人员复核"；效果图需注明"计算机渲染示意图，非实景照片"。
8. **隐私与数据**：演示环境不得使用真实客户姓名、电话、地址、真实户型文件；公开截图前清除或脱敏（当前截图中的"澄园 128 平方米新房"为演示项目名，需确认是否可用真实楼盘名）。
9. **责任边界**：是否需要在 README/软件内加入"设计结果不构成施工图审查、结构/消防/燃气安全结论，须由具备资质的专业人员复核"的免责声明。
10. **开源贡献**：是否要求贡献者签署 DCO（Signed-off-by）或 CLA；第三方 PR 引入的素材是否需授权证明。

**建议流程**：法务部先审本文件 + `README.md` + `handoff/publicity/` 清单 + `handoff/assets/` 授权模板 → 给出修改意见 → 项目组修订 → 再进行首次公开宣传。

## 7. 变更记录

| 版本 | 日期 | 说明 |
| --- | --- | --- |
| v1.0 | 2026-12-22 | 首次公开前合规评估：现状盘点、已落地措施、素材分级、检查清单、法务审核建议 |
| v1.1 | 2026-12-22 | 资产部入库首个真实商品资产（Wayfair CC BY 4.0 沙发）后更新：补充 CC BY 署名要求、可再分发判定、宣传禁用口径与审计规则 |
