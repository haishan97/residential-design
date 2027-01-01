"""Models shared by the design review: thresholds, findings, report, diff."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import Field

from ..models import StrictModel
from .simulation import ScalarGrid

ReviewSeverity = Literal["fail", "warning", "suggestion"]

_SEVERITY_ORDER = {"fail": 0, "warning": 1, "suggestion": 2}


class ReviewThresholds(StrictModel):
    """Every number the review compares against, in one tunable place.

    Defaults follow the sources cited in ``pitfalls.json`` (GB 50034 / GB 50096,
    common installer guidance).  Operators override them through
    ``DESIGN_REVIEW_*`` settings or the API without touching detector code.
    """

    # circulation (mm)
    walkway_min_mm: int = Field(default=600, ge=300, le=2000)
    walkway_comfort_mm: int = Field(default=800, ge=400, le=2500)
    bed_side_mm: int = Field(default=600, ge=300, le=1500)
    cabinet_front_mm: int = Field(default=800, ge=400, le=2000)
    dining_pullout_mm: int = Field(default=800, ge=400, le=2000)
    sofa_coffee_min_mm: int = Field(default=300, ge=0, le=1500)
    sofa_coffee_max_mm: int = Field(default=600, ge=0, le=2000)
    tv_min_ratio: float = Field(default=1.4, gt=0, le=10)
    tv_max_ratio: float = Field(default=3.5, gt=0, le=20)
    fridge_side_min_mm: int = Field(default=50, ge=0, le=500)
    fridge_hinge_mm: int = Field(default=110, ge=0, le=500)
    fridge_back_min_mm: int = Field(default=30, ge=0, le=500)
    curtain_cabinet_mm: int = Field(default=200, ge=0, le=1000)
    daylight_ratio_min: float = Field(default=0.143, gt=0, le=1)
    # lighting (lx)
    light_targets: dict[str, int] = Field(
        default_factory=lambda: {
            "living_room": 100,
            "bedroom": 75,
            "dining_room": 150,
            "kitchen": 100,
            "bathroom": 100,
            "corridor": 50,
            "balcony": 30,
            "other": 50,
        }
    )
    light_coverage_min_pct: float = Field(default=80.0, ge=0, le=100)
    light_spacing_max_mm: int = Field(default=1100, ge=300, le=3000)
    light_wall_min_mm: int = Field(default=150, ge=0, le=1000)
    # hvac
    ac_min_w_per_m2: float = Field(default=150.0, gt=0, le=500)
    ac_max_w_per_m2: float = Field(default=260.0, gt=0, le=800)
    ac_direct_blow_mps: float = Field(default=0.3, ge=0, le=5)
    ac_block_mm: int = Field(default=500, ge=0, le=3000)
    airflow_min_mps: float = Field(default=0.15, ge=0, le=5)
    airflow_min_coverage_pct: float = Field(default=70.0, ge=0, le=100)
    # mep
    socket_min_per_room: dict[str, int] = Field(
        default_factory=lambda: {
            "living_room": 4,
            "bedroom": 3,
            "kitchen": 4,
            "bathroom": 2,
            "dining_room": 1,
            "corridor": 1,
            "balcony": 1,
        }
    )
    socket_water_mm: int = Field(default=300, ge=0, le=2000)
    # robot vacuum
    robot_diameter_mm: int = Field(default=350, ge=150, le=800)
    robot_height_mm: int = Field(default=97, ge=50, le=300)
    robot_passage_extra_mm: int = Field(default=50, ge=0, le=500)
    robot_reach_min_pct: float = Field(default=90.0, ge=0, le=100)
    robot_under_ok_mm: int = Field(default=100, ge=0, le=500)
    robot_under_thin_mm: int = Field(default=80, ge=0, le=500)
    # simulation resolution
    plan_step_mm: int = Field(default=50, ge=20, le=200)
    grid_step_mm: int = Field(default=100, ge=50, le=500)


class ReviewFinding(StrictModel):
    """One problem the review found, already joined with its pitfall entry."""

    pitfall_id: str
    detector: str
    severity: ReviewSeverity
    message: str
    room_id: str = ""
    room_name: str = ""
    object_ids: list[str] = Field(default_factory=list)
    actual: dict[str, Any] = Field(default_factory=dict)
    expected: dict[str, Any] = Field(default_factory=dict)
    fix: str = ""
    verify: str = ""
    source: str = ""
    url: str = ""
    # Where the workbench should look when the user clicks the finding.
    focus_x_mm: float | None = None
    focus_y_mm: float | None = None

    def key(self) -> tuple[str, str, str]:
        """Identity used to diff two reviews (pitfall, room, primary object)."""
        return (self.pitfall_id, self.room_id, self.object_ids[0] if self.object_ids else "")

    def compact(self) -> dict[str, Any]:
        return {
            "id": self.pitfall_id,
            "severity": self.severity,
            "room": self.room_name,
            "message": self.message,
            "fix": self.fix,
            "focus": [self.focus_x_mm, self.focus_y_mm] if self.focus_x_mm is not None else None,
        }


class RoomMetric(StrictModel):
    room_id: str
    room_name: str
    room_type: str
    area_m2: float
    walkway_mm: int | None = None
    daylight_ratio: float | None = None
    lighting: dict[str, Any] | None = None
    airflow: dict[str, Any] | None = None
    robot: dict[str, Any] | None = None


class ReviewReport(StrictModel):
    findings: list[ReviewFinding]
    rooms: list[RoomMetric]
    counts: dict[str, int]
    grids: dict[str, ScalarGrid] = Field(default_factory=dict)
    utilities: dict[str, Any] = Field(default_factory=dict)
    thresholds: ReviewThresholds
    elapsed_ms: int = 0

    def by_severity(self, severity: str) -> list[ReviewFinding]:
        return [item for item in self.findings if item.severity == severity]

    def blocking(self) -> list[ReviewFinding]:
        """Findings an agent turn must not make worse (fail + warning)."""
        return [item for item in self.findings if item.severity != "suggestion"]


class ReviewDiff(StrictModel):
    """What changed between the review before and after an agent turn."""

    resolved: list[ReviewFinding] = Field(default_factory=list)
    introduced: list[ReviewFinding] = Field(default_factory=list)
    persistent: list[ReviewFinding] = Field(default_factory=list)

    @property
    def summary(self) -> str:
        return f"解决 {len(self.resolved)} / 新增 {len(self.introduced)} / 仍存在 {len(self.persistent)}"

    def introduced_blocking(self) -> list[ReviewFinding]:
        return [item for item in self.introduced if item.severity != "suggestion"]


def severity_rank(severity: str) -> int:
    return _SEVERITY_ORDER.get(severity, 3)
