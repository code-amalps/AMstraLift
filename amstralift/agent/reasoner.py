"""Pluggable Reasoning Backend Protocol & Deterministic Default Reasoner (P30).

Engineered by Amal P S for AMstraLift Generation 3 (Enterprise Scale).
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional, Protocol, runtime_checkable

from amstralift.agent.models import AgentGoalSpec, ReasoningDecision
from amstralift.discovery.models import PatternMiningReport
from amstralift.planning.models import ModernizationPlan, TransformationStatus
from amstralift.semantic.universal import ContractEntityKind, UniversalSoftwareModel
from amstralift.transforms.models import TransformationRisk


@runtime_checkable
class ReasoningBackend(Protocol):
    """Protocol for pluggable P30 reasoning engines (deterministic or external)."""

    name: str

    def reason(
        self,
        *,
        repo_path: Path,
        goal: AgentGoalSpec,
        usm: UniversalSoftwareModel,
        plan: ModernizationPlan,
        mined_report: Optional[PatternMiningReport] = None,
    ) -> ReasoningDecision:
        """Analyze repository contract model and plan to emit prioritized transformation decisions."""
        ...


class HeuristicModernizationReasoner:
    """Zero-LLM deterministic planner evaluating USM security surfaces, risk tiers, and DAG waves."""

    name: str = "deterministic-heuristic-reasoner-v1"

    def reason(
        self,
        *,
        repo_path: Path,
        goal: AgentGoalSpec,
        usm: UniversalSoftwareModel,
        plan: ModernizationPlan,
        mined_report: Optional[PatternMiningReport] = None,
    ) -> ReasoningDecision:
        """Select safe execution sequence and flag auth/database contracts for explicit verification."""
        prioritized: list[str] = []
        deferred: list[str] = []
        safety_notes: list[str] = []

        auth_count = len(usm.by_kind(ContractEntityKind.AUTH_BOUNDARY))
        db_count = len(usm.by_kind(ContractEntityKind.DATABASE))
        api_count = len(usm.by_kind(ContractEntityKind.API))

        if auth_count > 0:
            safety_notes.append(
                f"Detected {auth_count} authentication boundary contract(s); Gate 6 + P25 risk checks mandatory."
            )
        if db_count > 0:
            safety_notes.append(
                f"Detected {db_count} database/table contract(s); verify schema continuity before merge."
            )
        if api_count > 0:
            safety_notes.append(
                f"Detected {api_count} HTTP/API endpoint contract(s); P26 runtime probing recommended."
            )

        for phase in plan.phases:
            for trans in phase.transformations:
                if trans.status == TransformationStatus.REFUSED:
                    deferred.append(trans.id)
                    continue
                if (
                    trans.risk in (TransformationRisk.HIGH, TransformationRisk.CRITICAL)
                    and not goal.allow_high_risk
                ):
                    deferred.append(trans.id)
                    safety_notes.append(
                        f"Deferred {trans.risk.value}-risk transform '{trans.id}' (allow_high_risk=False)."
                    )
                    continue
                prioritized.append(trans.id)

        mined_count = len(mined_report.candidate_rules) if mined_report else 0
        if mined_count > 0:
            safety_notes.append(
                f"Observed {mined_count} P27 candidate rule opportunity(ies); left unapplied pending P28 human approval."
            )

        rationale = (
            f"Deterministic USM-guided plan across {len(usm.elements)} contract element(s): "
            f"prioritized {len(prioritized)} transform(s) toward {plan.ecosystem} v{plan.target_major}, "
            f"deferred {len(deferred)}."
        )
        return ReasoningDecision(
            backend_name=self.name,
            recommended_ecosystem=plan.ecosystem,
            recommended_target_major=plan.target_major,
            prioritized_transformation_ids=prioritized,
            deferred_transformation_ids=deferred,
            rationale=rationale,
            safety_notes=safety_notes,
            usm_elements_count=len(usm.elements),
            mined_opportunities_count=mined_count,
        )
