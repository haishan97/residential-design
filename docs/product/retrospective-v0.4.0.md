# Residential Design v0.4.0 项目复盘记录（内部基线版）

| 项目 | 内容 |
| --- | --- |
| 文档编号 | RD-PMO-RT-010 |
| 版本 | **v0.3（ RC 终稿；2026-12-22 09:19，依据 Lead 最终验证、dist v0.4.0 产物、QA 基线与独立评审）** |
| 编制 | PMO（pmo-v04） |
| 日期 | 2026-12-22 |
| 状态 | 文档化归档复盘（ RC 终稿）；§1–§11 为基线阶段记录（08:52），§12 为 RC 收尾增量（09:19）；Program Lead 审定签收待确认 |
| 关联文档 | [v0.4.0 章程](v0.4.0-charter.md) · [发布说明 v0.4.0](release-notes-v0.4.0.md) · [风险台账](risk-register.md) §6–§8 · [质量门禁](quality-gates.md) §11–§17 · [v0.3.0 复盘](retrospective-v0.3.0.md) · [QA v0.4.0 基线报告](../qa/acceptance-report-v0.4.0.md) |

> 本记录由 PMO 据 QA v0.4.0-Baseline QA（2026-12-22 08:52）、[QA v1.1 最终 RC 验收](../qa/acceptance-report-v0.4.0.md)（09:22）、`docs/qa/v0.4.0/`、`docs/performance/`、Lead 通报（含 09:19 最终验证）、独立评审（08:54–08:58）与 PMO 只读复核整理。§1–§11 记录 08:52 基线阶段（当时为内部基线）；**§12 记录 RC 收尾增量（09:25 同步 QA v1.1 最终与 09:24:39 重建后 manifest）**：dist v0.4.0 已构建、QA-V04-01 RESOLVED / CLOSED、最终验证 527 passed/15.47 s 等；**QA v1.1 最终结论：工程/功能/几何/发布门禁 PASS；可发布内部 RC；写实生产级仍需用户资产/授权/3DGS provider**（基于 Lead 最终证据 + QA 轻量文件复核；独立重跑列下一阶段验证项）；原生 Blender P0 未实机复跑，独立评审黄（偏红），仅作为内部发布候选与下一阶段基线，产品负责人最终验收待确认。

---

## 1. 复盘信息

| 项 | 内容 |
| --- | --- |
| 复盘形式 | 文档化归档复盘（基线冻结版；待 Program Lead 审定签收） |
| 项目启动 | 2026-12-22 08:0x（Lead 立项通报；精确时间未单独记录） |
| QA 基线冻结 | 2026-12-22 08:52（QA v0.4.0-Baseline QA 落盘，基线证据冻结） |
| 目标版本 / 交付定位 | v0.4.0 **内部基线（Baseline）**，不对外分发；非对外发布版 |
| 发布构建 | **未执行 `build_release`；未构建 dist v0.4.0 三件套与 0.4.0 manifest**（内部基线口径；QA-V04-01 S2 OPEN 为对外发布阻断项） |
| 发布结论 | QA 分层结论：**代码与在线体验 通过（有条件 GO）；正式分发/更新通道 暂不建议（NO-GO）； 未验收**。运行时无 S1/S2 功能缺陷；QA-V04-01（S2，发布治理，OPEN）；QA-V04-02/03（S3，OPEN）；QA-V04-04/05/06（S4/观察） |
| 最终验收 | 待产品负责人（用户）确认；Program Lead 签批待确认；未签署前不得称已验收正式版 |
| 参加角色 | Program Lead（lead）、PMO（pmo-v04）、Vision Lead（vision-lead）、Assets Lead（assets-lead）、Performance Lead（perf-lead）、UX v0.4.0（ux-v04）、QA Lead（qa-lead）；新工作流（flooring-lead / real-assets-lead / clipping-lead / realism-lead）不在本次复盘范围 |
| 数据来源 | QA v0.4.0-Baseline QA（08:52）；`docs/qa/v0.4.0/`（ruff、pytest_full、smoke_flagship、api_probe、asset_library_verification、pwa_perf_static_verification、ui_refresh、4 张旗舰截图、preview JSON）；`docs/performance/baseline_v0.3.0.*`、`v0.4.0-benchmark.md`、`perf_v0.4.0.json`、`pwa-upgrade-verification*.md`、`pwa_upgrade_*.json`；Lead 通报（AI-02、方向调整）；各 Lead 事实清单（Vision 08:15、Perf 08:28、UX 08:30）；PMO 08:05–08:10 只读复核 |

---

## 2. 目标 vs 实际（只填有证据的数字）

| 指标 | 基线（v0.3.0 归档 / 立项实测） | v0.4.0 目标 | 实际结果（QA v0.4.0-Baseline QA，08:52） | 证据 | 结论 |
| --- | --- | --- | --- | --- | --- |
| K1 ruff | v0.3.0：`All checks passed!` | 保持通过；范围覆盖新增源码/测试/脚本 | **PASS** — QA 独立 `ruff check src tests scripts/qa_smoke.py scripts/perf_benchmark.py` → `All checks passed!`（08:43:46） | `docs/qa/v0.4.0/ruff.txt` | **达成** |
| K2 全量测试 | 201 passed / 0 failed；发布门禁 17/17；smoke 62/0/0 | 全绿；≥201 + 新增；既有 201 不删不跳不放宽 | **PASS — 334 passed / 0 failed（10.46 s）**（08:44:00；`pytest -o addopts="" -q -p no:cacheprovider`）；构成 201 + Vision 112（89+23）+ Assets 4 + PWA 17；旗舰 smoke **62/0/0 exit 0**（08:44:06） | `docs/qa/v0.4.0/pytest_full.txt`、`smoke_flagship.{txt,json}` | **达成** |
| K3 视觉链路（O1） | 无独立视觉链路；文本智能体 v1.0.1、`vision_enabled=false`；平台视觉模型为空 | 默认 `disabled`；状态/探针脱敏；mock 严格 Schema；失败显式降级不伪造；真实视觉未验证如实披露 | **PASS（契约/降级路径）** — `/v1/system/agent` `vision_enabled=false`；`GET /v1/system/vision-agent` 200 `mode=disabled`、无密钥；`POST /v1/system/vision-agent/probe` 200 `ok=false`、`error_code=disabled`、不触网、无凭据泄露；112 项 Vision 测试通过；**真实多模态提供方在线识别质量未验证**；说明包 `draft_not_published` | `api_probe.json`、`pytest_full.txt`、`vision.py`；QA 报告 §4 第 4–6 项 | **达成（附真实视觉未验证披露）** |
| K4 CC0 资产库与回退（O2） | 无 GLTF 模型库；程序化家具 + PBR；目录 18 材质 / 24 资产 ID | 模型清单来源/作者/CC0/大小/sha256 完整一致；本地 GLTF 加载归一；失败回退程序化并提示；包体增量量化 | **PASS** — 7 模型 / 38 文件 / 12,035,828 B / 61,831 tris；QA 独立 38/38 SHA-256、MD5、size 全匹配、`verified=true`、无未登记文件、全部 CC0-1.0 Poly Haven、glTF 本地相对引用无外链；旗舰 GLTF **5/5 就绪**（茶几、木柜、吊灯、盆栽、边几；主沙发程序化），`#assets-status`「高精度素材库 · 已就绪 5/5」；回退证据 `fallback_all_failed`/`fallback_partial`；`test_asset_library.py` 4 项通过；zip 增量未构建（不适用） | `asset_library_verification.json`、`pwa_perf_static_verification.json`、`ui_refresh.json`、`02_flagship_blender_assets_1440.png`、`docs/assets/README.md` | **达成（基线；zip 增量不适用）** |
| K5 PWA 缓存 v9（O3） | `CACHE = "rd-shell-v8"`；旧缓存场景未验证 | v9；清理旧缓存；`/v1/` 不缓存；`test_pwa.py` 通过；新旧缓存场景有结论 | **PASS（静态/证据复核）** — `sw.js` `rd-shell-v9`（4,837 B，sha256 `839adb…`，SHELL 17，08:12:13 未变）；QA 在线 `/sw.js` 与 17/17 SHELL 字节=磁盘最终文件；`test_pwa.py` 17 项通过；升级证据 live **16/16**（08:24:41，update→激活 3.17 s）、seeded **10/10**（08:25:02）、server-switch **15/15**（08:17:50）；QA 未独立重跑升级脚本；**QA-V04-02（S3 OPEN）**：证据早于最终 workbench.js 08:31:38 / plugins.html 08:27:11，缓存字节快照非最终 | `pwa_perf_static_verification.json`、`docs/performance/pwa_upgrade_*.json`、`pwa-upgrade-verification*.md`；QA 报告 §4 第 10–11 项 | **达成（附 QA-V04-02 证据时效说明）** |
| K6 性能基准（O3） | pytest 10.48–12.71 s；v0.3.0 基线（08:11:30）：FCP 196.0 ms、DCL 251.4 ms、LCP 4,524.0 ms、CLS 0.1651；Objects 460 / Tris 137,230；120 帧平均 316.79 ms（≈3.16 FPS） | 基准报告含环境/首屏/资源/WebGL/帧时间；对比基线；pytest ≤20 s；无未解释回退 | **PASS（文档/JSON 复核，未独立重跑）** — 最终 `final_v0.4.0`（08:40:55）：`/` FCP 204.0 ms（+4.1%）、DCL 259.5 ms（+3.2%）、Load 260.1 ms（+3.3%）、LCP 4,044.0 ms（−10.6%）、CLS 0.1477（−10.5%）；49 请求，有效体积 8,953,907 B（静态 8,881,632 B，其中 3D 7,250,777 B / 25 请求，占首屏有效体积 81.0%）；WebGL Objects 309 / Tris 171,417，24 帧平均帧间隔 256.93 ms（≈3.89 FPS）、P95 567.51 ms；GLTF 5/5；首页/插件页错误 0；**SwiftShader 软件渲染不代表真实 GPU，真实 GPU 未测** | `docs/performance/v0.4.0-benchmark.md`、`perf_v0.4.0.json`、`pwa_perf_static_verification.json`；QA 报告 §4 第 12 项 | **达成（附口径限制：软件渲染、24 帧、QA 未独立重跑）** |
| K7 UX 增量与版本（O4） | 浅暖工作台；版本 0.3.0；无 toast/视觉卡/资产提示 | 新 UI 可见且真实；版本 0.4.0；多视口无溢出无报错；既有 DOM 契约保留 | **PASS（4/5 阶段）** — QA 新拍 4 张旗舰截图（CAD 08:47:14、Blender 08:47:54、设置+视觉 disabled 探针 08:49:00、移动端 390×844 08:49:44）均无 console/pageerror/失败请求/HTTP≥400、无横向溢出；`#app-version=v0.4.0`；后端版本 0.4.0；既有 DOM 契约保留；**plugins v0.4.0 最终截图未生成（QA-V04-05 S4 OPEN）**；UX `C_update_toast` Timeout 为 harness 时序误报（QA-V04-03 S3 OPEN）；早期缺沙发截图为历史过程图 | `ui_refresh.json`、`01/02/03/05_*.png`、`output/ux-v04-review/review-report.json`；QA 报告 §4 第 14–15 项、§5 | **达成（附 QA-V04-03/05 证据说明）** |
| K8 兼容与回滚（O5） | 备份 integrity ok（2 projects）；无 v0.4.0 源快照；AI-03 未执行 | 无破坏性变更；旧 0.3.0 产物/备份完整；源快照/回滚路径明确；正式演练 | **部分达成** — AI-01 备份已复核（integrity ok、2 projects）；无数据库 schema 变更；旧 0.3.0 产物/manifest 原样保留；v0.4.0 未构建对外产物，回退即恢复 v0.3.0 源码/在线版本；**AI-03 正式回滚演练未执行**；v0.4.0 开工前独立源快照未确认；数据卫生 QA-V04-04（S4 OPEN，两个同名澄园项目） | `backups/20261221T162147Z`（PMO 08:06 复核）、`dist/update_manifest.json`；QA 报告 §6 | **部分达成（AI-03 遗留）** |
| K9 治理与发布（O5） | v0.3.0：QA GO、S1–S4=0 | QA v0.4.0 结论；S1=S2=0；文档回填；dist 与 manifest 一致；放行 | **分层结论（QA v0.4.0-Baseline QA，08:52）**：代码与在线体验 **通过（有条件 GO）**；正式分发/更新通道 **暂不建议（NO-GO）**； **未验收**。运行时 S1=0、S2=0；**QA-V04-01（S2，发布治理，OPEN）**：dist 无 0.4.0 产物、manifest 仍 0.3.0、`/v1/system/update` 返回 `current:"0.0.0"`、`latest:"0.3.0"`、`update_available:true`、artifact `/downloads/rd-web-0.3.0.zip`；v0.4.0 定位为内部基线，不对外分发、更新通道暂不开放；发布说明/风险/门禁/复盘已按基线回填；Program Lead 签批与产品负责人最终验收待确认 | `docs/qa/acceptance-report-v0.4.0.md` §6–§8、`api_probe.json`、`dist/` 清单 | **内部基线冻结；对外发布 NO-GO（QA-V04-01 OPEN）** |

