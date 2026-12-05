"""Data contracts and risk classification models for P25 Semantic Risk Engine.

Evolves Gate 6 from binary pass/fail to quantitative semantic risk scoring:
LOW / MEDIUM / HIGH / CRITICAL, feeding directly into P23 Human Approvals.

Engineered by Amal P S for AMstraLift Generation 3 (Enterprise Scale).
"""

from __future__ import annotations

from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class SemanticRiskLevel(str, Enum):
    """Quantified semantic risk levels for Gate 6."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class ApprovalRecommendation(str, Enum):
    """P23 human governance tier derived from semantic risk quantification."""

    AUTO = "auto"      # LOW -> automatic PR merge (SAFE)
    REVIEW = "review"  # MEDIUM / HIGH -> human review required (PENDING)
    BLOCK = "block"    # CRITICAL -> block & notify (BLOCKED)


class SemanticChangeKind(str, Enum):
    """Taxonomy of semantic changes evaluated by the P25 Semantic Risk Engine."""

    ADDED_PRIVATE_HELPER = "added_private_helper"
    ADDED_PUBLIC_METHOD = "added_public_method"
    ADDED_API_ROUTE = "added_api_route"
    CHANGED_INTERNAL_CONFIG = "changed_internal_config"
    CHANGED_API_RESPONSE_SHAPE = "changed_api_response_shape"
    REMOVED_PUBLIC_SYMBOL = "removed_public_symbol"
    REMOVED_CONFIG_KEY = "removed_config_key"
    REMOVED_API_ROUTE = "removed_api_route"
    CHANGED_DB_SCHEMA = "changed_db_schema"


class SemanticRiskFinding(BaseModel):
    """An individual semantic change quantified with a risk level and numeric score."""

    kind: SemanticChangeKind
    risk_level: SemanticRiskLevel
    score: int = Field(ge=0, le=100)
    target: str
    file_path: str = ""
    before_value: Optional[str] = None
    after_value: Optional[str] = None
    rationale: str = ""
    is_expected: bool = False


class SemanticRiskReport(BaseModel):
    """Aggregate Gate 6 semantic risk assessment and P23 routing recommendation."""

    overall_risk: SemanticRiskLevel = SemanticRiskLevel.LOW
    risk_score: int = Field(default=0, ge=0, le=100)
    approval_recommendation: ApprovalRecommendation = ApprovalRecommendation.AUTO
    findings: list[SemanticRiskFinding] = Field(default_factory=list)
    counts_by_level: dict[str, int] = Field(default_factory=dict)
    summary: str = ""
    author: str = "Amal P S"
