"""Generic Node.js / TypeScript / Vue / Express / NestJS ecosystem adapter.

Handles non-Angular, non-React Node.js projects via npm registry lookups,
package.json + package-lock.json updates, Dockerfile base alignment, and npm gates.

Engineered by Amal P S for AMstraLift.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import time
from collections.abc import Callable
from pathlib import Path

from amstralift.adapters._common import (
    classify_package_tier,
    pick_latest_stable_version,
    resilient_get_json,
)
from amstralift.adapters.base import BaseAdapter, get_node_execution_env
from amstralift.core.models import (
    DependencyChange,
    GateResult,
    GateStatus,
    GateSummary,
)

NPM_REGISTRY_BASE = "https://registry.npmjs.org"

TIER_2_NODE_PATTERNS = (
    re.compile(
        r"^(vue|nuxt|express|fastify|koa|@nestjs/.*|typescript|vite|vitest|jest|next|svelte|prisma)$",
        re.IGNORECASE,
    ),
    re.compile(r".*(router|orm|framework|graphql|server).*", re.IGNORECASE),
)


class NodejsAdapter(BaseAdapter):
    """Adapter for generic Node.js, TypeScript, Express, NestJS, and Vue repositories."""

    def __init__(
        self,
        registry_url: str = NPM_REGISTRY_BASE,
        timeout_seconds: float = 10.0,
        incremental: bool = False,
    ) -> None:
        self.registry_url = registry_url.rstrip("/")
        self.timeout_seconds = timeout_seconds
        self.incremental = incremental

    @property
    def name(self) -> str:
        return "nodejs"

    def detect(self, repo_path: Path) -> bool:
        """Detect generic Node.js / TS / Vue project (excluding Angular, React, and bare monorepo wrappers)."""
        pkg_file = repo_path / "package.json"
        if not pkg_file.is_file():
            return False
        try:
            data = json.loads(pkg_file.read_text(encoding="utf-8"))
            deps = {**data.get("dependencies", {}), **data.get("devDependencies", {})}
            if "@angular/core" in deps or "@angular/cli" in deps or (repo_path / "angular.json").is_file():
                return False
            if "react" in deps or "react-dom" in deps:
                return False
            if data.get("private") and "workspaces" in data and not deps:
                return False
            return bool(deps or data.get("scripts") or data.get("main") or data.get("type"))
        except Exception:
            return False

    def fetch_latest_version(self, package_name: str, current_version: str | None = None) -> str | None:
        """Query npm registry for newest stable non-prerelease version."""
        data = resilient_get_json(f"{self.registry_url}/{package_name}", timeout=self.timeout_seconds)
        if not isinstance(data, dict):
            return None
        versions = list((data.get("versions") or {}).keys())
        latest = (data.get("dist-tags") or {}).get("latest")
        if latest and latest not in versions:
            versions.append(str(latest))
        return pick_latest_stable_version(
            versions,
            current_version=current_version,
            incremental=self.incremental,
        )

    def discover_candidates(self, repo_path: Path) -> list[DependencyChange]:
        """Discover upgradable Node.js packages in dependencies and devDependencies."""
        pkg_file = repo_path / "package.json"
        if not pkg_file.is_file():
            return []
        data = json.loads(pkg_file.read_text(encoding="utf-8"))
        candidates: list[DependencyChange] = []

        for section, change_type in (("dependencies", "direct"), ("devDependencies", "dev")):
            for pkg, cur_ver in sorted((data.get(section) or {}).items()):
                cur_clean = str(cur_ver).lstrip("^~>=<")
                latest = self.fetch_latest_version(pkg, current_version=cur_clean)
                if latest and latest != cur_clean:
                    prefix = "^" if str(cur_ver).startswith("^") else ("~" if str(cur_ver).startswith("~") else "^")
                    candidates.append(
                        DependencyChange(
                            package_name=pkg,
                            from_version=str(cur_ver),
                            to_version=f"{prefix}{latest}",
                            change_type=change_type,  # type: ignore[arg-type]
                            tier=classify_package_tier(pkg, TIER_2_NODE_PATTERNS),
                            rationale=f"Upgrade Node.js package {pkg} to latest stable {latest}",
                        )
                    )
        return candidates

    def apply_upgrade(
        self,
        repo_path: Path,
        changes: list[DependencyChange],
        ignore_scripts: bool = True,
    ) -> None:
        """Update package.json manifests, lockfile, and Node.js Dockerfile tags."""
        pkg_file = repo_path / "package.json"
        data = json.loads(pkg_file.read_text(encoding="utf-8"))

        for change in changes:
            if change.change_type == "transitive":
                clean_target = (
                    change.to_version if change.to_version.startswith(("^", "~")) else f"^{change.to_version}"
                )
                data.setdefault("overrides", {})[change.package_name] = clean_target
            elif change.package_name in data.get("dependencies", {}):
                data["dependencies"][change.package_name] = change.to_version
            elif change.package_name in data.get("devDependencies", {}):
                data["devDependencies"][change.package_name] = change.to_version

        pkg_file.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")

        from amstralift.adapters.npm_lockfile import update_npm_lockfile

        gate_env = get_node_execution_env(repo_path)
        update_npm_lockfile(repo_path, changes, env=gate_env, ignore_scripts=ignore_scripts)

        from amstralift.adapters.docker_updater import DockerfileUpdater

        DockerfileUpdater.update(repo_path, ecosystem="nodejs", target_version="22")

    def run_build_and_tests(
        self,
        repo_path: Path,
        timeout_seconds: float = 300.0,
        progress_callback: Callable[[str], None] | None = None,
    ) -> GateSummary:
        """Run test, build, and lint/typecheck npm scripts safely in non-interactive CI mode."""
        pkg_file = repo_path / "package.json"
        if not pkg_file.is_file():
            return GateSummary(results=[])

        data = json.loads(pkg_file.read_text(encoding="utf-8"))
        scripts = data.get("scripts", {}) or {}
        gate_env = get_node_execution_env(repo_path)
        gate_env["CI"] = "true"
        has_npm = shutil.which("npm", path=gate_env.get("PATH")) is not None

        results: list[GateResult] = []
        for gate_name, is_req in (("test", True), ("build", True), ("lint", False)):
            script_cmd = scripts.get(gate_name)
            if not script_cmd:
                results.append(
                    GateResult(
                        name=gate_name,
                        command="N/A",
                        status=GateStatus.REQUIRED_SKIPPED if is_req else GateStatus.OPTIONAL_PASSED,
                        exit_code=0,
                        stdout=f"Script '{gate_name}' not defined in package.json",
                    )
                )
                continue
            if not has_npm:
                results.append(
                    GateResult(
                        name=gate_name,
                        command=f"npm run {gate_name}",
                        status=GateStatus.REQUIRED_SKIPPED if is_req else GateStatus.OPTIONAL_PASSED,
                        exit_code=0,
                        stdout="npm CLI not detected in host environment",
                    )
                )
                continue
            if progress_callback:
                progress_callback(f"Running npm {gate_name}...")
            start_t = time.time()
            try:
                proc = subprocess.run(
                    f"npm run {gate_name}",
                    shell=True,
                    cwd=repo_path,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=timeout_seconds,
                    env=gate_env,
                )
                dur = time.time() - start_t
                status = (
                    (GateStatus.REQUIRED_PASSED if is_req else GateStatus.OPTIONAL_PASSED)
                    if proc.returncode == 0
                    else (GateStatus.REQUIRED_FAILED if is_req else GateStatus.OPTIONAL_FAILED)
                )
                results.append(
                    GateResult(
                        name=gate_name,
                        command=f"npm run {gate_name}",
                        status=status,
                        exit_code=proc.returncode,
                        stdout=proc.stdout or "",
                        stderr=proc.stderr or "",
                        duration_seconds=dur,
                    )
                )
            except subprocess.TimeoutExpired:
                dur = time.time() - start_t
                results.append(
                    GateResult(
                        name=gate_name,
                        command=f"npm run {gate_name}",
                        status=GateStatus.REQUIRED_TIMEOUT,
                        exit_code=124,
                        stdout=f"Runner timed out after {dur:.0f}s.",
                        duration_seconds=dur,
                    )
                )

        return GateSummary(results=results)

    def get_declared_dependencies(self, repo_path: Path) -> dict[str, str]:
        pkg_file = repo_path / "package.json"
        if not pkg_file.is_file():
            return {}
        try:
            data = json.loads(pkg_file.read_text(encoding="utf-8"))
            return {**data.get("dependencies", {}), **data.get("devDependencies", {})}
        except Exception:
            return {}
