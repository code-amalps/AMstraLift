"""Unit and integration tests for P25 Semantic Risk Engine, Gate 6 evolution, P23 routing, and CLI.

Engineered by Amal P S for AMstraLift Generation 3 (Enterprise Scale).
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from typer.testing import CliRunner

from amstralift.approvals import ApprovalEvaluator, ApprovalStatus, RiskTier
from amstralift.cli import app
from amstralift.planning.models import ModernizationPlan
from amstralift.provenance import ProvenanceGenerator
from amstralift.semantic import (
    ApprovalRecommendation,
    SemanticChangeKind,
    SemanticDiffEngine,
    SemanticRiskEngine,
    SemanticRiskLevel,
)

runner = CliRunner()


def _write_files(root: Path, files: dict[str, str]) -> None:
    root.mkdir(parents=True, exist_ok=True)
    for rel, content in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")


def test_risk_classification_matrix_low_medium_high_critical(tmp_path: Path):
    """Verify all 6 semantic risk classifications from ROADMAP.md P25."""
    # 1. Added private helper -> LOW -> AUTO
    b1 = tmp_path / "b1"
    a1 = tmp_path / "a1"
    _write_files(b1, {"svc.py": "class OrderService:\n    def get_order(self):\n        return 1\n"})
    _write_files(
        a1,
        {
            "svc.py": (
                "class OrderService:\n"
                "    def _normalize_id(self, x):\n"
                "        return str(x)\n"
                "    def get_order(self):\n"
                "        return 1\n"
            )
        },
    )
    rep1 = SemanticRiskEngine.assess_repositories(b1, a1)
    assert rep1.overall_risk == SemanticRiskLevel.LOW
    assert rep1.approval_recommendation == ApprovalRecommendation.AUTO
    assert any(f.kind == SemanticChangeKind.ADDED_PRIVATE_HELPER for f in rep1.findings)

    # 2. Added public method -> LOW -> AUTO
    b2 = tmp_path / "b2"
    a2 = tmp_path / "a2"
    _write_files(b2, {"svc.py": "class OrderService:\n    def get_order(self):\n        return 1\n"})
    _write_files(
        a2,
        {
            "svc.py": (
                "class OrderService:\n"
                "    def get_order(self):\n"
                "        return 1\n"
                "    def list_orders(self):\n"
                "        return []\n"
            )
        },
    )
    rep2 = SemanticRiskEngine.assess_repositories(b2, a2)
    assert rep2.overall_risk == SemanticRiskLevel.LOW
    assert rep2.approval_recommendation == ApprovalRecommendation.AUTO
    assert any(f.kind == SemanticChangeKind.ADDED_PUBLIC_METHOD for f in rep2.findings)

    # 3. Changed internal config -> MEDIUM -> REVIEW
    b3 = tmp_path / "b3"
    a3 = tmp_path / "a3"
    _write_files(b3, {"tsconfig.json": '{"compilerOptions": {"target": "ES2020"}}\n'})
    _write_files(a3, {"tsconfig.json": '{"compilerOptions": {"target": "ES2022"}}\n'})
    rep3 = SemanticRiskEngine.assess_repositories(b3, a3)
    assert rep3.overall_risk == SemanticRiskLevel.MEDIUM
    assert rep3.approval_recommendation == ApprovalRecommendation.REVIEW
    assert any(f.kind == SemanticChangeKind.CHANGED_INTERNAL_CONFIG for f in rep3.findings)

    # 4. Changed API response shape -> HIGH -> REVIEW
    b4 = tmp_path / "b4"
    a4 = tmp_path / "a4"
    _write_files(
        b4,
        {
            "api.py": (
                "@app.get('/orders')\n"
                "def get_orders():\n"
                "    return {'id': 1, 'total': 100}\n"
            )
        },
    )
    _write_files(
        a4,
        {
            "api.py": (
                "@app.get('/orders')\n"
                "def get_orders():\n"
                "    return {'orderId': 1, 'amount': 100}\n"
            )
        },
    )
    rep4 = SemanticRiskEngine.assess_repositories(b4, a4)
    assert rep4.overall_risk == SemanticRiskLevel.HIGH
    assert rep4.approval_recommendation == ApprovalRecommendation.REVIEW
    assert any(f.kind == SemanticChangeKind.CHANGED_API_RESPONSE_SHAPE for f in rep4.findings)

    # 5. Removed API route -> CRITICAL -> BLOCK
    b5 = tmp_path / "b5"
    a5 = tmp_path / "a5"
    _write_files(
        b5,
        {
            "api.py": "@app.get('/api/orders')\ndef orders(): return []\n"
        },
    )
    _write_files(a5, {"api.py": "def helper(): return []\n"})
    rep5 = SemanticRiskEngine.assess_repositories(b5, a5)
    assert rep5.overall_risk == SemanticRiskLevel.CRITICAL
    assert rep5.approval_recommendation == ApprovalRecommendation.BLOCK
    assert any(f.kind == SemanticChangeKind.REMOVED_API_ROUTE for f in rep5.findings)

    # 6. Changed DB schema -> CRITICAL -> BLOCK
    b6 = tmp_path / "b6"
    a6 = tmp_path / "a6"
    _write_files(b6, {"migrations/001_init.sql": "CREATE TABLE orders (id INT);\n"})
    _write_files(
        a6,
        {"migrations/001_init.sql": "ALTER TABLE orders ADD COLUMN status TEXT;\n"},
    )
    rep6 = SemanticRiskEngine.assess_repositories(b6, a6)
    assert rep6.overall_risk == SemanticRiskLevel.CRITICAL
    assert rep6.approval_recommendation == ApprovalRecommendation.BLOCK
    assert any(f.kind == SemanticChangeKind.CHANGED_DB_SCHEMA for f in rep6.findings)


def test_gate_6_evolves_with_risk_quantification_and_feeds_p23_approvals(tmp_path: Path):
    """Gate 6 reports quantified risk and feeds CRITICAL->BLOCK, HIGH->REVIEW, LOW->AUTO into P23."""
    before = tmp_path / "before"
    after = tmp_path / "after"
    _write_files(
        before,
        {
            "api.py": "@app.get('/api/v1/items')\ndef get_items():\n    return {'items': []}\n"
        },
    )
    _write_files(
        after,
        {
            "api.py": "@app.get('/api/v1/items')\ndef get_items():\n    return {'data': [], 'count': 0}\n"
        },
    )

    gate6 = SemanticDiffEngine().run_gate_6(before, after)
    assert gate6.risk_level == "high"
    assert gate6.risk_score >= 60
    assert gate6.approval_recommendation == "review"
    assert gate6.risk_report is not None

    plan_base = ModernizationPlan(
        plan_id="p25-plan",
        repo_path=str(after),
        ecosystem="python",
        current_version="3.11",
        target_version="3.12",
        phases=[],
    )

    # LOW -> AUTO_APPROVED
    low_report = SemanticRiskEngine.assess_changes(
        [
            SemanticRiskEngine.classify_change(
                SemanticChangeKind.ADDED_PRIVATE_HELPER, "_helper", file_path="utils.py"
            )
        ]
    )
    req_low = ApprovalEvaluator.evaluate(plan_base, semantic_risk=low_report)
    assert req_low.risk_tier == RiskTier.SAFE
    assert req_low.status == ApprovalStatus.AUTO_APPROVED

    # HIGH -> PENDING (REVIEW)
    req_high = ApprovalEvaluator.evaluate(plan_base, semantic_risk=gate6.risk_report)
    assert req_high.risk_tier == RiskTier.REVIEW
    assert req_high.status == ApprovalStatus.PENDING

    # CRITICAL -> BLOCKED
    crit_report = SemanticRiskEngine.assess_changes(
        [
            SemanticRiskEngine.classify_change(
                SemanticChangeKind.REMOVED_API_ROUTE, "DELETE /api/orders", file_path="api.py"
            )
        ]
    )
    req_crit = ApprovalEvaluator.evaluate(plan_base, semantic_risk=crit_report)
    assert req_crit.risk_tier == RiskTier.BLOCK
    assert req_crit.status == ApprovalStatus.BLOCKED


def test_p25_provenance_and_cli_risk_assess(tmp_path: Path):
    repo = tmp_path / "cli-risk-repo"
    repo.mkdir()
    subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Tester"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=repo, check=True, capture_output=True)

    (repo / "api.py").write_text("@app.get('/users')\ndef users(): return []\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "v1"], cwd=repo, check=True, capture_output=True)

    # Remove route in working tree -> CRITICAL -> BLOCK
    (repo / "api.py").write_text("def noop(): pass\n", encoding="utf-8")

    res = runner.invoke(app, ["risk", "assess", "--repo", str(repo), "--json"])
    assert res.exit_code == 0, res.output
    data = json.loads(res.stdout)
    assert data["overall_risk"] == "critical"
    assert data["approval_recommendation"] == "block"
    assert any(f["kind"] == "removed_api_route" for f in data["findings"])

    # Also test ProvenanceGenerator linkage with semantic_risk_report
    report = SemanticRiskEngine.assess_changes(
        [
            SemanticRiskEngine.classify_change(
                SemanticChangeKind.REMOVED_API_ROUTE, "GET /users", file_path="api.py"
            )
        ]
    )
    env = ProvenanceGenerator.generate(
        repo_path=repo,
        algorithm="hmac",
        key=b"test-secret",
        semantic_risk_report=report,
        timestamp="2026-12-05T17:00:00+00:00",
    )
    assert env.statement.predicate.semantic_risk_summary is not None
    assert env.statement.predicate.semantic_risk_summary["overall_risk"] == "critical"
    assert env.statement.predicate.lineage[0].semantic_risk_level == "critical"


def test_typescript_and_medium_config_routing_to_p23(tmp_path: Path):
    before = tmp_path / "ts-before"
    after = tmp_path / "ts-after"
    _write_files(
        before,
        {
            "order.dto.ts": "export interface OrderResponse { id: string; }\n",
            "order.service.ts": "export class OrderSvc { public fetch() {} }\n",
        },
    )
    _write_files(
        after,
        {
            "order.dto.ts": "export interface OrderResponse { id: string; currency: string; }\n",
            "order.service.ts": (
                "export class OrderSvc { private formatId() {} public fetch() {} public cancel() {} }\n"
            ),
        },
    )
    rep = SemanticRiskEngine.assess_repositories(before, after)
    assert rep.overall_risk == SemanticRiskLevel.HIGH
    assert rep.approval_recommendation == ApprovalRecommendation.REVIEW
    kinds = {f.kind for f in rep.findings}
    assert SemanticChangeKind.ADDED_PRIVATE_HELPER in kinds
    assert SemanticChangeKind.ADDED_PUBLIC_METHOD in kinds
    assert SemanticChangeKind.CHANGED_API_RESPONSE_SHAPE in kinds

    plan = ModernizationPlan(
        plan_id="p25-ts-plan",
        repo_path=str(after),
        ecosystem="angular",
        metadata={"semantic_risk": rep.model_dump(mode="json")},
    )
    req = ApprovalEvaluator.evaluate(plan)
    assert req.risk_tier == RiskTier.REVIEW
    assert req.status == ApprovalStatus.PENDING

