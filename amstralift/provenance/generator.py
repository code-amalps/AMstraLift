"""SLSA v1.0 / in-toto provenance generation engine (P24).

Captures source commit, tool version, Policy-as-Code hash, resolved dependency state,
6-gate verification receipts, transformation lineage, and P23 approval linkage into
deterministic, signed provenance envelopes.

Engineered by Amal P S for AMstraLift Generation 3 (Enterprise Scale).
"""

from __future__ import annotations

import json
import platform
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from amstralift import __author__, __version__
from amstralift.core.crypto import compute_file_sha256, compute_sha256
from amstralift.core.resolved_versions import capture_resolved_versions
from amstralift.core.workspace import get_head_commit, run_git
from amstralift.evidence.models import EvidenceBundle, GateVerificationRecord
from amstralift.planning.models import ModernizationPlan
from amstralift.policy import PolicyEvaluationReport, PolicyEvaluator, load_policy
from amstralift.provenance.lineage import build_transformation_lineage, collect_approval_linkages
from amstralift.provenance.models import (
    BuildDefinition,
    BuilderInfo,
    BuildMetadata,
    FileLineageRecord,
    GateProofReceipt,
    InTotoStatement,
    PolicySummary,
    ProvenanceEnvelope,
    ResourceDescriptor,
    RunDetails,
    SlsaProvenancePredicate,
    build_purl,
)
from amstralift.provenance.signers import (
    HMAC_ALGORITHM_ID,
    Signer,
    canonical_statement_bytes,
    create_signer,
)

DEFAULT_PROVENANCE_REL_PATH = Path(".amstralift") / "provenance" / "provenance.json"

_MANIFEST_HINTS: tuple[tuple[str, str], ...] = (
    ("angular.json", "angular"),
    ("package.json", "react"),
    ("pyproject.toml", "python"),
    ("requirements.txt", "python"),
)


def _detect_ecosystem(repo_path: Path) -> str:
    """Detect primary ecosystem deterministically from repository manifests."""
    if (repo_path / "angular.json").is_file():
        return "angular"
    pkg_json = repo_path / "package.json"
    if pkg_json.is_file():
        try:
            content = pkg_json.read_text(encoding="utf-8", errors="ignore")
            if "@angular/core" in content:
                return "angular"
            if '"react"' in content or "'react'" in content:
                return "react"
        except Exception:
            pass
    if list(repo_path.glob("*.csproj")) or list(repo_path.glob("*.sln")):
        return "dotnet"
    for filename, eco in _MANIFEST_HINTS:
        if (repo_path / filename).is_file():
            return eco
    return "unknown"


def _build_gate_receipts(
    verification: GateVerificationRecord | None = None,
    gate_overrides: list[GateProofReceipt] | None = None,
) -> list[GateProofReceipt]:
    """Convert GateVerificationRecord (Gates 1-6) into deterministic GateProofReceipt list."""
    if gate_overrides is not None:
        return sorted(gate_overrides, key=lambda g: g.gate_number)

    if verification is None:
        return [
            GateProofReceipt(gate_number=1, gate_name="clean_install", status="skipped"),
            GateProofReceipt(gate_number=2, gate_name="build", status="skipped"),
            GateProofReceipt(gate_number=3, gate_name="tests", status="skipped"),
            GateProofReceipt(gate_number=4, gate_name="post_rescan", status="skipped"),
            GateProofReceipt(gate_number=5, gate_name="manifest_diff", status="skipped"),
            GateProofReceipt(gate_number=6, gate_name="gate_6_semantic_diff", status="skipped"),
        ]

    semantic_details = "; ".join(verification.semantic_violations) if verification.semantic_violations else (
        "; ".join(verification.expected_changes) if verification.expected_changes else ""
    )
    return [
        GateProofReceipt(gate_number=1, gate_name="clean_install", status=verification.clean_install),
        GateProofReceipt(
            gate_number=2,
            gate_name="build",
            status=verification.build,
            details=f"duration={verification.build_duration_seconds:.2f}s"
            if verification.build_duration_seconds
            else "",
        ),
        GateProofReceipt(
            gate_number=3,
            gate_name="tests",
            status=verification.tests,
            details=f"run={verification.tests_run},passed={verification.tests_passed},failed={verification.tests_failed}"
            if verification.tests_run
            else "",
        ),
        GateProofReceipt(
            gate_number=4,
            gate_name="post_rescan",
            status=verification.post_rescan,
            details=f"cves_before={verification.pre_cves_count},cves_after={verification.post_cves_count}",
        ),
        GateProofReceipt(gate_number=5, gate_name="manifest_diff", status=verification.manifest_diff),
        GateProofReceipt(
            gate_number=6,
            gate_name="gate_6_semantic_diff",
            status=verification.gate_6_semantic_diff,
            details=semantic_details,
        ),
    ]


