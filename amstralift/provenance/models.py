"""Data contracts and SLSA v1.0 / in-toto Statement v1 models for Supply-Chain Attestation & Provenance Graph (P24).

Engineered by Amal P S for AMstraLift Generation 3 (Enterprise Scale).
"""

from __future__ import annotations

import json
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

IN_TOTO_STATEMENT_V1 = "https://in-toto.io/Statement/v1"
SLSA_PROVENANCE_V1 = "https://slsa.dev/provenance/v1"
SUPPORTED_SLSA_PREDICATE_TYPES: frozenset[str] = frozenset(
    {
        "https://slsa.dev/provenance/v1",
        "https://slsa.dev/provenance/v1.0",
    }
)
SUPPORTED_ENVELOPE_VERSIONS: frozenset[str] = frozenset({"1.0.0"})


class ResourceDescriptor(BaseModel):
    """in-toto ResourceDescriptor identifying an artifact, commit, or dependency material."""

    model_config = ConfigDict(populate_by_name=True)

    name: str
    uri: str = ""
    digest: dict[str, str] = Field(default_factory=dict)
    media_type: str | None = Field(default=None, alias="mediaType")
    annotations: dict[str, Any] = Field(default_factory=dict)


class AuthorizingRuleRef(BaseModel):
    """Reference to the deterministic rule or codemod that authorized a file modification."""

    rule_id: str
    rule_version: str = "1.0.0"
    adapter: str = "unknown"
    category: str = "ast"
    risk: str = "low"
    ast_nodes_changed: int = 0


class GateProofReceipt(BaseModel):
    """Verification proof receipt for one of the 6 AMstraLift verification gates."""

    gate_number: int
    gate_name: str
    status: str  # passed, failed, skipped, uncertain, passed_with_expected_changes
    details: str = ""
    evidence_sha256: str = ""


class PolicySummary(BaseModel):
    """Summary of Policy-as-Code (P20) evaluation authorizing the run."""

    policy_name: str = "enterprise-default"
    policy_version: str = "1.0"
    policy_sha256: str = ""
    verdict: str = "allow"
    allowed: bool = True


class ApprovalLinkage(BaseModel):
    """Cryptographically linked P23 human approval sign-off record."""

    request_id: str
    decision_id: str
    status: str
    verdict: str
    reviewer_name: str
    reviewer_email: str
    timestamp: str
    rationale: str = ""
    signature: str = ""
    signature_algorithm: str = "hmac-sha256"
    signature_verified: bool = False


class FileLineageRecord(BaseModel):
    """Fine-grained cryptographic transformation lineage for a single modified file."""

    file_path: str
    change_type: Literal["modified", "added", "deleted", "renamed"] = "modified"
    input_sha256: str | None = None
    output_sha256: str | None = None
    authorizing_rules: list[AuthorizingRuleRef] = Field(default_factory=list)
    policy_decision: str = "allow"
    gate_proof_refs: list[str] = Field(default_factory=list)
    approval_decision_ids: list[str] = Field(default_factory=list)
    approval_signatures: list[str] = Field(default_factory=list)
    semantic_risk_level: str | None = None


class BuildDefinition(BaseModel):
    """SLSA v1.0 BuildDefinition capturing parameters and dependency materials."""

    model_config = ConfigDict(populate_by_name=True)

    build_type: str = Field(
        default="https://amstralift.dev/provenance/v1",
        alias="buildType",
    )
    external_parameters: dict[str, Any] = Field(
        default_factory=dict,
        alias="externalParameters",
    )
    internal_parameters: dict[str, Any] = Field(
        default_factory=dict,
        alias="internalParameters",
    )
    resolved_dependencies: list[ResourceDescriptor] = Field(
        default_factory=list,
        alias="resolvedDependencies",
    )


class BuilderInfo(BaseModel):
    """SLSA v1.0 RunDetails.builder identification."""

    id: str
    version: dict[str, str] = Field(default_factory=dict)


class BuildMetadata(BaseModel):
    """SLSA v1.0 RunDetails.metadata timing and deterministic invocation ID."""

    model_config = ConfigDict(populate_by_name=True)

    invocation_id: str = Field(alias="invocationId")
    started_on: str = Field(alias="startedOn")
    finished_on: str = Field(alias="finishedOn")


class RunDetails(BaseModel):
    """SLSA v1.0 RunDetails describing builder, metadata, and verification byproducts."""

    builder: BuilderInfo
    metadata: BuildMetadata
    byproducts: list[ResourceDescriptor] = Field(default_factory=list)


class SlsaProvenancePredicate(BaseModel):
    """SLSA v1.0 predicate enriched with AMstraLift verification, policy, approval, and lineage proofs."""

    model_config = ConfigDict(populate_by_name=True)

    build_definition: BuildDefinition = Field(alias="buildDefinition")
    run_details: RunDetails = Field(alias="runDetails")
    repository_name: str = ""
    ecosystem: str = "unknown"
    source_commit_sha: str = ""
    head_commit_sha: str = ""
    tool_version: str = ""
    policy: PolicySummary = Field(default_factory=PolicySummary)
    resolved_versions: dict[str, str] = Field(default_factory=dict)
    gate_receipts: list[GateProofReceipt] = Field(default_factory=list)
    approvals: list[ApprovalLinkage] = Field(default_factory=list)
    lineage: list[FileLineageRecord] = Field(default_factory=list)
    semantic_risk_summary: dict[str, Any] | None = None


class InTotoStatement(BaseModel):
    """in-toto Statement v1 binding subjects to an SLSA v1.0 provenance predicate."""

    model_config = ConfigDict(populate_by_name=True)

    statement_type: str = Field(default=IN_TOTO_STATEMENT_V1, alias="_type")
    subject: list[ResourceDescriptor] = Field(default_factory=list)
    predicate_type: str = Field(default=SLSA_PROVENANCE_V1, alias="predicateType")
    predicate: SlsaProvenancePredicate


