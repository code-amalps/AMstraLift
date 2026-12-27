"""Data models for P26 Runtime Verification & Behavioral Equivalence.

Engineered by Amal P S for AMstraLift Generation 3 (Enterprise Scale).
"""

from __future__ import annotations

from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, Field


class RuntimeEquivalenceVerdict(str, Enum):
    """Aggregate runtime behavioral equivalence outcome."""

    EQUIVALENT = "equivalent"
    EQUIVALENT_WITH_DRIFT = "equivalent_with_drift"
    DIVERGENT = "divergent"
    ERROR = "error"


class ProbeComparisonStatus(str, Enum):
    """Per-probe comparison status between before and after sandboxes."""

    EQUIVALENT = "equivalent"
    LATENCY_DRIFT = "latency_drift"
    STATUS_MISMATCH = "status_mismatch"
    SCHEMA_MISMATCH = "schema_mismatch"
    BODY_MISMATCH = "body_mismatch"
    ERROR = "error"


class ProbeRequest(BaseModel):
    """Synthetic workload request executed against both pre- and post-modernization deployments."""

    name: str
    method: str = "GET"
    path: str = "/"
    headers: dict[str, str] = Field(default_factory=dict)
    body: Any = None
    expected_status: Optional[int] = None
    ignore_fields: list[str] = Field(
        default_factory=lambda: ["timestamp", "created_at", "updated_at", "request_id", "trace_id"]
    )
    max_latency_regression_ms: Optional[float] = 500.0
    strict_body: bool = True


class EndpointTelemetry(BaseModel):
    """Observed runtime telemetry from executing a single synthetic probe."""

    probe_name: str
    method: str
    path: str
    status_code: Optional[int] = None
    latency_ms: float = 0.0
    body_sha256: str = ""
    payload_shape: dict[str, str] = Field(default_factory=dict)
    body_preview: str = ""
    error: Optional[str] = None


class BehaviorComparisonItem(BaseModel):
    """Pairwise behavioral comparison of before vs after telemetry for one probe."""

    probe_name: str
    method: str
    path: str
    status_match: bool
    shape_match: bool
    body_match: bool
    before_status: Optional[int] = None
    after_status: Optional[int] = None
    before_latency_ms: float = 0.0
    after_latency_ms: float = 0.0
    latency_delta_ms: float = 0.0
    verdict: ProbeComparisonStatus
    details: str = ""


class RuntimeVerificationReport(BaseModel):
    """Complete P26 runtime behavioral equivalence report."""

    verdict: RuntimeEquivalenceVerdict
    before_target: str
    after_target: str
    probes_executed: int = 0
    equivalent_count: int = 0
    divergent_count: int = 0
    mean_before_latency_ms: float = 0.0
    mean_after_latency_ms: float = 0.0
    before_telemetry: list[EndpointTelemetry] = Field(default_factory=list)
    after_telemetry: list[EndpointTelemetry] = Field(default_factory=list)
    comparisons: list[BehaviorComparisonItem] = Field(default_factory=list)
    summary: str = ""
    author: str = "Amal P S"