---

## 3. 里程碑与门禁实际归档

> 项目实际为压缩窗口：08:0x 启动 → 08:40:00 被测服务重启 → 08:40:55 最终基准 → 08:43–08:52 QA 独立验收与基线冻结（约 50 分钟量级）；名义时间盒仅作阶段归属。M3/M4 高度重叠；M5 按 lead 08:50 指令转为**内部基线归档，未执行对外发布构建**。

| 里程碑 / 门禁 | 计划时间盒 | 实际时间 / 证据 | 结论 | 关键产出 |
| --- | --- | --- | --- | --- |
| M0 立项与基线 / G0 | T0 + 0–15 min | 启动 08:0x；PMO 基线复核 08:05–08:10；任务板 task-6..10 建立并 claim；治理文档草稿交付 | **完成（基线回填）**；G0 签核时间未单独记录 | 章程/风险增量/门禁增量/发布说明/复盘；备份只读复核；AI-02 通报 |
| M1 契约冻结与回滚基线 | T0 + 15–25 min | 未单独记录冻结时刻；独立源快照未见记录；CR-04-01/02/03 已登记、CR-04-04 版本字段 08:29 执行 | **部分（记录缺口）** | 章程 §6.3 契约冻结清单；CR 台账 |
| M2 并行实现 | T0 + 25–65 min | 约 08:07–08:39：`vision.py` 08:14:54、`api.py` 08:29:43、`sw.js` 08:12:13、`workbench.js` 08:31:38、`plugins.html` 08:27:11、`test_pwa.py` 08:20:12、`test_asset_library.py` 08:39:18；最终基准 08:40:55 | **完成（基线冻结）** | Vision 112 测试；Assets 7 模型 + 4 测试；PWA 17 测试；UX toast/视觉卡/资产徽标/版本 0.4.0 |
| M3 集成评审 | T0 + 65–80 min | 集成时刻未单独记录；8001 08:40:00 重启（PID 68008/54532）晚于最终源码 mtime；版本统一 0.4.0；未构建 CI 候选 dist / v0.4.0 dist | **完成（基线口径；发布治理 QA-V04-01 OPEN）** | 跨域联调；运行时无 S1/S2 |
| M4 QA 门禁 / V-G1–V-G6 | T0 + 80–110 min | QA 独立验收 08:43:46–08:52；报告 `docs/qa/acceptance-report-v0.4.0.md` **v0.4.0-Baseline QA**；按 lead 08:50 停止新增重负载并冻结基线 | **完成（基线冻结）**；分层结论见 §2 K9 | ruff PASS；pytest 334 passed/10.46 s；smoke 62/0/0；资产 38/38；PWA 17/17 + 升级证据复核；perf 文档/JSON 复核；4 张旗舰截图；缺陷 QA-V04-01..06 |
| M5 发布、复盘与归档 | T0 + 110–125 min | 按 lead 08:50 方向调整：v0.4.0 冻结为内部基线；**未执行 `build_release`，未构建 dist v0.4.0**；PMO 08:52 后回填发布说明/章程/风险/门禁/复盘 | **基线归档完成；对外发布未执行 / NO-GO** | 治理文档 v0.2；QA-V04-01 保留为对外发布阻断项；另行下发 |
| V-G1 视觉 mock 契约门 | M4 | QA：disabled 状态/探针脱敏 PASS；112 项测试通过；真实视觉未验证已披露 | **通过（QA 基线）** | `api_probe.json`、`pytest_full.txt` |
| V-G2 资产哈希与许可门 | M4 | QA 独立对账 38/38 哈希、MD5、size 全匹配；CC0-1.0；无未登记、无外链 | **通过** | `asset_library_verification.json` |
| V-G3 GLTF 加载与失败回退门 | M4 | 在线 GLTFLoader 200；旗舰 GLTF 5/5；`#assets-status` 就绪 5/5；回退证据 `fallback_all_failed`/`fallback_partial`；早期缺沙发截图为历史过程图 | **通过（QA 基线）** | `ui_refresh.json`、`02_*.png`、`docs/assets/screenshots/` |
| V-G4 PWA v9 门 | M4 | 在线 `/sw.js` 与 17/17 SHELL 字节=磁盘最终文件；`test_pwa.py` 17 项通过；升级证据 live 16/16、seeded 10/10、server-switch 15/15 经 QA 复核（未独立重跑）；QA-V04-02 时效说明 OPEN | **通过（静态/证据复核；附 QA-V04-02）** | `pwa_perf_static_verification.json`、`docs/performance/pwa_*` |
| V-G5 性能基准门 | M4 | 最终 `final_v0.4.0` 08:40:55；QA 文档/JSON 交叉核对一致；SwiftShader 3.89 FPS 不代表真实 GPU；QA 未独立重跑 | **通过（文档/JSON 复核；附口径限制）** | `v0.4.0-benchmark.md`、`perf_v0.4.0.json` |
| V-G6 最终截图与全量测试门 | M4 | ruff PASS、pytest 334 passed、smoke 62/0/0、4 张旗舰截图无报错无溢出；**plugins v0.4.0 最终截图未生成（QA-V04-05）**；**版本与 manifest 不一致（QA-V04-01）** | **部分通过；对外发布 NO-GO；内部基线口径下代码与在线体验 有条件 GO** | QA 报告 §4–§7、`docs/qa/v0.4.0/` |

---

## 4. 缺陷与风险终态

### 4.1 缺陷统计（QA v0.4.0-Baseline QA，§6）

| ID | 级别 | 现象 | 责任 | 状态 |
| --- | --- | --- | --- | --- |
| QA-V04-01 | **S2（发布治理）** | v0.4.0 分发产物/更新清单/发布说明未完成：dist 无 0.4.0 产物；`dist/update_manifest.json` 仍 0.3.0（00:22:28）；`/v1/system/update` 返回 `current:"0.0.0"`、`latest:"0.3.0"`、`update_available:true`、artifact `/downloads/rd-web-0.3.0.zip`；原发布说明为草稿含占位 | lead / PMO / release | **OPEN** — 内部基线口径下不影响代码/在线体验 GO；对外发布/开放更新通道则阻断。PMO 已将发布说明改为内部基线版（不对外分发、更新通道暂不开放）；若对外发布须先构建 0.4.0 三件套+manifest、修复 `/v1/system/update`、审计包并由 QA 复验关闭 |
| QA-V04-02 | S3（证据时效） | PWA 升级验证 08:24:41/08:25:02（server-switch 08:17:50）早于最终 `workbench.js` 08:31:38 / `plugins.html` 08:27:11；缓存快照字节为当时版本（142,707/72,228 B vs 最终 142,957/74,121 B）；`sw.js` 自 08:12:13 未变且在线哈希一致，最终 perf 08:40:55 观察 v9 与 25 个 SW 响应 | perf-lead / QA | **OPEN（低）** — 已在发布说明/章程/风险/本复盘加注；如需彻底闭合，前用最终字节重跑 `verify_sw_upgrade.py` |
| QA-V04-03 | S3（证据工具/时效） | UX `review-report.json` 的 `problems[0]`：`C_update_toast` 点击 Timeout，因脚本用 `expect_navigation` 包裹点击而 `location.reload()` 立即触发导航；toast 已出现并完成点击（截图 13 可见），非产品缺陷；部分早期截图早于最终 `workbench.js`（如 08:27:38 主沙发缺失/徽标 8/8），与最终版不一致；实际 33 张 PNG 非 39 张 | ux-v04 / QA | **OPEN（低，证据说明）** — 判定为 harness 时序误报；早期缺沙发截图标为历史过程图，最终以 `docs/qa/v0.4.0/` + `after2_*` 为准 |
| QA-V04-04 | S4（数据卫生） | `/v1/projects` 返回 3 个项目，其中两个同名「澄园 128 平方米新房」：最终旗舰 `prj_d049…`（00:41:56）与早期 `prj_de7a…`（00:29:29），另有旧 128㎡ 回归项目 `prj_9f75…` | lead / 运维 | **OPEN（非阻断）** — 正式演示前建议归档/重命名早期同名项目；QA 未改数据 |
| QA-V04-05 | S4（证据缺口） | 计划 5 张 QA 新截图只完成 4 张：`04_plugins_v040_1440.png` 因 `Page.captureScreenshot: Unable to capture screenshot` 失败（Blender 重负载后）；旗舰仅拍 1 个 Blender 机位；现有 UX review 无 plugins 截图，v0.3 `final_07_plugins.png` 不适用 | QA / lead | **OPEN（证据未完成，非产品缺陷）** — 按停止指令未重试；v0.4.0 插件页以静态/HTTP/SW/测试 + UX 文本说明为准；重新建立截图证据 |
| QA-V04-06 | S4（观察） | 截图期间 CPU 温度在 Blender 重负载后达 74.1°C（>70°C 停止线）；guard 等待 15 s 冷却至 52.4°C 后才继续轻量页面；plugins 截图失败可能相关；lead 报告 perf 期间峰值 69.8°C 后降至 47°C | 环境/运维 / 全体 | **观察项** — 后续（3DGS/高模/多房间穿模）负载更高，重任务继续串行 + 温度守卫，必要时降并发/分段采样 |

