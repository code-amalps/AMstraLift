"""CLI integration tests for P24 Supply-Chain Attestation & Provenance (`amstralift provenance`).

Engineered by Amal P S for AMstraLift Generation 3 (Enterprise Scale).
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
from typer.testing import CliRunner

from amstralift.cli import app
from amstralift.provenance import generate_ed25519_keypair

runner = CliRunner()


def _init_git_repo(repo: Path) -> None:
    repo.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Test User"], cwd=repo, check=True, capture_output=True)
    subprocess.run(
        ["git", "config", "user.email", "test@example.com"], cwd=repo, check=True, capture_output=True
    )
    (repo / "requirements.txt").write_text("pydantic==2.13.5\n", encoding="utf-8")
    (repo / "service.py").write_text("def run():\n    return 1\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "initial"], cwd=repo, check=True, capture_output=True)


def test_cli_provenance_generate_and_verify_hmac(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    repo = tmp_path / "hmac-repo"
    _init_git_repo(repo)
    monkeypatch.setenv("AMSTRALIFT_HMAC_SECRET", "cli-test-hmac-secret-123")

    out_file = tmp_path / "out-provenance.json"
    gen_res = runner.invoke(
        app,
        [
            "provenance",
            "generate",
            "--repo",
            str(repo),
            "--out",
            str(out_file),
            "--signer",
            "hmac",
            "--timestamp",
            "2026-12-05T12:00:00+00:00",
        ],
    )
    assert gen_res.exit_code == 0, gen_res.output
    assert out_file.is_file()

    ver_res = runner.invoke(
        app,
        ["provenance", "verify", "--repo", str(repo), "--in", str(out_file), "--json"],
    )
    assert ver_res.exit_code == 0, ver_res.output
    payload = json.loads(ver_res.stdout)
    assert payload["valid"] is True
    assert payload["algorithm"] == "hmac-sha256"

    # Mutate file -> non-zero exit
    (repo / "service.py").write_text("def run():\n    return 999\n", encoding="utf-8")
    fail_res = runner.invoke(
        app,
        ["provenance", "verify", "--repo", str(repo), "--in", str(out_file)],
    )
    assert fail_res.exit_code != 0


def test_cli_provenance_generate_and_verify_ed25519(tmp_path: Path):
    repo = tmp_path / "ed-repo"
    _init_git_repo(repo)
    priv_pem, pub_pem = generate_ed25519_keypair()
    priv_file = tmp_path / "priv.pem"
    pub_file = tmp_path / "pub.pem"
    _, wrong_pub = generate_ed25519_keypair()
    wrong_file = tmp_path / "wrong.pem"
    priv_file.write_bytes(priv_pem)
    pub_file.write_bytes(pub_pem)
    wrong_file.write_bytes(wrong_pub)

    gen_res = runner.invoke(
        app,
        [
            "provenance",
            "generate",
            "--repo",
            str(repo),
            "--signer",
            "ed25519",
            "--key",
            str(priv_file),
        ],
    )
    assert gen_res.exit_code == 0, gen_res.output

    ver_res = runner.invoke(
        app,
        ["provenance", "verify", "--repo", str(repo), "--key", str(pub_file)],
    )
    assert ver_res.exit_code == 0, ver_res.output

    wrong_res = runner.invoke(
        app,
        ["provenance", "verify", "--repo", str(repo), "--key", str(wrong_file)],
    )
    assert wrong_res.exit_code != 0


def test_cli_provenance_query_changed_and_unchanged_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    from amstralift.approvals import ApprovalEvaluator, ApprovalQueue
    from amstralift.evidence.models import (
        EvidenceBundle,
        GateVerificationRecord,
        TransformationRecord,
    )
    from amstralift.planning.models import ModernizationPlan
    from amstralift.provenance import ProvenanceGenerator

    repo = tmp_path / "query-repo"
    _init_git_repo(repo)
    base_sha = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=repo, check=True, capture_output=True, text=True
    ).stdout.strip()

    # Modify service.py and commit, leaving requirements.txt unchanged
    (repo / "service.py").write_text("def run():\n    return 42\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "update service"], cwd=repo, check=True, capture_output=True)
    head_sha = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=repo, check=True, capture_output=True, text=True
    ).stdout.strip()

    plan = ModernizationPlan(
        plan_id="plan-query-001",
        repo_path=str(repo),
        ecosystem="python",
        current_version="3.10",
        target_version="3.12",
        phases=[],
    )
    req = ApprovalEvaluator.evaluate(plan=plan, repo_path=repo)
    ApprovalQueue.submit(req, base_dir=repo)
    ApprovalQueue.approve(
        req.request_id,
        reviewer_name="Platform Lead",
        reviewer_email="lead@example.com",
        rationale="Query test approval",
        base_dir=repo,
    )

    evidence = EvidenceBundle(
        repo_name="query-repo",
        repo_path=str(repo),
        ecosystem="python",
        transformations_applied=[
            TransformationRecord(
                adapter="python",
                rule_id="python:ruff-typing",
                file_path="service.py",
                ast_nodes_changed=2,
            )
        ],
        verification=GateVerificationRecord(
            clean_install="passed",
            build="passed",
            tests="passed",
            post_rescan="passed",
            manifest_diff="passed",
            gate_6_semantic_diff="passed",
        ),
    )

    monkeypatch.setenv("AMSTRALIFT_HMAC_SECRET", "query-secret-key")
    env = ProvenanceGenerator.generate(
        repo_path=repo,
        algorithm="hmac",
        plan=plan,
        evidence_bundle=evidence,
        source_commit=base_sha,
        head_commit=head_sha,
        timestamp="2026-12-05T14:00:00+00:00",
    )
    ProvenanceGenerator.save(env, repo_path=repo)

    # Query changed file (--json)
    changed_res = runner.invoke(
        app,
        ["provenance", "query", "service.py", "--repo", str(repo), "--json"],
    )
    assert changed_res.exit_code == 0, changed_res.output
    changed_data = json.loads(changed_res.stdout)
    assert changed_data["changed"] is True
    assert changed_data["envelope_verified"] is True
    assert [r["rule_id"] for r in changed_data["rules_applied"]] == ["python:ruff-typing"]
    assert len(changed_data["gates_passed"]) == 6
    assert len(changed_data["approvers"]) == 1
    assert changed_data["approvers"][0]["reviewer_name"] == "Platform Lead"
    assert changed_data["input_sha256"] != changed_data["output_sha256"]

    # Query unchanged file (Rich output + --json)
    unchanged_text = runner.invoke(
        app,
        ["provenance", "query", "requirements.txt", "--repo", str(repo)],
    )
    assert unchanged_text.exit_code == 0, unchanged_text.output
    assert "UNCHANGED" in unchanged_text.stdout

    unchanged_json = runner.invoke(
        app,
        ["provenance", "query", "requirements.txt", "--repo", str(repo), "--json"],
    )
    assert unchanged_json.exit_code == 0
    unchanged_data = json.loads(unchanged_json.stdout)
    assert unchanged_data["changed"] is False
    assert unchanged_data["rules_applied"] == []
    assert unchanged_data["approvers"] == []


def test_cli_provenance_export_cyclonedx_and_spdx(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    from amstralift.provenance import SBOMExporter

    repo = tmp_path / "export-repo"
    _init_git_repo(repo)
    monkeypatch.setenv("AMSTRALIFT_HMAC_SECRET", "sbom-cli-secret-123")

    gen_res = runner.invoke(
        app,
        [
            "provenance",
            "generate",
            "--repo",
            str(repo),
            "--signer",
            "hmac",
            "--timestamp",
            "2026-12-05T16:00:00+00:00",
        ],
    )
    assert gen_res.exit_code == 0, gen_res.output

    cdx_out = tmp_path / "bom.cdx.json"
    cdx_res = runner.invoke(
        app,
        [
            "provenance",
            "export",
            "--repo",
            str(repo),
            "--format",
            "cyclonedx",
            "--out",
            str(cdx_out),
        ],
    )
    assert cdx_res.exit_code == 0, cdx_res.output
    cdx_doc = json.loads(cdx_out.read_text(encoding="utf-8"))
    assert cdx_doc["bomFormat"] == "CycloneDX"
    assert cdx_doc["specVersion"] == "1.5"
    assert SBOMExporter.verify_sbom(cdx_doc) is True

    spdx_res = runner.invoke(
        app,
        ["provenance", "export", "--repo", str(repo), "--format", "spdx"],
    )
    assert spdx_res.exit_code == 0, spdx_res.output
    spdx_doc = json.loads(spdx_res.stdout)
    assert spdx_doc["spdxVersion"] == "SPDX-2.3"
    assert SBOMExporter.verify_sbom(spdx_doc) is True


