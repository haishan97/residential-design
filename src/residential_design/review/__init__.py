"""Design review: real-renovation pitfall knowledge base + deterministic checks.

The review layer answers "what will go wrong with this layout?" before
construction, and "did the agent's edit make things better or worse?" after
every agent turn.  It is pure and deterministic so the same design always gets
the same findings.
"""
from .knowledge import Pitfall, advisory_for, load_pitfalls, pitfalls_by_detector, pitfalls_by_id
from .models import ReviewDiff, ReviewFinding, ReviewReport, ReviewThresholds, RoomMetric
from .service import diff_reviews, known_issues_for_envelope, review_design

__all__ = [
    "Pitfall",
    "ReviewDiff",
    "ReviewFinding",
    "ReviewReport",
    "ReviewThresholds",
    "RoomMetric",
    "advisory_for",
    "diff_reviews",
    "known_issues_for_envelope",
    "load_pitfalls",
    "pitfalls_by_detector",
    "pitfalls_by_id",
    "review_design",
]