> **统计口径**：v0.4.0 **运行时 S1=0、S2=0 功能缺陷**；QA-V04-01 是唯一 S2，属发布治理；S3×2、S4×3（含观察项）。对比 v0.3.0：S1=1（已关闭）、S2=6（全部关闭）、S3=2（全部关闭）、S4=1（已关闭）、观察项 2（已关闭）。

### 4.2 风险台账终态（详见 [risk-register.md](risk-register.md) §6）

| 风险 ID | 终态 | 说明 / 证据 |
| --- | --- | --- |
| R17 视觉端点不可用 | **已缓解（持续监控）** | 默认 `disabled`；QA 实测状态/探针脱敏、不触网；真实视觉未验证已披露；平台提供视觉模型后再验证 |
| R18 视觉误报/越权 | **已缓解（持续监控）** | 严格 Pydantic/JSON Schema、`invalid_output` 不修补、`needs_verification=true`、provenance；112 项测试经 MockTransport/mock 通过；真实端点未验证 |
| R19 GLTF 风格/尺寸/朝向/性能 | **已发生并修复 / 已缓解（持续监控）** | 曾出现 workbench 回退缺陷（主沙发缺失），Perf Lead 08:28 通报后 Assets 修复（最终 `workbench.js` 08:31:38）；QA 最终旗舰 GLTF 5/5、Objects 309/Tris 171,417、截图可见程序化主沙发 + GLTF 家具；早期缺沙发截图为历史过程图；QA-V04-03 说明保留 |
| R20 Poly Haven 许可/供应链 | **已关闭** | QA 独立对账 38/38 SHA-256/MD5/size 全匹配、`verified=true`、无未登记文件、全部 CC0-1.0 Poly Haven、glTF 本地相对引用无外链；`docs/assets/README.md`、`THIRD_PARTY_NOTICES.md` 登记 |
| R21 SW 旧缓存 | **已关闭（基线；附 QA-V04-02 时效说明）** | `rd-shell-v9`；在线 17/17 SHELL 字节=磁盘；升级证据 16/16、10/10、15/15 经 QA 复核；`sw.js` 自 08:12:13 未变；QA-V04-02（S3 OPEN）记录快照字节时效，SWR 下次加载刷新 |
| R22 资产包体 | **已缓解 / 持续监控** | 首屏静态有效体积 +510.1% 几乎全部来自新增 3D 模型/贴图 7,250,777 B（功能增量而非纯回归）；FCP +4.1%、DCL +3.2%、LCP −10.6%；zip 未构建；后续优化建议（压缩/懒加载/按需渲染）转/后续 |
| R23 测试契约变化 | **已关闭** | 独立全量 pytest 334 passed（201 既有 + 112 + 4 + 17），无删除/跳过/放宽；smoke 62/0/0；版本统一 0.4.0；仅 manifest/update 仍为 0.3.0（属 QA-V04-01 发布治理，非测试契约回归） |
| R24 真实视觉未验证却被表述为已交付 | **已缓解（持续监控）** | 发布说明/状态卡/QA 报告统一口径：平台无视觉模型、默认 `disabled`、真实端点未验证、mock 仅契约测试；说明包 `draft_not_published`；未出现「已支持识图」表述 |
| R05 外接文本探针（v0.3.0 遗留） | **已关闭** | AI-02：Lead 08:0x 真实探针 `ok=true`、`app_version=v1.0.1`、`response_excerpt="ok"`、`error=null`（原始记录与精确时间待补录） |
| R06 能力边界口径（v0.3.0 遗留） | **持续监控** | 与 R24 联动；真实视觉未验证前不启用、不宣称 |
| R07 性能量化（v0.3.0 遗留） | **部分完成 / 遗留** | 基线与最终基准已落盘并经 QA 文档/JSON 复核；真实 GPU/低端设备/长时稳定性无基线；QA 未独立重跑基准 |
| R08 缓存 bump（v0.3.0 遗留） | **已关闭（基线）** | v9 + 17 项测试 + 升级证据 16/16、10/10、15/15 复核；QA-V04-02 时效说明保留 |
| R09 DB 备份/回滚演练（v0.3.0 遗留） | **部分缓解** | AI-01 备份已复核（integrity ok、2 projects）；**AI-03 正式回滚演练未执行**；v0.4.0 未构建对外产物 |
| R15 原生渲染（v0.3.0 遗留） | **遗留** | QA 未运行原生 Blender；GLTF 在 Blender 中导入/材质表现未独立验证；旗舰仅 1 个 Blender 机位 |

> **统计**：v0.4.0 新增 R17–R24：已关闭 2（R20、R23）；已缓解/持续监控 6（R17、R18、R19、R21、R22、R24）；无「开放未处置」或「已发生未修复」项。v0.3.0 承接：R05、R08 已关闭；R06 持续监控；R07、R09 部分；R15 遗留。**风险转化为实际问题**：R19 的主沙发回退缺陷在 08:23 草案基准与早期截图中暴露，经 Perf Lead 08:28 通报后由 Assets 修复，最终 GLTF 5/5；未进入最终基线缺陷清单，但导致草案性能数字作废重跑。

---

## 5. 复盘讨论

### 5.1 做得好的（保留做法）

1. **能力缺位时不伪造**：平台模型广场视觉模型为空 → 不把文本智能体包装成多模态、不用启发式冒充识别，而是独立可配置链路默认 `disabled`，状态可见、可探针、可替换（CR-04-02）。QA 实测 disabled 状态/探针脱敏、112 项测试通过，文档/界面口径一致。
2. **第三方资产做成可验证事实源**：`model_library.json` 逐模型记录来源/作者/CC0/分辨率/三角面，逐文件记录下载 URL、`size_bytes`、`md5`、`sha256`、`verified`；QA 独立重算 38/38 全匹配、合计 12,035,828 B 与清单一致、glTF 本地相对引用无外链。许可、README、第三方声明同步齐全。
3. **真实资产 + 程序化回退双保险**：GLTF 提升质感，失败保留程序化几何并 `console.warn`，`fallback_all_failed`/`fallback_partial` 有证据；主沙发回退缺陷在基线冻结前修复，最终旗舰 GLTF 5/5、事件全 0。
4. **PWA 缓存版本化 + 可见更新提示 + 可复现升级验证**：`rd-shell-v9`、`skipWaiting`、旧缓存清理、`clients.claim`、`controllerchange` toast、`verify_sw_upgrade.py` 三份升级证据（live 16/16、seeded 10/10、server-switch 15/15）；QA 在线 17/17 SHELL 字节=磁盘最终文件。
5. **独立 QA 与温度守卫**：QA 独立复跑 ruff/pytest/smoke、独立对账资产哈希与 PWA 在线字节、补拍 4 张旗舰截图；严格温度守卫（Blender 重负载后 74.1°C 即暂停，冷却至 52.4°C 才继续轻量任务），lead 08:50 及时停止新增重负载，避免机器持续高温。
6. **遗留项收敛与方向判断**：v0.3.0 AI-01/02/04/05/06/07/09/10/11 关闭或有基线结论；QA 明确指出 5 类 GLTF + 程序化家具仅是基线，不满足「照片级真实商品」，为转向提供依据。

### 5.2 做得不足的（事实与影响）

1. **发布治理滞后于代码**：代码/版本先到 0.4.0，但 dist 仍 0.3.0、`/v1/system/update` 返回 `current:"0.0.0"`、latest 0.3.0、artifact 指向旧 0.3.0 包，发布说明长期为草稿占位；QA 记为 **QA-V04-01（S2，发布治理，OPEN）**，导致「正式分发/更新通道 NO-GO」。影响：若此刻对外，会把 0.4.0 用户引导到旧 0.3.0 包；内部基线口径下不阻断代码结论，但对外发布前必须补齐。
2. **证据时效未与最终产物绑定**：PWA 升级验证（08:24:41/08:25:02/08:17:50）早于最终 `workbench.js` 08:31:38 / `plugins.html` 08:27:11，缓存字节快照非最终（**QA-V04-02 S3 OPEN**）；部分早期截图早于最终 workbench.js（主沙发缺失、徽标 8/8），UX 自动化 `C_update_toast` Timeout 为 harness 时序误报（**QA-V04-03 S3 OPEN**）。影响：需要额外加注/重跑才能彻底闭合证据链。
3. **性能草案在回退缺陷态下运行**：08:23:34 `final_v0.4.0` 草案处于 workbench 主沙发回退缺陷态，Perf Lead 08:28 通报「数字会变、不得作最终结论」，之后修复冻结并于 08:40:55 重跑最终基准。影响：多消耗一轮基准（23.5 s 级）与沟通成本；说明「缺陷修复冻结 → 最终基准」门闩应更早执行。
4. **QA 截图计划未完成**：计划 5 张只完成 4 张，`04_plugins_v040_1440.png` 因 `Page.captureScreenshot: Unable to capture screenshot` 未生成（**QA-V04-05 S4 OPEN**）；旗舰仅 1 个 Blender 机位。影响：v0.4.0 插件页最终视觉证据缺位，需以静态/HTTP/SW/测试证据替代；验收须重新建立截图证据。
5. **回滚就绪缺口**：AI-03 正式回滚演练未执行；v0.4.0 开工前独立源快照未见记录（M1 记录缺口）；备份 `backups/20261221T162147Z` 为 00:21 快照，晚于该时点的新数据（含旗舰项目）不在其中。
6. **单机高温约束**：Blender 重负载后 CPU 74.1°C，超过 70°C 停止线，guard 冷却 15 s 后才继续；plugins 截图失败可能相关（**QA-V04-06 观察项**）。后续（3DGS/高模/多房间穿模）负载更高，必须继续串行 + 温度守卫。
7. **成果与用户最终期望的差距**：v0.4.0 仅 7 个精选模型、旗舰 5 类 GLTF、主沙发仍程序化；用户方向已转向（淘宝商品→3D、地板样本库、3DGS→Blender、逐房间逐构件穿模），v0.4.0 只是基线，不是交付。
8. **数据卫生**：两个同名「澄园 128 平方米新房」项目（QA-V04-04 S4 OPEN），演示时可能误选；建议归档/重命名早期项目。

### 5.3 根因分析

