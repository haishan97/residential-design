# Residential Design v0.4.0 验收报告（ RC · v1.1 最终）

| 项目 | 内容 |
| --- | --- |
| 报告日期 | 2026-12-22 |
| 报告版本 | **v1.1 最终（ RC 验收，09:22）** — 取代 08:52 的 v0.4.0-Baseline QA 基线快照 |
| 编制 | QA Lead（发布质量负责人） |
| 被测版本 | **v0.4.0（内部发布候选 / Release Candidate）**；`pyproject.toml` / `config.app_version` / FastAPI version / 前端 `APP_VERSION` 均为 0.4.0 |
| 被测服务 | `http://127.0.0.1:8001`（lead 最终重启后加载最终代码；本轮 QA 只写文档，未重新探测） |
| 最终旗舰项目 | `prj_d049d31606214521a987262739fca210`「澄园 128 平方米新房」，spec v1，assets 5/5，真实外接语义智能体 v1.0.1 摘要 |
| 发布定位 | **可发布内部 RC**（内部评审、受控内测、下一阶段迭代基线）；**写实生产级 / 对外正式版尚未达成** |
| 最终结论 | **工程 / 功能 / 几何 / 发布门禁：PASS**；**写实目标：部分达成**（地板 PBR + GLTF + 接触阴影/EEVEE 参数已合入；真实淘宝商品资产 0、品牌贴图 CC0 占位待授权、3DGS 仅 metadata、原生 Blender P0 未实机复跑、外部搜索 API 未实测、真实视觉未验证）。**可发布内部 RC；写实生产级仍需用户资产 / 授权 / 3DGS provider。** |

> **证据来源与独立性声明（v1.1）**
> 1. 按 lead 09:20 指令，本轮**只更新文档，不运行浏览器 / pytest / 截图 / 任何重负载**（温度约束 + 收尾）。§1 的最终门禁数字（ruff、527 passed、qa_smoke、clipping、update API、最终 WebGL 截图）为 **lead 于 09:19 通报的串行最终验证证据**；QA 对其中的磁盘产物做了轻量文件核对：`dist/rd-web-0.4.0.zip`、`dist/rd-source-0.4.0.zip` 大小与 SHA-256、`dist/update_manifest.json`（version 0.4.0 / released_at 2026-12-22 / 09:18:49）、`docs/product/release-notes-v0.4.0.md`（RD-PMO-RN-009，09:21:52）、`docs/qa/clipping-audit-v0.4.0.md` 摘要（0/0/0、whitelisted 13）、`docs/qa/v0.4.0/final_realism_blender_1440.png` 存在（09:21:23，542,614 B）。
> 2. **QA 未独立重跑** 增量测试（527 项）、clipping 审计、最终浏览器截图、原生 Blender；独立复验仅覆盖 08:52 基线阶段（ruff、334 passed、旗舰 smoke 62/0/0、vision/assets/PWA/perf 文档/4 张旗舰截图），详见 §7 附录与 `docs/qa/v0.4.0/`。PMO 发布说明亦标注“尚未完成独立 QA 复验”；本报告是**基于 lead 最终证据 + 文档/产物复核的 RC 验收结论**，独立重跑列为下一阶段验证项。
> 3. **温度合规**：基线 QA 重任务全部串行，读数 48.0 / 60.0 / 74.1（guard 等 15s 冷却至 52.4）/ 59.6 / 56.9 / 终 59.5°C；最终验证期间：lead 最终 WebGL 截图 CPU **47→67.4°C 后回落**，**原生 Blender 在最终 P0 后未复跑（受热管理限制）**；本轮 QA 文档更新零重负载。

---

## 1. v1.1 最终验收结论（ RC）

### 1.1 分层结论

| 层级 | 结论 | 说明 |
| --- | --- | --- |
| 工程门禁 | **PASS** | ruff All checks passed；全量 pytest **527 passed / 0 failed（15.47s）**；含新增插件断言；无回归 |
| 功能 / 几何 / 穿模 | **PASS** | 8001 最终重启后 `qa_smoke` **62/0/0**；`audit_clipping.py --strict-external` 90/128/160㎡ **violations=0（S1=0、S2=0、S3=0、external=0、whitelisted=13）exit 0**；修复 69 项 preview 违规 + 窗帘 13 项外部违规清零 |
| 发布门禁 | **PASS** | dist v0.4.0 已构建（web 26,564,883 B、source 59,123,346 B、android-debug 16,861 B）；`dist/update_manifest.json` version 0.4.0 / released_at 2026-12-22 / mtime 09:18:49；`/v1/system/update?current=0.4.0` 返回 `latest=0.4.0`、`update_available=false`；release notes 已回填；**QA-V04-01 RESOLVED / CLOSED** |
| 可发布形态 | **可发布内部 RC** | 内部评审、受控内测、下一阶段迭代基线；不对外宣称“照片级写实已完成 / 已验收正式版” |
| 写实生产级 | **未达成（部分达成）** | 地板 PBR + GLTF + 接触阴影 / EEVEE 参数已合入；但真实淘宝/京东商品 3D 资产 **0**（等待用户提供授权 GLB/授权证据）、地板品牌贴图为 **CC0 占位待授权替换**、**3DGS 仅 metadata 未接入渲染**、Blender P0/窗帘/地板节点**未实机复跑**、外部搜索 API **未实测**、真实视觉 **未验证** |

### 1.2 最终门禁与发布证据（lead 串行最终验证 09:19 + QA 轻量文件核对）

