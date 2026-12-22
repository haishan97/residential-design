# 宣传部素材包（docs/publicity）

| 文件 | 用途 |
| --- | --- |
| `宣传部演示视频与宣传物料对接清单.docx` / `.pdf` / `.md` | 发给宣传部的主文件：视频脚本、可用素材、禁用清单、致谢、规格、审批与法务建议 |
| `assets/`（8 个文件，约 8.8 MB） | 已确认可公开的素材：CC0/程序化场景渲染成图、新版界面截图与架构图；`assets/README.txt` 有逐文件说明 |
| `build_publicity_docx.py` | 生成 Word 的脚本（python-docx；例如 `E:\anaconda3\python.exe docs\publicity\build_publicity_docx.py`） |

## 三条红线（务必转达宣传部）

1. **不展示其他品牌资产**：资产部入库或制作的真实商品模型、商品图、贴图，以及 `docs/qa/real-assets-alignment/` 的验证截图，一律不进宣传物料。
2. **不直接录屏当前工作台**：旗舰项目已绑定真实商品沙发；动态演示须使用隔离的 CC0 环境，或由项目组先撤回真实资产。
3. **不使用**：品牌选品结果界面、本地 `测试/` 任何资料、`incoming/` 未审素材、真实授权书、`.env` / API Key；不把 Cycles 渲染说成 3DGS 或实拍。

## 法务审核

需要。开源许可证只覆盖代码版权；品牌指名性使用、CC BY 署名、宣传用语、广告法与隐私需法务部复核（清单第 8 节、`docs/legal/public-release-compliance.md`）。
