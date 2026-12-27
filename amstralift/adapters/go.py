"""Go ecosystem adapter (go.mod, go.sum, proxy.golang.org, go build/test/vet).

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
    resilient_get_text,
    run_gate_commands,
)
from amstralift.adapters.base import BaseAdapter
from amstralift.core.models import DependencyChange, GateSummary
from amstralift.core.workspace import sanitize_environment

GO_PROXY_BASE = "https://proxy.golang.org"

TIER_2_GO_PATTERNS = (
    re.compile(
        r"^(github\.com/gin-gonic/gin|github\.com/labstack/echo.*|github\.com/go-chi/chi.*|"
        r"github\.com/gofiber/fiber.*|google\.golang\.org/grpc|gorm\.io/gorm|go\.uber\.org/zap)$",
        re.IGNORECASE,
    ),
)

_REQUIRE_LINE_RE = re.compile(r"^\s*(?:require\s+)?([a-zA-Z0-9.\-_/~]+)\s+(v[^\s/]+)(.*)$")


def _escape_go_module_path(module_path: str) -> str:
    """Encode uppercase ASCII characters as `!lower` per Go module proxy spec."""
    return "".join(f"!{ch.lower()}" if "A" <= ch <= "Z" else ch for ch in module_path)


def parse_go_mod_requires(go_mod_text: str) -> list[tuple[str, str, bool]]:
    """Return list of `(module_path, version, is_indirect)` from go.mod content."""
    entries: list[tuple[str, str, bool]] = []
    in_block = False
    for raw_line in go_mod_text.splitlines():
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("//"):
            continue
        if stripped.startswith("require ("):
            in_block = True
            continue
        if in_block and stripped == ")":
            in_block = False
            continue
        if stripped.startswith("require ") or in_block:
            line_for_match = stripped[len("require ") :].strip() if stripped.startswith("require ") else stripped
            m = _REQUIRE_LINE_RE.match(line_for_match)
            if m:
                mod, ver, tail = m.group(1), m.group(2), m.group(3)
                is_indirect = "// indirect" in tail
                entries.append((mod, ver, is_indirect))
    return entries


class GoAdapter(BaseAdapter):
    """Adapter for Go repositories using Go modules (`go.mod` / `go.sum`)."""

    def __init__(
        self,
        proxy_url: str = GO_PROXY_BASE,
        timeout_seconds: float = 10.0,
        incremental: bool = False,
    ) -> None:
        self.proxy_url = proxy_url.rstrip("/")
        self.timeout_seconds = timeout_seconds
        self.incremental = incremental

    @property
    def name(self) -> str:
        return "go"

    def detect(self, repo_path: Path) -> bool:
        return (repo_path / "go.mod").is_file()

    def fetch_latest_version(self, module_path: str, current_version: str | None = None) -> str | None:
        """Query proxy.golang.org for latest stable release of a Go module."""
        escaped = _escape_go_module_path(module_path)
        list_text = resilient_get_text(f"{self.proxy_url}/{escaped}/@v/list", timeout=self.timeout_seconds)
        versions: list[str] = list_text.splitlines() if list_text else []
        if not versions:
            latest_json = resilient_get_json(f"{self.proxy_url}/{escaped}/@latest", timeout=self.timeout_seconds)
            if isinstance(latest_json, dict) and latest_json.get("Version"):
                versions.append(str(latest_json["Version"]))

        # Strip/restore `v` prefix consistently
        stripped_cur = current_version.lstrip("v") if current_version else None
        clean_versions = [v.strip().lstrip("v") for v in versions if v.strip()]
        picked = pick_latest_stable_version(
            clean_versions,
            current_version=stripped_cur,
            incremental=self.incremental,
        )
        return f"v{picked}" if picked else None

    def discover_candidates(self, repo_path: Path) -> list[DependencyChange]:
        go_mod = repo_path / "go.mod"
        if not go_mod.is_file():
            return []

        candidates: list[DependencyChange] = []
        for mod, cur_ver, is_indirect in parse_go_mod_requires(go_mod.read_text(encoding="utf-8")):
            if is_indirect:
                continue
            latest = self.fetch_latest_version(mod, current_version=cur_ver)
            if latest and latest != cur_ver:
                candidates.append(
                    DependencyChange(
                        package_name=mod,
                        from_version=cur_ver,
                        to_version=latest,
                        change_type="direct",
                        tier=classify_package_tier(mod, TIER_2_GO_PATTERNS),
                        rationale=f"Upgrade Go module {mod} to latest stable {latest}",
                    )
                )
        return candidates

    def apply_upgrade(
        self,
        repo_path: Path,
        changes: list[DependencyChange],
        ignore_scripts: bool = True,
    ) -> None:
        go_mod = repo_path / "go.mod"
        if not go_mod.is_file():
            return

        change_map = {c.package_name: c for c in changes}
        updated_lines: list[str] = []
        for line in go_mod.read_text(encoding="utf-8").splitlines(keepends=True):
            replaced = False
            for mod, ch in change_map.items():
                pat = re.compile(rf"^(\s*(?:require\s+)?{re.escape(mod)}\s+){re.escape(ch.from_version)}(\b.*)$")
                m = pat.match(line.rstrip("\r\n"))
                if m:
                    eol = "\r\n" if line.endswith("\r\n") else ("\n" if line.endswith("\n") else "")
                    target_v = ch.to_version if ch.to_version.startswith("v") else f"v{ch.to_version}"
                    updated_lines.append(f"{m.group(1)}{target_v}{m.group(2)}{eol}")
                    replaced = True
                    break
            if not replaced:
                updated_lines.append(line)

        go_mod.write_text("".join(updated_lines), encoding="utf-8")

        if shutil.which("go"):
            try:
                subprocess.run(
                    ["go", "mod", "tidy"],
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

        DockerfileUpdater.update(repo_path, ecosystem="go", target_version="1.23")

    def run_build_and_tests(
        self,
        repo_path: Path,
        timeout_seconds: float = 300.0,
        progress_callback: Callable[[str], None] | None = None,
    ) -> GateSummary:
        return run_gate_commands(
            repo_path,
            [
                ("build", ["go", "build", "./..."], True),
                ("test", ["go", "test", "./..."], True),
                ("vet", ["go", "vet", "./..."], False),
            ],
            env=sanitize_environment(),
            timeout_seconds=timeout_seconds,
            progress_callback=progress_callback,
        )

    def get_declared_dependencies(self, repo_path: Path) -> dict[str, str]:
        go_mod = repo_path / "go.mod"
        if not go_mod.is_file():
            return {}
        return {
            mod: ver.lstrip("v")
            for mod, ver, _ in parse_go_mod_requires(go_mod.read_text(encoding="utf-8"))
        }
