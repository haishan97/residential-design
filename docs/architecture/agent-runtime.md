# 自建智能体运行时（Agent Runtime）

> 代码：`src/residential_design/agent/`（`ops.py` · `policy.py` · `tools.py` · `memory.py` · `runtime.py`）。
> 测试：`tests/test_agent_ops.py` · `tests/test_agent_memory.py` · `tests/test_agent_runtime.py`。

## 1. 要解决的问题

此前的"智能体"是一条固定管线：`extract → update_spec → validate → preview → compose_reply`。

| 症状 | 根因 |
| --- | --- |
| "把它往左挪 200" 解析不出"它" | 每次调用新建会话，零记忆 |
| 聊天改了、工作台没变，或反之 | 聊天写 `object_intents`（按品类寻址、只追加回放），拖拽写 overlay（按 id 寻址），两条写入路径互不相通 |
| 有歧义时什么都不发生 | 引擎 `len(candidates) > 1: continue`，静默吞掉 |
| 过程面板像假进度条 | 7 个固定阶段标签包装线性管线，同参数 preview 重复构建 3 次 |
| "记忆"没有记忆 | `_sync_memories` 每版全量重写规格快照 |
| 越聊越贵 | 每轮把全部家具坐标 + 全量条件 + 知识库发给模型 |

## 2. 架构

```
用户输入 ──► AgentRuntime.run_turn                      ◄── 内核（外接 LLM，HiAgent OpenAPI）
              │ 1. 构建有界上下文包：分层记忆 + 紧凑场景快照      │   只提议操作，不执行、不记忆
              │ 2. plan_operations ─────────────────────────────►│ plan_operations
              │ 3. 容错解析 + 预算截断                            │ repair_operations
              │ 4. ToolRegistry.run（工作副本，逐条 OpResult）    │ compose_reply
              │    └─ 有被拒 → 携带原因与最新场景 ◄──────────────►│
              │ 5. 提交：overlay 补丁（= 拖拽路径）+ 一个新 spec 版本
              │ 6. 回复：确定性结果块（真值）+ 内核说明
              │ 7. 压缩记忆，落盘 TurnRecord + Digest
              └─ 每一步都是真实 ProcessEvent ──► 过程面板
```

**职责边界**：内核是*无状态提议者*。循环、工具、记忆、守卫、几何、版本化全在确定性 Python 引擎里。
平台侧每次任务都新建会话，平台历史不可能泄漏进调用；对话记忆由本运行时独占。

### 2.1 操作协议 `ops.py`

带类型的操作，按 `asset_id` 寻址（稳定性来自场景快照），`(category, room_name)` 为兜底，必须唯一命中：

| kind | 关键字段 | 持久化路径 |
| --- | --- | --- |
| `add_asset` | category / catalog_id / quantity / placement / x,y | `object_intents`（引擎回放复现） |
| `move_asset` | asset_id 或 category+room；dx,dy / to_x,to_y / placement | **overlay**（与拖拽同一路径） |
| `rotate_asset` | rotation_deg | overlay |
| `remove_asset` | asset_id | `object_intents`（引擎按 id 精确删除） |
| `set_finish` | material_id | overlay |
| `set_context` | area / floor_height / kitchen_type / … | `project_context` |

规范直接编进字段约束（层高 2200–4500 mm、相对位移 ≤ 10 m、数量 1–12、坐标 0–50 m），
**通过 schema 的计划已在可执行包络内**；工具再叠加语义校验（目标存在且唯一、素材已知、无碰撞）。

### 2.2 工具注册表 `tools.py`

每个工具 = 操作模型 + `precheck`（语义拒绝原因）+ `apply`（改工作副本、产出 `OpResult`）。
几何、碰撞、素材查询全部复用 `preview.py` / `catalog.py` 的确定性原语，工具不发明几何。
`ToolContext.assets` 在每条生效操作后同步，因此同一轮里第 N+1 条操作基于第 N 条的结果推理。

`OpResult.status ∈ {applied, rejected, noop}`，拒绝必带 `reason`（如"有 2 个 table，请用 asset_id 指定：…#id"）。
这正是旧版静默 `continue` 的地方，现在成为内核可观察、可修复的信号。

