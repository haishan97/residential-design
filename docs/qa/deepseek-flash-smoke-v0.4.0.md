# DeepSeek Flash 程序化建模实测记录（v0.4.0）

- 日期：2026-12-23
- 模型：`deepseek-flash`（`https://api.deepseek.com/v1`，`thinking=disabled`）
- 用途边界：该 Key **仅用于建模**（参考图 → 白名单参数 → Blender GLB/预览）；外接语义智能体仍使用同济平台内置模型，不切换到 DeepSeek
- 参考物料：资产部 4 组家具参考图，每组 5 张不同角度（仅本地 `handoff/assets/references/`，不随仓库分发）
- 生成环境：本机 Blender 5.2.0 LTS，`procedural_blender_worker.py` 可信生成；所有生成资产标注 `llm-procedural`、`approximate=true`、`needs_verification=true`、`license=User-Provided-1.0`、`commercial_use=false`、`redistributable=false`
- 资产落盘：仅本机 `data/runtime/user_assets.json` 与 `data/runtime/procedural_models/`（不进入公开仓库或发布包）

## 1. 结果汇总

| 资产类别 | 目标 W×D×H (mm) | 实测 W×D×H (mm) | 部件 | 三角面 | Prompt / Completion / Total tokens | 估算费用 (CNY) | 总耗时 (ms) | 结果 |
| --- | --- | --- | ---: | ---: | --- | ---: | ---: | --- |
| 三人位布艺沙发 | 2280×950×830 | 2280×950×830 | 14 | 2,872 | 5,646 / 1,307 / 6,953 | 0.010874 | 8,210 | 成功 |
| 软包双人床 | 1640×2060×850 | 1640×2060×850 | 18 | 3,176 | 5,651 / 1,335 / 6,986 | 0.010615 | 8,331 | 成功 |
| 长方形餐桌 | 1800×900×750 | 1800×900×750 | 14 | 2,632 | 5,637 / 1,278 / 6,915 | 0.010373 | 10,905 | 成功 |
| 电视柜 | 1800×420×390 | 1800×420×390 | 17 | 1,244 | 5,638 / 1,258 / 6,896 | 0.010294 | 6,577 | 成功 |
| **合计** | — | 4/4 尺寸误差 0 | 63 | 9,924 | **27,750 tokens** | **0.042156** | 34,023 | **4/4 成功** |

- 4 件均写入临时库并成功保存；随后替换本机运行库中原先由会话视觉参数生成的 4 件资产（旧记录与文件已备份到本地 `backups/before_deepseek_smoke/`）。
- 每件均实际调用 DeepSeek Flash API；资产记录 `provider=deepseek`、`model=deepseek-flash`、`deepseek_api_used=true`，含真实 usage 与费用估算。
- 实测参考：`GET https://api.deepseek.com/models` 返回 `deepseek-flash`、`deepseek-v4-pro`；本次按要求仅使用 `deepseek-flash`。

## 2. 外观复核

- 沙发：米灰方正三人位轮廓，宽扶手、双坐垫、双靠垫、深色矮脚齐全；部件数由会话视觉版的 12 增至 14。
- 床：浅灰软包床头/床尾/侧帮，白色床垫、两只枕头与深色短脚；部件数由 14 增至 18。
- 餐桌：深棕圆角长方形桌面、四角直腿、内收望板；部件数由 9 增至 14。
- 电视柜：黑褐长柜体、两侧柜门、中部抽屉/开放格与黄铜色小拉手；部件数由 11 增至 17。
- 4 件仍属近似外观模型，不还原布艺褶皱、木纹或五金细节，不是 3DGS/摄影测量重建，不用于生产制造或商品真伪鉴定。
- 预览拼图：`handoff/assets/deepseek_flash_contact.jpg`；原始记录：`handoff/assets/deepseek_smoke_report_v0.4.0.json`。

## 3. 运行库接入复核

- `GET /v1/assets/procedural` 返回 4 件新资产（`provider=deepseek`、`model=deepseek-flash`、`deepseek_api_used=true`），绑定关系不变：
  - 沙发 → `sofa_3seat_modern`
  - 床 → `bed_queen_soft`
  - 餐桌 → `dining_table_6`
  - 电视柜 → `tv_cabinet_1800`
- WebGL 与 Blender 原生渲染均按 `approved 真实商品 → 运行时程序化资产 → 随包 CC0 → 程序化几何` 优先级加载；资产 ID 变为 `user_801b514974d4`（沙发）、`user_80a39fe327f6`（床）、`user_c04acfdd3f8a`（餐桌）、`user_b7f4f0e6aedf`（电视柜）。
- WebGL 复核（Playwright + ANGLE D3D11）：模型加载 `10/10`、`0 failed`；实际使用新资产的实例为 `procedural:user_c04acfdd3f8a`（餐桌）×2、`procedural:user_80a39fe327f6`（床）×3；主沙发由已批准的 Wayfair 真实商品模型优先覆盖。
- Blender 原生渲染复核（2026-12-23）：EEVEE standard、5 机位、约 **50.6 s**，`ok=true`；保存的 `.blend` 含 950 个对象，其中 `procedural:user_c04acfdd3f8a` 2 个网格、`procedural:user_80a39fe327f6` 3 个网格，以及 Wayfair 沙发 9 个网格、CC0 单椅 2 个网格；渲染后 CPU 56.3°C。
- 穿模审计复核（当前 `main`）：`scripts/audit_clipping.py --areas 90 128 160 --strict-external` 退出码 0；三个户型 `violations_total=0`、S1/S2/S3 均为 0、设计性叠放白名单 13 项。

## 4. 复现与安全

- `.env` 中 `DESIGN_DEEPSEEK_API_KEY` 仅保存在本机、已被 `.gitignore` 忽略；未写入任何跟踪文件、日志或文档。
- 外接语义智能体配置保持 `DESIGN_AGENT_MODE=external` 与 `DESIGN_SEMANTIC_AGENT_*`（同济平台内置模型），本次未修改。
- 复现脚本：按 `procedural_modeling.generate_deepseek_procedural_asset` 读取每组 5 张参考图，依次串行调用（未并行），总耗时约 34 s。

## 5. Cycles 渲染对比（2026-12-23）

| 引擎 / 质量 | 机位 | 耗时 | 结果 | 保存的 `.blend` 资产核对 |
| --- | ---: | ---: | --- | --- |
| EEVEE / standard | 5 | 50.6 s | `ok=true` | 950 对象；DeepSeek 餐桌 2 网格、床 3 网格、Wayfair 沙发 9 网格、CC0 单椅 2 网格 |
| Cycles / standard | 5 | 97.9 s | `ok=true` | 950 对象；资产组成与 EEVEE 一致（`procedural:user_c04acfdd3f8a` ×2、`procedural:user_80a39fe327f6` ×3） |

- Cycles 成图（仅本地留存，不随公开仓库分发）：`handoff/assets/deepseek_flash_cycles_overview.png`、`deepseek_flash_cycles_living.png`、`deepseek_flash_cycles_dining.png`。
- 观感：Cycles 下木地板反射、墙面软阴影与空间光感更接近路径追踪成图；新餐桌、床与 Wayfair 沙发均正常入镜。但 4 件程序化资产本身为低多边形近似（1,244–3,176 三角面、无真实布艺/木纹贴图），与相机高斯重建或摄影测量扫描的真实商品仍有明显差距，**不宣称达到 3DGS 写实等级**。
- 热管理：EEVEE 后 CPU 56.3°C；Cycles standard 后 CPU 56.3°C，均低于 70°C，重任务全程串行。
