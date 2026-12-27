"""Rust ecosystem adapter (Cargo.toml, Cargo.lock, crates.io, cargo check/test).

Engineered by Amal P S for AMstraLift.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

from amstralift.adapters._common import (
    classify_package_tier,
    pick_latest_stable_version,
    resilient_get_json,
    run_gate_commands,
)
from amstralift.adapters.base import BaseAdapter
from amstralift.core.models import DependencyChange, GateSummary
from amstralift.core.workspace import sanitize_environment

try:
    import tomllib
except ImportError:  # pragma: no cover
    import tomli as tomllib  # type: ignore

CRATES_IO_API_BASE = "https://crates.io/api/v1/crates"

TIER_2_RUST_PATTERNS = (
    re.compile(r"^(tokio|actix-web|axum|rocket|serde|sqlx|diesel|reqwest|hyper|tonic)$", re.IGNORECASE),
)


def _extract_cargo_version(spec: Any) -> str | None:
    if isinstance(spec, str):
        return spec.strip()
    if isinstance(spec, dict):
        if spec.get("path") or spec.get("git"):
            return None
        ver = spec.get("version")
        return str(ver).strip() if ver else None
    return None


class RustAdapter(BaseAdapter):
    """Adapter for Rust Cargo repositories (`Cargo.toml` / `Cargo.lock`)."""

    def __init__(
        self,
        registry_url: str = CRATES_IO_API_BASE,
        timeout_seconds: float = 10.0,
        incremental: bool = False,
    ) -> None:
        self.registry_url = registry_url.rstrip("/")
        self.timeout_seconds = timeout_seconds
        self.incremental = incremental

    @property
    def name(self) -> str:
        return "rust"

    def detect(self, repo_path: Path) -> bool:
        return (repo_path / "Cargo.toml").is_file()

    def fetch_latest_version(self, crate_name: str, current_version: str | None = None) -> str | None:
        """Query crates.io API for newest non-yanked stable crate version."""
        data = resilient_get_json(
            f"{self.registry_url}/{crate_name}",
            timeout=self.timeout_seconds,
            headers={"User-Agent": "AMstraLift/0.4 (supply-chain-modernization)"},
        )
        if not isinstance(data, dict):
            return None
        versions = [
            str(v["num"])
            for v in data.get("versions", [])
            if isinstance(v, dict) and not v.get("yanked", False) and v.get("num")
        ]
        crate_meta = data.get("crate") or {}
        if crate_meta.get("max_stable_version"):
            versions.append(str(crate_meta["max_stable_version"]))

        clean_cur = current_version.lstrip("^~>=<") if current_version else None
        return pick_latest_stable_version(
            versions,
            current_version=clean_cur,
            incremental=self.incremental,
        )

    def discover_candidates(self, repo_path: Path) -> list[DependencyChange]:
        cargo_toml = repo_path / "Cargo.toml"
        if not cargo_toml.is_file():
            return []
        try:
            doc = tomllib.loads(cargo_toml.read_text(encoding="utf-8"))
        except Exception:
            return []

        candidates: list[DependencyChange] = []
        for section, change_type in (("dependencies", "direct"), ("dev-dependencies", "dev")):
            deps = doc.get(section, {})
            if not isinstance(deps, dict):
                continue
            for crate_name, spec in sorted(deps.items()):
                cur_spec = _extract_cargo_version(spec)
                if not cur_spec:
                    continue
                cur_clean = cur_spec.lstrip("^~>=<")
                latest = self.fetch_latest_version(crate_name, current_version=cur_clean)
                if latest and latest != cur_clean:
                    prefix = "^" if cur_spec.startswith("^") else ("~" if cur_spec.startswith("~") else "")
                    candidates.append(
                        DependencyChange(
                            package_name=crate_name,
                            from_version=cur_spec,
                            to_version=f"{prefix}{latest}",
                            change_type=change_type,  # type: ignore[arg-type]
                            tier=classify_package_tier(crate_name, TIER_2_RUST_PATTERNS),
                            rationale=f"Upgrade Rust crate {crate_name} to latest stable {latest}",
                        )
                    )
        return candidates

    def apply_upgrade(
        self,
        repo_path: Path,
        changes: list[DependencyChange],
        ignore_scripts: bool = True,
    ) -> None:
        cargo_toml = repo_path / "Cargo.toml"
        if not cargo_toml.is_file():
            return

        text = cargo_toml.read_text(encoding="utf-8")
        for ch in changes:
            # Handle both: crate = "1.0.0" and crate = { version = "1.0.0", ... }
            pat_simple = re.compile(
                rf'^(\s*{re.escape(ch.package_name)}\s*=\s*["\'])'
                rf'{re.escape(ch.from_version)}(["\'].*)$',
                re.MULTILINE,
            )
            new_text = pat_simple.sub(rf"\g<1>{ch.to_version}\g<2>", text, count=1)
            if new_text == text:
                pat_inline = re.compile(
                    rf'^(\s*{re.escape(ch.package_name)}\s*=\s*\{{[^}}]*\bversion\s*=\s*["\'])'
                    rf'{re.escape(ch.from_version)}(["\'].*)$',
                    re.MULTILINE,
                )
                new_text = pat_inline.sub(rf"\g<1>{ch.to_version}\g<2>", text, count=1)
            text = new_text

        cargo_toml.write_text(text, encoding="utf-8")

        if shutil.which("cargo"):
            try:
                subprocess.run(
                    ["cargo", "generate-lockfile"],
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

        DockerfileUpdater.update(repo_path, ecosystem="rust", target_version="1.82")

    def run_build_and_tests(
        self,
        repo_path: Path,
        timeout_seconds: float = 300.0,
        progress_callback: Callable[[str], None] | None = None,
    ) -> GateSummary:
        return run_gate_commands(
            repo_path,
            [
                ("build", ["cargo", "check", "--all-targets"], True),
                ("test", ["cargo", "test"], True),
                ("lint", ["cargo", "clippy", "--", "-D", "warnings"], False),
            ],
            env=sanitize_environment(),
            timeout_seconds=timeout_seconds,
            progress_callback=progress_callback,
        )

    def get_declared_dependencies(self, repo_path: Path) -> dict[str, str]:
        cargo_toml = repo_path / "Cargo.toml"
        if not cargo_toml.is_file():
            return {}
        try:
            doc = tomllib.loads(cargo_toml.read_text(encoding="utf-8"))
        except Exception:
            return {}
        out: dict[str, str] = {}
        for section in ("dependencies", "dev-dependencies"):
            deps = doc.get(section, {})
            if isinstance(deps, dict):
                for name, spec in deps.items():
                    ver = _extract_cargo_version(spec)
                    if ver:
                        out[name] = ver.lstrip("^~>=<")
        return out
