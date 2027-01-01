"""Tunable agent policy.

Everything an operator may want to adjust without touching code lives here:
per-turn budgets, repair depth, memory tier sizes, which tools the agent may
use, and whether destructive tools are enabled.  Values come from
``DESIGN_AGENT_*`` environment variables with safe defaults.
"""
from __future__ import annotations

from pydantic import Field

from ..config import Settings
from ..models import StrictModel
from .ops import OP_KINDS


class AgentPolicy(StrictModel):
    """Budgets and guardrails for one agent turn."""

    # Maximum operations accepted from the kernel in one turn.  Excess ops are
    # dropped and reported, never silently executed.
    max_ops_per_turn: int = Field(default=8, ge=1, le=32)
    # How many times the kernel may repair a partially rejected plan.  Each
    # round is one extra kernel call; 0 disables repair.
    max_repair_rounds: int = Field(default=1, ge=0, le=3)
    # Memory tiers: the last ``hot_turns`` turns go to the kernel verbatim,
    # the ``warm_turns`` before them as one-liners, anything older is folded
    # into the cold digest.  Context size is bounded by these three numbers
    # regardless of how long the project conversation runs.
    hot_turns: int = Field(default=4, ge=1, le=20)
    warm_turns: int = Field(default=12, ge=0, le=100)
    digest_items: int = Field(default=40, ge=4, le=500)
    # Compact scene snapshot sent to the kernel (movable assets only).
    snapshot_max_assets: int = Field(default=80, ge=10, le=400)
    # Footprint clearance used by the deterministic collision check.
    collision_clearance_mm: int = Field(default=40, ge=0, le=500)
    # When an add names a position that is taken, the engine may move it to
    # the nearest free spot within this radius (and say so) instead of failing.
    add_nudge_limit_mm: int = Field(default=600, ge=0, le=3_000)
    # Tools the agent may use.  ``remove_asset`` is destructive and can be
    # switched off independently for demo / review deployments.
    enabled_tools: frozenset[str] = Field(default=frozenset(OP_KINDS))
    allow_remove: bool = True
    # Design review (体检): run the deterministic detectors before planning so
    # the kernel knows what is already wrong, and again after the operations to
    # check coupling (what the edit fixed, what it broke).
    review_enabled: bool = True
    # Extra kernel rounds allowed when the turn's own operations introduced a
    # fail/warning finding; 0 reports the regression without trying to fix it.
    coupling_repair_rounds: int = Field(default=1, ge=0, le=2)

    def tool_enabled(self, kind: str) -> bool:
        if kind == "remove_asset" and not self.allow_remove:
            return False
        return kind in self.enabled_tools


def _csv(value: str | None) -> set[str]:
    return {item.strip() for item in (value or "").split(",") if item.strip()}


def policy_from_settings(settings: Settings) -> AgentPolicy:
    """Build the policy from ``Settings``; unknown tool names are ignored."""
    disabled = _csv(settings.agent_disabled_tools)
    unknown = disabled - set(OP_KINDS)
    if unknown:
        raise ValueError(
            "DESIGN_AGENT_DISABLED_TOOLS 含未知工具: " + ", ".join(sorted(unknown))
        )
    return AgentPolicy(
        max_ops_per_turn=settings.agent_max_ops_per_turn,
        max_repair_rounds=settings.agent_max_repair_rounds,
        hot_turns=settings.agent_hot_turns,
        warm_turns=settings.agent_warm_turns,
        digest_items=settings.agent_digest_items,
        snapshot_max_assets=settings.agent_snapshot_max_assets,
        collision_clearance_mm=settings.agent_collision_clearance_mm,
        add_nudge_limit_mm=settings.agent_add_nudge_limit_mm,
        enabled_tools=frozenset(set(OP_KINDS) - disabled),
        allow_remove=settings.agent_allow_remove,
        review_enabled=settings.agent_review_enabled,
        coupling_repair_rounds=settings.agent_coupling_repair_rounds,
    )
