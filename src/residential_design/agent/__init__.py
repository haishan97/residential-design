"""Self-built agent runtime for the residential design workbench.

Package layout (import order matters: ``ops`` is a leaf that only depends on
``models``; ``runtime`` depends on ``agents`` and must be imported explicitly,
not from here, to keep the import graph acyclic):

* :mod:`ops`      – typed operation protocol shared by chat and workbench
* :mod:`policy`   – tunable budgets, memory tier sizes, tool switches
* :mod:`tools`    – deterministic executor behind every operation kind
* :mod:`memory`   – tiered conversation memory (hot / warm / cold)
* :mod:`runtime`  – plan → run → observe → repair → commit → compact → reply
"""
from .ops import (
    OP_CONTRACT_VERSION,
    OP_KINDS,
    AddAssetOp,
    MoveAssetOp,
    OpPlan,
    OpResult,
    RemoveAssetOp,
    RotateAssetOp,
    SetContextOp,
    SetFinishOp,
    op_label,
    parse_plan,
)
from .policy import AgentPolicy, policy_from_settings


__all__ = [
    "OP_CONTRACT_VERSION",
    "OP_KINDS",
    "AddAssetOp",
    "AgentPolicy",
    "MoveAssetOp",
    "OpPlan",
    "OpResult",
    "RemoveAssetOp",
    "RotateAssetOp",
    "SetContextOp",
    "SetFinishOp",
    "op_label",
    "parse_plan",
    "policy_from_settings",
]
