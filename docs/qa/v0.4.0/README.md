# v0.4.0 验收证据索引（docs/qa/v0.4.0）

本目录是 v0.4.0 的截图、原生渲染成图与机读证据。结论与分层说明见 [acceptance-report-v0.4.0.md](../acceptance-report-v0.4.0.md)；发布说明见 [release-notes-v0.4.0.md](../../product/release-notes-v0.4.0.md)。

## 一、界面截图（Web，1440×900，Chrome headless / Playwright）

| 文件 | 内容 |
| --- | --- |
| `01_flagship_cad_1440.png` | 旗舰项目 CAD 工作台：平面图、规则审查提示、需求对话 |
| `02_flagship_blender_assets_1440.png` | Blender 工作台：CC0 glTF 家具 + PBR 地板 + 接触阴影 |
| `03_flagship_settings_vision_disabled_1440.png` | 设置面板：视觉智能体 `disabled` 状态展示 |
| `04_plugins_v040_1440.png` | 插件工作台：版本 0.4.0、6 个插件（含「品牌选品与建模请求」） |
| `05_flagship_mobile_390.png` | 移动端 390 px 视口 |
| `06_plugins_brand_sourcing_1440.png` | 品牌选品：输入「源氏木语 / H314R01」→ 1 候选（¥1,045 内购价、1604×854×762 mm、置信度 78%、未建模） |
| `07_render_engine_selector_1440.png` | 渲染环境弹层：新增「引擎」下拉，已选 Cycles · 路径追踪（写实） |
| `final_realism_blender_1440.png` | 写实 P0 合入后 WebGL 截图（assets 5/5、Objects 308 / Tris 170,817） |
| `final_realism_blender_render_gate_1440.png` | 真实商品渲染门禁 + PWA 生效后 WebGL 截图（0 pageerror / 0 失败请求 / 无横向溢出） |

## 二、原生 Blender 5.2.0 LTS 成图（旗舰澄园 128㎡ v1）

| 目录 | 引擎 / 规格 | 实测 | 说明 |
| --- | --- | --- | --- |
| `native/native_{living,bedroom,dining,overview}.png` | EEVEE Next，1120×720，standard | 约 13 s / 4 视图 | 默认实时预览路径；含 PBR 木地板、窗帘、glTF 茶几/边柜/橡木边几+陶盆多肉 |
| `cycles/cycles_{living,bedroom,dining,overview}.png` | Cycles GPU（OPTIX/CUDA），64 采样 + OIDN，1120×720 | 49.7 s / 4 视图 | 真实全局光照与柔和接触阴影 |
| `cycles_final/cycles_final_{living,bedroom,dining,overview}.png` | Cycles GPU，128 采样 + OIDN，1600×1024 | 156.2 s / 4 视图 | 高质量写实主图（README 引用 `cycles_final_living.png`） |

## 三、对比图

| 文件 | 内容 |
| --- | --- |
| `realism_compare_v0.3_vs_v0.4.png` | v0.3.0 原生 Blender（程序化地板/旧窗帘）→ v0.4.0 原生（PBR 地板/窗帘/边几多肉/新机位）→ v0.4.0 WebGL |
| `realism_compare_eevee_vs_cycles.png` | 同一场景 EEVEE Next 实时 vs Cycles GPU 路径追踪（64 采样） |

## 四、机读证据与日志

| 文件 | 内容 |
| --- | --- |
| `blender_5_2_probe.json` | Blender 5.2.0 LTS `.blend` RNA 探针：EEVEE Next P0 参数实际值 + 原生 Gaussian Splat 能力（无 splat 导入算子，`wm.ply_import` 仅 mesh PLY） |
| `api_probe.json` | 外接语义/视觉/系统接口探针结果（脱敏） |
| `asset_library_verification.json` | 7 个 CC0 模型 / 地板贴图的文件清单与哈希核对 |
| `pwa_perf_static_verification.json` | PWA 缓存名、SHELL 字节一致性、性能基准记录（SwiftShader 参考值） |
| `smoke_flagship.json` / `smoke_flagship.txt` | 旗舰项目在线 qa_smoke 明细（62 项） |
| `preview_flagship.json` / `preview_flagship_smoke.json` / `preview_legacy_regression.json` | 预览 JSON 快照（穿模审计与回归用） |
| `ui_refresh.json` | 界面刷新/版本提示相关记录 |
| `pytest_full.txt` / `ruff.txt` / `_assets_stdout.txt` / `_probe_stdout.txt` / `_shots_stdout.txt` / `_static_stdout.txt` | 基线 QA 阶段留存的测试与探针输出；**最新计数以验收报告为准**（当前全量 546 passed、ruff All checks passed、qa_smoke 62/0/0） |

## 五、不在本目录的相关证据

- 穿模审计：`docs/qa/clipping-audit-v0.4.0.md`、`docs/qa/clipping-whitelist-v0.4.0.json`、`docs/qa/clipping-v0.4.0/`（三户型 violations=0）。
- 写实方案与实测：`docs/rendering/realism-plan.md`（§8 实机记录：EEVEE、Cycles、glTF 导入、边几多肉、3DGS 能力）。
- 资产与地板库：`docs/assets/README.md`、`docs/assets/flooring-library.md`、`docs/assets/real-product-asset-spec.md`。
- 品牌选品：`docs/sourcing/brand-sourcing.md`。
- 外部协作对接单：`handoff/assets/`（Word / PDF / Markdown + 模板）。
- 发布产物：`dist/update_manifest.json`（大小 / sha256 的单一事实源）。