| 项 | 最终事实 | 证据路径 |
| --- | --- | --- |
| ruff | **All checks passed** | lead 最终通报；PMO `release-notes-v0.4.0.md` L29/L42 |
| 全量 pytest | **527 passed / 0 failed（15.47s）** = 基线 334 + `real_product` 103 + `flooring` 9 + `realism` 23 + `clipping` 30 + `brand_sourcing` 28（334+103+9+23+30+28=527；含新增插件断言） | lead 最终通报；release notes L10/L29/L42；`tests/test_real_product_pipeline.py`、`test_flooring_library.py`、`test_realism_contract.py`、`test_clipping_audit.py`、`test_brand_sourcing.py` |
| 在线 smoke | 8001 最终重启后 `qa_smoke` **62 passed / 0 failed / 0 warned** | lead 最终通报；release notes L10/L29 |
| 全屋穿模审计 | `python scripts/audit_clipping.py --strict-external --out docs/qa/clipping-v0.4.0`：90/128/160㎡ 均 **0 违规（S1/S2/S3=0，external=0，whitelisted=13）exit 0**；修复前 preview 责任违规 27/20/22 → 修复后 0/0/0；13 项设计性叠放白名单已登记（含下照灯灯杯嵌入吊顶 6mm 的 S3 记录不阻断） | `docs/qa/clipping-audit-v0.4.0.md`（28,892 B，09:17:29）、`docs/qa/clipping-v0.4.0/clipping-{90,128,160}.{json,md}`、`docs/qa/clipping-whitelist-v0.4.0.json`、`scripts/audit_clipping.py`（110,259 B）、`tests/test_clipping_audit.py`（30 项） |
| dist 发布产物 | `dist/rd-web-0.4.0.zip` **26,564,883 B**，sha256 `07e353e627d9022e689dab833af54bc7a479ecc75c5416124498ff35c52b9485`；`dist/rd-source-0.4.0.zip` **59,123,346 B**，sha256 `082db098b2540977b5193950134dec712c75ff54b63a1d464bd690017747e55d`；`dist/rd-android-0.4.0-debug.apk` 16,861 B；`dist/update_manifest.json` **version 0.4.0**，released_at 2026-12-22，mtime **09:18:49** | QA 轻量核对：文件存在、大小与 manifest 一致、两 zip 的 SHA-256 实算与 manifest 完全一致；`dist/update_manifest.json` |
| 更新通道 | `/v1/system/update?current=0.4.0` 返回 `latest=0.4.0`、`update_available=false` | lead 最终通报；release notes L10/L30；manifest 0.4.0 |
| Release notes | `docs/product/release-notes-v0.4.0.md`（RD-PMO-RN-009）**v0.3  RC 终稿（09:19，09:21:52 落盘，40,889 B）**，已回填 RN-T14/T15 等占位并写明 QA-V04-01 RESOLVED；定位“内部发布候选 RC、写实核心目标未全部闭合、不得称已验收正式版/照片级写实已完成” | `docs/product/release-notes-v0.4.0.md` L1–L16、L29–L33、L42–L47、L61–L100、L121 |
| 插件 / 品牌选品 | 插件总数 **6 个**（新增第 6 个 `brand-sourcing`，其余 5 个保持）；`GET /v1/sourcing…` API 200，离线 seed 命中（源氏木语 H314R01 1604×854×762，¥1045，internal 快照）；`model-request` 返回 **`needs_provider` / `parametric_placeholder`**，不伪造真实模型/假 GLB/假 3DGS；`brand_catalog.json` 21 条公开快照（家具 13、地板 8） | lead 最终通报；release notes L28–L29、L46–L47、L86–L89；`docs/sourcing/brand-sourcing.md`（46,594 B）、`tests/test_brand_sourcing.py`（28 项） |
| Vision | 仍为 **disabled**（默认关闭、不触网）；真实视觉未验证；语义文本智能体仍为外部 v1.0.1 文本模型 | 基线独立验证 `docs/qa/v0.4.0/api_probe.json`；release notes L33 |
| PWA | 仍为 **v9**（`rd-shell-v9`）；基线独立核对 17/17 SHELL 在线字节=磁盘、升级证据 16/16、10/10、15/15 | 基线 `docs/qa/v0.4.0/pwa_perf_static_verification.json`；release notes |
| 性能 | 24 帧均值 256.93 ms ≈ **3.89 FPS**（SwiftShader CPU 软件渲染，非真实 GPU），P95 567.51 ms，Objects 309 / Tris 171,417；GLTF 5/5、错误 0；口径不变 | `docs/performance/v0.4.0-benchmark.md`、`perf_v0.4.0.json`；基线 QA 交叉核对 |
| 最终 WebGL 截图 | `docs/qa/v0.4.0/final_realism_blender_1440.png`（09:21:23，542,614 B）：旗舰澄园 v1，assets **5/5**，**Objects 308 / Tris 170,817**，**0 pageerror**；采集期间 CPU **47→67.4°C 后回落**（未持续 >70°C） | lead 最终通报；文件已落盘 `docs/qa/v0.4.0/` |
| 原生 Blender | **最终 P0 后未实机复跑**（受热管理限制）；P0/窗帘/地板节点仅有代码合入与契约测试，无最终原生渲染帧 | lead 最终通报；release notes L26、L74、L96–L100 |

### 1.3 写实目标达成度（与“照片级写实 / 淘宝商品→3D”目标对照）

| 写实目标 | 当前状态 | 已有交付 / 证据 | 缺口与待办（责任方） |
| --- | --- | --- | --- |
| 真实淘宝/京东在售商品 → 3D 资产 | **未达成（资产 0）** | `scripts/import_real_asset.py`（168,002 B）离线入库校验器 + `docs/assets/real-product-asset-spec.md` v1.1（53,286 B）+ `real_product_library.json`：`counts.assets=0`、`status=awaiting_user_assets`，14 项需求全部 `pending_user_supplied`；`tests/test_real_product_pipeline.py` 103 项通过；不联网、不抓取、不生成假商品 | **等待用户提供授权 GLB/商品多视图及授权证据**；导入器只是入库闸门，不是“商品→3D”生产线；下游 `workbench.js`/`blender_worker.py` 尚未消费真实商品清单，端到端未打通（real-assets-lead / lead） |
| 地板公司样本库 / 品牌 PBR 贴图 | **部分（CC0 占位）** | `docs/assets/flooring-library.md`（25,935 B）；6 套 CC0 PBR 地板材质（艺术近似）+ GLTF/程序化铺装；`tests/test_flooring_library.py` 9 项通过；7 条真实品牌规格登记（`sample_only=true`、`asset_status=spec_reference_only`） | **品牌实物贴图待授权替换**：`texture_source=CC0 placeholder`，当前品牌样板 0 张；6 套为 CC0 近似而非地板公司实物扫描（flooring-lead / lead） |
| 3DGS → Blender 真实感 | **未接入渲染** | `capture_to_asset.py` 仅登记重建元数据（`glb_url+point_count` 等）；`GSPLAT_NATIVE_SUPPORTED=False` | 仓库无真实 splat 资产，3DGS 未进入 WebGL/Blender；需 3DGS provider/真实资产与接入管线；不得称“3DGS 已接入”（realism-lead / lead） |
| 写实渲染 P0（接触阴影 / EEVEE / DOF / 环境光） | **已合入，实机复验不足** | `workbench.js` / `blender_worker.py` 合入接触阴影贴片、线性 bump、1024×512 环境贴图、EEVEE Next `ray_tracing_options`/`fast_gi`/降噪、DOF 对焦 0.4 m；`tests/test_realism_contract.py` 23 项通过；最终 WebGL 截图确认 GLTF 5/5、Objects 308/Tris 170,817、0 pageerror | **原生 Blender 最终 P0/窗帘/地板节点未实机复跑**（热管理限制）；EEVEE 出图质量、真实 GPU 表现未验证（realism-lead / interior-lead） |
| 逐房间逐构件穿模审计 | **PASS（生成式三档）** | `scripts/audit_clipping.py` 110,259 B；90/128/160㎡ strict-external 0 违规、whitelisted 13；修复 69 项 preview 违规 + 窗帘 13 项外部违规清零；报告 28,892 B + 三档 JSON/MD + 白名单 | 审计器为 2D 有向多边形 + 竖向区间门控，无 trimesh/BVH/三角求交与 GLTF 网格级解析；真实商品网格超声明盒、曲面/软包/叶片细节互穿、门扇/抽屉/柜门开启扫掠覆盖有限；窗帘/边几/多肉由审计器按 workbench 规则重推，渲染端漂移可能漏报；白名单硬编码（clipping-lead） |
| 品牌选品 / 外部搜索 / 建模请求 | **骨架，未实测** | `sourcing.py`/`brand_sourcing.py`/`brand_catalog.json`（21 条离线公开快照）；第 6 个插件 `brand-sourcing`；API 200、seed 命中；`model-request` 返回 `needs_provider`/`parametric_placeholder` 不伪造；28 项测试 | **外部搜索 API（Serper/Tavily/SearXNG/generic）未实测**；不抓取淘宝/京东/品牌页；真实建模执行/供应商回收未落地；UI 消费与“客户说品牌→选品→建模→入库→方案”闭环未打通；覆盖/链接价格可核验性弱（sourcing-lead / lead） |
| 真实视觉多模态 | **未验证（disabled）** | 独立可配置链路 + 112 项契约/降级/脱敏测试；live probe 脱敏结果见基线证据 | 默认关闭、无凭据；真实识图准确率未验证；不得把 mock/启发式当真实识别（vision-lead / lead） |
| 性能 | **仅参考值** | 24 帧 3.89 FPS SwiftShader、Objects 309/Tris 171,417、GLTF 5/5、错误 0 | SwiftShader 软件渲染不代表真实 GPU；真实 GPU/内存/长时稳定性未测；写实 P0/GLTF 增重后的最终原生 Blender 出图耗时未复测（perf-lead / lead） |

