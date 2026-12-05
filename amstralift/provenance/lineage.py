"""Transformation lineage graph builder and P23 human approval linkage (P24).

Maps every altered file through:
  input_sha256 -> authorizing rule IDs -> output_sha256 -> policy verdict ->
  6-gate verification receipts -> P23 HMAC decision signatures.

Engineered by Amal P S for AMstraLift Generation 3 (Enterprise Scale).
"""

from __future__ import annotations

import fnmatch
import os
import subprocess
from pathlib import Path

from amstralift import __version__
from amstralift.approvals import ApprovalQueue
from amstralift.core.crypto import compute_file_sha256, compute_sha256
from amstralift.core.workspace import run_git
from amstralift.evidence.models import EvidenceBundle
from amstralift.planning.models import ModernizationPlan
from amstralift.provenance.models import (
    ApprovalLinkage,
    AuthorizingRuleRef,
    FileLineageRecord,
    GateProofReceipt,
)


def _norm_rel(path_str: str) -> str:
    return path_str.replace("\\", "/").lstrip("./")


def _git_blob_sha256(repo_path: Path, commit_sha: str, rel_path: str) -> str | None:
    """Compute SHA-256 over the exact bytes of rel_path at commit_sha in Git history."""
    if not commit_sha or set(commit_sha) == {"0"}:
        return None
    try:
        proc = subprocess.run(
            ["git", "show", f"{commit_sha}:{rel_path}"],
            cwd=repo_path,
            capture_output=True,
            timeout=10,
            check=False,
        )
        if proc.returncode != 0:
            return None
        return compute_sha256(proc.stdout)
    except Exception:
        return None


def _git_changed_files(
    repo_path: Path,
    source_commit: str,
    head_commit: str,
) -> dict[str, str]:
    """Collect changed file paths and their change types from git diff and working tree."""
    changes: dict[str, str] = {}

    if source_commit and head_commit and source_commit != head_commit and set(source_commit) != {"0"}:
        try:
            diff_res = run_git(
                ["diff", "--name-status", source_commit, head_commit],
                cwd=repo_path,
            )
            if diff_res.returncode == 0 and diff_res.stdout:
                for line in diff_res.stdout.splitlines():
                    parts = line.split("\t")
                    if len(parts) >= 2:
                        code = parts[0].strip().upper()
                        rel = _norm_rel(parts[-1].strip())
                        if not rel or rel.startswith(".amstralift/"):
                            continue
                        if code.startswith("A"):
                            changes[rel] = "added"
                        elif code.startswith("D"):
                            changes[rel] = "deleted"
                        elif code.startswith("R"):
                            changes[rel] = "renamed"
                        else:
                            changes[rel] = "modified"
        except Exception:
            pass

    try:
        st = run_git(["status", "--porcelain"], cwd=repo_path)
        if st.returncode == 0 and st.stdout:
            for line in st.stdout.splitlines():
                if len(line) < 4:
                    continue
                status_xy = line[:2]
                raw_path = line[3:].strip().strip('"').split(" -> ")[-1]
                rel = _norm_rel(raw_path)
                if not rel or rel.startswith(".amstralift/"):
                    continue
                if "D" in status_xy:
                    changes[rel] = "deleted"
                elif status_xy == "??" or "A" in status_xy:
                    changes.setdefault(rel, "added")
                else:
                    changes.setdefault(rel, "modified")
    except Exception:
        pass

    return changes


def _match_pattern(rel_path: str, pattern: str) -> bool:
    norm_pat = _norm_rel(pattern)
    if norm_pat.startswith("**/"):
        sub = norm_pat[3:]
        if fnmatch.fnmatch(rel_path, sub) or fnmatch.fnmatch(Path(rel_path).name, sub):
            return True
    return fnmatch.fnmatch(rel_path, norm_pat)


def collect_approval_linkages(
    repo_path: Path | str,
    *,
    plan_id: str | None = None,
    approval_secret: str | None = None,
) -> list[ApprovalLinkage]:
    """Read P23 approval decisions from .amstralift/approvals/ and verify their HMAC signatures."""
    root = Path(repo_path).resolve()
    requests = ApprovalQueue.list_requests(base_dir=root)
    secret = approval_secret or os.environ.get("AMSTRALIFT_APPROVAL_SECRET") or "amstralift-approval-secret"

    linkages: list[ApprovalLinkage] = []
    for req in requests:
        if plan_id and req.plan_id != plan_id:
            continue
        if req.decision is None:
            continue
        dec = req.decision
        verified = dec.verify_signature(secret_key=secret)
        linkages.append(
            ApprovalLinkage(
                request_id=req.request_id,
                decision_id=dec.decision_id,
                status=req.status.value,
                verdict=dec.decision.value,
                reviewer_name=dec.reviewer_name,
                reviewer_email=dec.reviewer_email,
                timestamp=dec.timestamp,
                rationale=dec.rationale,
                signature=dec.signature,
                signature_algorithm="hmac-sha256",
                signature_verified=verified,
            )
        )

    linkages.sort(key=lambda a: (a.request_id, a.decision_id))
    return linkages


