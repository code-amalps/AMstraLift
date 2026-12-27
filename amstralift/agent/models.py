"""Data models for P30 Autonomous Modernization Agent.

Engineered by Amal P S for AMstraLift Generation 3 (Enterprise Scale).
"""

from __future__ import annotations

from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, Field

from amstralift.runtime.models import ProbeRequest


class AgentExecutionStage(str, Enum):
    """Deterministic stages orchestrated by the P30 Autonomous Modernization Agent."""

    INSPECT_AND_MODEL = "inspect_and_model"
    REASONING_AND_PLANNING = "reasoning_and_planning"
    CONFLICT_AND_POLICY_GATE = "conflict_and_policy_gate"
    SANDBOX_EXECUTION = "sandbox_execution"
    VERIFICATION_AND_RISK = "verification_and_risk"
    HUMAN_APPROVAL_GATE = "human_approval_gate"
    PROVENANCE_ATTESTATION = "provenance_attestation"


class AgentRunOutcome(str, Enum):
    """Terminal state of an Autonomous Modernization Agent orchestration run."""

    COMPLETED = "completed"
    AWAITING_HUMAN_APPROVAL = "awaiting_human_approval"
    BLOCKED_BY_POLICY = "blocked_by_policy"
    BLOCKED_BY_CONFLICT = "blocked_by_conflict"
    FAILED_VERIFICATION = "failed_verification"


class AgentGoalSpec(BaseModel):
    """High-level modernization goal specification supplied to the P30 agent."""

    goal_description: str = "Modernize repository safely under semantic, policy, and provenance guarantees"
    ecosystem: Optional[str] = None
    target_major: Optional[int] = None
    target_version: Optional[str] = None
    dry_run: bool = True
    allow_high_risk: bool = False
    run_runtime_verification: bool = False
    probes: list[ProbeRequest] = Field(default_factory=list)
    before_runtime_url: Optional[str] = None
    after_runtime_url: Optional[str] = None
    policy_path: Optional[str] = None
    provenance_algorithm: str = "hmac-sha256"
    provenance_key: Optional[str] = None
    provenance_output_path: Optional[str] = None
    include_learned_rules: bool = True
    generate_provenance: bool = True


class AgentStepTrace(BaseModel):
    """Structured audit record for a single P30 orchestration stage."""

    stage: AgentExecutionStage
    status: str  # "ok" | "halted" | "blocked" | "skipped" | "failed"
    summary: str
    details: dict[str, Any] = Field(default_factory=dict)


class ReasoningDecision(BaseModel):
    """Deterministic decision produced by a pluggable ReasoningBackend."""

    backend_name: str
    recommended_ecosystem: str
    recommended_target_major: int
    prioritized_transformation_ids: list[str] = Field(default_factory=list)
    deferred_transformation_ids: list[str] = Field(default_factory=list)
    rationale: str
    safety_notes: list[str] = Field(default_factory=list)
    usm_elements_count: int = 0
    mined_opportunities_count: int = 0


class AgentRunReport(BaseModel):
    """Complete auditable report produced by AutonomousModernizationAgent."""

    outcome: AgentRunOutcome
    repo_path: str
    goal: AgentGoalSpec
    reasoning: Optional[ReasoningDecision] = None
    usm_sha256: str = ""
    plan_id: Optional[str] = None
    conflict_blocking_count: int = 0
    policy_allowed: Optional[bool] = None
    execution_success: Optional[bool] = None
    gate6_passed: Optional[bool] = None
    semantic_risk_level: Optional[str] = None
    semantic_risk_score: Optional[int] = None
    runtime_verdict: Optional[str] = None
    approval_request_id: Optional[str] = None
    approval_status: Optional[str] = None
    provenance_path: Optional[str] = None
    provenance_sha256: Optional[str] = None
    steps: list[AgentStepTrace] = Field(default_factory=list)
    summary: str = ""
    author: str = "Amal P S"