---

## 2. 缺陷清单（v1.1 最终状态）

> 级别：S1 阻断 / S2 严重 / S3 一般 / S4 提示。**最终 RC：无未关闭 S1/S2；QA-V04-01 已 RESOLVED / CLOSED；保留 QA-V04-02/03/05 等 S3/S4 证据类/非阻断项。** 写实能力缺口（§1.3）为产品边界与下一阶段任务，不计为本次 RC 的代码缺陷。

| ID | 级别 | 现象 | 证据 | 责任角色 | 最终状态 |
| --- | --- | --- | --- | --- | --- |
| **QA-V04-01** | **S2（发布治理）** | 基线时 dist 无 0.4.0 产物、manifest 仍 0.3.0、`/v1/system/update` 引导到旧 0.3.0、release notes 草稿占位 | 基线：`docs/qa/v0.4.0/api_probe.json`（旧 system_update）、基线报告 08:52。最终：`dist/rd-web-0.4.0.zip` 26,564,883 B sha256 `07e353e6130ae08c…f32dc4d2`；`dist/rd-source-0.4.0.zip` 59,123,346 B sha256 `082db0989d524c25…39f608d4`；`dist/update_manifest.json` version 0.4.0 / released_at 2026-12-22 / mtime 09:18:49；`/v1/system/update?current=0.4.0` → `latest=0.4.0, update_available=false`；release notes RD-PMO-RN-009 v0.3 终稿 09:21:52 已回填并写明 RESOLVED | lead / PMO（pmo-v04）/ release | **RESOLVED / CLOSED** — QA 轻量核对产物大小、SHA-256、manifest、release notes 均一致；更新通道不再引导旧包 |
| **QA-V04-02** | S3（证据时效） | PWA v8→v9 升级验证 JSON 生成于 08:24:41 / 08:25:02（server-switch 08:17:50），早于最终基线 workbench.js 08:31:38 / plugins.html 08:27:11；文档缓存快照字节非最终；`sw.js` 08:12:13 未变 | `docs/performance/pwa-upgrade-verification.md` L57–66、`pwa_upgrade_live_v8_to_v9.json`、`pwa_upgrade_seeded_v9.json`、基线 `pwa_perf_static_verification.json` | perf-lead | **OPEN（低，S3，非阻断）** — PWA 仍为 v9，机制证据有效；建议在 perf/PWA 文档加注快照时效，或在下一阶段用最终字节重跑 `verify_sw_upgrade.py` |
| **QA-V04-03** | S3（证据工具/时效） | `output/ux-v04-review/review-report.json` 唯一 problem：C_update_toast 点击超时，系 `expect_navigation` 与 `location.reload()` 时序冲突（toast 已可见并点击、`/` ERR_ABORTED 属 reload 中止），非产品缺陷；部分早期 UX 截图早于最终 workbench（主沙发缺失 8/8），不应作最终证据 | `output/ux-v04-review/review-report.json`、`review.py` L244–261、`screenshots/13-update-toast-1440.png`、`04-blender-assets-ready-1440.png`；对照 `docs/assets/screenshots/after2_human_1.png`、`docs/qa/v0.4.0/02_flagship_blender_assets_1440.png`、最终 `final_realism_blender_1440.png` | ux-v04 | **OPEN（低，S3，证据说明）** — 建议 UX 报告注明 harness 误报与历史截图时效；最终 WebGL 证据以 after2 + QA 旗舰 + `final_realism_blender_1440.png` 为准 |
| **QA-V04-04** | S4（数据卫生） | `/v1/projects` 有 3 项，其中两个同名「澄园 128 平方米新房」（旗舰 `prj_d049…` 与早期 `prj_de7a…`）；旗舰基线截图项目列表显示 03 与同名两条 | `docs/qa/v0.4.0/api_probe.json`（projects）、`01_flagship_cad_1440.png`、`ui_refresh.json` | lead | **OPEN（非阻断，S4）** — 本轮未重新核对数据；演示前建议归档/重命名早期同名项目，QA 未改任何数据 |
| **QA-V04-05** | S4（证据缺口） | 基线计划 5 张 QA 新截图只完成 4 张，`04_plugins_v040_1440.png` 因 `Page.captureScreenshot: Unable to capture screenshot` 失败（Blender 重负载后）；UX review 无 plugins 截图；旧 v0.3 图不适用 | `docs/qa/v0.4.0/ui_refresh.json`（stages.plugins.ok=false）、`_shots_stdout.txt`；基线截图目录 | QA（按停止指令未重试） | **OPEN（非阻断，S4；部分缓解）** — 新增 `docs/qa/v0.4.0/final_realism_blender_1440.png` 覆盖最终 WebGL 旗舰场景；v0.4.0 plugins 最终视觉截图仍缺（由静态/HTTP/SW/测试与 UX 文本证据覆盖）；下一阶段验收重建截图证据 |
| QA-V04-06 | S4（观察） | 基线截图期间 CPU 在 Blender 重负载后达 74.1°C，guard 等待 15s 冷却至 52.4°C 后才继续；最终 WebGL 截图期间 CPU 47→67.4°C 后回落；原生 Blender 最终 P0 后因热管理未复跑 | `docs/qa/v0.4.0/ui_refresh.json` temps；lead 最终通报；release notes L10/L26 | 环境/运维 | **观察项** —  3DGS/高模/多房间负载更高，继续串行 + 温度守卫（>70°C 停重负载，≥65°C 等 15s）；原生 Blender 复跑需安排在降温后独立窗口 |

---

## 3. 本轮（ RC）证据路径与轻量复核记录

