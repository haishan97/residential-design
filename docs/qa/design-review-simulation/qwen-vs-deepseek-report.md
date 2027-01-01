# 内核适用性对比：Qwen4-35B-A3B vs DeepSeek（初步）

- 日期：2027-01-01；分支 `feat/design-review`
- 目的：回答「Qwen4-35B-A3B 这个小模型能否完整跑通整个智能体；与 DeepSeek 使用上是否有差别、差在哪里」
- 数据：`chat-turns-qwen.json` / `chat-turns-deepseek.json`（同一脚本 `scripts/simulate_chat_turns.py --mode qwen|deepseek`，12 个相同场景、各自全新项目、真实内核 + 完整运行时：体检 → 操作 → 耦合检查 → 修复轮 → 回复）
- 样本量只有 12 轮，以下结论是**初步的、模糊的**，不构成基准测试。

## 1. 配置

| | DeepSeek | Qwen4-35B-A3B |
|---|---|---|
| 接入方式 | 同一内核类 `DeepSeekKernel(provider=...)`，OpenAI 兼容 `/chat/completions` | 同左（同济 AGI 网关 `agi.tongji.edu.cn/v1`，校园网私网地址需显式 `DESIGN_QWEN_ALLOW_PRIVATE_ENDPOINT=true`） |
| 思考开关 | DeepSeek 专属 `thinking` 参数 | 不发送（网关自带 reasoning，思考在 `reasoning_content`，答案在 `content`） |
| 防护 | — | 网关地址做公网校验（私网需显式确认） |

## 2. 结果总表

| 指标 | Qwen4-35B-A3B | DeepSeek |
|---|---|---|
| 有真实生效操作的轮次 | **10 / 12** | **10 / 12** |
| 单轮耗时（均值 / 最长） | **约 33 s / 124 s** | **约 5 s / 8 s** |
| JSON 纪律 | `extract` 未过 IntentResult 严格校验（8 处不符）→ 已降级为确定性解析兜底；plan 靠内核容错提取 | `extract` 通过；plan 同样走容错提取 |
| 体检耦合 | 两轮出现"新增"（旋转餐桌引入侧身通道；扫地机图层灯具重排——真实后果） | 两轮出现"新增"（冰箱压插座；衣柜挡柜门） |
| 「加洗衣机」全链路（点位×3 + 建模） | ✅ 一轮内自发完成 4 项操作，点位命名专业（"专用地漏+存水弯"） | ❌ 同轮 0 操作（明确解释"引擎校验结果是 ask"）；在单轮冒烟中曾成功 |

## 3. 逐轮耗时与操作（12 场景）

| # | 场景 | Qwen | DeepSeek |
|---|---|---|---|
| 1 | 加台灯 | 22 s，2 项生效 | 4 s，1 项 |
| 2 | 沙发左移 300 | 16 s，1 项 | 3 s，1 项 |
| 3 | 层高 3 m | 16 s，1 项 | 4 s，1 项 |
| 4 | 餐桌转 90° | 18 s，1 项 | 5 s，2 轮修复后 2 项 |
| 5 | 沙发挪到入户门 | 18 s，**0 项（拒做）** | 6 s，2 项（顺带解决直吹） |
| 6 | 主卧加衣柜 | 40 s，1 项 | 7 s，1 项 + 1 项被拒 |
| 7 | 空调移位 | **124 s，0 项** | 6 s，0 项（两模型本轮都空转） |
| 8 | 扫地机基站 | 27 s，2 项 | 4 s，1 项 |
| 9 | 次卧床转向 | 26 s，1 项 | 5 s，1 项 |
| 10 | 厨房加冰箱 | 42 s，**3 项**（建模+插座，命名"嵌入式薄款"） | 8 s，**3 项**（建模+两个插座，一个略冗余） |
| 11 | 客厅加洗衣机 | 17 s，**4 项**（给水+排水+插座+建模，全链路自发完成） | 4 s，**0 项** |
| 12 | 阳台洗衣机+水电+插座 | 36 s，**6 项** | 8 s，5 项 + 1 noop |

## 4. 模糊结论

1. **能跑通**：Qwen4-35B-A3B 在同一套内核 / 工具 / 体检闭环上完整跑通 12 个场景，10/12 轮有真实生效操作，包括本轮新增的「自主建模」和「水电点位」——甚至比 DeepSeek 更主动：「客厅加一台洗衣机」它自发完成了点位×3 + 建模的全链路，而 DeepSeek 同轮空转。
2. **最大的差别是延迟，不是能力**：Qwen 是推理模型（思考占 `reasoning_content`），单轮 15–124 s，比 DeepSeek（3–8 s）慢 5–20 倍；最坏一轮等了两分钟还没有产出操作。**交互式对话的主内核仍建议 DeepSeek**；Qwen 适合离线批处理、夜间自动体检、或作为 DeepSeek 故障时的降级通道。
3. **格式纪律弱一档**：Qwen 的 `extract` 输出对不上 IntentResult 的严格 schema（已降级为确定性解析兜底，用户无感）；plan 的 JSON 靠内核的容错提取兜住。工程上已经消化，但说明小模型的输出契约更脆。
4. **指令服从有波动，两个模型都有**：两边的"该动不动"（本样本各 1–2 轮）更像 LLM 随机性而非模型等级差异——同一条 DeepSeek 在不同批次里对同一句话时而执行时而拒绝。
5. **质量面的小观察**：Qwen 给点位起的名字更专业（"专用地漏+存水弯"、"嵌入式薄款"），DeepSeek 曾在同一轮加了一个略冗余的插座。样本太小，只作记录不作结论。

## 5. 复现

```bash
# .env 里配置 DESIGN_QWEN_API_KEY / DESIGN_QWEN_BASE_URL / DESIGN_QWEN_MODEL
# （校园网私网网关需 DESIGN_QWEN_ALLOW_PRIVATE_ENDPOINT=true）
python scripts/simulate_chat_turns.py --mode qwen
python scripts/simulate_chat_turns.py --mode deepseek
```