| 问题 | 直接原因 | 根本原因（可改变的流程/契约/制度层） | 影响 | 归类 |
| --- | --- | --- | --- | --- |
| QA-V04-01 发布治理 | 未执行 `build_release`，manifest/update 接口仍 0.3.0，发布说明草稿占位 | 发布构建/更新通道检查未纳入「基线冻结」Definition of Done；方向转向后未及时确定「内部基线不对外」口径并同步文档 | 正式分发/更新通道 NO-GO；对外发布阻断 | 流程/治理 |
| QA-V04-02 证据时效 | PWA 升级验证早于最终 workbench.js/plugins.html | 证据未绑定最终产物哈希；workbench 回退缺陷修复晚于 perf/升级验证 | 升级证据字节快照非最终，需加注或重跑 | 流程/证据 |
| QA-V04-03 harness 误报/早期截图 | `expect_navigation` 包裹触发 `location.reload()` 的点击；早期截图在最终 workbench.js 之前 | 自动化脚本未适配 SPA reload 语义；截图未按最终源码 mtime 过滤 | 报告出现非产品 problem；早期截图易被误用 | 工具/证据 |
| 主沙发回退缺陷（R19） | workbench 回退路径缺陷致主沙发缺失；08:23 草案基准与 08:27 早期截图处于缺陷态 | 缺陷修复与最终基准/最终截图的先后顺序未冻结；回退路径测试覆盖不足 | 草案性能数字作废重跑；早期截图不可用 | 技术/流程 |
| QA-V04-05 截图缺口 | Blender 重负载后 `Page.captureScreenshot` 协议错误；按停止指令未重试 | 单机高温约束下重任务串行，重负载后未冷却即进入下一截图阶段；无失败重试/替代截图预案 | plugins v0.4.0 最终截图缺失 | 环境/流程 |
| AI-03 未执行 / 源快照未确认 | 压缩窗口优先代码/QA；M1 未单独记录冻结与快照 | 回滚演练与源快照未设硬门闩/负责人签收 | 切换前仍需补演练；回滚基线仅到 v0.3.0 | 流程/治理 |
| 高温 74.1°C（QA-V04-06） | Blender 重负载 + 单机浏览器截图 | 单机承载高负载渲染/截图/测试，缺少分段冷却与资源预算 | 截图失败、机器温度高、被迫停止 | 环境/运维 |
| 写实度不足 | 仅 7 个精选低模、5 类 GLTF、主沙发程序化 | 平台视觉模型为空 + 资产来源/时间有限；需求方向升级为 | v0.4.0 仅能作基线，不满足照片级商品目标 | 需求/范围 |

### 5.4 与计划的偏差

| 偏差项 | 计划 | 实际 | 原因 | 是否接受 | 对策 |
| --- | --- | --- | --- | --- | --- |
| 交付定位 | Professional Release Candidate，GO 后构建 dist v0.4.0 | 内部基线（Baseline），不对外分发、更新通道暂不开放；未构建 dist v0.4.0 | 用户方向转；lead 08:50 停止新增重负载；QA 正式分发 NO-GO | 接受（按 lead 决策） | 发布说明/章程/复盘统一内部基线口径；QA-V04-01 带入发布治理 |
| 时间盒 | 相对时间盒 M0–M5 | 压缩窗口约 08:0x–08:52（约 50 分钟量级）；M3/M4 重叠 | 单会话压缩执行 + 温度约束 | 接受 | 保留证据口径；恢复分段节奏与温度守卫 |
| 资产清单 | 低多边形真实家具 GLTF 资产库（含沙发类等） | 最终 7 模型（两把单椅/休闲椅、茶几、边几、木柜、吊灯、盆栽）；旗舰 5 类 GLTF；主沙发程序化 | 可用模型/风格/包体/时间筛选；回退缺陷修复 | 接受为基线 | 引入真实商品 3D 资产、地板样本库、3DGS 管线（AI-13） |
| 真实视觉验证 | 平台无视觉模型时默认关闭，不要求真实调用 | 未执行真实视觉探针；未创建/发布线上视觉智能体；112 项测试全为 MockTransport/mock | 平台模型广场视觉模型为空 | 接受（如实披露） | 平台具备视觉模型后按启用步骤验证（AI-12）；未验证前保持 disabled |
| 性能基准 | 完整指标对比、无未解释回退 | 最终基准完成，但 QA 未独立重跑；SwiftShader 24 帧≈3.89 FPS，非真实 GPU；首屏静态有效体积 +510.1%（3D 功能增量） | 温度/停止重负载指令；资产新增 | 接受（附口径限制） | 前真实 GPU 复测；优化建议转 AI-14 |
| 发布产物/文档 | dist v0.4.0 + manifest + 对外发布说明 | 无 dist v0.4.0；发布说明改为内部基线版 v0.2 | 内部基线定位 + 时间/温度约束 | 接受 | QA-V04-01 保留 OPEN；对外发布须先构建/修复/复验 |
| 回滚演练 | M5 前完成 AI-03 | 未执行；v0.4.0 独立源快照未确认 | 压缩窗口 + 停止重负载 | 不接受为已完成；列为遗留 | 正式切换/前完成演练并记录（AI-03） |
| 最终截图 | 5 张旗舰新截图 + 插件页 | 4/5 完成；plugins v0.4.0 最终截图未生成；旗舰 1 个 Blender 机位 | Blender 重负载后截图协议失败 + 停止指令 | 接受为证据缺口 | QA-V04-05 登记；重新建立截图证据 |

---

## 6. 行动项（Action Items）

| 编号 | 行动项 | 类型 | 负责人 | 计划完成 | 验收标准 | 优先级 | 状态（基线冻结 08:52） |
| --- | --- | --- | --- | --- | --- | --- | --- |
| AI-01 | 正式 DB 备份 | 运维/修复 | Program Lead | 正式切换前 | 备份存在且可恢复 | P0 | **已关闭** — `backups/20261221T162147Z`；PMO 08:06 只读复核 integrity ok、12 表、2 projects |
| AI-02 | 真实 `POST /v1/system/agent/probe` | 验证 | QA Lead / Program Lead | 发布后维护窗口 | 探针记录归档 | P1 | **已关闭** — Lead 08:0x：`ok=true`、`app_version=v1.0.1`、`response_excerpt="ok"`、`error=null`（原始记录/精确时间待补录） |
| AI-03 | 正式回滚演练并填写质量门禁 §14.3 记录表 | 验证 | Program Lead（QA 见证） | 正式切换/前 | 记录含时间、级别、恢复清单、耗时、`/health` 200；不破坏基线数据 | P0 | **未执行（遗留）** |
| AI-04 | `sw.js` 缓存 bump 与旧缓存升级验证 | 修复/改进 | Performance Lead（UX toast 配合） | v0.4.0 | v9；`test_pwa.py` 通过；升级证据复核 | P1 | **已关闭（基线）** — v9、17 项测试通过、证据 16/16 + 10/10 + 15/15 经 QA 复核；QA-V04-02 时效说明另跟踪（AI-16） |
| AI-05 | QA 报告头部版本同步 | 文档 | QA Lead | 下一报告修订 | 报告头部为 v0.3.0 | P2 | **已关闭** — v0.3.0 QA 报告头部已同步；v0.4.0 报告 `docs/qa/acceptance-report-v0.4.0.md` 自带 v0.4.0 头部 |
| AI-06 | `docs/testing.md` 同步 201 | 文档 | PMO / Program Lead | v0.3.1 前 | 不再以 150 为现状 | P2 | **已关闭** — 首段已同步 201（v0.3.0 口径）；v0.4.0 最终 334 以 QA 报告为准，可再补说明 |
| AI-07 | 插件页/主工作台版本显示统一 | 修复/确认 | UX v0.4.0 / Program Lead | v0.4.0 | 显示 0.4.0，在线字节与测试通过 | P2 | **已关闭（基线）** — 页面/后端均 0.4.0；QA 在线 `/plugins` 200、74,121 B、SW 字节=磁盘；最终截图缺口见 QA-V04-05 |
| AI-08 | 原生渲染抽检与性能基线（真实 GPU/首屏/帧率） | 验证/改进 | Performance Lead / QA / Interior Lead | v0.4.0 / 前 | 基准报告含环境与数字；真实 GPU 与原生抽检结论如实记录 | P2 | **部分完成 / 遗留** — 基线与最终基准已落盘并经 QA 文档/JSON 复核；真实 GPU、低端设备、原生 Blender 抽检未完成；转（AI-14） |
| AI-09 | 源码包重建并核对 manifest | 发布 | Program Lead | v0.3.0 / 对外发布时 | 决策记录；新哈希归档 | P2 | **v0.3.0 已完成；v0.4.0 未构建（内部基线，不适用）** — 见 QA-V04-01 / AI-15 |
| AI-10 | 契约冻结清单补充（新增顶层键、三端对齐） | 流程改进 | Program Lead / QA Lead / PMO | v0.4.0 计划冻结时 | 清单模板；契约变更验证 | P2 | **已完成（基线）** — 章程 §6.3；QA 334 passed、smoke 62/0/0、DOM/在线契约通过；Lead 签核待确认 |
| AI-11 | 外接智能体视觉能力评估 | 路线图 | Program Lead / 产品负责人 | 后续路线图 | 评估记录；未验证前不启用、不宣称 | P3 | **已关闭（评估+实现基线）** — 平台视觉模型为空；独立视觉链路默认 disabled；QA disabled/探针脱敏 PASS、112 项测试通过；真实端点未验证；后续验证转 AI-12 |
| AI-12（候选） | 平台提供视觉模型后，对 `external` / `openai_compatible` 真实端点执行探针与识别质量评估，再决定是否建议启用 | 验证/路线图 | Vision Lead / Program Lead | 平台具备视觉模型后 | 真实探针与样例评估记录；未验证前保持默认关闭 | P3 | 候选，待/后续确认 |
| AI-13（候选） | 真实资产管线：淘宝商品→3D、地板样本库、3DGS→Blender 质感、逐房间逐构件穿模审计 | 需求/新工作流 | lead / flooring-lead / real-assets-lead / clipping-lead / realism-lead | 迭代 | 新验收门禁覆盖资产来源/许可/哈希/尺寸归一、PBR 平铺、3DGS 管线、穿模报告；保留温度守卫与串行重任务 | P0（新方向） | 待 lead 下发验收任务；v0.4.0 基线不满足照片级目标 |
| AI-14（候选） | 真实 GPU 与低端设备首屏/帧率基线；性能优化（按需渲染、gzip/brotli、静态缓存头、首屏 JS 代码分割、GLTF 几何/贴图压缩与懒加载、效果图懒加载） | 验证/改进 | Performance Lead / QA / Assets Lead | /后续迭代 | 真实硬件基准报告；优化后复测对比；SwiftShader 与真实 GPU 分开呈现 | P2 | 候选，建议纳入 |
| AI-15（候选） | 发布治理：若决定对外发布 v0.4.0 或，先构建对应 dist 三件套+manifest、修复 `/v1/system/update` 的 current/latest、审计包内容并由 QA 复验；否则保持内部基线/更新通道关闭 | 发布/治理 | Program Lead / release / PMO | 对外发布前 | QA-V04-01 CLOSED；manifest sha256/size 与文件一致；update 接口指向新版本；发布说明与包一致 | P0（对外发布阻断） | 开放 — QA-V04-01 S2 OPEN；v0.4.0 内部基线不对外分发，更新通道暂不开放 |
| AI-16（候选） | 证据时效闭合：前用最终字节重跑 `verify_sw_upgrade.py`；UX 报告注明 `C_update_toast` 为 harness 误报、早期缺沙发截图标为历史过程图 | 证据/文档 | Performance Lead / UX / QA | 前 | 新升级报告字节=最终产物；UX 报告勘误；QA-V04-02/03 CLOSED | P3 | 开放 — QA-V04-02/03 S3 OPEN；发布说明/复盘已加注 |
| AI-17（候选） | 数据卫生：归档/重命名早期同名「澄园 128 平方米新房」项目，避免演示误选 | 数据/运维 | lead / 运维 | 演示前 | `/v1/projects` 无同名歧义或明确标注；QA-V04-04 CLOSED | P4 | 开放 — QA-V04-04 S4 OPEN；QA 未改数据 |
| AI-18（候选） | 插件页 v0.4.0 最终截图与多机位 Blender 截图补齐（或由重新建立截图证据） | 证据 | QA / UX | 验收 | 最终截图覆盖 plugins/多机位；QA-V04-05 CLOSED 或由证据替代 | P4 | 开放 — QA-V04-05 S4 OPEN；按停止重负载指令不重试 |

