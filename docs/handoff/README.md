# 对接资料（Handoff）

本目录是给**外部协作部门 / 供应商**使用的对接单与填写模板，用于收集 v0.4.0仍缺的授权素材与外部接口。

> **2026-12-22 进展**：H1 已先行接入 1 件 CC-BY-4.0 的 Wayfair 真实商品沙发模型 `wayfair_mercer41_frankie_velvet_sofa`（SKU `MCRF6337`，绑定 `sofa_3seat_modern`，WebGL + Blender 均实测替换）。淘宝/天猫商品、品牌地板贴图、3DGS/摄影测量 provider、外部搜索 API 与视觉端点仍按本单继续收集；请勿把 Wayfair/CC-BY 资产当作淘宝商品，也不要提交任何未授权素材或真实密钥到本目录。

| 文件 | 用途 |
| --- | --- |
| `v0.4.0-真实资产与外部接口对接单.docx` | **发给对方的主文件**（8 页，可编辑、可签字）。Word 版便于填写接收部门/对接人/日期 |
| `v0.4.0-真实资产与外部接口对接单.pdf` | 同内容的只读 PDF，便于直接转发/打印 |
| `v0.4.0-真实资产与外部接口对接单.md` | Markdown 源稿，便于版本对比与后续修改 |
| `templates/real_product_meta.template.json` | H1 每件真实商品的 `meta.json` 填写模板（含注释字段，导入时自动忽略以下划线开头的说明键） |
| `templates/flooring_pbr_intake_template.csv` | H2 地板 PBR 样本登记表（Excel 可直接打开，UTF-8 BOM） |
| `templates/delivery_manifest_template.csv` | 每批交付的文件清单模板（文件名、SHA-256、授权到期日） |
| `build_handoff_docx.py` | 生成 Word 的脚本（需要 python-docx，例如 `E:\anaconda3\python.exe docs\handoff\build_handoff_docx.py`） |

## 对接事项速览（详见对接单）

| 编号 | 事项 | 交付物 | 优先级 |
| --- | --- | --- | --- |
| H1 | 真实商品 3D 资产 | 授权 GLB/GLTF + 贴图 + `meta.json` + 授权证据（+ 可选商品图） | 高 |
| H2 | 品牌地板 PBR 样本 | albedo / normal / roughness 贴图 + 样本信息 + 授权 | 高 |
| H3 | 3DGS / 摄影测量 | 重建好的 mesh glTF（推荐）/ 公网重建 provider / splat 文件 + 参考图 | 中 |
| H4 | 外部搜索 API | Serper / Tavily / SearXNG 任一（地址 + Key，加密渠道） | 中 |
| H5 | 视觉模型端点（可选） | OpenAI 兼容 base_url / model / api_key | 低 |

## 回传与处理

1. 对方按 `incoming/H1|H2|H3/<id>/` 目录交付，附 `delivery_manifest.csv`。
2. 我方 1 个工作日内跑自动校验并逐条反馈；授权证据人工审核后 `--approve` 生效。
3. 真实商品入库规范见 `docs/assets/real-product-asset-spec.md`；渲染门禁与下游消费见同文档 §10。

> 安全提示：API Key / Token 只通过密码管理器或加密渠道交付并写入本地 `.env`，不要写进对接单、模板或聊天记录。`docs/handoff/` 会随源码包归档，请勿把任何真实密钥或未脱敏的授权书原件放进本目录（授权证据随 `incoming/` 单独交付）。