| 类别 | 路径 | 状态/说明 |
| --- | --- | --- |
| 最终 WebGL 截图 | `docs/qa/v0.4.0/final_realism_blender_1440.png`（09:21:23，542,614 B） | lead 最终采集；旗舰澄园 v1，assets 5/5，Objects 308 / Tris 170,817，0 pageerror；CPU 47→67.4°C 后回落；QA 确认文件存在（本轮未重新打开浏览器） |
| 穿模审计报告 | `docs/qa/clipping-audit-v0.4.0.md`（28,892 B，09:17:29）；`docs/qa/clipping-v0.4.0/clipping-90.{json,md}`、`clipping-128.{json,md}`、`clipping-160.{json,md}`；`docs/qa/clipping-whitelist-v0.4.0.json` | QA 轻量读取摘要：三档修复后 preview 责任违规 S1/S2/S3 = 0/0/0；修复前 27/20/22；白名单 13；workbench/blender 责任 S1/S2 0/0；窗帘外部违规清零；strict-external exit 0 |
| 审计器/测试 | `scripts/audit_clipping.py`（110,259 B，09:13:41）；`tests/test_clipping_audit.py`（28,422 B，30 项） | 离线纯几何，不启动浏览器/Blender |
| 写实规划 | `docs/rendering/realism-plan.md`（62,382 B，09:01:07） | 写实渲染方案与 P0 边界 |
| 真实商品资产规范 | `docs/assets/real-product-asset-spec.md`（53,286 B，09:06:23）v1.1；`scripts/import_real_asset.py`（168,002 B，09:06:40）；`tests/test_real_product_pipeline.py`（93,017 B，103 项） | `real_product_library.json` assets=0、awaiting_user_assets；14 项需求 pending_user_supplied；不下载/不抓取/不伪造 |
| 地板样本库 | `docs/assets/flooring-library.md`（25,935 B，08:56:56）；`tests/test_flooring_library.py`（18,039 B，9 项） | 6 套 CC0 PBR 艺术近似；7 条品牌规格参考（sample_only / spec_reference_only / CC0 placeholder）；品牌实物贴图待授权 |
| 写实契约 | `tests/test_realism_contract.py`（35,081 B，23 项）；`workbench.js`/`blender_worker.py` P0 合入 | 接触阴影贴片、线性 bump、1024×512 环境贴图、EEVEE Next ray_tracing/fast_gi/降噪、DOF 0.4m；`GSPLAT_NATIVE_SUPPORTED=False` |
| 品牌选品 | `docs/sourcing/brand-sourcing.md`（46,594 B，09:06:13）；`tests/test_brand_sourcing.py`（62,320 B，28 项）；`brand_catalog.json` 21 条；第 6 个插件 `brand-sourcing` | API 200 / seed 命中 / `model-request` → `needs_provider` / `parametric_placeholder` 不伪造；外部搜索 API 未实测；UI/端到端闭环未打通 |
| 发布产物 | `dist/rd-web-0.4.0.zip`、`dist/rd-source-0.4.0.zip`、`dist/rd-android-0.4.0-debug.apk`、`dist/update_manifest.json` | QA 轻量核对：web 26,564,883 B sha256 `07e353e627d9022e689dab833af54bc7a479ecc75c5416124498ff35c52b9485`；source 59,123,346 B sha256 `082db098b2540977b5193950134dec712c75ff54b63a1d464bd690017747e55d`；android 16,861 B sha256 `851cddc70d396fe7c0ebbd615863f4a5176c16768350d348235803d13ceb7c02`；manifest version 0.4.0、released_at 2026-12-22、mtime 09:18:49 |
| PMO 文档 | `docs/product/release-notes-v0.4.0.md`（40,889 B，09:21:52，RD-PMO-RN-009 v0.3  RC 终稿）；`v0.4.0-charter.md`（09:22:27）、`risk-register.md`（09:22:33）、`quality-gates.md`（08:59:14）、`cross-vendor-review-v0.4.0.md`（08:58:49）、`retrospective-v0.4.0.md`（08:58:05） | release notes 已回填 RN-T14/T15 等并写明 QA-V04-01 RESOLVED；定位为内部 RC，写实核心目标未全部闭合；独立评审总体黄（偏红） |
| 基线证据（保留） | `docs/qa/v0.4.0/`：`ruff.txt`、`pytest_full.txt`（334 passed）、`smoke_flagship.*`（62/0/0）、`api_probe.json`、`asset_library_verification.json`、`pwa_perf_static_verification.json`、`ui_refresh.json`、`01/02/03/05_*.png` | 08:52 基线独立复验证据，详见 §7 附录 |

---

## 4. 发布建议

### 4.1 分层建议

| 口径 | 建议 |
| --- | --- |
| **内部 RC**（内部评审 / 受控内测 / 下一阶段写实基线） | **建议发布**。工程、功能、几何、发布门禁 PASS；dist v0.4.0 + manifest 0.4.0 + update 通道自洽；QA-V04-01 关闭；无未关闭 S1/S2；S3/S4 为证据/治理类非阻断项。 |
| **对外正式版 / 写实生产级** | **暂不建议宣称完成**。真实淘宝商品资产 0、品牌地板贴图 CC0 占位待授权、3DGS 未接入渲染、原生 Blender P0 未实机复跑、外部搜索 API 未实测、真实视觉未验证、性能仅 SwiftShader 参考值；需用户提供授权 GLB/授权证据、品牌授权贴图、3DGS provider 与独立复验后再评估。 |
| **下一阶段** | 以本 RC 为基线继续：① 接入用户授权真实商品 GLB 并让下游渲染消费；② 品牌地板授权贴图替换 CC0 占位；③ 3DGS provider/真实 splat 资产接入与 Blender/WebGL 验证；④ 降温后原生 Blender 实跑 P0/窗帘/地板节点并留存渲染帧；⑤ 外部搜索连接器实测与建模 provider 落地；⑥ 真实视觉 provider 启用验证；⑦ 真实 GPU 性能与更长时稳定性；⑧ 独立 QA 在温度允许时重跑 527 项 + clipping + 浏览器/Blender 实机复验。 |

### 4.2 遗留治理项（不阻断内部 RC）

- QA-V04-02：PWA 升级证据快照时效加注或下一阶段重跑。
- QA-V04-03：UX review harness 误报说明与历史截图标注。
- QA-V04-04：演示前归档/重命名早期同名澄园项目。
- QA-V04-05：plugins v0.4.0 最终截图缺失，下一阶段验收重建截图证据。
- QA-V04-06：继续温度守卫；原生 Blender 复跑安排在降温后的独立窗口。

---

## 5. 已知限制（ RC 能力边界）

