"""Shared data models for observations, positive controls, tolerances, and validation runs."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from . import STANDARD_CLAUSE_REF


@dataclass
class ToleranceConfig:
    """Configurable deterministic comparison tolerances for DPR validation."""

    chainage_tol_m: float = 1.0
    dimension_tol_m: float = 0.05
    segment_length_tol_m: float = 1.0
    project_length_tol_km: float = 0.0005
    max_plausible_width_m: float = 100.0

    def to_dict(self) -> dict[str, float]:
        return asdict(self)


@dataclass
class Observation:
    """Evidence-linked observation raised by a deterministic validation rule."""

    observation_id: str
    rule_id: str
    rule_name: str
    severity: str  # "Critical" | "Major" | "Minor" | "Advisory"
    entity: str
    finding: str
    value_a: str
    value_b: str
    evidence_a: str
    evidence_b: str
    suggested_action: str
    clause_reference: str = STANDARD_CLAUSE_REF
    officer_decision: str = ""  # "" | "Accept" | "Reject" | "Needs clarification"
    officer_remarks: str = ""
    decision_history: list[dict[str, str]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class PositiveControl:
    """A deterministic check that passed cleanly (positive verification)."""

    control_id: str
    rule_id: str
    check_name: str
    summary: str
    evidence: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ValidationResult:
    """Complete output of a DPR-Sakshya validation run."""

    run_id: str
    created_at: str
    is_synthetic: bool
    documents: list[dict[str, Any]]
    observations: list[Observation] = field(default_factory=list)
    positive_controls: list[PositiveControl] = field(default_factory=list)
    stats: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    tolerances: dict[str, float] = field(default_factory=lambda: ToleranceConfig().to_dict())

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "created_at": self.created_at,
            "is_synthetic": self.is_synthetic,
            "documents": self.documents,
            "observations": [o.to_dict() for o in self.observations],
            "positive_controls": [p.to_dict() for p in self.positive_controls],
            "stats": self.stats,
            "warnings": self.warnings,
            "tolerances": self.tolerances,
        }