---

## 7. 未关闭事项移交

| 事项 | 来源 | 级别/性质 | 移交对象 | 建议处理窗口 | 备注 |
| --- | --- | --- | --- | --- | --- |
| v0.4.0 dist 产物/manifest/update 接口未完成；对外发布/更新通道 NO-GO | QA-V04-01 / K9 / AI-15 | S2（发布治理，OPEN） | Program Lead / release / PMO | 发布治理或决定对外发布 v0.4.0 时 | v0.4.0 内部基线不对外分发、更新通道暂不开放；对外发布前必须构建 0.4.0 三件套+manifest、修复 update、QA 复验关闭 |
| PWA 升级证据字节时效 | QA-V04-02 / R21 / AI-16 | S3（证据时效，OPEN，低） | Performance Lead / QA | 前 | 证据仍有效但快照字节非最终；SWR/预缓存下次加载刷新；可用最终字节重跑 `verify_sw_upgrade.py` |
| UX harness 误报与早期截图时效 | QA-V04-03 / AI-16 | S3（证据工具，OPEN，低） | ux-v04 / QA | 前 | `C_update_toast` 为脚本时序误报，非产品缺陷；早期缺沙发截图标为历史过程图；最终以 `docs/qa/v0.4.0/` + `after2_*` 为准 |
| 同名项目数据卫生 | QA-V04-04 / AI-17 | S4（数据卫生，OPEN，非阻断） | lead / 运维 | 演示前 | 两个同名「澄园 128 平方米新房」；QA 未改数据 |
| plugins v0.4.0 最终截图与多机位 | QA-V04-05 / AI-18 | S4（证据缺口，OPEN，非产品缺陷） | QA / UX | 验收 | 按停止重负载指令不重试；v0.4.0 插件页以静态/HTTP/SW/测试 + UX 文本为准；重新建立截图证据 |
| 高温观察（74.1°C） | QA-V04-06 | 观察项 | 环境/运维 / 全体 | 全程 | 重任务串行 + 温度守卫；高负载需降并发/分段 |
| AI-03 正式回滚演练 | AI-03 / R09 | P0（切换前必做，未执行） | Program Lead（QA 见证） | 正式切换/前 | 填写 quality-gates §14.3；先备份当前库（00:21 备份不含其后新数据） |
| 真实 GPU/低端性能基线、原生 Blender 抽检 | AI-08 / R07 / R15 / AI-14 | 非阻断遗留 | Performance Lead / QA / Interior Lead | 前/后续迭代 | SwiftShader 3.89 FPS 不代表真实 GPU；QA 未运行原生 Blender |
| 真实视觉端点验证 | R17 / AI-12 | 外部依赖，非阻断（默认关闭） | Vision Lead / Lead | 平台提供视觉模型后 | 未验证前保持 `disabled`，不宣称识图 |
| 验收 | 用户方向调整 | 新验收任务 | lead / 新工作流 | 待 lead 下发 | 淘宝商品→3D、地板样本库、3DGS→Blender、逐房间逐构件穿模审计；v0.4.0 仅基线 |
| AI-02 精确时间/原始脱敏记录、CR-04-04 批准时间、M1 源快照/G0 签核记录 | 文档补录 | 记录补录 | Lead / PMO | 最终归档 | 不影响已回填的基线结论 |

---

## 8. 经验沉淀（可复用做法）

1. **能力缺位时的治理模式**：「可配置 + 默认关闭 + 状态可见 + 探针脱敏 + 显式降级 + 不伪造」，比把缺口藏在启发式里更能保护用户信任；适用于后续任何外部模型/端点接入。
2. **第三方资产的可验证清单**：来源 ID/URL、作者、许可（CC0）、分辨率、逐文件 `size_bytes` + `md5` + `sha256` + `verified`，配合 QA 独立重算与本地化存储，使「素材合规」从声明变成可核对的哈希事实。
3. **真实资产与程序化回退并行**：新增外部模型/资产必须保留确定性回退路径，并在界面如实提示当前是真实加载还是回退；回退路径本身必须有测试与截图证据（主沙发回退缺陷的教训）。
4. **缓存版本化 + 用户可见更新 + 升级脚本**：`CACHE` bump、activate 清理旧缓存、`controllerchange` toast、`verify_sw_upgrade.py` 三件套，才能把「发布了但用户还是旧界面」变成可恢复的更新体验；升级证据应在最终产物冻结后重采或明确标注时效。
5. **独立 QA 分层结论 + 温度守卫**：把「代码与在线体验」「正式分发/更新通道」「」分层判定，避免一个 GO/NO-GO 掩盖发布治理缺口；单机高负载必须串行 + 温度守卫，重负载后冷却再进入轻量阶段。
6. **方向判断要早**：5 类 GLTF + 程序化家具只能作为基线，不能宣称照片级真实商品；当需求升级到时，及时冻结基线、停止低收益打磨与重负载，把资源转给新方向。
7. **证据必须绑定最终产物**：mtime/哈希对齐最终 `workbench.js`/`plugins.html`/`sw.js`，草稿/历史过程图要显式标注，避免被当作最终验收依据。

---

## 9. 证据清单

### 9.1 QA 基线证据（v0.4.0-Baseline QA，2026-12-22 08:52）

| 证据 | 路径 / 值 | 记录时间 |
| --- | --- | --- |
| QA 基线验收报告 | `docs/qa/acceptance-report-v0.4.0.md`（v0.4.0-Baseline QA，基线证据已冻结；结论：代码与在线体验 有条件 GO / 正式分发与更新通道 NO-GO / 未验收） | 2026-12-22 08:52 |
| 独立 ruff | `docs/qa/v0.4.0/ruff.txt` → `All checks passed!`（`ruff check src tests scripts/qa_smoke.py scripts/perf_benchmark.py`） | 08:43:46 |
| 独立全量 pytest | `docs/qa/v0.4.0/pytest_full.txt` → **334 passed / 0 failed in 10.46s** | 08:44:00 |
| 在线只读 smoke（旗舰） | `docs/qa/v0.4.0/smoke_flagship.{txt,json}`、`preview_flagship_smoke.json` → **62 passed / 0 failed / 0 warned，exit 0**；旗舰项目 `prj_d049d31606214521a987262739fca210` | 08:44:06 |
| API/视觉/更新探测 | `docs/qa/v0.4.0/api_probe.json`：health/agent/vision-agent/probe/projects/catalog/licenses/remote assets/update/sw/static；`problems=[]`；`/v1/system/update` 仍 `current:"0.0.0"`、`latest:"0.3.0"`、artifact 旧 0.3.0 包 | 08:41–08:52 采样 |
| 资产库独立对账 | `docs/qa/v0.4.0/asset_library_verification.json`：7 模型 / 38 文件 / 12,035,828 B / 61,831 tris；38/38 SHA-256、MD5、size 全匹配、`verified=true`；`all_hashes_ok=true, problems=[]` | 08:41–08:52 |
| PWA/perf 静态复核 | `docs/qa/v0.4.0/pwa_perf_static_verification.json`：`sw.js` 4,837 B sha256 `839adb…2297` 在线=磁盘；17/17 SHELL 字节=磁盘最终文件；升级 JSON 摘要；perf 文档/JSON 一致；`problems=[]` | 08:41–08:52 |
| 旗舰截图/DOM | `docs/qa/v0.4.0/ui_refresh.json`、`01_flagship_cad_1440.png`（08:47:14）、`02_flagship_blender_assets_1440.png`（08:47:54）、`03_flagship_settings_vision_disabled_1440.png`（08:49:00）、`05_flagship_mobile_390.png`（08:49:44）；`04_plugins_v040_1440.png` 未生成 | 08:47–08:49 |
| 已有视觉证据复核 | `docs/assets/screenshots/`（26 PNG）、`output/ux-v04-review/screenshots/`（33 PNG）+ `review-report.json`；`after2_*`（08:28 后）与 QA 旗舰截图为最终依据；早期缺沙发截图为历史过程图 | 08:28–08:52 |

### 9.2 性能/升级证据（Performance Lead，QA 文档/JSON 复核）

| 证据 | 路径 / 值 | 记录时间 |
| --- | --- | --- |
| v0.3.0 基线 | `docs/performance/baseline_v0.3.0.md` / `.json`：FCP 196.0 ms、DCL 251.4 ms、Load 251.8 ms、LCP 4,524.0 ms、CLS 0.1651；资源 24 个；WebGL Objects 460 / Tris 137,230，120 帧平均帧间隔 316.79 ms（≈3.16 FPS）；SwiftShader；0 页面错误 | 08:11:30 |
| v0.4.0 最终基准 | `docs/performance/v0.4.0-benchmark.md` / `perf_v0.4.0.json`：`final_v0.4.0`；FCP 204.0 ms、DCL 259.5 ms、Load 260.1 ms、LCP 4,044.0 ms、CLS 0.1477；49 请求，有效体积 8,953,907 B（静态 8,881,632 B，其中 3D 7,250,777 B / 25 请求）；WebGL Objects 309 / Tris 171,417，24 帧平均帧间隔 256.93 ms（≈3.89 FPS）、P95 567.51 ms；GLTF 5/5；首页/插件页错误 0；总耗时 23.5 s | 08:40:55 |
| PWA 升级 live-upgrade | `docs/performance/pwa-upgrade-verification.md`、`pwa_upgrade_live_v8_to_v9.json`：v8 存档快照经路由提供→update 拉取 v9；16/16 通过；update→激活 3.17 s；controllerchange 触发；caches 仅 v9；新缓存 17 项；离线外壳可加载；pageerror 0 | 08:24:41 |
| PWA 升级 seeded | `docs/performance/pwa-upgrade-verification-seeded.md`、`pwa_upgrade_seeded_v9.json`：10/10 通过 | 08:25:02 |
| PWA 升级 server-switch | `pwa_upgrade_live_v8_to_v9_server_switch.json`：15/15 通过；update→激活 1.38 s | 08:17:50 |
| v8 快照 | `docs/performance/sw_v8_snapshot.js`：2,202 B，sha256 `bdbd0488970e1a5c7951cdf029171c02878d7939ef7cf34313651d984af1eb19` | 存档 |

### 9.3 PMO 立项基线复核与治理文档

