"""Forensic 'Six-Months-Later' Provenance Query Engine (P24).

Answers compliance and audit questions for any file path:
"Why was this code changed, by which rules, under what policy, what gates passed,
who approved it, and what are the before/after SHA-256 hashes?"

Engineered by Amal P S for AMstraLift Generation 3 (Enterprise Scale).
"""

from __future__ import annotations

from pathlib import Path

from amstralift.core.crypto import compute_file_sha256
from amstralift.provenance.models import (
    FileProvenanceQueryResult,
    ProvenanceEnvelope,
)
from amstralift.provenance.verifier import ProvenanceVerifier


def _normalize_query_path(file_path: str | Path, repo_path: Path | None = None) -> str:
    raw = str(file_path).strip()
    if repo_path is not None:
        try:
            candidate = Path(raw)
            if candidate.is_absolute():
                return candidate.resolve().relative_to(repo_path.resolve()).as_posix()
        except ValueError:
            pass
    return raw.replace("\\", "/").lstrip("./")


class ProvenanceQueryEngine:
    """Queries signed provenance envelopes for file-level forensic answers."""

    @classmethod
    def query(
        cls,
        envelope: ProvenanceEnvelope,
        file_path: str | Path,
        *,
        repo_path: Path | str | None = None,
        key: str | bytes | Path | None = None,
        allow_embedded_key: bool = False,
    ) -> FileProvenanceQueryResult:
        """Return forensic provenance details for file_path (changed or unchanged)."""
        root = Path(repo_path).resolve() if repo_path else None
        norm_path = _normalize_query_path(file_path, repo_path=root)
        pred = envelope.statement.predicate

        envelope_verified = False
        try:
            ver_res = ProvenanceVerifier.verify_envelope(
                envelope,
                key=key,
                repo_path=None,
                check_working_tree=False,
                allow_embedded_key=allow_embedded_key,
            )
            envelope_verified = ver_res.valid
        except Exception:
            envelope_verified = False

        working_sha: str | None = None
        if root is not None:
            target = (root / norm_path).resolve()
            try:
                target.relative_to(root)
                if target.is_file():
                    working_sha = compute_file_sha256(str(target))
            except ValueError:
                pass

        matched_lineage = next(
            (rec for rec in pred.lineage if rec.file_path == norm_path),
            None,
        )

        if matched_lineage is not None:
            rule_ids = ", ".join(r.rule_id for r in matched_lineage.authorizing_rules) or "none"
            if matched_lineage.approval_decision_ids:
                matching_approvers = [
                    a for a in pred.approvals if a.decision_id in matched_lineage.approval_decision_ids
                ]
            else:
                matching_approvers = list(pred.approvals)

            verb = (
                "Added"
                if matched_lineage.change_type == "added"
                else ("Deleted" if matched_lineage.change_type == "deleted" else "Modified")
            )
            reason = (
                f"{verb} by deterministic rule(s) [{rule_ids}] "
                f"under policy '{pred.policy.policy_name}' ({matched_lineage.policy_decision.upper()})."
            )
            return FileProvenanceQueryResult(
                file_path=norm_path,
                changed=True,
                reason=reason,
                source_commit_sha=pred.source_commit_sha,
                head_commit_sha=pred.head_commit_sha,
                tool_version=pred.tool_version,
                timestamp=pred.run_details.metadata.finished_on,
                input_sha256=matched_lineage.input_sha256,
                output_sha256=matched_lineage.output_sha256,
                working_tree_sha256=working_sha,
                rules_applied=list(matched_lineage.authorizing_rules),
                gates_passed=[
                    g for g in pred.gate_receipts if g.status in ("passed", "passed_with_expected_changes")
                ],
                policy_name=pred.policy.policy_name,
                policy_verdict=matched_lineage.policy_decision,
                policy_sha256=pred.policy.policy_sha256,
                approvers=matching_approvers,
                signature_algorithm=envelope.signature.algorithm,
                envelope_verified=envelope_verified,
            )

        return FileProvenanceQueryResult(
            file_path=norm_path,
            changed=False,
            reason=(
                f"File '{norm_path}' was NOT altered during attested run "
                f"'{pred.run_details.metadata.invocation_id}'."
            ),
            source_commit_sha=pred.source_commit_sha,
            head_commit_sha=pred.head_commit_sha,
            tool_version=pred.tool_version,
            timestamp=pred.run_details.metadata.finished_on,
            input_sha256=working_sha,
            output_sha256=working_sha,
            working_tree_sha256=working_sha,
            rules_applied=[],
            gates_passed=[
                g for g in pred.gate_receipts if g.status in ("passed", "passed_with_expected_changes")
            ],
            policy_name=pred.policy.policy_name,
            policy_verdict=pred.policy.verdict,
            policy_sha256=pred.policy.policy_sha256,
            approvers=[],
            signature_algorithm=envelope.signature.algorithm,
            envelope_verified=envelope_verified,
        )

    @classmethod
    def query_file(
        cls,
        envelope_path: Path | str,
        file_path: str | Path,
        *,
        repo_path: Path | str | None = None,
        key: str | bytes | Path | None = None,
        allow_embedded_key: bool = False,
    ) -> FileProvenanceQueryResult:
        """Load a provenance envelope from disk and run forensic query for file_path."""
        env_file = Path(envelope_path).resolve()
        if not env_file.is_file():
            raise FileNotFoundError(f"Provenance envelope not found: {env_file}")
        envelope = ProvenanceEnvelope.from_json(env_file.read_text(encoding="utf-8"))
        return cls.query(
            envelope,
            file_path,
            repo_path=repo_path,
            key=key,
            allow_embedded_key=allow_embedded_key,
        )