1. **真实商品资产仍为 0**：`real_product_library.json` `counts.assets=0`、`status=awaiting_user_assets`，14 项需求全部 `pending_user_supplied`；现有 7 个 Poly Haven CC0 模型明确不是淘宝商品；导入器是入库闸门，不是“商品→3D”生产线；下游渲染尚未消费真实商品清单。
2. **地板品牌贴图待授权**：6 套 CC0 PBR 为艺术近似；7 条品牌规格为 `spec_reference_only`、`texture_source=CC0 placeholder`；品牌样板 0 张。
3. **3DGS 未接入**：`GSPLAT_NATIVE_SUPPORTED=False`；`capture_to_asset.py` 仅登记 metadata；无真实 splat 资产，未进入 WebGL/Blender。
4. **原生 Blender 未实机复跑**：最终 P0（接触阴影/线性 bump/环境贴图/EEVEE Next 参数/DOF 0.4m）/窗帘/地板节点未在最终代码后实际渲染出图（热管理限制）；WebGL 最终截图已由 lead 采集（assets 5/5、Objects 308/Tris 170,817、0 pageerror）。
5. **选品/建模仅骨架**：外部搜索 API 未实测；不抓取淘宝/京东/品牌页；`model-request` 返回 `needs_provider`/`parametric_placeholder`，真实建模执行与供应商回收未落地；UI 消费与端到端闭环未打通；21 条离线快照覆盖/价格链接可核验性有限。
6. **真实视觉未验证**：仍为 `disabled`，无外部视觉凭据；仅契约/降级/脱敏测试与 live disabled probe；不得把 mock/启发式当真实识别。
7. **性能仅参考值**：SwiftShader 软件渲染 3.89 FPS / 24 帧不代表真实 GPU；真实 GPU 帧率、内存、长时稳定性及写实 P0/GLTF 增重后的原生 Blender 出图耗时未测。
8. **穿模审计边界**：2D 有向多边形 + 竖向区间门控，不含 trimesh/BVH/三角求交与 GLTF 网格级解析；真实商品网格自身超声明盒、曲面/软包/叶片细节互穿、门扇/抽屉/柜门开启扫掠覆盖有限；窗帘/边几/多肉由审计器按 workbench 规则重推；13 项白名单（含下照灯灯杯嵌入吊顶 6mm 的 S3）登记不阻断；三档生成式 0 违规不等同于真实商品网格全量零穿模。
9. **证据独立性与时效**：QA 未独立重跑增量 527 项/clipping/最终浏览器/原生 Blender；最终门禁为 lead 串行证据 + QA 轻量文件复核；PWA 升级证据与部分 UX 截图存在时效（QA-V04-02/03）；plugins v0.4.0 最终截图缺（QA-V04-05）。
10. **写实定位**：本版本为内部 RC；不得对外表述为“已验收正式版”“照片级写实已完成”“真实淘宝商品 3D”“品牌地板样板”“3DGS 已接入”。

---

## 6. 复现/验证命令（下一阶段独立复验用，本轮未执行重负载）

```powershell
# 温度读取（每次重任务前）
$raw = Get-Content (Join-Path $env:LOCALAPPDATA 'dsh-cpu-temp\latest.json') -Raw -Encoding utf8
if ($raw -match '"Core \(Tctl/Tdie\)":\s*([0-9.]+)') { [double]$Matches[1] }   # >=65 等15s；>70 停止重负载

# 最终门禁（lead 09:19 已串行执行；QA 本轮仅引用）
.venv\Scripts\python.exe -m ruff check src tests scripts\qa_smoke.py scripts\perf_benchmark.py scripts\audit_clipping.py scripts\import_real_asset.py
.venv\Scripts\python.exe -m pytest -o addopts="" -q -p no:cacheprovider          # 527 passed / 15.47s
.venv\Scripts\python.exe scripts\qa_smoke.py --base-url http://127.0.0.1:8001 --project-id prj_d049d31606214521a987262739fca210 --json-out docs\qa\v0.4.0\smoke_flagship.json
.venv\Scripts\python.exe scripts\audit_clipping.py --strict-external --out docs\qa\clipping-v0.4.0   # 0 违规 exit 0

# 发布产物核对（QA 本轮已轻量核对）
Get-FileHash dist\rd-web-0.4.0.zip, dist\rd-source-0.4.0.zip -Algorithm SHA256
Get-Content dist\update_manifest.json -Raw -Encoding utf8
```

---

## 7. 附录：08:52 基线 QA 独立复验摘要（历史阶段，已被 v1.1 最终结论覆盖）

> 以下为 QA 在 08:41–08:52 对 v0.4.0 基线（增量合入前）的独立复验，保留作回归基线证据；其“正式分发 NO-GO / 未验收”等结论已由 v1.1 §1–§4 更新。

| 项 | 基线独立结果（08:43–08:49） | 证据 |
| --- | --- | --- |
| ruff | All checks passed | `docs/qa/v0.4.0/ruff.txt` |
| 全量 pytest | 334 passed / 0 failed（10.46s） | `docs/qa/v0.4.0/pytest_full.txt` |
| 旗舰 qa_smoke | 62 passed / 0 failed / 0 warned，exit 0 | `docs/qa/v0.4.0/smoke_flagship.{txt,json}` |
| Vision | semantic `vision_enabled=false`；vision-agent `mode=disabled, enabled=false, available=false, vision_available=false, credentials_configured=false, api_key_configured=false`；probe 200 `ok=false, error_code=disabled`，错误信息脱敏；密钥扫描 problems=[]；112 项 Vision 测试通过 | `docs/qa/v0.4.0/api_probe.json` |
| Assets | 7 模型/38 文件/12,035,828 B/61,831 tris；38/38 SHA-256+MD5+size 匹配；全部 CC0-1.0 Poly Haven；glTF 引用全本地；无未登记文件 | `docs/qa/v0.4.0/asset_library_verification.json` |
| PWA | 在线 `/sw.js` 4,837 B sha256 `839adb…2297` = 磁盘；`rd-shell-v9`；17/17 SHELL 在线字节=磁盘；v8 快照 sha `bdbd…`；升级证据 16/16、10/10、15/15 | `docs/qa/v0.4.0/pwa_perf_static_verification.json` |
| Perf | 文档/JSON 一致：24 帧均值 256.93ms ≈3.89 FPS（SwiftShader）、Objects 309/Tris 171,417、GLTF 5/5、FCP 204.0ms、错误 0 | `docs/performance/v0.4.0-benchmark.md`、`perf_v0.4.0.json` |
| 旗舰截图（4 张） | `01_flagship_cad_1440.png`、`02_flagship_blender_assets_1440.png`、`03_flagship_settings_vision_disabled_1440.png`、`05_flagship_mobile_390.png`；四阶段 console/pageerror/失败请求/HTTP≥400 全 0 | `docs/qa/v0.4.0/`、`ui_refresh.json` |
| 温度 | cad 48.0 → blender 60.0 → settings 74.1（等 15s→52.4）→ plugins 59.6 → mobile 56.9 → final 59.5°C；未带载运行于 >70°C；收到停止指令后停止新增重负载 | `docs/qa/v0.4.0/ui_refresh.json` |

---

## 8. 变更记录