def build_transformation_lineage(
    repo_path: Path | str,
    *,
    source_commit: str,
    head_commit: str,
    ecosystem: str,
    policy_verdict: str,
    gate_receipts: list[GateProofReceipt],
    approvals: list[ApprovalLinkage],
    evidence_bundle: EvidenceBundle | None = None,
    plan: ModernizationPlan | None = None,
    explicit_files: list[str] | None = None,
    input_hashes: dict[str, str] | None = None,
    semantic_risk_map: dict[str, str] | None = None,
) -> list[FileLineageRecord]:
    """Construct per-file cryptographic transformation lineage with rules, proofs, and P23 approvals."""
    root = Path(repo_path).resolve()
    gate_refs = [f"gate-{r.gate_number}:{r.gate_name}:{r.status}" for r in gate_receipts]
    approval_ids = [a.decision_id for a in approvals]
    approval_sigs = [f"{a.decision_id}:{a.signature}" for a in approvals if a.signature]

    rules_by_file: dict[str, list[AuthorizingRuleRef]] = {}

    if evidence_bundle is not None:
        for tr in evidence_bundle.transformations_applied:
            rel = _norm_rel(tr.file_path)
            if not rel:
                continue
            rules_by_file.setdefault(rel, []).append(
                AuthorizingRuleRef(
                    rule_id=tr.rule_id,
                    rule_version=__version__,
                    adapter=tr.adapter,
                    category="ast",
                    risk="low",
                    ast_nodes_changed=tr.ast_nodes_changed,
                )
            )

    git_changes = _git_changed_files(root, source_commit=source_commit, head_commit=head_commit)

    candidate_paths: set[str] = set(rules_by_file.keys()) | set(git_changes.keys())
    if explicit_files:
        for p in explicit_files:
            norm = _norm_rel(p)
            if norm and not norm.startswith(".amstralift/provenance"):
                candidate_paths.add(norm)

    if plan is not None:
        for phase in plan.phases:
            for t in phase.transformations:
                matched_any = False
                for rel in sorted(candidate_paths):
                    if any(_match_pattern(rel, pat) for pat in t.affected_file_patterns):
                        matched_any = True
                        existing_ids = {r.rule_id for r in rules_by_file.get(rel, [])}
                        if t.id not in existing_ids:
                            rules_by_file.setdefault(rel, []).append(
                                AuthorizingRuleRef(
                                    rule_id=t.id,
                                    rule_version=__version__,
                                    adapter=plan.ecosystem,
                                    category=t.category.value,
                                    risk=t.risk.value,
                                )
                            )
                if not matched_any and not candidate_paths:
                    # Keep declared targets when no concrete file diff exists yet
                    for pat in t.affected_file_patterns:
                        if "*" not in pat and "?" not in pat:
                            norm = _norm_rel(pat)
                            if (root / norm).is_file():
                                candidate_paths.add(norm)
                                rules_by_file.setdefault(norm, []).append(
                                    AuthorizingRuleRef(
                                        rule_id=t.id,
                                        rule_version=__version__,
                                        adapter=plan.ecosystem,
                                        category=t.category.value,
                                        risk=t.risk.value,
                                    )
                                )

    lineage: list[FileLineageRecord] = []
    for rel in sorted(candidate_paths):
        fp = (root / rel).resolve()
        try:
            fp.relative_to(root)
        except ValueError:
            continue

        change_type = git_changes.get(rel, "modified")
        if change_type == "deleted" or not fp.is_file():
            output_sha = None
            change_type = "deleted"
        else:
            output_sha = compute_file_sha256(str(fp))

        baseline_sha: str | None = None
        if input_hashes and rel in input_hashes:
            baseline_sha = input_hashes[rel]
        else:
            baseline_sha = _git_blob_sha256(root, source_commit, rel)

        if baseline_sha is None and output_sha is not None and change_type != "modified":
            change_type = "added"

        file_rules = sorted(
            rules_by_file.get(rel, []),
            key=lambda r: (r.rule_id, r.rule_version),
        )
        if not file_rules:
            file_rules = [
                AuthorizingRuleRef(
                    rule_id=f"{ecosystem}:workspace-change",
                    rule_version=__version__,
                    adapter=ecosystem,
                    category="upgrade",
                    risk="low",
                )
            ]

        lineage.append(
            FileLineageRecord(
                file_path=rel,
                change_type=change_type,  # type: ignore[arg-type]
                input_sha256=baseline_sha,
                output_sha256=output_sha,
                authorizing_rules=file_rules,
                policy_decision=policy_verdict,
                gate_proof_refs=list(gate_refs),
                approval_decision_ids=list(approval_ids),
                approval_signatures=list(approval_sigs),
                semantic_risk_level=semantic_risk_map.get(rel) if semantic_risk_map else None,
            )
        )

    return lineage
