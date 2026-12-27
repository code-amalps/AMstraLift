"""Tests for Hardened Docker / Podman Stage A Container Sandbox Runner.

Engineered by Amal P S for AMstraLift Generation 3 (Enterprise Scale).
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from amstralift.execution import (
    ContainerRuntime,
    ContainerSandboxConfig,
    ContainerSandboxRunner,
    ContainerSandboxUnavailableError,
    SandboxIsolationMode,
)


def _ok_proc(cmd, **kwargs):
    return subprocess.CompletedProcess(args=cmd, returncode=0, stdout="Docker version 27.0.0\n", stderr="")


def test_build_hardened_container_command(tmp_path: Path):
    ws = tmp_path / "repo"
    ws.mkdir()

    cfg = ContainerSandboxConfig(
        image="node:22-alpine",
        network_mode="none",
        memory_limit="1g",
        cpu_limit="1.5",
        pids_limit=128,
        extra_env={"CI": "true"},
    )
    cmd = ContainerSandboxRunner.build_run_command(
        ws,
        ["npm", "test"],
        config=cfg,
        executable="docker",
    )

    assert cmd[:3] == ["docker", "run", "--rm"]
    assert "--cap-drop" in cmd and "ALL" in cmd
    assert "--security-opt" in cmd and "no-new-privileges:true" in cmd
    assert "--network" in cmd and "none" in cmd
    assert "--read-only" in cmd
    assert "--pids-limit" in cmd and "128" in cmd
    assert "--memory" in cmd and "1g" in cmd
    assert f"{ws.resolve()}:/workspace:rw" in cmd
    assert "--privileged" not in cmd
    assert cmd[-3:] == ["node:22-alpine", "npm", "test"]


def test_container_required_fails_when_runtime_missing(tmp_path: Path):
    ws = tmp_path / "repo"
    ws.mkdir()

    with pytest.raises(ContainerSandboxUnavailableError, match="unavailable"):
        ContainerSandboxRunner.run_in_sandbox(
            ws,
            ["echo", "hi"],
            mode=SandboxIsolationMode.CONTAINER_REQUIRED,
            which_fn=lambda _: None,
        )


def test_container_if_available_falls_back_to_host_and_runs_python(tmp_path: Path):
    ws = tmp_path / "repo"
    ws.mkdir()

    res = ContainerSandboxRunner.run_in_sandbox(
        ws,
        [sys.executable, "-c", "print('sandbox-ok')"],
        mode=SandboxIsolationMode.CONTAINER_IF_AVAILABLE,
        which_fn=lambda _: None,
    )
    assert res.mode_used == SandboxIsolationMode.HOST
    assert res.returncode == 0
    assert "sandbox-ok" in res.stdout
    assert res.fallback_reason


def test_container_execution_uses_mocked_podman(tmp_path: Path):
    ws = tmp_path / "repo"
    ws.mkdir()

    captured_calls: list[list[str]] = []

    def fake_run(cmd, **kwargs):
        captured_calls.append(list(cmd))
        return subprocess.CompletedProcess(args=cmd, returncode=0, stdout="podman run ok", stderr="")

    res = ContainerSandboxRunner.run_in_sandbox(
        ws,
        ["pytest", "-q"],
        mode=SandboxIsolationMode.CONTAINER_REQUIRED,
        config=ContainerSandboxConfig(runtime=ContainerRuntime.PODMAN),
        which_fn=lambda name: f"/usr/bin/{name}" if name == "podman" else None,
        run_fn=fake_run,
    )
    assert res.mode_used == SandboxIsolationMode.CONTAINER_REQUIRED
    assert res.runtime == "podman"
    assert res.returncode == 0
    assert res.stdout == "podman run ok"
    # Verify version, info, and run calls
    assert len(captured_calls) == 3
    assert captured_calls[2][0] == "/usr/bin/podman"
    assert "run" in captured_calls[2]