def normalize_statement_dict(statement: InTotoStatement) -> dict[str, Any]:
    """Build a deterministically ordered dict representation of an in-toto Statement v1."""
    data = statement.model_dump(mode="json", by_alias=True)
    data["subject"] = sorted(
        data.get("subject", []),
        key=lambda s: (s.get("name", ""), s.get("uri", "")),
    )

    pred = data.get("predicate", {})
    build_def = pred.get("buildDefinition", {})
    build_def["resolvedDependencies"] = sorted(
        build_def.get("resolvedDependencies", []),
        key=lambda d: (d.get("name", ""), d.get("uri", "")),
    )
    run_details = pred.get("runDetails", {})
    run_details["byproducts"] = sorted(
        run_details.get("byproducts", []),
        key=lambda b: (b.get("name", ""), b.get("uri", "")),
    )
    pred["resolved_versions"] = dict(sorted(pred.get("resolved_versions", {}).items()))
    pred["gate_receipts"] = sorted(
        pred.get("gate_receipts", []),
        key=lambda g: (int(g.get("gate_number", 0)), g.get("gate_name", "")),
    )
    pred["approvals"] = sorted(
        pred.get("approvals", []),
        key=lambda a: (a.get("request_id", ""), a.get("decision_id", "")),
    )

    normalized_lineage = []
    for item in sorted(pred.get("lineage", []), key=lambda x: x.get("file_path", "")):
        item_copy = dict(item)
        item_copy["authorizing_rules"] = sorted(
            item_copy.get("authorizing_rules", []),
            key=lambda r: (r.get("rule_id", ""), r.get("rule_version", "")),
        )
        item_copy["gate_proof_refs"] = sorted(item_copy.get("gate_proof_refs", []))
        item_copy["approval_decision_ids"] = sorted(item_copy.get("approval_decision_ids", []))
        item_copy["approval_signatures"] = sorted(item_copy.get("approval_signatures", []))
        normalized_lineage.append(item_copy)
    pred["lineage"] = normalized_lineage
    return data


def canonical_json_bytes(payload: Any) -> bytes:
    """Serialize any JSON-compatible object deterministically (UTF-8, sorted keys, compact separators)."""
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode(
        "utf-8"
    )


def canonical_statement_bytes(statement: InTotoStatement) -> bytes:
    """Serialize an in-toto Statement v1 to deterministic canonical JSON bytes for signing/hashing."""
    return canonical_json_bytes(normalize_statement_dict(statement))


def build_purl(ecosystem: str, package_name: str, version: str) -> str:
    """Format a deterministic Package URL (purl) for resolved dependency materials."""
    eco = ecosystem.lower()
    if eco in ("angular", "react", "node", "npm"):
        encoded = package_name.replace("@", "%40")
        return f"pkg:npm/{encoded}@{version}"
    if eco == "python":
        return f"pkg:pypi/{package_name.lower()}@{version}"
    if eco == "dotnet":
        return f"pkg:nuget/{package_name}@{version}"
    return f"pkg:generic/{package_name}@{version}"


class SignatureBlock(BaseModel):
    """Signature-agnostic container allowing algorithm swaps without schema changes."""

    algorithm: str
    key_id: str = ""
    value: str
    public_key: str | None = None


class ProvenanceEnvelope(BaseModel):
    """Top-level signed provenance envelope persisted under .amstralift/provenance/."""

    model_config = ConfigDict(populate_by_name=True)

    envelope_version: str = "1.0.0"
    payload_type: str = "application/vnd.in-toto+json"
    statement: InTotoStatement
    payload_sha256: str = ""
    signature: SignatureBlock
    author: str = "Amal P S"

    def to_canonical_json(self, indent: int | None = 2) -> str:
        """Serialize the complete envelope deterministically with sorted keys and normalized statement."""
        raw = self.model_dump(mode="json", by_alias=True)
        raw["statement"] = normalize_statement_dict(self.statement)
        if indent is None:
            return json.dumps(raw, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        return json.dumps(raw, sort_keys=True, indent=indent, ensure_ascii=False) + "\n"

    @classmethod
    def from_json(cls, content: str) -> "ProvenanceEnvelope":
        """Parse and validate a ProvenanceEnvelope from JSON text."""
        return cls.model_validate_json(content)


class FileProvenanceQueryResult(BaseModel):
    """Forensic query response answering 'Why was this code changed?' for a repository file."""

    file_path: str
    changed: bool
    reason: str
    source_commit_sha: str = ""
    head_commit_sha: str = ""
    tool_version: str = ""
    timestamp: str = ""
    input_sha256: str | None = None
    output_sha256: str | None = None
    working_tree_sha256: str | None = None
    rules_applied: list[AuthorizingRuleRef] = Field(default_factory=list)
    gates_passed: list[GateProofReceipt] = Field(default_factory=list)
    policy_name: str = ""
    policy_verdict: str = ""
    policy_sha256: str = ""
    approvers: list[ApprovalLinkage] = Field(default_factory=list)
    signature_algorithm: str = ""
    envelope_verified: bool = False


class ProvenanceVerificationResult(BaseModel):
    """Detailed verification outcome for an attested provenance envelope."""

    valid: bool
    algorithm: str = ""
    schema_valid: bool = False
    signature_valid: bool = False
    payload_digest_valid: bool = False
    working_tree_checked: bool = False
    working_tree_valid: bool = True
    checked_files: int = 0
    mismatched_files: list[str] = Field(default_factory=list)
    missing_files: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    summary: str = ""
