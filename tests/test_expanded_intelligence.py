"""Tests for expanded P16/P17/P27/P29/P30 intelligence across Go, Java, Rust, Node.js, Ruby, and PHP.

Engineered by Amal P S for AMstraLift.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from typer.testing import CliRunner

from amstralift.agent import AgentGoalSpec, AgentRunOutcome, AutonomousModernizationAgent
from amstralift.cli import app
from amstralift.discovery import PatternMiningEngine
from amstralift.planning import ModernizationPlanner, RepoAnalyzer
from amstralift.semantic import UniversalEcosystem, UniversalSemanticExtractor
from amstralift.transforms import build_default_graph, get_transformations_for_ecosystem

runner = CliRunner()


def test_p16_graph_and_p17_planner_cover_all_new_ecosystems(tmp_path: Path):
    graph = build_default_graph()
    for eco in ("go", "java", "rust", "nodejs", "ruby", "php"):
        nodes = get_transformations_for_ecosystem(eco)
        assert len(nodes) >= 2, f"Expected transformation nodes for {eco}"
        assert all(graph.has_node(n.id) for n in nodes)

        res = runner.invoke(app, ["graph", "--ecosystem", eco, "--json"])
        assert res.exit_code == 0, res.output
        data = json.loads(res.stdout)
        assert len(data["nodes"]) >= 2

    # RepoAnalyzer & Planner inspect Go repo cleanly
    go_repo = tmp_path / "go-plan"
    go_repo.mkdir()
    (go_repo / "go.mod").write_text("module example.com/app\n\ngo 1.22\n", encoding="utf-8")
    analysis = RepoAnalyzer.analyze(go_repo)
    assert analysis.ecosystem == "go"
    assert analysis.current_major == 22

    plan = ModernizationPlanner().generate_plan(go_repo)
    assert plan.ecosystem == "go"
    assert plan.target_major == 23
    assert plan.total_transformations >= 4


def test_p27_pattern_mining_across_all_six_new_languages(tmp_path: Path):
    repo = tmp_path / "polyglot-mine"
    repo.mkdir()
    (repo / "file.go").write_text("package main\nfunc f() { ioutil.ReadAll(r) }\n", encoding="utf-8")
    (repo / "OldTest.java").write_text("import org.junit.Test;\npublic class OldTest {}\n", encoding="utf-8")
    (repo / "lib.rs").write_text("fn g() { let x = try!(call()); }\n", encoding="utf-8")
    (repo / "index.js").write_text("const fs = require('fs');\n", encoding="utf-8")
    (repo / "url.rb").write_text("s = URI.escape('a b')\n", encoding="utf-8")
    (repo / "db.php").write_text("<?php mysql_query('SELECT 1');\n", encoding="utf-8")

    report = PatternMiningEngine.mine_repositories([repo])
    pids = {p.pattern_id for p in report.mined_patterns}
    assert {
        "go-ioutil-deprecated",
        "java-junit4-to-junit5",
        "rust-try-macro-legacy",
        "nodejs-commonjs-require",
        "ruby-uri-escape-removed",
        "php-legacy-mysql-ext",
    }.issubset(pids)


def test_p29_usm_and_p30_agent_on_go_and_rust(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("AMSTRALIFT_HMAC_SECRET", "expanded-eco-agent-secret")
    poly = tmp_path / "ten-eco"
    (poly / "rust_app").mkdir(parents=True)
    (poly / "rust_app" / "Cargo.toml").write_text(
        '[package]\nname = "rs"\nversion = "0.1.0"\nedition = "2021"\n[dependencies]\nserde = "1.0"\n',
        encoding="utf-8",
    )
    (poly / "rust_app" / "main.rs").write_text(
        '#[get("/health")]\npub fn health() {}\npub struct BillingService {}\n',
        encoding="utf-8",
    )
    (poly / "go_app").mkdir(parents=True)
    (poly / "go_app" / "go.mod").write_text("module example.com/gosvc\n\ngo 1.22\n", encoding="utf-8")
    (poly / "go_app" / "main.go").write_text(
        'package main\nfunc Ping() {}\n',
        encoding="utf-8",
    )
    (poly / "ruby_app").mkdir()
    (poly / "ruby_app" / "Gemfile").write_text('gem "sinatra", "~> 4.0"\n', encoding="utf-8")
    (poly / "ruby_app" / "app.rb").write_text("class OrderService\nend\nget '/ping'\n", encoding="utf-8")
    (poly / "php_app").mkdir()
    (poly / "php_app" / "composer.json").write_text(
        json.dumps({"require": {"laravel/framework": "^11.0"}}),
        encoding="utf-8",
    )
    (poly / "php_app" / "routes.php").write_text("<?php\nRoute::get('/php-ok', fn() => 'ok');\n", encoding="utf-8")
    (poly / "node_app").mkdir()
    (poly / "node_app" / "package.json").write_text(
        json.dumps({"name": "node-svc", "dependencies": {"express": "^4.18.0"}}),
        encoding="utf-8",
    )

    model = UniversalSemanticExtractor.extract(poly)
    assert {
        UniversalEcosystem.GO,
        UniversalEcosystem.RUST,
        UniversalEcosystem.RUBY,
        UniversalEcosystem.PHP,
        UniversalEcosystem.NODEJS,
    }.issubset(set(model.ecosystems_detected))
    assert any(e.canonical_id == "api:GET:/health" for e in model.elements)
    assert any(e.canonical_id == "api:GET:/ping" for e in model.elements)
    assert any(e.canonical_id == "api:GET:/php-ok" for e in model.elements)

    for sub in ("go_app", "rust_app"):
        repo = poly / sub
        subprocess.run(["git", "init"], cwd=repo, capture_output=True, check=True)
        subprocess.run(["git", "config", "user.name", "Test"], cwd=repo, capture_output=True, check=True)
        subprocess.run(["git", "config", "user.email", "t@e.com"], cwd=repo, capture_output=True, check=True)
        subprocess.run(["git", "add", "."], cwd=repo, capture_output=True, check=True)
        subprocess.run(["git", "commit", "-m", "init"], cwd=repo, capture_output=True, check=True)

    # Go plan contains only LOW-risk nodes -> completes autonomously with P24 provenance
    go_prov = tmp_path / "go-prov.json"
    go_rep = AutonomousModernizationAgent().run(
        poly / "go_app",
        AgentGoalSpec(ecosystem="go", dry_run=True, provenance_output_path=str(go_prov)),
    )
    assert go_rep.outcome == AgentRunOutcome.COMPLETED, go_rep.summary
    assert go_prov.is_file()

    # Rust plan contains MEDIUM-risk `rust:edition-upgrade` -> P23 governance halts cleanly for human approval
    rust_rep = AutonomousModernizationAgent().run(
        poly / "rust_app",
        AgentGoalSpec(ecosystem="rust", dry_run=True),
    )
    assert rust_rep.outcome == AgentRunOutcome.AWAITING_HUMAN_APPROVAL, rust_rep.summary
    assert rust_rep.approval_request_id