### 2.3 分层记忆 `memory.py`

规格 = 设计真值，**不进上下文**；上下文只承载意图历史与决策。

| 层 | 内容 | 大小 |
| --- | --- | --- |
| hot | 最近 N 轮原文（用户文本、操作、结果） | `hot_turns`（默认 4） |
| warm | 再往前 M 轮，每轮一行确定性摘要 | `warm_turns`（默认 12） |
| cold · digest | 更早的轮次，按**整轮**结构化保存（决策 + 一行摘要） | `digest_items`（默认 40） |
| cold · archive | 溢出 digest 的轮次合并为一个聚合（轮数、按类型计数、被拒数） | 1 条 |

压缩是确定性的、每轮执行、幂等（水位线）。**越早的记忆压得越粗**；上下文大小是策略的函数，与轮数无关——
`test_memory_view_stays_bounded_as_the_conversation_grows` 对 23 轮与 200 轮断言结构完全一致，仅轮号位数增长。
当前事实与偏好每轮从规格重新推导，永不过期。

### 2.4 运行时 `runtime.py`

`plan → run → observe → repair(有界) → commit → reply → compact`。一次提交 = 一个 spec 版本（`change_reason="agent_ops"`，
provenance 记到 `/operations/<n>`）；无生效操作的轮次不升版本，但仍作为一轮被记住。回复以确定性结果块为真值，内核说明只能解释不能改写。

### 2.5 可调与规范 `policy.py`

全部走 `DESIGN_AGENT_*` 环境变量，默认值即安全值：

| 变量 | 默认 | 含义 |
| --- | --- | --- |
| `DESIGN_AGENT_MAX_OPS_PER_TURN` | 8 | 单轮操作预算，超出截断并报告 |
| `DESIGN_AGENT_MAX_REPAIR_ROUNDS` | 1 | 修复轮数上限（每轮一次内核调用） |
| `DESIGN_AGENT_HOT_TURNS` / `_WARM_TURNS` / `_DIGEST_ITEMS` | 4 / 12 / 40 | 三层记忆大小 |
| `DESIGN_AGENT_SNAPSHOT_MAX_ASSETS` | 80 | 场景快照上限 |
| `DESIGN_AGENT_COLLISION_CLEARANCE_MM` | 40 | 碰撞净距 |
| `DESIGN_AGENT_DISABLED_TOOLS` | 空 | 禁用的工具 kinds |
| `DESIGN_AGENT_ALLOW_REMOVE` | true | 破坏性工具总开关 |

规范侧不可绕过：schema 约束、碰撞、素材目录、规则引擎 `validate_spec`、结构形式/房屋状态的文本落地检查（复用 `guard.py`）。

## 3. 创新点（可对外表述）

1. **操作协议统一人机两条写入路径**：聊天里的每句话都是工作台上的一串操作，鼠标拖拽与智能体移动走同一 overlay 路径、同一碰撞校验。
2. **内核无状态、记忆自持**：LLM 平台只需"看包络、回操作"，可替换、可离线（mock）；记忆与压缩完全在引擎侧，行为可测、可复现。
3. **可证伪的有界上下文**：压缩是确定性算法并有测试锁定，而不是"让模型总结一下"。
4. **过程即审计**：`ProcessEvent` 是真实步骤而非标签；每条操作的 before/after、拒绝原因、冲突对象都落库。

## 4. 本次增量边界

- 已做：6 种操作、修复循环、三层记忆、真实 trace、策略化配置、前端操作行渲染（动词徽标 + 结果芯片）。
- 复用不改：`preview.py` 的布局与碰撞原语（仅给 remove 增加 `asset_id` 分支）；overlay / spec 版本化机制。
- 延伸点（未做）：更多工具（`apply_variant`、`render`、`set_wall_finish`）只需实现 `Tool` 三个方法并注册；digest 的 LLM 归并可作为可选策略挂入 `MemoryDigest.absorb`；HiAgent 侧可把 `plan_operations` 的 schema 固化进发布提示词以提高 JSON 稳定性。
