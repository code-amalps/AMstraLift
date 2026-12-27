"""Self-Learning Transformation Library & Governance Promotion Gate (P28).

Pipeline:
  Corpus Ingestion (.amstralift/corpus/) -> Pattern Extraction (P27) ->
  Validation Corpus & Regression Suite -> Cryptographic Human Review (HMAC) ->
  Trusted Transformation Library (TransformationNode for P16 TransformationGraph)

Production modernization runs NEVER auto-promote or auto-trust mined rules.

Engineered by Amal P S for AMstraLift Generation 3 (Enterprise Scale).
"""

from __future__ import annotations

import ast
import hashlib
import hmac
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from amstralift.core.crypto import compute_sha256, load_hmac_secret
from amstralift.discovery.miner import PatternMiningEngine
from amstralift.discovery.models import CandidateRule, CandidateRuleStatus
from amstralift.learning.corpus import CorpusStore
from amstralift.learning.models import (
    GovernanceViolationError,
    HumanApprovalRecord,
    LearnedRuleRecord,
    RuleValidationResult,
    ValidationFixture,
)
from amstralift.transforms.graph import TransformationGraph
from amstralift.transforms.models import TransformationNode

_FORBIDDEN_AUTO_APPROVERS = {
    "",
    "auto",
    "automation",
    "autonomous",
    "bot",
    "ai",
    "llm",
    "agent",
    "system",
    "amstralift",
}


def _compute_rule_digest(candidate: CandidateRule) -> str:
    """Canonical SHA-256 over immutable transformation semantics of a CandidateRule."""
    payload = {
        "rule_id": candidate.rule_id,
        "pattern_id": candidate.pattern_id,
        "ecosystem": candidate.ecosystem,
        "category": candidate.category.value,
        "risk": candidate.risk.value,
        "match_pattern": candidate.match_pattern,
        "replacement_template": candidate.replacement_template,
        "affected_file_patterns": sorted(candidate.affected_file_patterns),
    }
    return compute_sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")))


def _sign_approval_payload(
    *,
    rule_id: str,
    rule_sha256: str,
    approver: str,
    approved_at: str,
    secret: bytes,
) -> str:
    msg = f"{rule_id}:{rule_sha256}:{approver}:{approved_at}".encode("utf-8")
    return hmac.new(secret, msg, hashlib.sha256).hexdigest()


def _apply_candidate_rewrite(candidate: CandidateRule, code: str) -> str:
    pat = candidate.match_pattern
    if pat.startswith("regex:"):
        return re.sub(pat[len("regex:") :], candidate.replacement_template, code)
    return code.replace(pat, candidate.replacement_template)