def _safe_git_rev(repo_path: Path, ref: str = "HEAD") -> str:
    try:
        res = run_git(["rev-parse", ref], cwd=repo_path)
        if res.returncode == 0 and res.stdout.strip():
            return res.stdout.strip()
    except Exception:
        pass
    try:
        if ref == "HEAD":
            return get_head_commit(repo_path)
    except Exception:
        pass
    return "0" * 40


def _collect_working_tree_subjects(
    repo_path: Path,
    file_paths: list[str] | None = None,
) -> list[ResourceDescriptor]:
    """Build deterministic subject ResourceDescriptors with SHA-256 digests from repo files."""
    if file_paths:
        rel_candidates = sorted(
            {
                p.replace("\\", "/").lstrip("./")
                for p in file_paths
                if not p.replace("\\", "/").lstrip("./").startswith(".amstralift/provenance")
            }
        )
    else:
        # Fallback to changed files vs HEAD or tracked non-provenance files
        rel_candidates = []
        try:
            st = run_git(["status", "--porcelain"], cwd=repo_path)
            if st.returncode == 0 and st.stdout.strip():
                for line in st.stdout.splitlines():
                    if len(line) > 3:
                        raw_path = line[3:].strip().strip('"').split(" -> ")[-1]
                        norm = raw_path.replace("\\", "/").lstrip("./")
                        if not norm.startswith(".amstralift/"):
                            rel_candidates.append(norm)
        except Exception:
            pass
        if not rel_candidates:
            try:
                ls = run_git(["ls-files"], cwd=repo_path)
                if ls.returncode == 0 and ls.stdout.strip():
                    for line in ls.stdout.splitlines():
                        norm = line.strip().replace("\\", "/").lstrip("./")
                        if norm and not norm.startswith(".amstralift/"):
                            rel_candidates.append(norm)
            except Exception:
                pass
        if not rel_candidates:
            for p in sorted(repo_path.rglob("*")):
                if p.is_file():
                    rel = p.relative_to(repo_path).as_posix()
                    if not rel.startswith((".git/", ".amstralift/", "node_modules/", ".venv/")):
                        rel_candidates.append(rel)
        rel_candidates = sorted(set(rel_candidates))

    subjects: list[ResourceDescriptor] = []
    for rel in rel_candidates:
        fp = (repo_path / rel).resolve()
        try:
            fp.relative_to(repo_path.resolve())
        except ValueError:
            continue
        if fp.is_file():
            subjects.append(
                ResourceDescriptor(
                    name=rel,
                    uri=f"file://{rel}",
                    digest={"sha256": compute_file_sha256(str(fp))},
                )
            )
    return subjects


