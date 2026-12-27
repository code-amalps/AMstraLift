"""Data models for P28 Self-Learning Transformation Library.

Enforces strict separation between unverified mined candidate rules and
cryptographically human-approved trusted rules promoted to TransformationNode.

Engineered by Amal P S for AMstraLift Generation 3 (Enterprise Scale).
"""

from __future__ import annotations

from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, Field

from amstralift.discovery.models import CandidateRule
from amstralift.transforms.models import TransformationNode


class GovernanceViolationError(PermissionError):
    """Raised when attempting an unsafe or unapproved rule promotion into trusted execution."""


class CorpusEntry(BaseModel):
    """Single historical transformation evidence record stored in `.amstralift/corpus/`."""

    entry_id: str
    repo_name: str
    ecosystem: str
    patch_text: str
    source_run_id: Optional[str] = None
    source_bundle_sha256: str = ""
    ingested_at: str
    metadata: dict[str, Any] = Field(default_factory=dict)


class ValidationFixture(BaseModel):
    """Regression test case used to validate a CandidateRule before human sign-off."""

    fixture_id: str
    ecosystem: str
    before_code: str
    expected_after_code: str
    negative_control_code: Optional[str] = None


class RuleValidationResult(BaseModel):
    """Outcome of running deterministic validation fixtures against a CandidateRule."""

    rule_id: str
    passed: bool
    fixtures_tested: int = 0
    fixtures_passed: int = 0
    regressions_detected: list[str] = Field(default_factory=list)
    details: str = ""


class HumanApprovalRecord(BaseModel):
    """Cryptographic HMAC-SHA256 human review sign-off for promoting a learned rule."""

    rule_id: str
    rule_sha256: str
    approver: str
    rationale: str
    approved_at: str
    hmac_signature: str
    key_fingerprint: str


class LearnedRuleStatusSummary(str, Enum):
    """Summary lifecycle stages in the Self-Learning Transformation Library."""

    CANDIDATE = "candidate"
    VALIDATED = "validated"
    APPROVED = "approved"
    TRUSTED = "trusted"


class LearnedRuleRecord(BaseModel):
    """Complete governance state of a learned candidate transformation rule."""

    candidate: CandidateRule
    validation: Optional[RuleValidationResult] = None
    approval: Optional[HumanApprovalRecord] = None
    trusted: bool = False
    promoted_node: Optional[TransformationNode] = None
