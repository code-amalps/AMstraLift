"""Unit tests for P24 transformation lineage and P23 human approval linkage.

Engineered by Amal P S for AMstraLift Generation 3 (Enterprise Scale).
"""

from __future__ import annotations

import subprocess
from pathlib import Path

from amstralift.approvals import ApprovalEvaluator, ApprovalQueue, ApprovalStatus
from amstralift.core.crypto import compute_file_sha256, compute_sha256
from amstralift.evidence.models import (
    EvidenceBundle,
    GateVerificationRecord,
    TransformationRecord,
)
from amstralift.planning.models import (
    ExecutionPhase,
    ModernizationPlan,
    PhaseType,
    PlannedTransformation,
    TransformationCategory,
    TransformationRisk,
)
from amstralift.provenance import (
    ProvenanceGenerator,
    ProvenanceVerifier,
    generate_ed25519_keypair,
)


def _git_init_and_commit(repo: Path, files: dict[str, str], msg: str = "init") -> str:
    if not (repo / ".git").exists():
        repo.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True)
        subprocess.run(["git", "config", "user.name", "Test User"], cwd=repo, check=True, capture_output=True)
        subprocess.run(
            ["git", "config", "user.email", "test@example.com"], cwd=repo, check=True, capture_output=True
        )
    for rel, text in files.items():
        target = repo / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(text.encode("utf-8"))
    subprocess.run(["git", "add", "."], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", msg], cwd=repo, check=True, capture_output=True)
    return subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=repo, check=True, capture_output=True, text=True
    ).stdout.strip()


def test_lineage_tracks_input_rules_output_gates_and_p23_approvals(tmp_path: Path):
    repo = tmp_path / "angular-enterprise-app"
    base_sha = _git_init_and_commit(
        repo,
        {
            "package.json": '{"dependencies": {"@angular/core": "^15.0.0"}}\n',
            "src/app/app.component.ts": "export class AppComponent {}\n",
        },
        msg="base angular 15",
    )

    # Apply modernized state on top of base commit
    (repo / "src/app/app.component.ts").write_bytes(
        b"@Component({standalone: true})\nexport class AppComponent {}\n"
    )
    (repo / "src/app/new-helper.ts").write_bytes(b"export const helper = () => true;\n")
    head_sha = _git_init_and_commit(repo, {}, msg="modernized angular 18")

    # Build a ModernizationPlan & link P23 signed HumanDecision
    plan = ModernizationPlan(
        plan_id="plan-lineage-001",
        repo_path=str(repo),
        ecosystem="angular",
        current_version="15.0.0",
        target_version="18.2.0",
        phases=[
            ExecutionPhase(
                phase_index=0,
                name="AST Modernization",
                phase_type=PhaseType.TEMPLATE_MIGRATION,
                transformations=[
                    PlannedTransformation(
                        id="angular:standalone",
                        name="Standalone migration",
                        category=TransformationCategory.AST,
                        risk=TransformationRisk.HIGH,
                        affected_file_patterns=["src/app/app.component.ts"],
                    )
                ],
            )
        ],
    )
    approval_req = ApprovalEvaluator.evaluate(plan=plan, repo_path=repo)
    assert approval_req.status == ApprovalStatus.PENDING
    ApprovalQueue.submit(approval_req, base_dir=repo)
    signed_req = ApprovalQueue.approve(
        approval_req.request_id,
        reviewer_name="Lead Architect",
        reviewer_email="lead@corp.com",
        rationale="Verified standalone migration in staging",
        base_dir=repo,
    )

    evidence = EvidenceBundle(
        repo_name="angular-enterprise-app",
        repo_path=str(repo),
        ecosystem="angular",
        framework_from="15.0.0",
        framework_to="18.2.0",
        transformations_applied=[
            TransformationRecord(
                adapter="angular",
                rule_id="angular:standalone",
                file_path="src/app/app.component.ts",
                ast_nodes_changed=4,
            ),
            TransformationRecord(
                adapter="angular",
                rule_id="angular:helper-gen",
                file_path="src/app/new-helper.ts",
                ast_nodes_changed=1,
            ),
        ],
        verification=GateVerificationRecord(
            clean_install="passed",
            build="passed",
            tests="passed",
            post_rescan="passed",
            manifest_diff="passed",
            gate_6_semantic_diff="passed",
            tests_run=12,
            tests_passed=12,
        ),
    )

    priv_pem, pub_pem = generate_ed25519_keypair()
    env = ProvenanceGenerator.generate(
        repo_path=repo,
        algorithm="ed25519",
        key=priv_pem,
        plan=plan,
        evidence_bundle=evidence,
        source_commit=base_sha,
        head_commit=head_sha,
        timestamp="2026-12-05T13:00:00+00:00",
    )

    pred = env.statement.predicate
    assert len(pred.approvals) == 1
    assert pred.approvals[0].decision_id == signed_req.decision.decision_id
    assert pred.approvals[0].signature == signed_req.decision.signature
    assert pred.approvals[0].signature_verified is True

    by_file = {item.file_path: item for item in pred.lineage}
    assert "src/app/app.component.ts" in by_file
    app_lineage = by_file["src/app/app.component.ts"]
    assert app_lineage.change_type == "modified"
    assert app_lineage.input_sha256 == compute_sha256("export class AppComponent {}\n")
    assert app_lineage.output_sha256 == compute_file_sha256(
        str(repo / "src/app/app.component.ts")
    )
    assert [r.rule_id for r in app_lineage.authorizing_rules] == ["angular:standalone"]
    assert len(app_lineage.gate_proof_refs) == 6
    assert signed_req.decision.decision_id in app_lineage.approval_decision_ids
    assert f"{signed_req.decision.decision_id}:{signed_req.decision.signature}" in app_lineage.approval_signatures

    assert "src/app/new-helper.ts" in by_file
    assert by_file["src/app/new-helper.ts"].change_type == "added"
    assert by_file["src/app/new-helper.ts"].input_sha256 is None

    res = ProvenanceVerifier.verify_envelope(env, key=pub_pem, repo_path=repo)
    assert res.valid is True


def test_lineage_flags_tampered_p23_decision_signature(tmp_path: Path):
    repo = tmp_path / "tampered-approval-repo"
    base_sha = _git_init_and_commit(repo, {"app.py": "x = 1\n"})

    plan = ModernizationPlan(
        plan_id="plan-tamper-check",
        repo_path=str(repo),
        ecosystem="python",
        current_version="3.10",
        target_version="3.12",
        phases=[],
    )
    req = ApprovalEvaluator.evaluate(plan=plan, repo_path=repo)
    ApprovalQueue.submit(req, base_dir=repo)
    approved = ApprovalQueue.approve(
        req.request_id,
        reviewer_name="Security Officer",
        reviewer_email="sec@corp.com",
        rationale="Approved original plan",
        base_dir=repo,
    )
    # Tamper rationale in persisted approval JSON without re-signing
    approved.decision.rationale = "Tampered rationale"
    ApprovalQueue.submit(approved, base_dir=repo)

    (repo / "app.py").write_bytes(b"x = 2\n")
    env = ProvenanceGenerator.generate(
        repo_path=repo,
        algorithm="hmac",
        key=b"provenance-secret",
        plan=plan,
        source_commit=base_sha,
    )
    assert len(env.statement.predicate.approvals) == 1
    assert env.statement.predicate.approvals[0].signature_verified is False
