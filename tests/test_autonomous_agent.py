"""Tests for P30 Autonomous Modernization Agent Orchestration Pipeline.

Engineered by Amal P S for AMstraLift Generation 3 (Enterprise Scale).
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from typer.testing import CliRunner

from amstralift.agent import (
    AgentExecutionStage,
    AgentGoalSpec,
    AgentRunOutcome,
    AutonomousModernizationAgent,
    ReasoningDecision,
)
from amstralift.approvals import ApprovalQueue, ApprovalStatus
from amstralift.cli import app
from amstralift.provenance import ProvenanceVerifier

runner = CliRunner()


def _commit_repo(repo_dir: Path, files: dict[str, str]) -> None:
    repo_dir.mkdir(parents=True, exist_ok=True)
    for rel_path, content in files.items():
        fp = repo_dir / rel_path
        fp.parent.mkdir(parents=True, exist_ok=True)
        fp.write_text(content, encoding="utf-8")
    subprocess.run(["git", "init"], cwd=repo_dir, capture_output=True, check=True)
    subprocess.run(["git", "config", "user.name", "Test User"], cwd=repo_dir, capture_output=True, check=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=repo_dir, capture_output=True, check=True)
    subprocess.run(["git", "add", "."], cwd=repo_dir, capture_output=True, check=True)
    subprocess.run(["git", "commit", "-m", "initial"], cwd=repo_dir, capture_output=True, check=True)


def test_autonomous_agent_end_to_end_with_provenance(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("AMSTRALIFT_HMAC_SECRET", "agent-p30-hmac-secret")
    repo = tmp_path / "demo_react_repo"
    _commit_repo(
        repo,
        {
            "package.json": json.dumps(
                {
                    "name": "demo-react",
                    "dependencies": {"react": "^17.0.0", "react-dom": "^17.0.0"},
                }
            ),
            "src/Widget.jsx": "export function Widget({ title }) { return <span>{title}</span>; }\n",
        },
    )

    prov_out = tmp_path / "agent-provenance.json"
    agent = AutonomousModernizationAgent()
    report = agent.run(
        repo,
        AgentGoalSpec(
            ecosystem="react",
            target_major=18,
            dry_run=True,
            provenance_output_path=str(prov_out),
        ),
    )

    assert report.outcome == AgentRunOutcome.COMPLETED, report.summary
    assert report.policy_allowed is True
    assert report.execution_success is True
    assert report.gate6_passed is True
    assert report.usm_sha256
    assert report.provenance_sha256
    assert prov_out.is_file()

    # Verify full P24 SLSA/in-toto signature emitted by agent
    ver = ProvenanceVerifier.verify_file(prov_out, repo_path=repo)
    assert ver.valid is True, ver.errors

    stages = [s.stage for s in report.steps]
    assert AgentExecutionStage.INSPECT_AND_MODEL in stages
    assert AgentExecutionStage.PROVENANCE_ATTESTATION in stages


def test_autonomous_agent_p23_human_approval_halt(tmp_path: Path):
    repo = tmp_path / "demo_angular_repo"
    _commit_repo(
        repo,
        {
            "package.json": json.dumps(
                {"name": "demo-ng", "dependencies": {"@angular/core": "^17.0.0"}}
            ),
            "angular.json": "{}",
            "src/app.component.ts": "@Injectable()\nexport class CartService {}\n",
        },
    )

    agent = AutonomousModernizationAgent()
    report = agent.run(
        repo,
        AgentGoalSpec(ecosystem="angular", target_major=18, dry_run=True, allow_high_risk=True),
    )
    assert report.outcome == AgentRunOutcome.AWAITING_HUMAN_APPROVAL, report.summary
    assert report.approval_request_id
    assert report.approval_status == ApprovalStatus.PENDING.value
    pending = ApprovalQueue.list_requests(status=ApprovalStatus.PENDING, base_dir=repo)
    assert any(r.request_id == report.approval_request_id for r in pending)


def test_autonomous_agent_custom_reasoner_and_policy_halt(tmp_path: Path):
    repo = tmp_path / "blocked_repo"
    _commit_repo(
        repo,
        {
            "package.json": json.dumps(
                {"name": "demo-blocked", "dependencies": {"react": "^17.0.0"}}
            ),
        },
    )

    policy_file = repo / ".amstralift-policy.yaml"
    policy_file.write_text(
        "policy:\n"
        "  version: '1.0'\n"
        "  name: strict-freeze\n"
        "  governance:\n"
        "    allow_major_upgrade: false\n"
        "  transformations:\n"
        "    required_transformations:\n"
        "      - mandatory-compliance-check\n",
        encoding="utf-8",
    )

    class CustomReasoner:
        name = "custom-test-reasoner"

        def reason(self, *, repo_path, goal, usm, plan, mined_report=None):
            return ReasoningDecision(
                backend_name=self.name,
                recommended_ecosystem=plan.ecosystem,
                recommended_target_major=plan.target_major,
                prioritized_transformation_ids=[],
                rationale="Custom test reasoner active",
                usm_elements_count=len(usm.elements),
            )

    agent = AutonomousModernizationAgent(reasoner=CustomReasoner())
    report = agent.run(
        repo,
        AgentGoalSpec(ecosystem="react", target_major=18, policy_path=str(policy_file), dry_run=True),
    )
    assert report.outcome == AgentRunOutcome.BLOCKED_BY_POLICY
    assert report.policy_allowed is False
    assert report.reasoning is not None
    assert report.reasoning.backend_name == "custom-test-reasoner"
    assert report.execution_success is None


def test_autonomous_agent_cli_plan_and_run(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("AMSTRALIFT_HMAC_SECRET", "agent-cli-secret-01")
    repo = tmp_path / "cli_agent_repo"
    _commit_repo(
        repo,
        {
            "package.json": json.dumps(
                {"name": "cli-react", "dependencies": {"react": "^17.0.0"}}
            ),
        },
    )

    res_plan = runner.invoke(
        app, ["agent", "plan", "--repo", str(repo), "--ecosystem", "react", "--json"]
    )
    assert res_plan.exit_code == 0, res_plan.output
    data = json.loads(res_plan.stdout)
    assert data["outcome"] == "completed"
    assert data["plan_id"]

    prov_file = tmp_path / "cli-prov.json"
    res_run = runner.invoke(
        app,
        [
            "agent",
            "run",
            "--repo",
            str(repo),
            "--ecosystem",
            "react",
            "--dry-run",
            "--provenance-out",
            str(prov_file),
            "--json",
        ],
    )
    assert res_run.exit_code == 0, res_run.output
    run_data = json.loads(res_run.stdout)
    assert run_data["outcome"] == "completed"
    assert prov_file.is_file()
