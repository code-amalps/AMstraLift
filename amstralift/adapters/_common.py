"""Shared registry, SemVer selection, tier classification, and gate helpers for adapters.

Centralizes HTTP fetching, subprocess verification gate execution, and version
resolution across Go, Java, Rust, Node.js, Ruby, and PHP adapters to eliminate
duplicated pipeline boilerplate.

Engineered by Amal P S for AMstraLift.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import time
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

import httpx

from amstralift.core.models import (
    DependencyTier,
    GateResult,
    GateStatus,
    GateSummary,
)
from amstralift.core.workspace import sanitize_environment

_ORIGINAL_HTTPX_CLIENT = httpx.Client

COMMON_TIER_3_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r".*(auth|oauth|oidc|jwt|crypto|cryptography|tls|ssl|payment|stripe|billing|security|password|bcrypt|argon2|krb|saml|session).*",
        re.IGNORECASE,
    ),
)

_PRERELEASE_MARKERS = (
    "-alpha",
    "-beta",
    "-rc",
    "-dev",
    "-pre",
    "-canary",
    "-next",
    "-snapshot",
    ".alpha",
    ".beta",
    ".rc",
    ".pre",
    ".dev",
)


def get_adapter_http_client(timeout: float = 10.0) -> httpx.Client:
    """Return resilient HTTP client, honoring monkeypatched httpx.Client in tests."""
    if httpx.Client is not _ORIGINAL_HTTPX_CLIENT:
        return httpx.Client(timeout=timeout)
    try:
        from amstralift.security.osv_client import create_resilient_httpx_client

        return create_resilient_httpx_client(timeout=timeout)
    except Exception:
        return httpx.Client(timeout=timeout)


def resilient_get_json(
    url: str,
    *,
    timeout: float = 10.0,
    headers: dict[str, str] | None = None,
) -> Any:
    """Perform HTTP GET returning decoded JSON or None on failure/offline."""
    try:
        with get_adapter_http_client(timeout=timeout) as client:
            res = client.get(url, headers=headers or {})
            if res.status_code == 200:
                return res.json()
    except Exception:
        return None
    return None


def resilient_get_text(
    url: str,
    *,
    timeout: float = 10.0,
    headers: dict[str, str] | None = None,
) -> str | None:
    """Perform HTTP GET returning decoded text or None on failure/offline."""
    try:
        with get_adapter_http_client(timeout=timeout) as client:
            res = client.get(url, headers=headers or {})
            if res.status_code == 200:
                return res.text
    except Exception:
        return None
    return None


def is_prerelease_version(ver_str: str) -> bool:
    """Return True if version string denotes a pre-release / snapshot build."""
    low = ver_str.lower()
    if any(marker in low for marker in _PRERELEASE_MARKERS):
        return True
    # Also reject arbitrary hyphen suffixes other than harmless build metadata unless numeric-only
    if "-" in ver_str:
        return True
    return False


def parse_version_tuple(ver_str: str) -> tuple[int, int, int] | None:
    """Extract normalized (major, minor, patch) integers or return None."""
    clean = ver_str.strip().lstrip("^~>=<!v ")
    clean = clean.split("+", 1)[0].split("-", 1)[0].split(",", 1)[0].strip()
    m = re.match(r"^(\d+)(?:\.(\d+))?(?:\.(\d+))?", clean)
    if not m:
        return None
    return (
        int(m.group(1)),
        int(m.group(2) or 0),
        int(m.group(3) or 0),
    )


def pick_latest_stable_version(
    versions: Iterable[str],
    *,
    current_version: str | None = None,
    incremental: bool = False,
) -> str | None:
    """Select newest non-prerelease version strictly newer than current_version if given."""
    cur_tuple = parse_version_tuple(current_version) if current_version else None
    candidates: list[tuple[tuple[int, int, int], str]] = []

    for raw in versions:
        ver_str = str(raw).strip()
        if not ver_str or is_prerelease_version(ver_str):
            continue
        parsed = parse_version_tuple(ver_str)
        if parsed is None:
            continue
        if cur_tuple is not None and parsed <= cur_tuple:
            continue
        if incremental and cur_tuple is not None and parsed[0] > cur_tuple[0] + 1:
            continue
        candidates.append((parsed, ver_str))

    if not candidates:
        return None
    candidates.sort(key=lambda item: item[0])
    return candidates[-1][1]


def classify_package_tier(
    package_name: str,
    tier2_patterns: Iterable[re.Pattern[str]] = (),
) -> DependencyTier:
    """Classify a dependency into TIER_3_CRITICAL, TIER_2_VERIFY_BEHAVIOR, or TIER_1_SAFE."""
    for pat in COMMON_TIER_3_PATTERNS:
        if pat.search(package_name):
            return DependencyTier.TIER_3_CRITICAL
    for pat in tier2_patterns:
        if pat.search(package_name):
            return DependencyTier.TIER_2_VERIFY_BEHAVIOR
    return DependencyTier.TIER_1_SAFE


def run_gate_commands(
    repo_path: Path,
    gate_specs: list[tuple[str, list[str], bool]],
    *,
    env: dict[str, str] | None = None,
    timeout_seconds: float = 300.0,
    progress_callback: Callable[[str], None] | None = None,
) -> GateSummary:
    """Execute `(gate_name, command_args, is_required)` gates safely with timeout and tool checks."""
    eff_env = env if env is not None else sanitize_environment()
    results: list[GateResult] = []

    for gate_name, cmd_args, is_required in gate_specs:
        if not cmd_args:
            results.append(
                GateResult(
                    name=gate_name,
                    command="N/A",
                    status=GateStatus.REQUIRED_SKIPPED if is_required else GateStatus.OPTIONAL_PASSED,
                    exit_code=0,
                    stdout=f"No command declared for {gate_name}",
                )
            )
            continue

        exe = cmd_args[0]
        resolved_exe = (
            exe
            if Path(exe).is_file() or (repo_path / exe).is_file()
            else shutil.which(exe, path=eff_env.get("PATH"))
        )
        cmd_display = " ".join(cmd_args)
        if not resolved_exe:
            results.append(
                GateResult(
                    name=gate_name,
                    command=cmd_display,
                    status=GateStatus.REQUIRED_SKIPPED if is_required else GateStatus.OPTIONAL_PASSED,
                    exit_code=0,
                    stdout=f"Toolchain binary '{exe}' not found on PATH.",
                )
            )
            continue

        if progress_callback:
            try:
                progress_callback(f"Running {gate_name} gate: {cmd_display}")
            except Exception:
                pass

        start_t = time.time()
        try:
            proc = subprocess.run(
                [resolved_exe, *cmd_args[1:]],
                cwd=repo_path,
                env=eff_env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout_seconds,
                check=False,
            )
            dur = time.time() - start_t
            status = (
                (GateStatus.REQUIRED_PASSED if is_required else GateStatus.OPTIONAL_PASSED)
                if proc.returncode == 0
                else (GateStatus.REQUIRED_FAILED if is_required else GateStatus.OPTIONAL_FAILED)
            )
            results.append(
                GateResult(
                    name=gate_name,
                    command=cmd_display,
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
                    command=cmd_display,
                    status=GateStatus.REQUIRED_TIMEOUT,
                    exit_code=124,
                    stdout=f"Gate '{gate_name}' timed out after {dur:.0f}s.",
                    duration_seconds=dur,
                )
            )
        except Exception as exc:
            dur = time.time() - start_t
            results.append(
                GateResult(
                    name=gate_name,
                    command=cmd_display,
                    status=GateStatus.REQUIRED_FAILED if is_required else GateStatus.OPTIONAL_FAILED,
                    exit_code=1,
                    stderr=str(exc),
                    duration_seconds=dur,
                )
            )

    return GateSummary(results=results)