| 证据 | 路径 / 值 | 记录时间 |
| --- | --- | --- |
| 备份只读复核 | `backups/20261221T162147Z/residential-design.db`：`integrity_check=ok`、12 表、`projects=2`、1,474,560 B、sha256 `d485720ac77623bbdcb2c2be6d35b751ce782bf3e0ecd47a288e1c29ff478dbc`；`user_assets.json` 30,754 B、sha256 `87503412d1cdc1816e8949ef8acc443b4fa85c63e9f41549d4637ca559e135f3` | 08:06（PMO） |
| AI-02 真实文本探针（Lead 通报） | 8001：`ok=true`、`source=external-agent:demo-app-id`、`app_version=v1.0.1`、`response_excerpt="ok"`、`error=null` | 08:0x（精确时间待补录） |
| 版本字段 | `pyproject.toml` / `config.app_version` / `api.py` / Web 均为 0.4.0；`dist/update_manifest.json` 仍 0.3.0（00:22:28）；dist 无 0.4.0 产物 | 08:29 后复核；QA 08:52 确认 |
| 治理文档 | `docs/product/v0.4.0-charter.md`（v0.2）、`release-notes-v0.4.0.md`（v0.2 内部基线版）、`retrospective-v0.4.0.md`（v0.2）、`risk-register.md`（v2.0）、`quality-gates.md`（v2.0） | 08:52 后基线回填 |
| Git | 未创建 commit / push / tag | 全程 |

---

## 10. 签署

| 角色 | 姓名 / 代理 | 签署 | 日期 |
| --- | --- | --- | --- |
| 记录 | PMO（pmo-v04） | 已编制（v0.2 基线回填版） | 2026-12-22 |
| 审定 | Program Lead（lead） | 待签收/确认内部基线口径 | — |
| 最终验收 | 产品负责人（用户） | 待确认（v0.4.0 为内部基线，不对外发布） | — |

## 11. 修订记录

| 版本 | 日期 | 修订人 | 说明 |
| --- | --- | --- | --- |
| v0.1-draft | 2026-12-22 | PMO（pmo-v04） | 创建复盘模板并预填立项基线、AI-01..11 承接状态与候选经验 |
| v0.2 | 2026-12-22 | PMO（pmo-v04） | **基线回填版**：依据 QA v0.4.0-Baseline QA（08:52）回填 K1–K9、M0–M5/V-G1–V-G6、缺陷 QA-V04-01..06、风险终态、讨论/根因/偏差、行动项 AI-01..18、移交与证据；记录内部基线定位（未构建 dist v0.4.0、更新通道暂不开放、对外发布 NO-GO）与未验收 |

---

## 12.  RC 收尾增量（v0.3，2026-12-22 09:19）

> 本节记录 08:54–09:25 阶段：用户方向转为「」后，真实商品入库管线/规范 v1.1、6 套 CC0 地板材质、写实 P0、穿模审计与修复、sourcing 后端与第 6 个插件、独立评审、dist v0.4.0 构建、Lead 最终验证与 QA v1.1 最终 RC 验收。**定位： RC（内部发布候选）**；dist 已构建（源码包 09:24:38 重建为 59,123,346 B `082db098…5077b13f`，manifest 09:24:39 更新）、QA-V04-01 RESOLVED / CLOSED；**QA v1.1 最终（09:22）：可发布内部 RC；写实生产级仍需用户资产/授权/3DGS provider**（基于 Lead 最终证据 + QA 轻量文件复核；QA 未独立重跑写实增量测试/clipping/最终截图/原生 Blender，独立重跑列下一阶段验证项）；原生 Blender P0 未实机复跑，独立评审黄（偏红），不宣称照片级写实已完成。

### 12.1 最终验证（Lead 串行，09:18–09:19）

| 项 | 基线阶段（08:52） |  RC 最终（09:19） | 结论 |
| --- | --- | --- | --- |
| ruff | `ruff check src tests scripts/qa_smoke.py scripts/perf_benchmark.py` PASS | 范围扩至 `src`+`tests`+`scripts`（ / qa_smoke / perf_benchmark / audit_clipping / import_real_asset）→ **All checks passed** | 达成 |
| 全量 pytest | 334 passed / 0 failed（10.46 s） | **527 passed / 0 failed（15.47 s）**：201 基线 + real_product 103 + flooring 9 + realism 23 + clipping 30 + brand_sourcing 28 + vision 112 + assets 4 + PWA 17 | 达成（Lead 串行） |
| 在线 smoke | 旗舰 62/0/0 | 8001 最终重启后 **62 passed / 0 failed / 0 warned** | 达成 |
| 穿模审计 | 未纳入基线 | `--strict-external` 90/128/160㎡ **violations=0（S1/S2/S3=0，external=0，whitelisted=13）exit 0**；修复 69 preview + 13 窗帘外部违规 | 达成（2D 审计口径） |
| Sourcing | 未纳入基线 | API 200：源氏木语 H314R01 1604×854×762 ¥1045 `internal_purchase_price`；顾家沙发命中 2 条；21 条快照（家具 13/地板 8）；插件共 6 个（新增 `brand-sourcing`）；`model-request` → `needs_provider`/`parametric_placeholder` 不伪造 | 部分达成（后端骨架；外部 API 未实测） |
| Vision / PWA / 性能 | disabled / v9 / 3.89 FPS SwiftShader | 仍 disabled / v9 / 24 帧 ≈3.89 FPS SwiftShader（基准 08:40:55 早于写实 P0/地板合入，未重测真实 GPU） | 保持并如实披露口径 |
| 发布产物 | 未构建 dist v0.4.0；QA-V04-01 S2 OPEN | **dist v0.4.0 已构建**：web 26,564,883 B `07e353e6…dc4d2`；**source 59,123,346 B `082db098…5077b13f`（09:24:38 重建，取代 09:18:49 首版 50,589,871 B `cad28829…608d4`）**；android-debug 16,861 B；manifest 0.4.0、released_at 2026-12-22（09:24:39 更新）；update?current=0.4.0 → latest 0.4.0/update_available=false；包审计 web 81 / source 394 项无敏感条目；**QA-V04-01 RESOLVED / CLOSED（QA v1.1 最终 09:22）**；QA v1.1 结论：可发布内部 RC；写实生产级仍需用户资产/授权/3DGS provider | 达成（内部发布候选） |

### 12.2 增量交付与目标对照

| 用户要求 / 增量 | 最终交付事实 | 判定 |
| --- | --- | --- |
| ① 房屋细节逐项查穿模 | `scripts/audit_clipping.py`；修复 69 项 preview 违规 + 窗帘 13 项外部违规清零；白名单 13；strict 三档 0 违规；30 项测试 | **部分达成**：2D 多边形+竖向门控，无网格级三角求交/开启扫掠/外置白名单 |
| ② 真实在售商品转 3D 资产 | `import_real_asset.py` + `real-product-asset-spec v1.1`（授权证据/许可范围/到期/撤回/render_gate）+ `real_product_library.json` + 103 项测试；`assets=0`、`awaiting_user_assets`；7 CC0 占位不冒充淘宝 | **未达成核心目标**：仅入库校验/规范；无真实商品 3D 资产、无转换生产线、下游未消费、授权无真实案例 |
| ③ 地板来自地板公司样本库 | 6 套 CC0 PBR 1k（24 JPEG，12,179,624 B，Poly Haven）接入 WebGL/Blender；`brand_references` 7 条真实品牌规格仅参考、贴图占位待授权；9 项测试 | **部分达成**：CC0 占位材质库，非品牌实物样板；1k/AO 未接/命名与来源错配/措辞待整改 |
| ④ 整体像 3DGS 转 Blender 一样真实 | 写实 P0 已合入 workbench/blender（接触阴影贴片、线性 bump、1024×512 env、EEVEE Next ray_tracing_options/fast_gi/降噪、DOF 0.4 m、`GSPLAT_NATIVE_SUPPORTED=False`、W4 曝光默认未改）；23 项测试 | **部分达成/未实机**：无 Blender 5.2/浏览器 A/B/真实 GPU 实测；3DGS 未接入；不得称照片级写实 |
| ⑤ 品牌搜索→建模→入库→方案 | `sourcing.py`、`brand_sourcing.py`（第 6 插件）、`brand_catalog.json` 21 条快照、API/状态机/证据哈希、文档、28 项测试；`model-request` 返回 `needs_provider`/`parametric_placeholder`；sourcing API 200 | **部分达成（骨架）**：外部搜索 API 未实测、建模执行未落地、UI/端到端未闭环、淘宝/京东覆盖极薄、价格/链接可核验性弱 |
| ⑥ 热管理/证据治理 | Lead 串行最终验证；dist/manifest/update 闭合；QA-V04-01 RESOLVED / CLOSED；QA v1.1 最终 RC 验收（基于 Lead 证据 + QA 轻量文件复核）；独立评审纳入 | **部分达成**：QA 未独立重跑写实增量测试/clipping/最终截图/原生 Blender（独立重跑列下一阶段验证项）；新截图仅最终 WebGL 截图 1 张（assets 5/5、Objects 308 / Tris 170,817、0 pageerror）；原始最终日志路径待归档；AI-03 回滚演练仍未执行；74.1°C/67.4°C 观察项要求后续运行中采样/熔断 |

### 12.3 独立评审结论（黄偏红）与 Top5 缺口

- 报告：`docs/product/cross-vendor-review-v0.4.0.md`（vendor-reviewer-fallback，08:54–08:58 只读静态审查；主快照 08:57，补记至 08:58:18；主评审快照时部分写实文件刚落盘/未落盘）。
- **总体评级：黄（偏红）**——方案层可信、工程态度诚实、交付层未闭合；快照时六项用户要求无一项可判「已满足」；判定「未通过验收（No-Go for 已完成宣称）」，可「有条件继续」。
- **Top5 缺口（最终 RC 仍成立/仅部分推进）**：① 真实商品资产仍为 0（只有入库校验器/规范，无转换生产线，下游未消费）；② 授权证据仍待真实案例验证（规范已定义证据/范围/到期/撤回/render_gate，自声明不等于已授权）；③ 写实零实测（P0 评审后已合入但未实机 Blender/浏览器、无真实 GPU 数据；3DGS 未接入）；④ 穿模仅 2D（无网格级三角求交/开启扫掠/外置白名单）；⑤ 选品仅骨架（离线 21 条快照、外部搜索 API 未实测、建模执行未落地、UI 未闭环）。
- 评审快照后变化：08:57–09:18 落盘的 sourcing 后端/文档/测试、real-product 规范/测试、clipping 审计器/报告/测试、realism P0 合入、dist v0.4.0 与最终验证均已纳入本文 §12.1–§12.2；但总体黄（偏红）与 Top5 结论不变，**不得对外宣称已完成或照片级写实**。

### 12.4 缺陷与风险终态更新（ RC）

