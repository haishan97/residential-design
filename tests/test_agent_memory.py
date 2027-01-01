from __future__ import annotations

from residential_design.agent.memory import (
    AgentMemory,
    MemoryDigest,
    TurnRecord,
    build_memory_view,
    compact,
    summarize_turn,
    view_size_chars,
)
from residential_design.agent.ops import OpResult
from residential_design.agent.policy import AgentPolicy


def _turn(turn: int, *, applied: int = 1, rejected: int = 0, chat_only: bool = False) -> TurnRecord:
    if chat_only:
        return TurnRecord(turn=turn, task_id=f"t{turn}", spec_version=turn, user_text=f"问题 {turn}", ops=[])
    ops = [{"kind": "move_asset", "_label": f"移动 sofa_{turn}"} for _ in range(applied)]
    ops += [{"kind": "add_asset", "_label": f"新增 lamp_{turn}"} for _ in range(rejected)]
    ops += [{"kind": "set_context", "_label": "设置项目条件"}]
    results = [OpResult(op_index=i + 1, kind="move_asset", status="applied", summary=f"已移动 {turn}") for i in range(applied)]
    results += [OpResult(op_index=applied + i + 1, kind="add_asset", status="rejected", summary="重叠", reason="与「茶几」重叠") for i in range(rejected)]
    results += [OpResult(op_index=applied + rejected + 1, kind="set_context", status="applied", summary="层高=3000")]
    return TurnRecord(turn=turn, task_id=f"t{turn}", spec_version=turn, user_text=f"请求 {turn}", ops=ops, results=results)


def test_summarize_turn_is_one_deterministic_line():
    line = summarize_turn(_turn(3, applied=1, rejected=1))
    assert line.startswith("T3 v3：")
    assert "移动 sofa_3 ✓" in line
    assert "新增 lamp_3 ✗与「茶几」重叠" in line
    assert "设置项目条件 ✓" in line
    assert summarize_turn(_turn(4, chat_only=True)) == "T4 v4：对话（无操作）"


def test_compaction_moves_old_turns_into_digest_exactly_once():
    policy = AgentPolicy(hot_turns=2, warm_turns=1, digest_items=10)
    turns = [_turn(1, rejected=1)] + [_turn(n) for n in range(2, 6)]
    memory = AgentMemory(project_id="p", turns=turns)

    compacted = compact(memory, policy)

    # 5 turns: 2 hot, 1 warm, the 2 oldest absorbed into the digest.
    assert [record.turn for record in compacted.turns] == [3, 4, 5]
    assert [record.turn for record in compacted.hot(policy)] == [4, 5]
    assert [record.turn for record in compacted.warm(policy)] == [3]
    assert [entry.turn for entry in compacted.digest.entries] == [1, 2]
    assert compacted.digest.absorbed_through_turn == 2
    # Decisions keep the intent-changing ops (set_context applied; add rejected).
    assert compacted.digest.entries[0].decisions == ["T1 v1：设置项目条件（层高=3000）"]
    assert compacted.digest.entries[0].rejected == 1

    # Re-running compaction on the same memory absorbs nothing twice.
    again = compact(compacted, policy)
    assert [entry.turn for entry in again.digest.entries] == [1, 2]


def test_digest_overflow_folds_whole_turns_into_a_coarse_archive():
    policy = AgentPolicy(hot_turns=1, warm_turns=0, digest_items=4)
    turns = [_turn(n, rejected=1) for n in range(1, 9)]
    compacted = compact(AgentMemory(project_id="p", turns=turns), policy)

    # 8 turns: 1 hot, 7 absorbed, the digest keeps the last 4, 3 are archived.
    assert [entry.turn for entry in compacted.digest.entries] == [4, 5, 6, 7]
    archive = compacted.digest.archive
    assert archive.turns == 3 and archive.turns_from == 1 and archive.turns_to == 3
    assert archive.ops_by_kind == {"move_asset": 3, "add_asset": 3, "set_context": 3}
    assert archive.rejected == 3
    line = archive.render()
    assert line.startswith("T1–T3 归档：3 轮，共 9 项操作")
    assert "被拒 3" in line


def test_memory_view_stays_bounded_as_the_conversation_grows():
    """The core claim: the context is a function of the policy, not of turn
    count.  It grows while the tiers fill, then the structure is frozen; only
    the digits in turn numbers keep growing (logarithmically)."""
    policy = AgentPolicy(hot_turns=4, warm_turns=8, digest_items=10)

    def view_after(total_turns: int) -> dict:
        turns = [_turn(n, rejected=n % 2) for n in range(1, total_turns + 1)]
        memory = compact(AgentMemory(project_id="p", turns=turns), policy)
        return build_memory_view(
            memory, policy, facts=["面积 105 ㎡", "层高 2800 mm"], preferences=["现代风格"]
        )

    plateau = 4 + 8 + 10 + 1  # every tier is full and the archive exists from here on
    filling, full, long_run = view_after(12), view_after(plateau), view_after(200)
    assert view_size_chars(filling) < view_size_chars(full)

    def shape(view: dict) -> tuple[int, ...]:
        return tuple(len(view[key]) for key in ("decisions", "history", "archive", "earlier_turns", "recent_turns"))

    assert shape(full) == shape(long_run) == (10, 10, 1, 8, 4)
    assert view_size_chars(long_run) - view_size_chars(full) < 0.2 * view_size_chars(full)


def test_facts_and_preferences_come_from_the_caller_not_from_history():
    policy = AgentPolicy()
    memory = AgentMemory(project_id="p", digest=MemoryDigest(absorbed_through_turn=3), turns=[_turn(4)])
    view = build_memory_view(memory, policy, facts=["面积 88 ㎡"], preferences=["奶油风"] * 60)

    assert view["facts"] == ["面积 88 ㎡"]
    assert len(view["preferences"]) == policy.digest_items
    assert view["recent_turns"][0]["user"] == "请求 4"
    assert view["recent_turns"][0]["outcome"] == ["✓ 已移动 4", "✓ 层高=3000"]
