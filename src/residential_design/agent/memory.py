"""Tiered conversation memory: one project, one conversation, bounded context.

The spec is the ground-truth design state and never enters the prompt as a
transcript.  What the kernel sees about the past is a three-tier view:

* hot  – the last ``hot_turns`` turns, verbatim (user text, ops, results).
* warm – the ``warm_turns`` turns before them, one deterministic line each.
* cold – a digest of whole turns: design decisions and one-liners per turn,
         capped at ``digest_items`` turns; turns that fall out of the cap are
         merged into a single archive aggregate.  The older a memory, the
         coarser it gets, and the size is bounded by the policy alone.

Current facts and preferences are re-derived from the spec every turn, so
they can never go stale.  Compaction is deterministic (no model call).
"""
from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from pydantic import Field

from ..models import StrictModel
from .ops import OpResult
from .policy import AgentPolicy


_STATUS_MARK = {"applied": "✓", "noop": "–", "rejected": "✗"}
_DECISION_KINDS = frozenset({"add_asset", "remove_asset", "set_context"})


class TurnRecord(StrictModel):
    """Full record of one agent turn; persisted as the audit trail."""

    turn: int = Field(ge=1)
    task_id: str
    spec_version: int = Field(ge=1)
    user_text: str
    ops: list[dict[str, Any]] = Field(default_factory=list)
    results: list[OpResult] = Field(default_factory=list)
    reply: str = ""
    # Coupling result of the turn (resolved / introduced / persistent pitfall
    # ids, advisory ids) so later turns remember what was already fixed.
    review: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class ArchiveStats(StrictModel):
    """Coarse aggregate of turns folded out of the digest."""

    turns_from: int = 0
    turns_to: int = 0
    turns: int = 0
    ops_by_kind: dict[str, int] = Field(default_factory=dict)
    rejected: int = 0

    def render(self) -> str | None:
        if not self.turns:
            return None
        total = sum(self.ops_by_kind.values())
        parts = " / ".join(f"{kind} {count}" for kind, count in sorted(self.ops_by_kind.items()))
        rejected = f"，被拒 {self.rejected}" if self.rejected else ""
        return (
            f"T{self.turns_from}–T{self.turns_to} 归档：{self.turns} 轮，共 {total} 项操作"
            f"（{parts}）{rejected}"
        )

    def absorb(self, entry: DigestEntry) -> None:
        first = self.turns
        self.turns_from = entry.turn if not first else min(self.turns_from, entry.turn)
        self.turns_to = entry.turn if not first else max(self.turns_to, entry.turn)
        self.turns += 1
        for kind, count in entry.ops_by_kind.items():
            self.ops_by_kind[kind] = self.ops_by_kind.get(kind, 0) + count
        self.rejected += entry.rejected


class DigestEntry(StrictModel):
    """Cold-tier record of one absorbed turn (exact, structured)."""

    turn: int
    spec_version: int
    history: str | None = None
    decisions: list[str] = Field(default_factory=list)
    ops_by_kind: dict[str, int] = Field(default_factory=dict)
    rejected: int = 0

    @classmethod
    def from_record(cls, record: TurnRecord) -> DigestEntry:
        counts: dict[str, int] = {}
        rejected = 0
        decisions: list[str] = []
        for index, raw in enumerate(record.ops):
            kind = str(raw.get("kind", "?"))
            counts[kind] = counts.get(kind, 0) + 1
            result = record.results[index] if index < len(record.results) else None
            if result is None:
                continue
            rejected += result.status == "rejected"
            if kind in _DECISION_KINDS and result.status == "applied":
                label = raw.get("_label") or kind
                decisions.append(f"T{record.turn} v{record.spec_version}：{label}（{result.summary}）")
        # The review result is a decision-grade fact: "that walkway problem
        # was fixed in T3" must survive compression even after the ops fold away.
        review = record.review or {}
        resolved, introduced = review.get("resolved", []), review.get("introduced", [])
        if resolved or introduced:
            fixed = f"{'、'.join(resolved[:3])}{'…' if len(resolved) > 3 else ''}" if resolved else "无"
            decisions.append(
                f"T{record.turn} 体检：解决 {len(resolved)}（{fixed}），本次新增 {len(introduced)}"
            )
        return cls(
            turn=record.turn,
            spec_version=record.spec_version,
            history=summarize_turn(record) if record.ops else None,
            decisions=decisions,
            ops_by_kind=counts,
            rejected=rejected,
        )


