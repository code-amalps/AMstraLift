"""Tests for expanded 6-ecosystem support across Adapters, Security/OSV, Monorepo, Fleet, and Scaffold.

Covers Go, Java (Maven/Gradle), Rust (Cargo), Generic Node.js/TS/Vue, Ruby, and PHP.
Engineered by Amal P S for AMstraLift.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from amstralift.adapters import (
    GoAdapter,
    JavaAdapter,
    NodejsAdapter,
    PhpAdapter,
    RubyAdapter,
    RustAdapter,
)
from amstralift.core.models import DependencyTier
from amstralift.core.monorepo import MonorepoScanner
from amstralift.core.resolved_versions import capture_resolved_versions
from amstralift.core.scaffold import detect_repository_status, scaffold_starter_project
from amstralift.core.security import classify_migration_diff, validate_patch_security
from amstralift.multirepo import FleetScanner
from amstralift.security.dependency_graph import DependencyGraphAnalyzer
from amstralift.security.osv_client import ECOSYSTEM_MAP
from amstralift.service import UpgradeOrchestrator


def test_go_adapter_end_to_end(tmp_path: Path, monkeypatch):
    repo = tmp_path / "go-svc"
    repo.mkdir()
    (repo / "go.mod").write_text(
        "module example.com/ordersvc\n\ngo 1.22\n\n"
        "require (\n"
        "\tgithub.com/gin-gonic/gin v1.9.1\n"
        "\tgithub.com/golang-jwt/jwt/v5 v5.0.0\n"
        "\tgolang.org/x/text v0.14.0 // indirect\n"
        ")\n",
        encoding="utf-8",
    )
    (repo / "go.sum").write_text(
        "github.com/gin-gonic/gin v1.9.1 h1:abc=\n"
        "golang.org/x/text v0.14.0/go.mod h1:xyz=\n",
        encoding="utf-8",
    )
    (repo / "Dockerfile").write_text("FROM golang:1.21-alpine AS builder\n", encoding="utf-8")

    adapter = GoAdapter()
    assert adapter.detect(repo) is True

    def fake_get_text(url: str, **kwargs):
        if "gin-gonic/gin" in url:
            return "v1.9.1\nv1.10.0-rc1\nv1.10.0\n"
        if "golang-jwt" in url:
            return "v5.0.0\nv5.2.1\n"
        return None

    monkeypatch.setattr("amstralift.adapters.go.resilient_get_text", fake_get_text)
    monkeypatch.setattr("amstralift.adapters.go.shutil.which", lambda _: None)

    candidates = adapter.discover_candidates(repo)
    assert {c.package_name for c in candidates} == {
        "github.com/gin-gonic/gin",
        "github.com/golang-jwt/jwt/v5",
    }
    gin_ch = next(c for c in candidates if "gin" in c.package_name)
    jwt_ch = next(c for c in candidates if "jwt" in c.package_name)
    assert gin_ch.to_version == "v1.10.0"
    assert gin_ch.tier == DependencyTier.TIER_2_VERIFY_BEHAVIOR
    assert jwt_ch.tier == DependencyTier.TIER_3_CRITICAL

    adapter.apply_upgrade(repo, candidates)
    new_mod = (repo / "go.mod").read_text(encoding="utf-8")
    assert "github.com/gin-gonic/gin v1.10.0" in new_mod
    assert "github.com/golang-jwt/jwt/v5 v5.2.1" in new_mod
    assert "FROM golang:1.23-alpine" in (repo / "Dockerfile").read_text(encoding="utf-8")

    resolved = capture_resolved_versions(repo, "go")
    assert resolved["github.com/gin-gonic/gin"] == "1.9.1"

    deps = DependencyGraphAnalyzer.analyze(repo, "go")
    assert any(d.package_name == "github.com/gin-gonic/gin" and d.is_direct for d in deps)
    assert any(d.package_name == "golang.org/x/text" and not d.is_direct for d in deps)


def test_java_maven_and_gradle_adapter(tmp_path: Path, monkeypatch):
    repo = tmp_path / "java-svc"
    repo.mkdir()
    (repo / "pom.xml").write_text(
        '<project xmlns="http://maven.apache.org/POM/4.0.0">\n'
        "  <groupId>com.acme</groupId><artifactId>orders</artifactId><version>1.0.0</version>\n"
        "  <properties><java.version>17</java.version></properties>\n"
        "  <dependencies>\n"
        "    <dependency>\n"
        "      <groupId>org.springframework.boot</groupId>\n"
        "      <artifactId>spring-boot-starter-web</artifactId>\n"
        "      <version>3.2.0</version>\n"
        "    </dependency>\n"
        "  </dependencies>\n"
        "</project>\n",
        encoding="utf-8",
    )
    (repo / "Dockerfile").write_text("FROM eclipse-temurin:17-jre-jammy\n", encoding="utf-8")

    adapter = JavaAdapter()
    assert adapter.detect(repo) is True

    xml_meta = "<metadata><versioning><versions><version>3.2.0</version><version>3.3.5-M1</version><version>3.3.5</version></versions></versioning></metadata>"
    monkeypatch.setattr("amstralift.adapters.java.resilient_get_text", lambda *a, **k: xml_meta)

    candidates = adapter.discover_candidates(repo)
    assert len(candidates) == 1
    assert candidates[0].package_name == "org.springframework.boot:spring-boot-starter-web"
    assert candidates[0].to_version == "3.3.5"

    adapter.apply_upgrade(repo, candidates)
    assert "<version>3.3.5</version>" in (repo / "pom.xml").read_text(encoding="utf-8")
    assert "FROM eclipse-temurin:21-jre-jammy" in (repo / "Dockerfile").read_text(encoding="utf-8")

    deps = DependencyGraphAnalyzer.analyze(repo, "java")
    assert deps[0].package_name == "org.springframework.boot:spring-boot-starter-web"
    assert deps[0].version == "3.3.5"


def test_rust_adapter_and_lockfile(tmp_path: Path, monkeypatch):
    repo = tmp_path / "rust-svc"
    repo.mkdir()
    (repo / "Cargo.toml").write_text(
        '[package]\nname = "rust-api"\nversion = "0.1.0"\nedition = "2021"\n\n'
        '[dependencies]\nserde = "1.0.190"\ntokio = { version = "1.35.0", features = ["full"] }\n',
        encoding="utf-8",
    )
    (repo / "Cargo.lock").write_text(
        '[[package]]\nname = "serde"\nversion = "1.0.190"\n',
        encoding="utf-8",
    )
    (repo / "Dockerfile").write_text("FROM rust:1.78-slim\n", encoding="utf-8")

    adapter = RustAdapter()
    assert adapter.detect(repo) is True

    def fake_crates(url: str, **kwargs):
        if url.endswith("/serde"):
            return {"crate": {"max_stable_version": "1.0.215"}, "versions": [{"num": "1.0.215", "yanked": False}]}
        if url.endswith("/tokio"):
            return {"versions": [{"num": "1.42.0-beta.1", "yanked": False}, {"num": "1.42.0", "yanked": False}]}
        return None

    monkeypatch.setattr("amstralift.adapters.rust.resilient_get_json", fake_crates)
    monkeypatch.setattr("amstralift.adapters.rust.shutil.which", lambda _: None)

    cands = adapter.discover_candidates(repo)
    assert {c.package_name: c.to_version for c in cands} == {"serde": "1.0.215", "tokio": "1.42.0"}

    adapter.apply_upgrade(repo, cands)
    toml_txt = (repo / "Cargo.toml").read_text(encoding="utf-8")
    assert 'serde = "1.0.215"' in toml_txt
    assert 'version = "1.42.0"' in toml_txt
    assert "FROM rust:1.82-slim" in (repo / "Dockerfile").read_text(encoding="utf-8")
    assert capture_resolved_versions(repo, "rust")["serde"] == "1.0.190"


def test_nodejs_ruby_and_php_adapters(tmp_path: Path, monkeypatch):
    # 1. Generic Node.js (Express) — must not collide with Angular/React or bare workspaces
    node_dir = tmp_path / "node-api"
    node_dir.mkdir()
    (node_dir / "package.json").write_text(
        json.dumps({"name": "express-api", "dependencies": {"express": "^4.18.0"}}),
        encoding="utf-8",
    )
    ws_dir = tmp_path / "monorepo-wrapper"
    ws_dir.mkdir()
    (ws_dir / "package.json").write_text(
        json.dumps({"name": "root", "private": True, "workspaces": ["apps/*"]}),
        encoding="utf-8",
    )
    node_adapter = NodejsAdapter()
    assert node_adapter.detect(node_dir) is True
    assert node_adapter.detect(ws_dir) is False

    monkeypatch.setattr(
        "amstralift.adapters.nodejs.resilient_get_json",
        lambda *a, **k: {"dist-tags": {"latest": "4.21.2"}, "versions": {"4.18.0": {}, "4.21.2": {}}},
    )
    monkeypatch.setattr("amstralift.adapters.npm_lockfile.update_npm_lockfile", lambda *a, **k: None)
    node_cands = node_adapter.discover_candidates(node_dir)
    assert node_cands[0].package_name == "express"
    assert node_cands[0].to_version == "^4.21.2"
    node_adapter.apply_upgrade(node_dir, node_cands)
    assert json.loads((node_dir / "package.json").read_text())["dependencies"]["express"] == "^4.21.2"

    # 2. Ruby (Gemfile + Gemfile.lock)
    rb_dir = tmp_path / "ruby-app"
    rb_dir.mkdir()
    (rb_dir / "Gemfile").write_text('source "https://rubygems.org"\ngem "rails", "~> 7.1.0"\n', encoding="utf-8")
    (rb_dir / "Gemfile.lock").write_text("GEM\n  specs:\n    rails (7.1.3)\n", encoding="utf-8")
    rb_adapter = RubyAdapter()
    assert rb_adapter.detect(rb_dir) is True
    monkeypatch.setattr(
        "amstralift.adapters.ruby.resilient_get_json",
        lambda *a, **k: [{"number": "7.2.2", "prerelease": False}, {"number": "8.0.0.rc1", "prerelease": True}],
    )
    monkeypatch.setattr("amstralift.adapters.ruby.shutil.which", lambda _: None)
    rb_cands = rb_adapter.discover_candidates(rb_dir)
    assert rb_cands[0].package_name == "rails"
    assert rb_cands[0].to_version == "~> 7.2.2"
    rb_adapter.apply_upgrade(rb_dir, rb_cands)
    assert '~> 7.2.2' in (rb_dir / "Gemfile").read_text(encoding="utf-8")
    assert capture_resolved_versions(rb_dir, "ruby")["rails"] == "7.1.3"

    # 3. PHP (composer.json + composer.lock)
    php_dir = tmp_path / "php-app"
    php_dir.mkdir()
    (php_dir / "composer.json").write_text(
        json.dumps({"name": "acme/web", "require": {"php": "^8.2", "laravel/framework": "^11.0.0"}}),
        encoding="utf-8",
    )
    (php_dir / "composer.lock").write_text(
        json.dumps({"packages": [{"name": "laravel/framework", "version": "v11.1.0"}]}),
        encoding="utf-8",
    )
    php_adapter = PhpAdapter()
    assert php_adapter.detect(php_dir) is True
    monkeypatch.setattr(
        "amstralift.adapters.php.resilient_get_json",
        lambda *a, **k: {"packages": {"laravel/framework": [{"version": "v11.30.0"}]}},
    )
    monkeypatch.setattr("amstralift.adapters.php.shutil.which", lambda _: None)
    php_cands = php_adapter.discover_candidates(php_dir)
    assert php_cands[0].package_name == "laravel/framework"
    assert php_cands[0].to_version == "^11.30.0"
    php_adapter.apply_upgrade(php_dir, php_cands)
    assert json.loads((php_dir / "composer.json").read_text())["require"]["laravel/framework"] == "^11.30.0"
    assert capture_resolved_versions(php_dir, "php")["laravel/framework"] == "11.1.0"


def test_orchestrator_monorepo_fleet_security_osv_and_scaffold(tmp_path: Path):
    # OSV mappings cover all ecosystems
    assert ECOSYSTEM_MAP["go"] == "Go"
    assert ECOSYSTEM_MAP["java"] == "Maven"
    assert ECOSYSTEM_MAP["rust"] == "crates.io"
    assert ECOSYSTEM_MAP["nodejs"] == "npm"
    assert ECOSYSTEM_MAP["ruby"] == "RubyGems"
    assert ECOSYSTEM_MAP["php"] == "Packagist"

    # Security manifest-only vs app source checks cover new extensions
    m_diff = classify_migration_diff(["go.mod", "Cargo.toml", "pom.xml", "Gemfile", "composer.json"])
    assert m_diff.manifest_or_lockfile_only is True
    assert m_diff.risk_level == "LOW"
    src_diff = classify_migration_diff(["src/Main.java"])
    assert src_diff.application_source_modified is True
    validate_patch_security("diff --git a/Cargo.toml b/Cargo.toml\n--- a/Cargo.toml\n+++ b/Cargo.toml\n@@ -1 +1 @@\n")

    # Orchestrator resolves aliases cleanly
    orch = UpgradeOrchestrator()
    for key in ("go", "golang", "java", "maven", "rust", "cargo", "nodejs", "node", "vue", "ruby", "php"):
        assert orch.get_adapter(key) is not None

    # Scaffold + Monorepo + Fleet Scanner across all 6 new ecosystems
    mono = tmp_path / "polyglot-enterprise"
    mono.mkdir()
    scaffold_starter_project(mono / "svc-go", ecosystem="go")
    scaffold_starter_project(mono / "svc-java", ecosystem="java")
    scaffold_starter_project(mono / "svc-rust", ecosystem="rust")
    scaffold_starter_project(mono / "svc-node", ecosystem="nodejs")
    scaffold_starter_project(mono / "svc-ruby", ecosystem="ruby")
    scaffold_starter_project(mono / "svc-php", ecosystem="php")

    assert detect_repository_status(mono / "svc-go")["root_ecosystem"] == "go"
    assert detect_repository_status(mono / "svc-rust")["root_ecosystem"] == "rust"
    assert detect_repository_status(mono / "svc-php")["root_ecosystem"] == "php"

    topo = MonorepoScanner.discover(mono)
    assert set(topo.ecosystems) == {"go", "java", "nodejs", "php", "ruby", "rust"}

    # Fleet scanner discovers cross-repo Cargo dependency
    (mono / "svc-rust" / "Cargo.toml").write_text(
        '[package]\nname = "core-lib"\nversion = "0.1.0"\nedition = "2021"\n',
        encoding="utf-8",
    )
    consumer_rust = mono / "svc-rust-consumer"
    consumer_rust.mkdir()
    (consumer_rust / ".git").mkdir()
    (consumer_rust / "Cargo.toml").write_text(
        '[package]\nname = "api-bin"\nversion = "0.1.0"\nedition = "2021"\n\n[dependencies]\ncore-lib = "0.1.0"\n',
        encoding="utf-8",
    )
    fleet = FleetScanner.scan_directory(mono)
    assert any(
        d.provider_repo_id == "svc-rust" and d.consumer_repo_id == "svc-rust-consumer"
        for d in fleet.dependencies
    )

    # Gate checks skip gracefully if Go/Cargo aren't installed locally; verify execution doesn't crash
    res = orch.get_adapter("rust").run_build_and_tests(mono / "svc-rust")
    assert len(res.results) == 3
    subprocess.run(["git", "status"], cwd=mono / "svc-go", check=True, capture_output=True)