class SelfLearningLibrary:
    """Manages candidate rule extraction, regression validation, human sign-off, and promotion."""

    @classmethod
    def extract_candidates(
        cls,
        base_dir: Path | str,
        *,
        min_occurrences: int = 2,
        min_repos: int = 2,
    ) -> list[LearnedRuleRecord]:
        """Mine `.amstralift/corpus/` entries via P27 and store untrusted candidates."""
        entries = CorpusStore.list_entries(base_dir)
        patches = [(e.repo_name, e.ecosystem, e.patch_text) for e in entries]
        mined = PatternMiningEngine.mine_diff_corpus(
            patches,
            min_occurrences=min_occurrences,
            min_repos=min_repos,
        )

        existing = {r.candidate.rule_id: r for r in CorpusStore.list_rules(base_dir)}
        for cand in mined:
            # Always keep human approval requirement & never auto-trust mined discoveries
            cand.status = CandidateRuleStatus.PENDING_HUMAN_REVIEW
            cand.requires_human_approval = True
            if cand.rule_id in existing:
                rec = existing[cand.rule_id]
                # Preserve existing validation/approval only if pattern semantics haven't drifted
                if _compute_rule_digest(rec.candidate) == _compute_rule_digest(cand):
                    rec.candidate.occurrences = cand.occurrences
                    rec.candidate.repo_breadth = cand.repo_breadth
                    rec.candidate.confidence_score = cand.confidence_score
                    continue
            existing[cand.rule_id] = LearnedRuleRecord(
                candidate=cand,
                validation=None,
                approval=None,
                trusted=False,
                promoted_node=None,
            )

        records = list(existing.values())
        CorpusStore.save_rules(base_dir, records)
        return CorpusStore.list_rules(base_dir)

    @classmethod
    def register_candidate(cls, base_dir: Path | str, candidate: CandidateRule) -> LearnedRuleRecord:
        """Persist an external CandidateRule (e.g. from `amstralift discover scan`) into review queue."""
        candidate.status = CandidateRuleStatus.PENDING_HUMAN_REVIEW
        candidate.requires_human_approval = True
        existing = {r.candidate.rule_id: r for r in CorpusStore.list_rules(base_dir)}
        rec = LearnedRuleRecord(candidate=candidate, trusted=False)
        existing[candidate.rule_id] = rec
        CorpusStore.save_rules(base_dir, list(existing.values()))
        return rec

    @classmethod
    def validate_candidate(
        cls,
        base_dir: Path | str,
        rule_id: str,
        fixtures: list[ValidationFixture],
    ) -> RuleValidationResult:
        """Run validation corpus & regression checks against a CandidateRule."""
        if not fixtures:
            raise ValueError("Validation corpus must contain at least one ValidationFixture.")

        rules = {r.candidate.rule_id: r for r in CorpusStore.list_rules(base_dir)}
        if rule_id not in rules:
            raise FileNotFoundError(f"Candidate rule '{rule_id}' not found in learning library.")

        rec = rules[rule_id]
        regressions: list[str] = []
        passed_count = 0

        for fix in fixtures:
            rewritten = _apply_candidate_rewrite(rec.candidate, fix.before_code)
            if rewritten != fix.expected_after_code:
                regressions.append(
                    f"[{fix.fixture_id}] Rewrite mismatch: expected {fix.expected_after_code!r}, got {rewritten!r}"
                )
                continue

            if fix.ecosystem.lower() == "python":
                try:
                    ast.parse(rewritten)
                except SyntaxError as syn_err:
                    regressions.append(f"[{fix.fixture_id}] Invalid Python syntax after rewrite: {syn_err}")
                    continue

            if fix.negative_control_code is not None:
                neg_out = _apply_candidate_rewrite(rec.candidate, fix.negative_control_code)
                if neg_out != fix.negative_control_code:
                    regressions.append(
                        f"[{fix.fixture_id}] Negative control regression: unrelated code was modified"
                    )
                    continue

            passed_count += 1

        all_ok = passed_count == len(fixtures) and not regressions
        res = RuleValidationResult(
            rule_id=rule_id,
            passed=all_ok,
            fixtures_tested=len(fixtures),
            fixtures_passed=passed_count,
            regressions_detected=regressions,
            details=(
                f"Validated {passed_count}/{len(fixtures)} fixture(s) with 0 regressions."
                if all_ok
                else f"Validation failed ({len(regressions)} regression(s))."
            ),
        )
        rec.validation = res
        rec.candidate.status = (
            CandidateRuleStatus.VALIDATED if all_ok else CandidateRuleStatus.REJECTED
        )
        # Invalidate any stale approval or trust if re-validation runs
        rec.approval = None
        rec.trusted = False
        rec.promoted_node = None
        CorpusStore.save_rules(base_dir, list(rules.values()))
        return res

    @classmethod
    def approve_candidate(
        cls,
        base_dir: Path | str,
        rule_id: str,
        *,
        approver: str,
        rationale: str = "Human reviewed corpus evidence and validation fixtures",
        secret: Optional[str] = None,
        timestamp: Optional[str] = None,
        allow_ephemeral_secret: bool = False,
    ) -> HumanApprovalRecord:
        """Record a cryptographic human approval signature after validation passes."""
        clean_approver = approver.strip()
        if clean_approver.lower() in _FORBIDDEN_AUTO_APPROVERS or len(clean_approver) < 2:
            raise GovernanceViolationError(
                f"Refusing non-human or empty approver identity '{approver}'. "
                "Human review sign-off is strictly mandatory for P28 rule promotion."
            )

        rules = {r.candidate.rule_id: r for r in CorpusStore.list_rules(base_dir)}
        if rule_id not in rules:
            raise FileNotFoundError(f"Candidate rule '{rule_id}' not found in learning library.")

        rec = rules[rule_id]
        if rec.validation is None or not rec.validation.passed:
            raise GovernanceViolationError(
                f"Cannot approve rule '{rule_id}': validation corpus must pass with 0 regressions first."
            )

        resolved_secret = load_hmac_secret(secret, allow_ephemeral=allow_ephemeral_secret)
        rule_hash = _compute_rule_digest(rec.candidate)
        approved_at = timestamp or datetime.now(timezone.utc).isoformat()
        sig = _sign_approval_payload(
            rule_id=rule_id,
            rule_sha256=rule_hash,
            approver=clean_approver,
            approved_at=approved_at,
            secret=resolved_secret,
        )
        approval = HumanApprovalRecord(
            rule_id=rule_id,
            rule_sha256=rule_hash,
            approver=clean_approver,
            rationale=rationale,
            approved_at=approved_at,
            hmac_signature=sig,
            key_fingerprint=hashlib.sha256(resolved_secret).hexdigest()[:16],
        )
        rec.approval = approval
        rec.candidate.status = CandidateRuleStatus.APPROVED
        CorpusStore.save_rules(base_dir, list(rules.values()))
        return approval

    @classmethod
    def promote_to_trusted(
        cls,
        base_dir: Path | str,
        rule_id: str,
        *,
        secret: Optional[str] = None,
        allow_ephemeral_secret: bool = False,
        target_graph: Optional[TransformationGraph] = None,
    ) -> TransformationNode:
        """Promote a validated AND cryptographically human-approved rule to TransformationNode."""
        rules = {r.candidate.rule_id: r for r in CorpusStore.list_rules(base_dir)}
        if rule_id not in rules:
            raise FileNotFoundError(f"Candidate rule '{rule_id}' not found in learning library.")

        rec = rules[rule_id]
        if rec.validation is None or not rec.validation.passed:
            raise GovernanceViolationError(
                f"Governance gate blocked promotion of '{rule_id}': validation has not passed."
            )
        if rec.candidate.status != CandidateRuleStatus.APPROVED or rec.approval is None:
            raise GovernanceViolationError(
                f"Governance gate blocked promotion of '{rule_id}': human approval record is missing."
            )

        resolved_secret = load_hmac_secret(secret, allow_ephemeral=allow_ephemeral_secret)
        expected_hash = _compute_rule_digest(rec.candidate)
        if rec.approval.rule_sha256 != expected_hash:
            raise GovernanceViolationError(
                f"Governance gate blocked promotion of '{rule_id}': candidate definition mutated after approval."
            )
        expected_sig = _sign_approval_payload(
            rule_id=rule_id,
            rule_sha256=expected_hash,
            approver=rec.approval.approver,
            approved_at=rec.approval.approved_at,
            secret=resolved_secret,
        )
        if not hmac.compare_digest(rec.approval.hmac_signature, expected_sig):
            raise GovernanceViolationError(
                f"Governance gate blocked promotion of '{rule_id}': invalid HMAC human approval signature."
            )

        cand = rec.candidate
        node = TransformationNode(
            id=f"learned:{cand.rule_id}",
            name=cand.name,
            description=cand.description,
            ecosystem=cand.ecosystem,
            category=cand.category,
            risk=cand.risk,
            affected_file_patterns=cand.affected_file_patterns or ["**/*"],
            metadata={
                "source": "p28_self_learning",
                "rule_id": cand.rule_id,
                "rule_sha256": expected_hash,
                "approved_by": rec.approval.approver,
                "approved_at": rec.approval.approved_at,
                "approval_hmac": rec.approval.hmac_signature,
                "match_pattern": cand.match_pattern,
                "replacement_template": cand.replacement_template,
            },
        )
        rec.trusted = True
        rec.promoted_node = node
        CorpusStore.save_rules(base_dir, list(rules.values()))

        if target_graph is not None:
            target_graph.add_node(node)
        return node

    @classmethod
    def list_rules(
        cls,
        base_dir: Path | str,
        *,
        trusted_only: bool = False,
    ) -> list[LearnedRuleRecord]:
        """Return candidate/trusted rules stored in `.amstralift/learning/`."""
        all_rules = CorpusStore.list_rules(base_dir)
        if trusted_only:
            return [r for r in all_rules if r.trusted]
        return all_rules

    @classmethod
    def get_trusted_nodes(cls, base_dir: Path | str) -> list[TransformationNode]:
        """Return all verified TransformationNodes ready for P16 TransformationGraph injection."""
        return [
            r.promoted_node
            for r in CorpusStore.list_rules(base_dir)
            if r.trusted and r.promoted_node is not None
        ]
