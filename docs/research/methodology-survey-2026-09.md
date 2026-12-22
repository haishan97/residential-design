# 方法论文献综述（2026-09）

针对Residential Design当前七大痛点的最新方法论文献。所有 arXiv 编号均经 arXiv API 逐条核实（2026-09-29）。

## 检索脚本

`tmp/arxiv_search.py`（代理 127.0.0.1:7897；URL 白名单 + 响应限长 + 拒绝 DTD，Mimosa 加固版）。

## 按痛点分类

### A. 摆放不符合生活要求 / 审美 / 流畅性

| 痛点 | 论文 | arXiv | 核心思路 |
|---|---|---|---|
| 摆放不合生活要求 | I-Design: Personalized LLM Interior Designer | 2404.02838 | 以用户活动序列为中心布局，人体工学/动线约束显式建模 |
| 摆放不合生活要求 | CausalStruct: Causal Reasoning Elicits Controllable 3D Scene Generation | 2509.15249 | 对象间因果/依赖图（床贴墙、电视对沙发）作硬约束 |
| 摆放/审美评审 | SceneCritic: A Symbolic Evaluator for 3D Indoor Scene Synthesis | 2604.13035 | 符号规则评估器替代不稳定的 LLM/VLM judge |
| 约束求解范式 | Holodeck: Language Guided Generation of 3D Embodied AI Environments | 2312.09067 | LLM 只产约束，确定性求解器定坐标 |
| 布局生成 | NaLA: A 3D Native LLM Layout Agent | 2606.29395 | 避免 3D↔文本来回转换的信息损失 |
| 布局生成 | CasLayout: Cascaded 3D Layout Diffusion | 2604.27361 | 全局建筑约束 + 局部语义一致性级联 |
| 布局生成 | HLG: Comprehensive 3D Room Construction via Hierarchical Layout Generation | 2508.17832 | 层级式布局生成 |
| 布局生成 | Direct Numerical Layout Generation for 3D Indoor Scene Synthesis | 2506.05341 | 空间推理直接产数值布局，不过拟合小数据集 |
| 布局编辑 | Architect-Ant: Editable Automatic Furnishing of Architectural Floor Plans | 2606.10953 | 户型图自动摆家具且可编辑 |
| 基线方法 | LayoutGPT: Compositional Visual Planning and Generation with LLMs | 2305.15393 | CSS 风格结构化布局提示 |

### B. 意图 → 视觉 → 3D 流程不流畅（生成-评审-修订闭环）

| 论文 | arXiv | 核心思路 |
|---|---|---|
| SceneCraft: An LLM Agent for Synthesizing 3D Scene as Blender Code | 2403.01248 | LLM agent 产 Blender Python 代码，渲染截图反馈迭代 |
| BlenderAlchemy: Editing 3D Graphics with Vision-Language Models | 2404.17672 | VLM 看渲染图提修改意见 → 程序改场景 |
| LayoutVLM: Differentiable Optimization of 3D Layout via VLMs | 2412.02193 | VLM 评审 + 数值优化收敛布局参数 |

### C. AI 没有审美（美学可度量）

| 论文 | arXiv | 核心思路 |
|---|---|---|
| NIMA: Neural Image Assessment | 1709.05424 | CNN 图像美学/质量打分（经典基线） |
| Q-Align: Teaching LMMs for Visual Scoring | 2312.17090 | LMM 五级美学/质量打分，可评渲染图 |
| ArtiScene: Language-Driven Artistic 3D Scene Generation | 2506.00742 | 风格中间表示驱动艺术化场景 |

### D. 没有方案给客户选（多样性 + 候选评分）

| 论文 | arXiv | 核心思路 |
|---|---|---|
| Generating Diverse Indoor Furniture Arrangements | 2206.10608 | 同约束下生成多样化摆放 |
| RoomDesigner: Encoding Anchor-latents | 2310.10027 | 风格一致 + 形状兼容的方案变体 |
| Mixed Diffusion for 3D Indoor Scene Synthesis | 2405.21066 | 形状/位姿混合扩散 |

### E. 三维模型太粗糙（资产与材质保真度）

| 论文 | arXiv | 核心思路 |
|---|---|---|
| TRELLIS: Structured 3D Latents for Scalable and Versatile 3D Generation | 2412.01506 | 结构化 latent，高质量可控资产生成（开源可本地跑） |
| Hunyuan3D 2.0: Scaling Diffusion Models for High Resolution Textured 3D Assets | 2501.12202 | 文/图生 3D 带纹理；淘宝照片→模型即其 image-to-3D 路线 |
| IL3D: A Large-Scale Indoor Layout Dataset for LLM-Driven 3D Scene Generation | 2510.12095 | 27,816 布局 + 29,215 高保真资产，实例级 NL 标注（资产库索引来源） |
| Open-Universe Indoor Scene Generation using LLM Program Synthesis | 2403.09675 | LLM 程序合成 + 非精选资产库，无固定词表 |
| DreamMat: High-quality PBR Material Generation | 2405.17176 | 几何/光照感知的 PBR 材质扩散 |
| MCMat: Multiview-Consistent and Physically Accurate PBR Material Generation | 2412.14148 | 多视角一致 PBR 材质 |
| MaterialMVP: Illumination-Invariant Material Generation | 2503.10289 | 光照不变的 PBR 生成 |
| TexGaussian: Generating High-quality PBR Material via Octree-based 3DGS | 2411.19654 | 八树 3DGS 产 PBR |
| Chord: Chain of Rendering Decomposition for PBR Material Estimation | 2509.09952 | 渲染分解估计 PBR |
| GS-PI: Appearance Decomposition for PBR Gaussian Assets | 2609.19907 | PBR 高斯资产外观分解 |

## 工程实践（API 不稳：中转乱、仅 DeepSeek 稳定）

非论文问题，标准工程手段：

1. **提供商注册表 + 健康评分**：滑动窗口记录各通道成功率/P95 延迟，低于阈值自动降级；DeepSeek 主通道，中转池备用。
2. **请求对冲（hedging）**：Dean & Barroso, *The Tail at Scale*（CACM 2013）—— 超 P90 未响应就并发第二份请求取先回者。
3. **熔断器**：单通道连续失败 N 次熔断 5 分钟。
4. **语义缓存**：意图抽取重复率高（同户型同需求），命中即回。
5. **本地兜底**：关键路径（意图抽取）可用 Ollama/vLLM 本地小模型兜底，断网可出方案。
6. Residential Design已有 `vision_primary` 路由 + 回退链，形式化成上述 registry 即可。

## Residential Design落地优先级（建议）

1. **方案候选 + 符号评分**（痛点 D）：架构现成——candidate 机制已在（`confirmed_candidate_id`），规则引擎已在；N 方案 → 12 规则 + 美学打分 → 排序出缩略图。
2. **渲染-评审-修订闭环**（痛点 A/B，SceneCraft/BlenderAlchemy 模式）：渲染 worker 已能截帧，接 VLM 评审 → 回写 spec 参数迭代。
3. **资产升级**（痛点 E）：PolyHaven PBR 贴图 + Hunyuan3D 图生模（工具链已接）。
4. **Provider registry**（痛点 F）：健康评分 + 对冲 + 缓存。