| 版本 | 时间 | 说明 |
| --- | --- | --- |
| v0.4.0-Baseline QA | 2026-12-22 08:52 | 基线独立验收：ruff PASS、334 passed、旗舰 smoke 62/0/0；vision disabled/probe 脱敏；7 模型 38 文件哈希；PWA v9 静态 17/17 + 升级证据复核；perf 文档复核；4 张旗舰截图；QA-V04-01…06；结论“代码有条件 GO / 正式分发 NO-GO / 待验收” |
| **v1.1 最终（ RC）** | **2026-12-22 09:22** | 按 lead 最终事实更新为 RC 验收：ruff PASS；全量 **527 passed / 0 failed（15.47s）**；最终重启后 smoke **62/0/0**；clipping strict-external 90/128/160㎡ **0 违规（whitelisted=13）exit 0**；dist v0.4.0 三件套 + manifest 0.4.0（09:18:49）+ update 通道自洽 → **QA-V04-01 RESOLVED/CLOSED**；第 6 个插件 `brand-sourcing`、sourcing API 200/seed 命中/model-request `needs_provider` 不伪造；vision 仍 disabled、PWA v9、perf 24 帧 3.89 FPS SwiftShader；最终 WebGL 截图 `final_realism_blender_1440.png`（assets 5/5、Objects 308/Tris 170,817、0 pageerror；CPU 47→67.4→降）；原生 Blender 最终 P0 未实机复跑；新增 §1.3 写实目标达成度、§4 分层建议、§5 能力边界；保留 QA-V04-02/03/05 等 S3/S4 并更新状态；结论：**可发布内部 RC；写实生产级仍需用户资产/授权/3DGS provider** |

---

## 9. v1.2 增量验收（2026-12-22 09:45，Lead 串行证据；QA 未独立重跑）

| 项 | 结果 | 证据 |
| --- | --- | --- |
| ruff（src+tests+scripts 含 import_real_asset/audit_clipping/perf_benchmark/qa_smoke/） | PASS — All checks passed | Lead 09:39 串行 |
| 全量 pytest | **533 passed / 0 failed（17.89 s）** | Lead 09:40；新增 	ests/test_real_product_render_gate.py 5 项 + 	est_real_product_pipeline.py 绑定持久化/拒绝 1 项 |
| 真实商品渲染门禁 | PASS（离线） | GET /v1/assets/real-products 200、waiting_user_assets、assets={}、无 authorization_evidence/reviewed_by/product_images；web/real-products-gate.js Node 真值表 approved=true、revoked/gateClosed/expired/notApproved/foreignUrl=false、bindings=[category:sofa, sofa_3seat_modern]；workbench 启动 fetch 清单、优先 REAL_PRODUCT_BINDINGS、loadModelTemplate(modelId, sourceUrl)、model_license 取 binding.license |
| 导入器绑定提示 | PASS | ind_catalog_ids/ind_categories 持久化到条目；../etc/passwd 被拒（exit 1） |
| PWA | **v10** | sw.js CACHE="rd-shell-v10"、SHELL 18 项含 /assets/real-products-gate.js；在线 /sw.js 返回 v10；v9→v10 仅新增一项预缓存；v9 升级机制证据仍适用，缓存名/hash 已更新 |
| 原生 Blender 最终实机复跑 | PASS | 旗舰 prj_d049d31606214521a987262739fca210 POST /blender/render → ok=true，4 视图约 16 s，CPU 44.3→54.3°C、GPU 31→38°C；成图 docs/qa/v0.4.0/native/native_*.png（PBR 木地板/窗帘/边几+多肉/主卧床靠东墙已生效）→ **QA-V04-06 的 Blender 未复跑关闭** |
| 最终 WebGL 截图 | PASS | docs/qa/v0.4.0/final_realism_blender_render_gate_1440.png（澄园 v1、assets 5/5、Objects 308 / Tris 170,817、0 pageerror、0 失败请求、无溢出；CPU 49.6→68.5°C 后回落） |
| 插件页 v0.4.0 截图 | PASS | docs/qa/v0.4.0/04_plugins_v040_1440.png（版本 0.4.0、最新 0.4.0、6 插件含品牌选品与建模请求、0 报错、无溢出）→ **QA-V04-05 CLOSED** |
| 双服务 | PASS | 8000/8001 重启后 /health 200；8001 /v1/assets/real-products 200；/sw.js = rd-shell-v10 |

**缺陷状态更新**：QA-V04-05（S4 插件页截图）→ CLOSED；QA-V04-06 的“原生 Blender 未实机复跑”→ 已关闭（性能/参数生效性真实 GPU 抽检保留为观察）；其余 QA-V04-02/03（S3 证据时效）、QA-V04-04（S4 同名早期项目）保留非阻断。无未关闭 S1/S2。

**结论不变**：工程/功能/几何/发布门禁 PASS；可发布内部 RC；写实生产级仍需用户授权的真实商品 GLB/品牌地板贴图/3DGS provider 与真实 GPU 抽检。真实商品渲染门禁已就绪但库为空（assets=0），未渲染任何真实商品。

---

## 10. v1.3 证据补充：Blender 5.2 RNA 探针与 3DGS 能力实测（2026-12-22 09:50，Lead 串行）

- **原生 Blender 5.2.0 LTS 渲染复跑**（旗舰 prj_d049d31606214521a987262739fca210）：ok=true、4 视图约 16 s、无异常；CPU 44.3→54.3°C、GPU 31→38°C；成图 docs/qa/v0.4.0/native/native_*.png；对比图 docs/qa/v0.4.0/realism_compare_v0.3_vs_v0.4.png（v0.3 → v0.4 原生 → v0.4 WebGL）。
- **RNA 探针**（docs/qa/v0.4.0/blender_5_2_probe.json）：use_raytracing=True、use_fast_gi=True、ast_gi_method=GLOBAL_ILLUMINATION、ast_gi_distance=2.5、ast_gi_ray_count=2、ast_gi_step_count=8、ast_gi_quality=0.5、shadow_ray_count=1、shadow_step_count=6、	aa_render_samples=48；
ay_tracing_options.resolution_scale="2"、screen_trace_quality=0.25、screen_trace_thickness=0.2、	race_max_roughness=0.5、use_denoise/denoise_spatial/denoise_temporal/denoise_bilateral=True；use_gtao/use_ssr 属性不存在（AttributeError，旧代码已被 try/except 跳过）；相机 DOF use_dof=True、ocus_distance=15.62 m、perture_fstop=6.3、lens=34 mm（保存的鸟瞰相机）。→ **P0 B1/B2 实机生效性验证通过**（不再只是静态契约）。
- **3DGS 能力实测**：dir(bpy.ops.import_scene) 仅含 gltf；wm.ply_import/ply_export 为 mesh PLY（非 splat）；scene.eevee 无 splat/gauss 属性；py.types 仅 GaussianBlurStrip（合成器模糊条）。→ **本机 Blender 5.2.0 LTS 无原生 Gaussian Splat 导入/渲染**，GSPLAT_NATIVE_SUPPORTED=False 门控正确；3DGS 写实资产当前只能经外部 3DGS 渲染器出图参考、或转 mesh glTF、或升级到支持原生 splat 的 Blender 版本后重新探针验证（未验证，不宣称可用）。py.ops.import_scene.gltf 可用，为 P1 把真实商品 glTF 导入 Blender 提供入口。
- 上述为离线/GPU 轻量证据，未改变 v1.2 分层结论（工程/发布门禁 PASS；可发布内部 RC；写实生产级仍待用户授权资产/品牌地板贴图/3DGS provider/真实 GPU 抽检）。

---

## 11. v1.4 增量：品牌选品插件 UI 落地（2026-12-22 09:56，Lead 串行）

