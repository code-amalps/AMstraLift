"""Tests for P27 Pattern Mining & Deterministic Rule Discovery.

Engineered by Amal P S for AMstraLift Generation 3 (Enterprise Scale).
"""

from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from amstralift.cli import app
from amstralift.discovery import CandidateRuleStatus, PatternMiningEngine

runner = CliRunner()


def test_mine_multi_repo_corpora_across_four_ecosystems(tmp_path: Path):
    repo_a = tmp_path / "svc_a"
    repo_b = tmp_path / "svc_b"
    repo_a.mkdir()
    repo_b.mkdir()

    # Shared Python legacy typing patterns across both repos
    (repo_a / "models.py").write_text(
        "from typing import Optional, List\n"
        "def find_items(x: Optional[str]) -> List[str]:\n    return []\n",
        encoding="utf-8",
    )
    (repo_b / "schemas.py").write_text(
        "from typing import Optional\n"
        "def get_name(user_id: Optional[int]) -> str:\n    return ''\n",
        encoding="utf-8",
    )

    # Angular, React, .NET patterns
    (repo_a / "app.component.html").write_text('<div *ngIf="ready">OK</div>\n', encoding="utf-8")
    (repo_a / "Widget.jsx").write_text(
        "export function Widget({ title }) { return <span>{title}</span>; }\n"
        "Widget.defaultProps = { title: 'x' };\n",
        encoding="utf-8",
    )
    (repo_b / "Serializer.cs").write_text(
        "var s = JsonConvert.SerializeObject(order);\n",
        encoding="utf-8",
    )

    report = PatternMiningEngine.mine_repositories([repo_a, repo_b])
    pattern_ids = {p.pattern_id for p in report.mined_patterns}
    assert "py-typing-optional-union" in pattern_ids
    assert "py-typing-collection-generics" in pattern_ids
    assert "ng-structural-ngif" in pattern_ids
    assert "react-default-props" in pattern_ids
    assert "dotnet-newtonsoft-to-stj" in pattern_ids

    # Check multi-repo breadth calculation for py-typing-optional-union
    opt_finding = next(p for p in report.mined_patterns if p.pattern_id == "py-typing-optional-union")
    assert opt_finding.repo_count == 2
    assert opt_finding.occurrences == 2

    # Every candidate rule MUST start pending human review (never auto-trusted)
    assert all(
        c.status == CandidateRuleStatus.PENDING_HUMAN_REVIEW and c.requires_human_approval is True
        for c in report.candidate_rules
    )

    # Determinism check
    report2 = PatternMiningEngine.mine_repositories([repo_a, repo_b])
    assert report.report_sha256 == report2.report_sha256


def test_mine_diff_corpus_and_cli_scan(tmp_path: Path):
    patch_1 = "--- a/mod.py\n+++ b/mod.py\n@@ -1 +1 @@\n-from collections import Iterable\n+from collections.abc import Iterable\n"
    patch_2 = "--- a/util.py\n+++ b/util.py\n@@ -1 +1 @@\n-from collections import Iterable\n+from collections.abc import Iterable\n"

    diff_rules = PatternMiningEngine.mine_diff_corpus(
        [("repo_1", "python", patch_1), ("repo_2", "python", patch_2)],
        min_occurrences=2,
        min_repos=2,
    )
    assert len(diff_rules) == 1
    assert diff_rules[0].status == CandidateRuleStatus.PENDING_HUMAN_REVIEW
    assert diff_rules[0].match_pattern == "from collections import Iterable"
    assert diff_rules[0].replacement_template == "from collections.abc import Iterable"

    repo_cli = tmp_path / "cli_repo"
    repo_cli.mkdir()
    (repo_cli / "test_old.py").write_text(
        "class T:\n    def check(self):\n        self.assertEquals(1, 1)\n",
        encoding="utf-8",
    )

    res = runner.invoke(app, ["discover", "scan", "--repo", str(repo_cli), "--json"])
    assert res.exit_code == 0, res.output
    data = json.loads(res.stdout)
    assert any(c["pattern_id"] == "py-unittest-removed-aliases" for c in data["candidate_rules"])