- **缺陷**：运行时无新增 S1/S2 功能缺陷；**QA-V04-01（S2 发布治理）→ RESOLVED（09:19）**：dist v0.4.0 三件套 + manifest 0.4.0 + update 检查通过 + 包审计通过。QA-V04-02/03（S3 OPEN）、QA-V04-04/05/06（S4/观察 OPEN）未变化：PWA 升级证据时效、UX harness 误报/早期截图、同名项目、plugins 截图/单机位缺口、高温观察。
- **风险**：新增 R25～R32（详见 [risk-register.md](risk-register.md) §6.4）：R25 真实商品资产 0/转换与下游缺失（红，已发生/开放）；R26 授权证据待真实案例验证（橙，开放）；R27 地板品牌贴图待授权/1k/AO/命名错配/措辞（橙，已发生/开放）；R28 写实 P0 未实机/3DGS 未接入（红，开放）；R29 穿模仅 2D（黄，2D 口径已缓解/覆盖局限开放）；R30 外部搜索 API 未实测/建模仅骨架/价格链接可核验性弱（橙，已发生/开放）；R31 无独立 QA 复验/证据缺口/温度（橙，开放）；R32 性能仅 SwiftShader 且写实后未重测（黄，口径已披露）。** 8 条风险无一条已关闭**，全部如实进入发布说明与移交。
- **既有风险终态不变**：R17/R18/R19/R21/R22/R24 已缓解或持续监控；R20/R23 已关闭；R05/R08 已关闭；R06 持续监控；R07/R09 部分；R15 遗留。R19 的教训（主沙发回退缺陷→早期截图失效）在再次体现为「评审快照早于最终落盘/验证」，说明证据时效治理需前置。

### 12.5 做得好的 / 做得不足的 / 根因 / 偏差（阶段）

**做得好的**：

1. **诚实标注边界**：真实商品库 `assets=0 awaiting_user_assets`、7 CC0 占位不冒充淘宝；地板如实写 CC0 占位/品牌待授权；`model-request` 返回 `needs_provider`/`parametric_placeholder` 不伪造；`GSPLAT_NATIVE_SUPPORTED=False`；发布说明/章程/风险/复盘统一不称照片级写实或已接入淘宝真实商品。
2. **规范与门禁先行**：real-product-asset-spec v1.1 把授权证据、许可范围、到期/撤回、render_gate 写成可审计字段；导入器离线校验、拒绝 Draco/Meshopt/KTX2、设尺寸/三角/贴图预算；103 项测试覆盖。
3. **独立审计器 + 实际修复**：clipping 不是只写报告——修复 69 项 preview + 13 项窗帘外部违规，strict 三档 0 违规、30 项测试；并保留 2D 覆盖局限的如实说明。
4. **合规优先的选品骨架**：不直接抓淘宝/京东/品牌页、不绕风控；21 条公开快照 `public_reference_only`；外部连接器作为可配置项而非默认；建模请求不伪造结果。
5. **最终验证与产物闭合**：Lead 串行 ruff、527 passed、smoke、clipping、sourcing API；dist v0.4.0 三件套+manifest 0.4.0+update 检查+包审计；QA-V04-01 从 OPEN 到 RESOLVED，发布治理缺口被实际关闭。
6. **独立评审被纳入而非回避**：黄（偏红）评级与 Top5 缺口写入发布说明/章程/风险/复盘，作为下一阶段整改清单。

**做得不足的**：

1. **写实核心目标未交付**：真实淘宝商品 3D 资产为 0、无商品→3D 转换生产线、下游未消费；品牌地板贴图待授权；3DGS 未接入——用户「照片级真实商品/3DGS 转 Blender」目标远未达到，v0.4.0 只能作为基线/骨架。
2. **写实 P0 零实机复验**：补丁虽已合入，但无 Blender 5.2 渲染、无浏览器 A/B、无真实 GPU 帧率/耗时/温度；23 项 realism 测试含文档契约/token 断言，不能证明观感变好；评审快照时甚至尚未合入，最终验证也未补实机。
3. **证据时效与独立重跑缺口**：QA 基线报告 08:52 冻结早于 08:54 后写实增量；虽已由 QA v1.1 最终（09:22）完成 RC 验收，但该验收为基于 Lead 最终证据 + QA 轻量文件复核，QA 未独立重跑写实增量 527 项/clipping/最终浏览器截图/原生 Blender；新截图仅 1 张最终 WebGL 截图，原始最终日志路径待归档；与基线阶段 QA-V04-02/03/05 同类问题部分延续（评审曾批评「绿灯是旧代码的」）；独立重跑列下一阶段验证项。
4. **地板与选品名实不符风险**：地板代码/注释仍称「flooring company sample library」、命名与贴图来源错配、AO 未接、1k 近景有限；选品淘宝/京东覆盖极薄、部分链接/价格可核验性弱、内购价口径易误读、UI 未接、建模仅排队占位。
5. **穿模审计覆盖不足**：仅 2D 多边形+竖向门控，无网格级三角求交、无门扇/抽屉/柜门开启扫掠、白名单硬编码、软装规则重推可能漂移；0 违规易被误读为「逐三角网格无穿模」。
6. **热管理与资源约束**：Blender 重负载后 74.1°C，plugins 截图失败；高负载资产/渲染使风险更大，守卫仍偏事后检查，缺运行中采样/自动熔断。
7. **回滚就绪仍缺口**：AI-03 正式回滚演练未执行；v0.4.0 独立源快照未确认；旧 manifest 已被 0.4.0 覆盖，回滚 v0.3.0 依赖备份的旧 manifest。

**根因分析**：

| 问题 | 直接原因 | 根本原因（流程/契约/制度） | 影响 | 归类 |
| --- | --- | --- | --- | --- |
| 真实商品资产 0 / 下游断链 | 导入器只接受用户已提供的 GLB/glTF；无商品→3D 转换/烘焙/LOD；workbench/Blender 未读真实商品清单 | 把「入库闸门」当成「生产线」；核心目标缺端到端纵切与验收样例；平台商品不提供 3D 模型的上游现实未在计划早期正面解决 | 核心用户目标未达成，只能称骨架 | 需求/技术/计划 |
| 写实零实机 | P0 合入晚于 QA 基线；最终阶段温度/时间约束下只做静态与测试验证 | 写实验收标准仍以契约/文档测试为主，未把「实机 A/B 截图 + 真实 GPU 指标」设为合入硬门禁 | 观感提升未证实，存在过度承诺风险 | 验证/流程 |
| 独立重跑/证据缺口 | QA 基线报告 08:52 冻结；08:54 后增量先由 Lead 最终验证与独立评审覆盖；QA v1.1（09:22）在只更新文档/温度约束下以 Lead 证据 + 轻量文件复核完成 RC 验收 | 基线冻结后新增范围未触发独立 QA 重新立项/重跑；证据冻结门闩未覆盖写实增量；独立重跑被推迟到下一阶段 | RC 验收结论成立，但独立运行时证据与完整截图套件仍待下一阶段补齐 | 治理/流程 |
| 地板/选品名实不符 | 占位素材/离线快照被放在「地板公司样本库」「搜索建模」叙事下；代码注释与文档未统一 | 对外用语与内部占位策略未同步；缺命名/来源一致性测试与 UI 文案审查 | 误导风险、评审扣分 | 沟通/合规 |
| 穿模仅 2D | 审计器用 2D 多边形+竖向区间，缺网格解析/BVH/扫掠 | 交付时间与复杂度权衡下选择快速覆盖，未明确验收口径边界 | 0 违规被高估为物理无穿模 | 技术/沟通 |
| 高温 74.1°C | Blender 重负载后截图阶段才被 guard 读到 | 单机高负载缺运行中采样/自动熔断与任务分段 | 截图失败、机器高温、被迫停止 | 环境/运维 |
| 回滚演练未执行 | 压缩窗口优先功能/验证；AI-03 未设硬截止与签收 | 回滚演练不是发布构建前置硬门闩 | 切换前仍有回滚风险 | 治理 |

**与计划的偏差**：① 交付定位从「完成」回落为「 RC 内部发布候选」——核心目标仅部分达成；② 写实增量范围扩张（real-assets/flooring/realism/clipping/sourcing 五条线 + 独立评审）远超原 v0.4.0 基线范围，时间/温度约束下部分只到规范/骨架/占位；③  RC 验收由 QA v1.1 基于 Lead 最终证据+轻量文件复核完成，独立重跑、原生 Blender 实机、浏览器 A/B 与真实 GPU 仍列下一阶段；④ 地板品牌贴图未取得授权；⑤ 外部搜索 API 未实测、建模执行未落地；⑥ 回滚演练 AI-03 仍未执行；⑦ 产物构建与 update 修复（QA-V04-01）最终完成并 RESOLVED / CLOSED，符合发布治理要求，但晚于代码完成与基线 QA；源码包 09:24:38 重建后 manifest 09:24:39 更新，QA v1.1（09:22）引用的是 09:18:49 首版源码包哈希，以当前 manifest 为准。

### 12.6 行动项（ RC 后，AI-19 起为候选/建议，待 lead 确认）

| 编号 | 行动项 | 类型 | 责任 | 优先级 | 状态 / 验收标准 |
| --- | --- | --- | --- | --- | --- |
| AI-19（候选） | 打通 1 条真实商品端到端纵切：授权证据审核→导入→workbench/Blender 消费→旗舰方案→穿模审计→截图；建立商品多视图→3D/烘焙/LOD 转换与按品类三角/贴图/显存预算 | 产品/技术 | real-assets-lead / lead / Assets / QA | P0 | 真实授权商品 ≥1 个入库并进入方案渲染；`real_product_library` assets>0；下游绑定与截图证据；R25/R26 缓解 |
| AI-20（候选） | 写实 P0 实机复验：串行+温度守卫下做 Blender 5.2 渲染与浏览器 A/B 截图、真实 GPU 帧率/耗时/温度；文档契约测试与运行时验收分离 | 验证 | realism-lead / Interior / Performance / QA | P0 | A/B 截图与真实 GPU 指标入档；未通过前不得称照片级写实；R28 缓解 |
| AI-21（候选） | 3DGS→PBR glTF 真实样例纵切；`GSPLAT_NATIVE_SUPPORTED` 仅在 Blender 实测通过后开启；原生 splat 资产哈希/许可登记 | 技术/验证 | realism-lead / lead | P1 | 真实样例导入并出图；否则保持禁用与如实文案；R28 |
| AI-22（候选） | 地板整改：统一改名「CC0 占位材质库」；取得品牌授权样本后替换；评估 2k/AO 接入、色卡/ΔE、命名与来源一致；UI 不展示为品牌型号真实纹理 | 合规/写实 | flooring-lead / real-assets-lead / lead | P1 | 品牌授权样本与许可登记；2k/AO/ΔE 报告；R27 缓解 |
| AI-23（候选） | 穿模审计升级：接入 GLTF 网格/OBB 分部件盒、门扇/抽屉/柜门开启扫掠、白名单外置带 owner/expires_at、已知穿透样例召回率验收；对外表述限定 2D 严格外部口径 | 质量/几何 | clipping-lead / QA | P1 | 网格级审计报告与召回率证据；R29 缓解 |
| AI-24（候选） | 选品闭环与合规数据源：官方 API/品牌官网/用户提供链接/离线快照优先；连接器实测（SSRF 守卫、出站白名单）；建模 provider 状态机与结果验收；价格类型/快照时间/证据哈希；UI 接入与端到端 mock 测试 ≥20 条；不抓取/不绕风控 | 产品/合规 | sourcing-lead / lead | P1 | 至少 1 个合规连接器可用或明确仅离线+用户链接；建模不伪造；R30 缓解 |
| AI-25（候选） | 独立重跑复验与证据补齐：QA v1.1 最终（09:22）已完成基于 Lead 证据+轻量文件复核的 RC 验收；下一阶段由 QA 独立重跑写实增量测试（527 项构成）、严格外部 clipping、最终浏览器/原生 Blender 复验；补完整截图套件（plugins/多机位/真实商品样例/地板/写实 A/B）；归档 Lead 最终验证原始日志 | 验证/治理 | QA Lead / Lead | P1 | 独立重跑记录与原始日志归档；完整截图套件落盘；R31 缓解 |
| AI-26（候选） | 热管理升级：运行中温度采样与自动熔断（>65°C 等待、>70°C 停止重负载）、重任务全局串行锁、分段采样；高负载前先演练 | 环境/运维 | 环境/运维 / 全体 | P1 | 温度日志与熔断演练记录；避免重演 74.1°C；R31/QA-V04-06 |
| AI-27（候选） | 真实 GPU/低端性能基线与优化：真实 GPU 复测 FCP/帧时间/内存；按需渲染、gzip/brotli、首屏 JS 代码分割、GLTF/贴图压缩懒加载；评估地板 12 MB 与新资产对首屏/显存影响 | 性能 | Performance Lead / QA / Assets | P2 | 真实硬件基准报告与优化前后对比；R32 缓解 |
| AI-28（候选） | 发布/回滚：AI-03 正式回滚演练完成并记录；补建/确认 v0.4.0 独立源快照；回滚 v0.3.0 需旧 manifest 备份；对外发布前完成产品负责人验收与 QA-V04-02～06 清理 | 治理/发布 | Program Lead / QA / PMO | P1（对外发布前） | 演练记录、源快照、旧 manifest 备份、QA 开放项关闭；未对外发布前保持内部 RC 口径 |
| AI-12～18（既有候选） | 真实视觉端点验证（平台具备模型后）、资产库扩充、真实 GPU 基线、证据时效闭合（PWA 升级重跑/UX 报告勘误）、数据卫生、plugins 截图/多机位 | 验证/证据/改进 | 见 §6 | P2–P4 | 继续跟踪；其中相关部分由 AI-19～28 承接/细化 |