class MemoryDigest(StrictModel):
    entries: list[DigestEntry] = Field(default_factory=list)
    archive: ArchiveStats = Field(default_factory=ArchiveStats)
    absorbed_through_turn: int = 0

    def absorb(self, record: TurnRecord, policy: AgentPolicy) -> None:
        self.entries.append(DigestEntry.from_record(record))
        # Cap by whole turns; overflowed turns are merged into the archive.
        while len(self.entries) > policy.digest_items:
            self.archive.absorb(self.entries.pop(0))
        self.absorbed_through_turn = record.turn


class AgentMemory(StrictModel):
    project_id: str
    digest: MemoryDigest = Field(default_factory=MemoryDigest)
    # Recent turns loaded from the store (oldest first).  The store only
    # returns the hot + warm window, so this list stays small by construction.
    turns: list[TurnRecord] = Field(default_factory=list)

    def hot(self, policy: AgentPolicy) -> list[TurnRecord]:
        return self.turns[-policy.hot_turns :]

    def warm(self, policy: AgentPolicy) -> list[TurnRecord]:
        split = max(0, len(self.turns) - policy.hot_turns)
        return self.turns[max(0, split - policy.warm_turns) : split]


# --------------------------------------------------------------------------- lines


def _short(text: str, limit: int = 60) -> str:
    text = text.strip().replace("\n", " ")
    return text if len(text) <= limit else text[: limit - 1] + "…"


def summarize_turn(record: TurnRecord) -> str:
    """One deterministic line per turn, e.g.
    ``T3 v4：新增 台灯@客厅 ✓；移动 sofa_3seat Δx-200 ✗与「三人沙发」重叠``"""
    if not record.ops:
        return f"T{record.turn} v{record.spec_version}：对话（无操作）"
    parts: list[str] = []
    for index, raw in enumerate(record.ops):
        label = raw.get("_label") or raw.get("kind", "?")
        result = record.results[index] if index < len(record.results) else None
        if result is None:
            parts.append(f"{label} ?")
        elif result.status == "rejected":
            parts.append(f"{label} ✗{_short(result.reason or result.summary)}")
        else:
            parts.append(f"{label} {_STATUS_MARK[result.status]}")
    return f"T{record.turn} v{record.spec_version}：" + "；".join(parts)


# --------------------------------------------------------------------------- compaction


def compact(memory: AgentMemory, policy: AgentPolicy) -> AgentMemory:
    """Fold turns that left the warm window into the digest and cap it.

    Idempotent: a turn is absorbed at most once (watermark on ``turn``).
    """
    digest = memory.digest.model_copy(deep=True)
    cutoff = max(0, len(memory.turns) - policy.hot_turns - policy.warm_turns)
    for record in memory.turns[:cutoff]:
        if record.turn > digest.absorbed_through_turn:
            digest.absorb(record, policy)
    return memory.model_copy(update={"digest": digest, "turns": memory.turns[cutoff:]})


# --------------------------------------------------------------------------- view for the kernel


def build_memory_view(
    memory: AgentMemory,
    policy: AgentPolicy,
    *,
    facts: list[str],
    preferences: list[str],
) -> dict[str, Any]:
    """The exact memory payload placed in the kernel envelope."""
    hot = [
        {
            "turn": record.turn,
            "user": record.user_text,
            "ops": [raw.get("_label") or raw.get("kind") for raw in record.ops],
            "outcome": [f"{_STATUS_MARK[result.status]} {result.summary}" for result in record.results],
        }
        for record in memory.hot(policy)
    ]
    entries = memory.digest.entries
    return {
        "facts": facts,
        "preferences": preferences[-policy.digest_items :],
        "decisions": [line for entry in entries for line in entry.decisions],
        "history": [entry.history for entry in entries if entry.history],
        "archive": [line] if (line := memory.digest.archive.render()) else [],
        "earlier_turns": [summarize_turn(record) for record in memory.warm(policy)],
        "recent_turns": hot,
    }


def view_size_chars(view: dict[str, Any]) -> int:
    return len(json.dumps(view, ensure_ascii=False))
