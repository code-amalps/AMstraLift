"""Ruby ecosystem adapter (Gemfile, Gemfile.lock, rubygems.org, Bundler/RSpec).

Engineered by Amal P S for AMstraLift.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path

from amstralift.adapters._common import (
    classify_package_tier,
    pick_latest_stable_version,
    resilient_get_json,
    run_gate_commands,
)
from amstralift.adapters.base import BaseAdapter
from amstralift.core.models import DependencyChange, GateSummary
from amstralift.core.workspace import sanitize_environment

RUBYGEMS_API_BASE = "https://rubygems.org/api/v1"

TIER_2_RUBY_PATTERNS = (
    re.compile(r"^(rails|sinatra|hanami|activerecord|sidekiq|puma|rack|rspec-rails)$", re.IGNORECASE),
)

_GEM_LINE_RE = re.compile(
    r"""^\s*gem\s+["']([A-Za-z0-9.\-_]+)["']\s*(?:,\s*["']([^"']+)["'])?"""
)


def parse_gemfile_entries(gemfile_text: str) -> list[tuple[str, str]]:
    """Extract `(gem_name, version_constraint)` from Gemfile lines."""
    entries: list[tuple[str, str]] = []
    for raw_line in gemfile_text.splitlines():
        line = raw_line.split("#", 1)[0].strip()
        m = _GEM_LINE_RE.match(line)
        if m and m.group(2):
            entries.append((m.group(1), m.group(2).strip()))
    return entries


class RubyAdapter(BaseAdapter):
    """Adapter for Ruby repositories using Bundler (`Gemfile` / `Gemfile.lock`)."""

    def __init__(
        self,
        registry_url: str = RUBYGEMS_API_BASE,
        timeout_seconds: float = 10.0,
        incremental: bool = False,
    ) -> None:
        self.registry_url = registry_url.rstrip("/")
        self.timeout_seconds = timeout_seconds
        self.incremental = incremental

    @property
    def name(self) -> str:
        return "ruby"

    def detect(self, repo_path: Path) -> bool:
        return (repo_path / "Gemfile").is_file()

    def fetch_latest_version(self, gem_name: str, current_version: str | None = None) -> str | None:
        """Query rubygems.org API for newest non-prerelease gem version."""
        versions_json = resilient_get_json(
            f"{self.registry_url}/versions/{gem_name}.json",
            timeout=self.timeout_seconds,
        )
        versions: list[str] = []
        if isinstance(versions_json, list):
            for entry in versions_json:
                if isinstance(entry, dict) and not entry.get("prerelease", False) and entry.get("number"):
                    versions.append(str(entry["number"]))
        if not versions:
            gem_info = resilient_get_json(
                f"{self.registry_url}/gems/{gem_name}.json",
                timeout=self.timeout_seconds,
            )
            if isinstance(gem_info, dict) and gem_info.get("version"):
                versions.append(str(gem_info["version"]))

        clean_cur = current_version.lstrip("~>=< ") if current_version else None
        return pick_latest_stable_version(
            versions,
            current_version=clean_cur,
            incremental=self.incremental,
        )

    def discover_candidates(self, repo_path: Path) -> list[DependencyChange]:
        gemfile = repo_path / "Gemfile"
        if not gemfile.is_file():
            return []

        candidates: list[DependencyChange] = []
        for gem_name, spec in parse_gemfile_entries(gemfile.read_text(encoding="utf-8")):
            cur_clean = spec.lstrip("~>=< ")
            latest = self.fetch_latest_version(gem_name, current_version=cur_clean)
            if latest and latest != cur_clean:
                op = "~> " if spec.startswith("~>") else ("~> " if "~>" in spec else "")
                candidates.append(
                    DependencyChange(
                        package_name=gem_name,
                        from_version=spec,
                        to_version=f"{op}{latest}",
                        change_type="direct",
                        tier=classify_package_tier(gem_name, TIER_2_RUBY_PATTERNS),
                        rationale=f"Upgrade Ruby gem {gem_name} to latest stable {latest}",
                    )
                )
        return candidates

    def apply_upgrade(
        self,
        repo_path: Path,
        changes: list[DependencyChange],
        ignore_scripts: bool = True,
    ) -> None:
        gemfile = repo_path / "Gemfile"
        if not gemfile.is_file():
            return

        text = gemfile.read_text(encoding="utf-8")
        for ch in changes:
            pat = re.compile(
                rf"""^(\s*gem\s+["']{re.escape(ch.package_name)}["']\s*,\s*["'])"""
                rf"""{re.escape(ch.from_version)}(["'].*)$""",
                re.MULTILINE,
            )
            text = pat.sub(rf"\g<1>{ch.to_version}\g<2>", text, count=1)
        gemfile.write_text(text, encoding="utf-8")

        if shutil.which("bundle"):
            try:
                subprocess.run(
                    ["bundle", "lock"],
                    cwd=repo_path,
                    env=sanitize_environment(),
                    capture_output=True,
                    text=True,
                    timeout=120,
                    check=False,
                )
            except Exception:
                pass

        from amstralift.adapters.docker_updater import DockerfileUpdater

        DockerfileUpdater.update(repo_path, ecosystem="ruby", target_version="3.3")

    def run_build_and_tests(
        self,
        repo_path: Path,
        timeout_seconds: float = 300.0,
        progress_callback: Callable[[str], None] | None = None,
    ) -> GateSummary:
        test_cmd = (
            ["bundle", "exec", "rspec"]
            if (repo_path / "spec").is_dir()
            else ["bundle", "exec", "rake", "test"]
        )
        return run_gate_commands(
            repo_path,
            [
                ("build", ["bundle", "check"], True),
                ("test", test_cmd, True),
                ("lint", ["bundle", "exec", "rubocop"], False),
            ],
            env=sanitize_environment(),
            timeout_seconds=timeout_seconds,
            progress_callback=progress_callback,
        )

    def get_declared_dependencies(self, repo_path: Path) -> dict[str, str]:
        gemfile = repo_path / "Gemfile"
        if not gemfile.is_file():
            return {}
        return {
            name: ver.lstrip("~>=< ")
            for name, ver in parse_gemfile_entries(gemfile.read_text(encoding="utf-8"))
        }
