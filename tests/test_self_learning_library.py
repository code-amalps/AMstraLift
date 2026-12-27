"""Tests for P28 Self-Learning Transformation Library & Governance Promotion Gate.

Engineered by Amal P S for AMstraLift Generation 3 (Enterprise Scale).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from amstralift.cli import app
from amstralift.discovery import CandidateRuleStatus
from amstralift.learning import (
    CorpusStore,
    GovernanceViolationError,
    SelfLearningLibrary,
    ValidationFixture,
)
from amstralift.transforms.graph import TransformationGraph

runner = CliRunner()


def test_self_learning_full_lifecycle_and_governance_blocks(tmp_path: Path):
    secret = "test-p28-hmac-signing-secret"
    # 1. Ingest historical EvidenceBundle corpora from two separate repos
    b1 = tmp_path / "bundle1.json"
    b2 = tmp_path / "bundle2.json"
    b1.write_text(
        json.dumps(
            {
                "run_id": "run-1",
                "repo_url": "https://github.com/org/orders-svc",
                "ecosystem": "python",
                "patch": "--- a/x.py\n+++ b/x.py\n@@ -1 +1 @@\n-from collections import Mapping\n+from collections.abc import Mapping\n",
            }
        ),
        encoding="utf-8",
    )
    b2.write_text(
        json.dumps(
            {
                "run_id": "run-2",
                "repo_url": "https://github.com/org/billing-svc",
                "ecosystem": "python",
                "patch": "--- a/y.py\n+++ b/y.py\n@@ -1 +1 @@\n-from collections import Mapping\n+from collections.abc import Mapping\n",
            }
        ),
        encoding="utf-8",
    )

    e1 = CorpusStore.ingest_bundle(tmp_path, b1)
    e2 = CorpusStore.ingest_bundle(tmp_path, b2)
    assert e1.repo_name == "orders-svc"
    assert e2.repo_name == "billing-svc"
    assert (tmp_path / ".amstralift" / "corpus" / "entries.json").is_file()

    # 2. Extract candidate rule (must stay untrusted & unapproved)
    records = SelfLearningLibrary.extract_candidates(tmp_path, min_occurrences=2, min_repos=2)
    assert len(records) == 1
    rec = records[0]
    rule_id = rec.candidate.rule_id
    assert rec.trusted is False
    assert rec.candidate.status == CandidateRuleStatus.PENDING_HUMAN_REVIEW

    # 3. Governance enforcement: cannot approve before validation, cannot promote unapproved
    with pytest.raises(GovernanceViolationError, match="validation corpus"):
        SelfLearningLibrary.approve_candidate(tmp_path, rule_id, approver="amal.ps", secret=secret)

    with pytest.raises(GovernanceViolationError, match="validation has not passed"):
        SelfLearningLibrary.promote_to_trusted(tmp_path, rule_id, secret=secret)

    # 4. Run validation corpus with negative control check
    fixtures = [
        ValidationFixture(
            fixture_id="fix-collections-abc",
            ecosystem="python",
            before_code="from collections import Mapping\nx: Mapping = {}\n",
            expected_after_code="from collections.abc import Mapping\nx: Mapping = {}\n",
            negative_control_code="from collections import deque\nq = deque()\n",
        )
    ]
    val_res = SelfLearningLibrary.validate_candidate(tmp_path, rule_id, fixtures)
    assert val_res.passed is True
    assert val_res.fixtures_passed == 1

    # Automated/bot approvers must be blocked
    with pytest.raises(GovernanceViolationError, match="non-human"):
        SelfLearningLibrary.approve_candidate(tmp_path, rule_id, approver="bot", secret=secret)

    # Unapproved validated rule STILL cannot be promoted
    with pytest.raises(GovernanceViolationError, match="human approval"):
        SelfLearningLibrary.promote_to_trusted(tmp_path, rule_id, secret=secret)

    # 5. Human cryptographic approval & promotion with mismatched-key tamper check
    approval = SelfLearningLibrary.approve_candidate(
        tmp_path,
        rule_id,
        approver="Amal P S",
        rationale="Reviewed PEP / collections.abc migration fixture",
        secret=secret,
    )
    assert approval.approver == "Amal P S"

    with pytest.raises(GovernanceViolationError, match="invalid HMAC"):
        SelfLearningLibrary.promote_to_trusted(tmp_path, rule_id, secret="wrong-secret")

    graph = TransformationGraph()
    node = SelfLearningLibrary.promote_to_trusted(
        tmp_path, rule_id, secret=secret, target_graph=graph
    )
    assert node.id == f"learned:{rule_id}"
    assert graph.get_node(node.id) is not None
    assert len(SelfLearningLibrary.get_trusted_nodes(tmp_path)) == 1


def test_self_learning_cli_workflow(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("AMSTRALIFT_HMAC_SECRET", "cli-test-secret-01")
    for idx, rname in enumerate(["r1", "r2"], start=1):
        bfile = tmp_path / f"b{idx}.json"
        bfile.write_text(
            json.dumps(
                {
                    "run_id": f"run-{idx}",
                    "repo_name": rname,
                    "ecosystem": "python",
                    "patch": "--- a/m.py\n+++ b/m.py\n@@ -1 +1 @@\n-self.assertEquals(a, b)\n+self.assertEqual(a, b)\n",
                }
            ),
            encoding="utf-8",
        )
        res_in = runner.invoke(
            app, ["learn", "ingest", "--bundle", str(bfile), "--directory", str(tmp_path)]
        )
        assert res_in.exit_code == 0, res_in.output

    res_ext = runner.invoke(
        app,
        ["learn", "extract", "--directory", str(tmp_path), "--json"],
    )
    assert res_ext.exit_code == 0, res_ext.output
    extracted = json.loads(res_ext.stdout)
    assert len(extracted) == 1
    rule_id = extracted[0]["candidate"]["rule_id"]

    fixtures_file = tmp_path / "fixtures.json"
    fixtures_file.write_text(
        json.dumps(
            [
                {
                    "fixture_id": "fx1",
                    "ecosystem": "python",
                    "before_code": "self.assertEquals(a, b)\n",
                    "expected_after_code": "self.assertEqual(a, b)\n",
                    "negative_control_code": "self.assertEqual(a, b)\n",
                }
            ]
        ),
        encoding="utf-8",
    )
    res_val = runner.invoke(
        app,
        [
            "learn",
            "validate",
            rule_id,
            "--fixtures",
            str(fixtures_file),
            "--directory",
            str(tmp_path),
            "--json",
        ],
    )
    assert res_val.exit_code == 0, res_val.output

    res_app = runner.invoke(
        app,
        [
            "learn",
            "approve",
            rule_id,
            "--approver",
            "Amal P S",
            "--directory",
            str(tmp_path),
            "--json",
        ],
    )
    assert res_app.exit_code == 0, res_app.output
    out = json.loads(res_app.stdout)
    assert out["promoted_node"]["id"] == f"learned:{rule_id}"

    res_list = runner.invoke(
        app, ["learn", "list", "--directory", str(tmp_path), "--trusted-only", "--json"]
    )
    assert res_list.exit_code == 0, res_list.output
    trusted_rules = json.loads(res_list.stdout)
    assert len(trusted_rules) == 1
    assert trusted_rules[0]["trusted"] is True