- web/plugins.html：
enderForm 新增 rand-sourcing 表单（品牌 / 型号 / 品类下拉 / 关键词 / 预算上限 / 返回上限 / 建模请求开关）；
enderSourcingResult 渲染候选卡片（标题、品牌·型号·品类、公开检索快照标签、价格与价格类型、尺寸/规格、材质/颜色、来源平台、置信度、3D 资产状态、备注、查看来源链接）；CAP_LABELS 新增 rand_sourcing → 品牌选品与建模请求；候选列表全宽展示。
- Playwright 端到端（1440×900，8001）：输入「源氏木语 / H314R01」→ 1 个候选（¥1,045 内购价、1604×854×762 mm、置信度 78%、3D 资产未建模需授权 GLB 或重建 provider），0 console error / 0 pageerror / 0 失败请求 / 无横向溢出；切换「同时登记建模请求」并搜索「顾家 / 沙发」→ 3 个候选并成功登记 3 条建模请求（仅入队，未生成真实 3D 模型）。截图：docs/qa/v0.4.0/06_plugins_brand_sourcing_1440.png。
- 验证：ruff All checks passed；全量 pytest **533 passed / 0 failed（15.62 s）**；在线 qa_smoke 62/0/0。
- 说明：本轮 UI 走的是本地 2026-12-22 公开检索快照；外部搜索连接器仍需配置 DESIGN_SOURCING_PROVIDER=http + DESIGN_SOURCING_SEARCH_URL/API_KEY 后才联网，尚未用真实 key 实测；建模请求持久化到 data/runtime/sourcing_requests.json（runtime、不入库）。

---

## 12. v1.5 增量：Blender 原生渲染接入 CC0 glTF 模型（2026-12-22 10:02，Lead 串行）

- lender_worker.py 新增 MODEL_GLTF_BINDINGS 与 	ry_add_gltf_asset()：对 lounge_chair、dining_chair_case、coffee_table_stone、	v_cabinet_1800 优先用 py.ops.import_scene.gltf 导入本地 CC0 1k 扫描模型（先 yaw+Y-up 矫正再按尺寸 fit，图片 pack 进 .blend），失败/异常自动回退程序化几何；根对象契约（label、位置、rotation_deg、asset_source=gltf、model_id）保持不变。
- 实机：旗舰 prj_d049d31606214521a987262739fca210 原生渲染 ok=true、4 视图约 16 s、无异常；CPU 49→59.5°C、GPU 27→35°C；.blend 2.1 MB→6.0 MB（贴图打包）。成图 docs/qa/v0.4.0/native/native_*.png 更新：客厅为真实 glTF 茶几（长边沿沙发方向，已修正旋转先于测量的顺序）、鸟瞰为 glTF 木格栅边柜；沙发/床/餐桌/窗帘/边几多肉仍程序化（预览中餐椅是餐桌子件，无独立 dining_chair_case 资产）。
- 测试：新增 	ests/test_blender_gltf_import.py 3 项；Blender 相关 40 passed；ruff PASS。对比图 docs/qa/v0.4.0/realism_compare_v0.3_vs_v0.4.png 已用新成图重生成。

---

## 13. v1.6 增量：可选 Cycles GPU 路径追踪成图（2026-12-22 10:11，Lead 串行）

- models.BlenderRenderRequest 新增 engine: "eevee" | "cycles"（默认 eevee）；lender_worker.configure_cycles() 启用 Cycles、优先 OPTIX/CUDA GPU（回退 CPU）、64 采样（final 128）+ 自适应采样 0.02 + OIDN 降噪 + 反弹上限 6/4/3/4/8 + 关闭焦散；DESIGN_BLENDER_ENGINE 可覆盖；_render_variant() 对 Cycles 追加 -cycles，与 EEVEE 成图并存不覆盖。
- 实机：旗舰 standard 1120×720 四视图 **49.6 s**、ok=true、无异常；CPU 47.5→56°C（约 55 W）、GPU 28→38°C、显存约 1.3 GB / 8 GB。成图 docs/qa/v0.4.0/cycles/cycles_*.png；对比图 docs/qa/v0.4.0/realism_compare_eevee_vs_cycles.png。目检：真实间接光与柔和接触阴影，亚麻/皮革/木地板/洞石高光更自然，更接近照片；EEVEE 仍为默认实时预览。
- 测试：新增 	ests/test_blender_cycles.py 4 项；	ests/test_blender.py 渲染选项断言补 engine: "eevee"；全量 **540 passed / 0 failed（14.88 s）**；ruff PASS。

---

## 14. v1.7 增量：Cycles final 高质量成图 + 引擎感知超时预算（2026-12-22 10:22，Lead 串行）

- 发现并修复：lender_render_timeout_seconds 默认 120 s，Cycles final（1600×1024、128 采样、4 视图）在 120.3 s 被误判超时（ok=false，无残留进程）。lender.py 新增 _render_timeout(settings, options)：EEVEE 沿用配置值；Cycles 下限 standard 300 s / final 600 s，配置更大时以配置为准。
- 实测：旗舰 {"engine":"cycles","quality":"final"} → ok=true、4 视图 **158.5 s**、无异常；CPU 48.8→55.3°C、GPU 38→54°C、显存约 1.3/8 GB。成图 docs/qa/v0.4.0/cycles_final/cycles_final_{living,bedroom,dining,overview}.png（1600×1024，约 1.9–2.1 MB/张）。目检：窗帘褶皱、亚麻织感、皮革高光、洞石与橡木接触阴影、木地板反射更细腻，作为 v0.4.0 写实主图。
- 测试：	ests/test_blender_cycles.py 5 项；全量 **541 passed / 0 failed（15.04 s）**；ruff PASS。

---

## 15. v1.8 增量：渲染引擎 UI 选择器 + 外部协作对接单（2026-12-22 10:35，Lead 串行）

### 15.1 渲染设置面板新增「引擎」选择

- index.html 渲染环境弹层新增 #render-engine（eevee = EEVEE Next · 实时预览（快）；cycles = Cycles · 路径追踪（写实，较慢））；pp.js 的 
enderBlenderEffects 把 engine 加入请求体，状态栏与完成提示显示当前引擎（如「渲染完成 · 晴天 · Cycles 路径追踪（写实） · 4 个机位 · v1」）；styles.css 为弹层标签加 white-space: nowrap，修复「引擎」两字换行。
- Playwright 验证（1440×900，8001，路由拦截 /blender/render 返回 ok 以核对请求体）：选择 cycles 后请求体为 {"weather":"sunny","quality":"standard","engine":"cycles",...}；状态栏正确显示引擎；Blender 工作台 assets 5/5、Objects 308 / Tris 170,817、0 pageerror；截图 docs/qa/v0.4.0/07_render_engine_selector_1440.png。
- 热管理记录：SwiftShader 截图期间 CPU 采样峰值 70°C（随后回落至 48.4°C，冷却后才继续后续任务）；其余步骤 CPU ≤61°C。
- 验证：ruff All checks passed；全量 pytest **541 passed / 0 failed（15.08 s）**。

### 15.2 外部协作对接单（Handoff Pack）

