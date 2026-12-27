"""PHP ecosystem adapter (composer.json, composer.lock, Packagist, PHPUnit).

Engineered by Amal P S for AMstraLift.
"""

from __future__ import annotations

import json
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

PACKAGIST_API_BASE = "https://repo.packagist.org/p2"

TIER_2_PHP_PATTERNS = (
    re.compile(r"^(laravel/framework|symfony/.*|doctrine/.*|guzzlehttp/guzzle|slim/slim)$", re.IGNORECASE),
)


class PhpAdapter(BaseAdapter):
    """Adapter for PHP Composer repositories (`composer.json` / `composer.lock`)."""

    def __init__(
        self,
        registry_url: str = PACKAGIST_API_BASE,
        timeout_seconds: float = 10.0,
        incremental: bool = False,
    ) -> None:
        self.registry_url = registry_url.rstrip("/")
        self.timeout_seconds = timeout_seconds
        self.incremental = incremental

    @property
    def name(self) -> str:
        return "php"

    def detect(self, repo_path: Path) -> bool:
        return (repo_path / "composer.json").is_file()

    def fetch_latest_version(self, package_name: str, current_version: str | None = None) -> str | None:
        """Query Packagist v2 metadata for newest stable Composer package release."""
        if "/" not in package_name:
            return None
        data = resilient_get_json(f"{self.registry_url}/{package_name}.json", timeout=self.timeout_seconds)
        if not isinstance(data, dict):
            return None
        pkg_entries = (data.get("packages") or {}).get(package_name, [])
        versions = [
            str(entry["version"]).lstrip("v")
            for entry in pkg_entries
            if isinstance(entry, dict) and entry.get("version")
        ]
        clean_cur = current_version.lstrip("^~>=<v ") if current_version else None
        return pick_latest_stable_version(
            versions,
            current_version=clean_cur,
            incremental=self.incremental,
        )

    def discover_candidates(self, repo_path: Path) -> list[DependencyChange]:
        composer_file = repo_path / "composer.json"
        if not composer_file.is_file():
            return []
        try:
            data = json.loads(composer_file.read_text(encoding="utf-8"))
        except Exception:
            return []

        candidates: list[DependencyChange] = []
        for section, change_type in (("require", "direct"), ("require-dev", "dev")):
            deps = data.get(section, {})
            if not isinstance(deps, dict):
                continue
            for pkg, cur_spec in sorted(deps.items()):
                if pkg == "php" or pkg.startswith(("ext-", "lib-")) or "/" not in pkg:
                    continue
                cur_clean = str(cur_spec).lstrip("^~>=<v ")
                latest = self.fetch_latest_version(pkg, current_version=cur_clean)
                if latest and latest != cur_clean:
                    prefix = "^" if str(cur_spec).startswith("^") else ("~" if str(cur_spec).startswith("~") else "^")
                    candidates.append(
                        DependencyChange(
                            package_name=pkg,
                            from_version=str(cur_spec),
                            to_version=f"{prefix}{latest}",
                            change_type=change_type,  # type: ignore[arg-type]
                            tier=classify_package_tier(pkg, TIER_2_PHP_PATTERNS),
                            rationale=f"Upgrade Composer package {pkg} to latest stable {latest}",
                        )
                    )
        return candidates

    def apply_upgrade(
        self,
        repo_path: Path,
        changes: list[DependencyChange],
        ignore_scripts: bool = True,
    ) -> None:
        composer_file = repo_path / "composer.json"
        if not composer_file.is_file():
            return
        data = json.loads(composer_file.read_text(encoding="utf-8"))
        for ch in changes:
            if ch.package_name in data.get("require", {}):
                data["require"][ch.package_name] = ch.to_version
            elif ch.package_name in data.get("require-dev", {}):
                data["require-dev"][ch.package_name] = ch.to_version

        composer_file.write_text(json.dumps(data, indent=4) + "\n", encoding="utf-8")

        if shutil.which("composer"):
            cmd = ["composer", "update", "--no-interaction"]
            if ignore_scripts:
                cmd.append("--no-scripts")
            try:
                subprocess.run(
                    cmd,
                    cwd=repo_path,
                    env=sanitize_environment(),
                    capture_output=True,
                    text=True,
                    timeout=180,
                    check=False,
                )
            except Exception:
                pass

        from amstralift.adapters.docker_updater import DockerfileUpdater

        DockerfileUpdater.update(repo_path, ecosystem="php", target_version="8.3")

    def run_build_and_tests(
        self,
        repo_path: Path,
        timeout_seconds: float = 300.0,
        progress_callback: Callable[[str], None] | None = None,
    ) -> GateSummary:
        phpunit = repo_path / "vendor" / "bin" / "phpunit"
        has_test_script = False
        composer_file = repo_path / "composer.json"
        if composer_file.is_file():
            try:
                data = json.loads(composer_file.read_text(encoding="utf-8"))
                has_test_script = "test" in (data.get("scripts") or {})
            except Exception:
                pass

        test_cmd = (
            ["composer", "test"]
            if has_test_script
            else ([str(phpunit)] if phpunit.is_file() else ["vendor/bin/phpunit"])
        )
        return run_gate_commands(
            repo_path,
            [
                ("build", ["composer", "validate", "--no-check-publish"], True),
                ("test", test_cmd, True),
            ],
            env=sanitize_environment(),
            timeout_seconds=timeout_seconds,
            progress_callback=progress_callback,
        )

    def get_declared_dependencies(self, repo_path: Path) -> dict[str, str]:
        composer_file = repo_path / "composer.json"
        if not composer_file.is_file():
            return {}
        try:
            data = json.loads(composer_file.read_text(encoding="utf-8"))
        except Exception:
            return {}
        out: dict[str, str] = {}
        for section in ("require", "require-dev"):
            for pkg, ver in (data.get(section) or {}).items():
                if pkg != "php" and not pkg.startswith(("ext-", "lib-")):
                    out[pkg] = str(ver).lstrip("^~>=<v ")
        return out