### 12.7 未关闭事项移交（ RC 后）

| 事项 | 来源 | 性质 | 移交对象 | 备注 |
| --- | --- | --- | --- | --- |
| 真实商品资产 0 / 转换生产线 / 下游断链 / 授权真实案例 | R25、R26、AI-19 | 核心目标未达成 | real-assets-lead / lead | 不得称已接入淘宝真实商品；先做 1 条端到端纵切与授权审核 |
| 写实 P0 未实机、3DGS 未接入 | R28、AI-20、AI-21 | 高优先验证 | realism-lead / Interior / Performance / QA | 未实测前不称照片级写实/3DGS 已接入；保持 `GSPLAT_NATIVE_SUPPORTED=False` |
| 地板品牌贴图待授权、1k/AO/命名错配/措辞 | R27、AI-22 | 合规/写实遗留 | flooring-lead / real-assets-lead / lead | 当前仅 CC0 占位材质库；统一改名、授权后替换 |
| 穿模审计 2D 局限 | R29、AI-23 | 质量遗留 | clipping-lead / QA | 0 违规仅指 2D 严格外部口径；网格级/开启扫掠待补 |
| 外部搜索 API 未实测、建模仅骨架、选品闭环未打通 | R30、AI-24 | 产品/合规遗留 | sourcing-lead / lead | 仅后端骨架+离线快照；不抓取/不绕风控；建模请求不伪造 |
| 独立重跑/完整截图套件/原始最终日志归档缺口、QA-V04-02/03/05 | R31、AI-25 | 治理/证据遗留（RC 验收已完成轻量复核） | QA Lead / Lead / perf / UX | 下一阶段独立重跑写实增量测试/clipping/最终浏览器/原生 Blender；补完整截图套件与日志归档；既有开放项继续跟踪 |
| 真实 GPU/低端性能基线、写实后未重测 | R32、AI-27、R07 | 性能遗留 | Performance Lead / QA | 3.89 FPS 仅 SwiftShader 参考，不代表真实 GPU |
| 温度守卫升级（运行中采样/自动熔断） | QA-V04-06、R31、AI-26 | 环境/运维 | 环境/运维 / 全体 | 高负载前落实 |
| AI-03 正式回滚演练、v0.4.0 源快照、旧 manifest 备份 | AI-03、AI-28、R09 | P0 切换前 | Program Lead（QA 见证） | 对外发布/正式切换前完成 |
| 真实视觉未验证 | R17、R24、AI-12 | 外部依赖，非阻断 | Vision Lead / Lead | 保持 `disabled`，平台具备模型后按启用步骤验证 |
| QA-V04-04 同名项目、QA-V04-05 plugins 截图/多机位 | QA-V04-04/05、AI-17/18 | S4 非阻断 | lead / 运维 / QA / UX | 验收重建截图证据；演示前清理同名项目 |

### 12.8 阶段经验沉淀

1. **规范/门禁先行只能保证「不越界」，不能替代「真交付」**：real-product-asset-spec v1.1 与导入器质量高，但 `assets=0` 说明核心价值在真实授权资产与转换/下游纵切；下一阶段以端到端样例为验收单位。
2. **契约测试 ≠ 实机验收**：写实 P0 的 23 项测试通过不等于 Blender/浏览器观感改善；必须建立实机 A/B 截图、真实 GPU 指标、耗时/温度记录作为合入/宣称前置门禁。
3. **诚实是资产，但需与对外口径纪律配套**：`assets=0`、CC0 占位、`GSPLAT_NATIVE_SUPPORTED=False`、`needs_provider`/`parametric_placeholder` 都做对了；仍需统一代码注释/文档/UI 用语（地板「样本库」改名、内购价口径、参考模型页不等于可下载模型），避免局部措辞抵消诚实标注。
4. **独立评审要早于冻结**：评审在 08:54–08:58 抓到「绿灯是旧代码的」「文档契约测试」「下游断链」等关键缺口；若评审与修复/验证更早交错，可减少最终 RC 的遗留。
5. **证据必须绑定最终产物哈希与独立重跑**：QA v1.1 最终已用 Lead 证据+轻量文件复核完成 RC 验收，但写实增量仍缺 QA 独立重跑、完整截图套件与最终日志归档，且源码包 09:24:38 重建使 09:22 复核的源码包哈希过时；下一阶段每轮冻结后由 QA 独立重跑并归档原始日志与产物哈希，而非仅由实现方/Lead 通报。
6. **热管理是硬约束**：单机高负载下 74.1°C 已导致截图失败；资产/渲染更重，必须运行中采样+自动熔断+全局串行，而非事后读取。

### 12.9 证据清单（增补）

| 证据 | 路径 / 值 | 时点 / 来源 |
| --- | --- | --- |
| Lead 最终验证 | ruff PASS（指定范围）；527 passed/0 failed/15.47 s；smoke 62/0/0；clipping strict 90/128/160㎡ violations=0（S1/S2/S3=0、external=0、whitelisted=13）exit 0；sourcing API 200；6 插件；model-request needs_provider/parametric_placeholder；vision disabled；PWA v9；perf 24 帧 3.89 FPS SwiftShader | 2026-12-22 09:19 Lead 通报；原始最终日志路径待归档 |
| dist v0.4.0 manifest | version 0.4.0、released_at 2026-12-22；`rd-web-0.4.0.zip` 26,564,883 B sha256 `07e353e627d9022e689dab833af54bc7a479ecc75c5416124498ff35c52b9485`；`rd-source-0.4.0.zip` **59,123,346 B sha256 `082db098b2540977b5193950134dec712c75ff54b63a1d464bd690017747e55d`**（09:24:38 重建；首版 09:18:49 为 50,589,871 B `cad28829…608d4`，已被取代）；android-debug 16,861 B sha256 `851cddc7…`（debug 外壳，与旧 0.3.0 字节相同） | `dist/update_manifest.json`，09:24:39 更新；QA v1.1（09:22）复核的是首版源码包哈希 |
| 包内容审计 | web 81 项 / source 394 项；无 `.env`/runtime/tmp/backups；含 38 模型文件、24 地板贴图、GLTFLoader、sourcing、audit_clipping | Lead 通报 09:19 |
| 更新检查 | `/v1/system/update?current=0.4.0` → latest 0.4.0、update_available=false；QA-V04-01 RESOLVED | Lead 通报 09:19 |
| 独立评审 | `docs/product/cross-vendor-review-v0.4.0.md`：黄（偏红），Top5 缺口，未通过「已完成」验收 | 08:54–08:58 快照，08:58:49 落盘 |
| 专项文档 | `docs/assets/real-product-asset-spec.md`（v1.1）、`docs/assets/flooring-library.md`、`docs/rendering/realism-plan.md`、`docs/sourcing/brand-sourcing.md`、`docs/qa/clipping-audit-v0.4.0.md`（以落盘为准） | 08:55–09:18 落盘 |
| 测试构成 | `test_real_product_pipeline.py` 103、`test_flooring_library.py` 9、`test_realism_contract.py` 23、`test_clipping_audit.py` 等 30、`test_brand_sourcing.py` 28；连同基线 201 + vision 112 + assets 4 + PWA 17 = 527 | Lead 最终 pytest 09:19 |

### 12.10  RC 签批

| 角色 | 姓名 / 代理 | 签署 / 状态 | 日期 |
| --- | --- | --- | --- |
| 记录 | PMO（pmo-v04） | 已编制 v0.3  RC 增量 | 2026-12-22 |
| 独立评审 | vendor-reviewer-fallback | 黄（偏红）；未通过「已完成」验收；可继续迭代 | 2026-12-22 08:58 |
| 审定 | Program Lead（lead） |  RC 内部发布候选；待签收/确认对外口径 | — |
| 最终验收 | 产品负责人（用户） | 待确认；未签署前不得称已验收正式版或照片级写实已完成 | — |

### 12.11 修订记录（续）

| 版本 | 日期 | 修订人 | 说明 |
| --- | --- | --- | --- |
| v0.3 | 2026-12-22 | PMO（pmo-v04） | ** RC 收尾增量**：新增 §12（最终验证 527 passed/15.47 s、smoke 62/0/0、clipping strict 0 违规、sourcing API/6 插件、dist v0.4.0 哈希、QA-V04-01 RESOLVED；目标对照与独立评审黄偏红 Top5；R25～R32；做得好/不足/根因/偏差；AI-19～28；移交；经验；证据；签批） |
| v0.3.1 | 2026-12-22 | PMO（pmo-v04） | **同步 QA v1.1 最终（09:22）与重建后 manifest（09:24:39）**：QA 结论「可发布内部 RC；写实生产级仍需用户资产/授权/3DGS provider」，验收为 Lead 最终证据 + QA 轻量文件复核，独立重跑列下一阶段；QA-V04-01 RESOLVED/CLOSED；补充最终 WebGL 截图（assets 5/5、Objects 308 / Tris 170,817、0 pageerror）；源码包更新为 59,123,346 B `082db098…5077b13f`；R31/AI-25/移交/经验同步为独立重跑与证据补齐 |