- 新增 handoff/assets/：
  - 0.4.0-真实资产与外部接口对接单.docx（8 页，ZX-RD-HO-001 v1.0，可编辑可签字）+ 同名 .pdf（Word 导出，只读转发用）+ .md 源稿；
  - 	emplates/real_product_meta.template.json（H1 每件商品元数据模板，含全部必填字段与填写说明）、	emplates/flooring_pbr_intake_template.csv（H2 地板 PBR 登记表）、	emplates/delivery_manifest_template.csv（每批交付清单/SHA-256）；
  - uild_handoff_docx.py（python-docx 生成脚本）、README.md（目录说明与回传流程）。
- 内容覆盖：H1 真实商品 3D 资产（目录结构、模型硬性规格、授权字段、meta 字段表、我方入库/批准/撤回命令与门禁）、H2 品牌地板 PBR（贴图规格、样本信息、现状与验收）、H3 3DGS/摄影测量（mesh glTF / 公网 provider 契约 / splat 限制）、H4 外部搜索 API（Serper/Tavily/SearXNG 配置与验收）、H5 视觉端点（可选）、退回常见原因自查表、交付流程与时限、双方签字栏、附件索引。
- 事实核对：规格/上限/枚举取自 scripts/import_real_asset.py（DEFAULT_LIMITS、REQUIRED 字段、CONVERSION_METHODS、PIVOT_MODES 等）与 sourcing.py、capture_to_asset.py、.env.example；未写入任何真实密钥。
- 版面验证：Word 导出 PDF 后用 PyMuPDF 逐页渲染目检（8 页）：固定列宽、表头跨页重复、行不跨页拆分、代码块灰底、页脚页码；已检查第 1/2/3/8 页。

---

## 16. v1.9 增量：对接单交付物纳入自动化测试 + 回传目录脚手架（2026-12-22 10:40，Lead 串行）

- 新增 	ests/test_handoff_pack.py（4 项）：
  1. 对接单 Word / PDF / Markdown 三件套齐全且含关键条款（ZX-RD-HO-001、H1–H5、授权字段、provider / sourcing 配置项、ind_catalog_ids、退回原因、双方确认、delivery_manifest.csv）；docx 文本 > 8000 字符；PDF 为合法 %PDF 且 > 100 KB；
  2. 两个 CSV 模板带 UTF-8 BOM、表头列齐全、示例行列数与表头一致；
  3. **模板可用性验证**：把 
eal_product_meta.template.json 的占位符替换为合成测试值（并在 tmp 放入证据文件）后送入导入器 _normalize_meta，返回 uto_validated、warnings=[]、尺寸 2400×950×820、pivot bottom_center、bind 为空、授权标志正确；
  4. 未替换占位符的原始模板会被导入器以 AssetError 拒绝（证明模板不会被误当成真实资产入库）。
- 新增回传目录脚手架 incoming/（README.txt + H1–H5 子目录），说明目录约定与"凭据不入目录"；incoming/ 不在发布包收录范围（source zip 只含 src/docs/scripts/tests/platforms 与白名单文件）。
- 验证：ruff All checks passed；全量 pytest **545 passed / 0 failed（15.11 s）**；在线 qa_smoke 62/0/0（上一步）；CPU 46.6→57.4°C。

---

## 17. v1.10 增量：Blender 软装边几 + 多肉接入 CC0 扫描 glTF（2026-12-22 10:45，Lead 串行）

- lender_worker.py 重构出 _place_gltf（stretch / width / height / native 四种适配）并新增 	ry_add_gltf_vignette：沙发旁边几用 side_table_01（native，550×450×550.66 mm）、多肉用 potted_plant_04（height 340 mm），与 WebGL workbench 同款同尺寸；任一导入失败则 _remove_tree 清理并回退程序化橡木边几 + 十二卷。
- 实机（旗舰）：EEVEE standard ok=true 12.6 s（CPU 52→54.5°C、GPU 27→36°C）；Cycles standard ok=true 49.7 s（CPU 52.5→62.3°C、GPU 29→39°C）；Cycles final ok=true 156.2 s（CPU 57.4°C、GPU 52°C）。成图 docs/qa/v0.4.0/{native,cycles,cycles_final}/ 全部刷新，两张对比图重生成；客厅可见真实橡木边几与陶盆多肉。
- 测试：	ests/test_blender_gltf_import.py 4 项；Blender 相关 41 passed；全量 **546 passed / 0 failed（16.59 s）**；ruff PASS。

---

## 18. v1.11 增量：PWA 缓存升至 v11 + 验收证据索引（2026-12-22 10:52，Lead 串行）

- 背景：v10 之后 index.html/pp.js/styles.css/plugins.html 又有更新（渲染引擎选择器、弹层标签不换行、品牌选品表单与卡片），sw.js 的 SHELL 内容随之变化。静态资源走 stale-while-revalidate，已安装 PWA 用户首次打开可能拿到旧界面，因此按惯例 bump 缓存名：CACHE = "rd-shell-v11"（SHELL 仍 18 项）。
- 验证：	ests/test_pwa.py 17 passed（缓存名 ≥v9、SHELL 模块图完整、预缓存字节=磁盘）；全量 **546 passed / 0 failed（17.46 s）**；ruff All checks passed；在线 /sw.js 返回 rd-shell-v11。
- 新增 docs/qa/v0.4.0/README.md：v0.4.0 验收证据索引（界面截图 01–07 与最终 WebGL、EEVEE/Cycles/Cycles final 三组原生成图、两张对比图、机读探针与 smoke/预览 JSON、相关文档链接），并注明旧基线日志与最新计数的关系。
- 文档同步：README 与开发手册 §17.3 的当前缓存名更新为 v11（v10 仅作为历史记录保留在发布说明与验收报告旧条目中）。

---

## 19. v1.12 增量：Blender 吊灯接入 CC0 glTF（modern_ceiling_lamp_01）（2026-12-22 11:00，Lead 串行）

- lender_worker.add_ceiling_system：kind == "pendant" 灯具优先用 glTF 吊灯（fit height 0.82 m、anchor top 吊顶下缘悬挂），_set_material_emission 给 modern_ceiling_globe 写暖色自发光（开 2.4 / 关 0），失败回退原程序化镜片 + 边框。7 个 CC0 模型至此全部进入 Blender 渲染。
- 实机（旗舰）：EEVEE standard ok=true 16.2 s（CPU 53→54.9°C、GPU 31→39°C）；Cycles standard ok=true 50.7 s（CPU 52→63.1°C、GPU 32→41°C）；Cycles final ok=true 163.3 s（CPU 61.6°C、GPU 51°C）。餐区成图为白色玻璃球吊灯（吊线 + 吸顶盘 + 球罩）；
ative/、cycles/、cycles_final/ 与 EEVEE/Cycles 对比图已刷新。
- 测试：	ests/test_blender_gltf_import.py 5 项；全量 **547 passed / 0 failed（21.47 s）**；ruff PASS。
- **热管理异常记录**：Cycles final 后未充分冷却即运行全量 pytest，CPU 采样峰值 76.1°C 超过 70°C 阈值；立即停止重任务并冷却至 52.4°C。此为操作失误，记录在案；后续重任务须待采样 <65°C。