class ProvenanceGenerator:
    """Assembles and signs deterministic SLSA v1.0 / in-toto Statement v1 provenance envelopes."""

    @staticmethod
    def default_output_path(repo_path: Path | str) -> Path:
        return Path(repo_path).resolve() / DEFAULT_PROVENANCE_REL_PATH

    @classmethod
    def generate(
        cls,
        repo_path: Path | str,
        *,
        signer: Signer | None = None,
        algorithm: str = HMAC_ALGORITHM_ID,
        key: str | bytes | Path | None = None,
        ecosystem: str | None = None,
        target_version: str | None = None,
        plan: ModernizationPlan | None = None,
        evidence_bundle: EvidenceBundle | None = None,
        policy_path: Path | str | None = None,
        policy_report: PolicyEvaluationReport | None = None,
        gate_receipts: list[GateProofReceipt] | None = None,
        resolved_versions: dict[str, str] | None = None,
        source_commit: str | None = None,
        head_commit: str | None = None,
        subject_files: list[str] | None = None,
        lineage_records: list[FileLineageRecord] | None = None,
        approval_secret: str | None = None,
        input_hashes: dict[str, str] | None = None,
        semantic_risk_map: dict[str, str] | None = None,
        semantic_risk_report: Any | None = None,
        timestamp: str | None = None,
        parameters: dict[str, Any] | None = None,
        semantic_risk_summary: dict[str, Any] | None = None,
    ) -> ProvenanceEnvelope:
        """Generate a signed SLSA v1.0 / in-toto provenance envelope for a repository."""
        root = Path(repo_path).resolve()
        if not root.is_dir():
            raise FileNotFoundError(f"Target repository directory does not exist: {root}")

        active_signer = signer or create_signer(algorithm=algorithm, key=key)

        effective_eco = (
            ecosystem
            or (evidence_bundle.ecosystem if evidence_bundle else None)
            or (plan.ecosystem if plan else None)
            or _detect_ecosystem(root)
        )
        effective_target = (
            target_version
            or (evidence_bundle.framework_to if evidence_bundle else None)
            or (plan.target_version if plan else None)
            or ""
        )

        # Deterministic Git commits
        actual_head = head_commit or _safe_git_rev(root, "HEAD")
        if source_commit:
            actual_source = source_commit
        else:
            parent_sha = _safe_git_rev(root, "HEAD~1")
            actual_source = parent_sha if parent_sha != "0" * 40 else actual_head

        # Policy summary & hash
        policy_obj = load_policy(repo_path=root, explicit_policy_path=policy_path)
        policy_sha = compute_sha256(policy_obj.to_yaml())
        verdict = "allow"
        allowed = True
        if policy_report is not None:
            verdict = policy_report.overall_action.value
            allowed = policy_report.allowed
        elif plan is not None:
            eval_rep = PolicyEvaluator.evaluate(plan, policy_obj)
            verdict = eval_rep.overall_action.value
            allowed = eval_rep.allowed

        policy_summary = PolicySummary(
            policy_name=policy_obj.name,
            policy_version=policy_obj.version,
            policy_sha256=policy_sha,
            verdict=verdict,
            allowed=allowed,
        )

        # Resolved dependency state
        if resolved_versions is not None:
            deps_map = dict(sorted(resolved_versions.items()))
        elif evidence_bundle and evidence_bundle.resolved_versions:
            deps_map = dict(sorted(evidence_bundle.resolved_versions.items()))
        else:
            deps_map = capture_resolved_versions(root, effective_eco)

        resolved_dep_descriptors: list[ResourceDescriptor] = [
            ResourceDescriptor(
                name="source_revision",
                uri=f"git+{root.name}",
                digest={"gitCommit": actual_source},
            )
        ]
        for pkg_name, pkg_ver in sorted(deps_map.items()):
            resolved_dep_descriptors.append(
                ResourceDescriptor(
                    name=pkg_name,
                    uri=build_purl(effective_eco, pkg_name, pkg_ver),
                    digest={"version": pkg_ver},
                )
            )

        # Verification gates (1-6)
        verification_rec = evidence_bundle.verification if evidence_bundle else None
        receipts = _build_gate_receipts(verification_rec, gate_overrides=gate_receipts)

        # P23 Approval Linkage & Transformation Lineage
        approvals = collect_approval_linkages(
            root,
            plan_id=plan.plan_id if plan else None,
            approval_secret=approval_secret,
        )

        effective_risk_map = dict(semantic_risk_map or {})
        effective_risk_summary = semantic_risk_summary
        if semantic_risk_report is not None:
            if effective_risk_summary is None and hasattr(semantic_risk_report, "model_dump"):
                effective_risk_summary = semantic_risk_report.model_dump(mode="json")
            if not effective_risk_map and hasattr(semantic_risk_report, "findings"):
                rank = {"low": 0, "medium": 1, "high": 2, "critical": 3}
                for finding in semantic_risk_report.findings:
                    fp = getattr(finding, "file_path", "")
                    if fp:
                        lvl = (
                            finding.risk_level.value
                            if hasattr(finding.risk_level, "value")
                            else str(finding.risk_level)
                        ).lower()
                        prev = effective_risk_map.get(fp)
                        if prev is None or rank.get(lvl, 0) > rank.get(prev, 0):
                            effective_risk_map[fp] = lvl

        if lineage_records is not None:
            lineage = list(lineage_records)
        else:
            lineage = build_transformation_lineage(
                root,
                source_commit=actual_source,
                head_commit=actual_head,
                ecosystem=effective_eco,
                policy_verdict=policy_summary.verdict,
                gate_receipts=receipts,
                approvals=approvals,
                evidence_bundle=evidence_bundle,
                plan=plan,
                explicit_files=subject_files,
                input_hashes=input_hashes,
                semantic_risk_map=effective_risk_map or None,
            )

        subject_paths = subject_files
        if subject_paths is None and lineage:
            subject_paths = [rec.file_path for rec in lineage if rec.change_type != "deleted"]
        elif subject_paths is None and evidence_bundle and evidence_bundle.transformations_applied:
            subject_paths = sorted(
                {t.file_path for t in evidence_bundle.transformations_applied if t.file_path}
            )
        subjects = _collect_working_tree_subjects(root, file_paths=subject_paths)

        # Explicit timestamp (only time input permitted inside signed statement)
        exec_timestamp = timestamp or datetime.now(timezone.utc).replace(microsecond=0).isoformat()

        inv_seed = json.dumps(
            {
                "repo": root.name,
                "source_commit": actual_source,
                "head_commit": actual_head,
                "policy_sha": policy_sha,
                "timestamp": exec_timestamp,
                "ecosystem": effective_eco,
            },
            sort_keys=True,
        )
        invocation_id = f"inv-{compute_sha256(inv_seed)[:12]}"

        ext_params: dict[str, Any] = {
            "ecosystem": effective_eco,
            "policy_name": policy_summary.policy_name,
            "policy_sha256": policy_summary.policy_sha256,
            "repository": root.name,
            "target_version": effective_target,
        }
        if plan is not None:
            ext_params["plan_id"] = plan.plan_id
        if parameters:
            ext_params["parameters"] = dict(sorted(parameters.items()))

        byproducts = [
            ResourceDescriptor(
                name=f"gate-{r.gate_number}:{r.gate_name}",
                uri=f"amstralift://gate/{r.gate_number}/{r.gate_name}",
                digest={"status": r.status},
                annotations={"details": r.details} if r.details else {},
            )
            for r in receipts
        ]

        predicate = SlsaProvenancePredicate(
            buildDefinition=BuildDefinition(
                externalParameters=ext_params,
                internalParameters={
                    "author": __author__,
                    "python_version": platform.python_version(),
                    "tool_name": "amstralift",
                    "tool_version": __version__,
                },
                resolvedDependencies=resolved_dep_descriptors,
            ),
            runDetails=RunDetails(
                builder=BuilderInfo(
                    id=f"https://amstralift.dev/engine/v{__version__}",
                    version={"amstralift": __version__},
                ),
                metadata=BuildMetadata(
                    invocationId=invocation_id,
                    startedOn=exec_timestamp,
                    finishedOn=exec_timestamp,
                ),
                byproducts=byproducts,
            ),
            repository_name=evidence_bundle.repo_name if evidence_bundle else root.name,
            ecosystem=effective_eco,
            source_commit_sha=actual_source,
            head_commit_sha=actual_head,
            tool_version=__version__,
            policy=policy_summary,
            resolved_versions=deps_map,
            gate_receipts=receipts,
            approvals=approvals,
            lineage=lineage,
            semantic_risk_summary=effective_risk_summary,
        )

        statement = InTotoStatement(subject=subjects, predicate=predicate)
        canonical_bytes = canonical_statement_bytes(statement)
        payload_sha = compute_sha256(canonical_bytes)
        sig_block = active_signer.sign(canonical_bytes)

        return ProvenanceEnvelope(
            statement=statement,
            payload_sha256=payload_sha,
            signature=sig_block,
            author=__author__,
        )

    @classmethod
    def save(
        cls,
        envelope: ProvenanceEnvelope,
        output_path: Path | str | None = None,
        *,
        repo_path: Path | str | None = None,
    ) -> Path:
        """Persist a canonical ProvenanceEnvelope JSON file cleanly to disk."""
        if output_path is not None:
            target = Path(output_path).resolve()
        elif repo_path is not None:
            target = cls.default_output_path(repo_path)
        else:
            target = Path(DEFAULT_PROVENANCE_REL_PATH).resolve()

        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(envelope.to_canonical_json(indent=2), encoding="utf-8")
        return target
