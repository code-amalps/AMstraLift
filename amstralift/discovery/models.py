"""Data models for P27 Pattern Mining & Deterministic Rule Discovery.

Engineered by Amal P S for AMstraLift Generation 3 (Enterprise Scale).
"""

from __future__ import annotations

from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, Field

from amstralift.transforms.models import TransformationCategory, TransformationRisk


class CandidateRuleStatus(str, Enum):
    """Lifecycle state of a discovered candidate transformation rule."""

    PENDING_HUMAN_REVIEW = "pending_human_review"
    VALIDATED = "validated"
    APPROVED = "approved"
    REJECTED = "rejected"


class PatternMatchEvidence(BaseModel):
    """Concrete code occurrence supporting a mined modernization pattern."""

    repo_name: str
    ecosystem: str
    file_path: str
    line_number: int = 1
    before_snippet: str
    after_snippet: Optional[str] = None


class MinedPatternFinding(BaseModel):
    """Aggregated structural/AST pattern discovered across one or more repositories."""

    pattern_id: str
    ecosystem: str
    category: TransformationCategory = TransformationCategory.AST
    risk: TransformationRisk = TransformationRisk.LOW
    title: str
    description: str
    occurrences: int = 0
    repo_count: int = 0
    repo_names: list[str] = Field(default_factory=list)
    confidence_score: float = Field(default=0.0, ge=0.0, le=1.0)
    evidences: list[PatternMatchEvidence] = Field(default_factory=list)


class CandidateRule(BaseModel):
    """Synthesized transformation proposal requiring explicit human review before activation."""

    rule_id: str
    pattern_id: str
    name: str
    description: str
    ecosystem: str
    category: TransformationCategory = TransformationCategory.AST
    risk: TransformationRisk = TransformationRisk.LOW
    match_pattern: str
    replacement_template: str
    affected_file_patterns: list[str] = Field(default_factory=list)
    confidence_score: float = Field(default=0.0, ge=0.0, le=1.0)
    occurrences: int = 0
    repo_breadth: int = 0
    status: CandidateRuleStatus = CandidateRuleStatus.PENDING_HUMAN_REVIEW
    requires_human_approval: bool = True
    metadata: dict[str, Any] = Field(default_factory=dict)


class PatternMiningReport(BaseModel):
    """Deterministic output of a P27 multi-repository pattern mining scan."""

    scanned_repos: list[str] = Field(default_factory=list)
    mined_patterns: list[MinedPatternFinding] = Field(default_factory=list)
    candidate_rules: list[CandidateRule] = Field(default_factory=list)
    report_sha256: str = ""
    author: str = "Amal P S"
