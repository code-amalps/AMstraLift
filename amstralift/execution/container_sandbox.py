"""Hardened Docker / Podman Container Sandbox Runner for Stage A Execution.

Provides rootless-friendly, least-privilege container isolation for executing
AMstraLift Stage A dependency upgrades, lockfile regeneration, and verification
gates without trusting untrusted repository build scripts on the host OS.

Engineered by Amal P S for AMstraLift Generation 3 (Enterprise Scale).
"""

from __future__ import annotations

import shutil
import subprocess
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Optional

from pydantic import BaseModel, Field

from amstralift.core.workspace import sanitize_environment


class SandboxIsolationMode(str, Enum):
    """Execution isolation policy for Stage A workloads."""

    HOST = "host"
    CONTAINER_IF_AVAILABLE = "container_if_available"
    CONTAINER_REQUIRED = "container_required"


class ContainerRuntime(str, Enum):
    """Supported OCI container CLI runtimes."""

    AUTO = "auto"
    DOCKER = "docker"
    PODMAN = "podman"


class ContainerSandboxUnavailableError(RuntimeError):
    """Raised when container isolation is required but no usable runtime is available."""


class ContainerSandboxConfig(BaseModel):
    """Hardened least-privilege container configuration for Stage A sandboxes."""

    runtime: ContainerRuntime = ContainerRuntime.AUTO
    image: str = "python:3.11-slim"
    network_mode: str = "none"
    memory_limit: str = "2g"
    cpu_limit: str = "2.0"
    pids_limit: int = Field(default=256, ge=16, le=4096)
    read_only_root: bool = True
    drop_capabilities: list[str] = Field(default_factory=lambda: ["ALL"])
    no_new_privileges: bool = True
    workdir: str = "/workspace"
    extra_env: dict[str, str] = Field(default_factory=dict)
    timeout_seconds: int = Field(default=600, ge=1)


class ContainerAvailability(BaseModel):
    """Probe result describing local OCI container runtime availability."""

    available: bool
    runtime: Optional[str] = None
    executable: Optional[str] = None
    version: Optional[str] = None
    reason: str = ""


class ContainerExecutionResult(BaseModel):
    """Structured result from executing a command inside a Stage A sandbox."""

    mode_used: SandboxIsolationMode
    runtime: Optional[str] = None
    command: list[str] = Field(default_factory=list)
    returncode: int
    stdout: str = ""
    stderr: str = ""
    timed_out: bool = False
    fallback_reason: Optional[str] = None


class ContainerSandboxRunner:
    """Executes Stage A commands inside a hardened Docker or Podman container."""

    @classmethod
    def detect_runtime(
        cls,
        preferred: ContainerRuntime = ContainerRuntime.AUTO,
        *,
        check_daemon: bool = True,
        which_fn: Callable[[str], Optional[str]] = shutil.which,
        run_fn: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    ) -> ContainerAvailability:
        """Probe whether docker or podman is installed and daemon-ready."""
        candidates = (
            ["docker", "podman"]
            if preferred == ContainerRuntime.AUTO
            else [preferred.value]
        )

        reasons: list[str] = []
        for candidate in candidates:
            exe = which_fn(candidate)
            if not exe:
                reasons.append(f"{candidate}: executable not found on PATH")
                continue

            ver_proc = run_fn(
                [exe, "--version"],
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
            if ver_proc.returncode != 0:
                reasons.append(
                    f"{candidate}: --version failed ({ver_proc.stderr.strip() or ver_proc.returncode})"
                )
                continue

            if check_daemon:
                info_proc = run_fn(
                    [exe, "info"],
                    capture_output=True,
                    text=True,
                    timeout=5,
                    check=False,
                )
                if info_proc.returncode != 0:
                    reasons.append(
                        f"{candidate}: daemon unavailable ({info_proc.stderr.strip() or 'info exited non-zero'})"
                    )
                    continue

            return ContainerAvailability(
                available=True,
                runtime=candidate,
                executable=exe,
                version=ver_proc.stdout.strip() or candidate,
                reason="ready",
            )

        return ContainerAvailability(
            available=False,
            reason="; ".join(reasons) if reasons else "No supported container runtime found.",
        )

    @classmethod
    def build_run_command(
        cls,
        workspace: Path | str,
        command: list[str],
        *,
        config: Optional[ContainerSandboxConfig] = None,
        executable: str = "docker",
    ) -> list[str]:
        """Construct deterministic hardened container CLI arguments."""
        if not command:
            raise ValueError("Container command must not be empty.")

        cfg = config or ContainerSandboxConfig()
        ws_path = Path(workspace).resolve()
        if not str(ws_path) or str(ws_path) in ("/", "\\"):
            raise ValueError("Refusing to mount filesystem root into container sandbox.")

        args: list[str] = [executable, "run", "--rm"]

        for cap in cfg.drop_capabilities:
            args.extend(["--cap-drop", cap])

        if cfg.no_new_privileges:
            args.extend(["--security-opt", "no-new-privileges:true"])

        args.extend(["--pids-limit", str(cfg.pids_limit)])
        args.extend(["--memory", cfg.memory_limit])
        args.extend(["--cpus", cfg.cpu_limit])
        args.extend(["--network", cfg.network_mode])

        if cfg.read_only_root:
            args.append("--read-only")
            args.extend(["--tmpfs", "/tmp:rw,nosuid,nodev,size=512m"])

        args.extend(["-w", cfg.workdir])
        args.extend(["-v", f"{ws_path}:{cfg.workdir}:rw"])

        # Forward only non-sensitive workspace baseline + explicitly requested env vars
        env_to_pass = {"HOME": "/tmp", "PYTHONDONTWRITEBYTECODE": "1"}
        env_to_pass.update(cfg.extra_env)
        for key in sorted(env_to_pass.keys()):
            args.extend(["-e", f"{key}={env_to_pass[key]}"])

        args.append(cfg.image)
        args.extend(command)
        return args

    @classmethod
    def build_stage_a_container_command(
        cls,
        workspace: Path | str,
        ecosystem: str,
        *,
        config: Optional[ContainerSandboxConfig] = None,
        executable: str = "docker",
    ) -> list[str]:
        """Build a hardened container invocation running AMstraLift Stage A on the mounted workspace."""
        inner_cmd = [
            "python",
            "-m",
            "amstralift.cli",
            "audit",
            "--directory",
            "/workspace",
            "--ecosystem",
            ecosystem,
        ]
        return cls.build_run_command(
            workspace=workspace,
            command=inner_cmd,
            config=config,
            executable=executable,
        )

    @classmethod
    def run_in_sandbox(
        cls,
        workspace: Path | str,
        command: list[str],
        *,
        mode: SandboxIsolationMode = SandboxIsolationMode.CONTAINER_IF_AVAILABLE,
        config: Optional[ContainerSandboxConfig] = None,
        which_fn: Callable[[str], Optional[str]] = shutil.which,
        run_fn: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    ) -> ContainerExecutionResult:
        """Execute a Stage A command in an isolated container or safe host fallback."""
        cfg = config or ContainerSandboxConfig()
        ws = Path(workspace).resolve()
        if not ws.is_dir():
            raise FileNotFoundError(f"Sandbox workspace directory does not exist: {ws}")

        availability: Optional[ContainerAvailability] = None
        if mode != SandboxIsolationMode.HOST:
            availability = cls.detect_runtime(
                cfg.runtime,
                check_daemon=True,
                which_fn=which_fn,
                run_fn=run_fn,
            )
            if not availability.available:
                if mode == SandboxIsolationMode.CONTAINER_REQUIRED:
                    raise ContainerSandboxUnavailableError(
                        f"Container sandbox required but unavailable: {availability.reason}"
                    )
                # Explicit safe fallback when container_if_available is selected
                return cls._execute_host(
                    ws,
                    command,
                    cfg.timeout_seconds,
                    cfg.extra_env,
                    run_fn=run_fn,
                    fallback_reason=availability.reason,
                )

            container_cmd = cls.build_run_command(
                ws,
                command,
                config=cfg,
                executable=availability.executable or "docker",
            )
            return cls._invoke(
                container_cmd,
                cwd=ws,
                env=sanitize_environment(),
                timeout_seconds=cfg.timeout_seconds,
                mode_used=mode,
                runtime=availability.runtime,
                run_fn=run_fn,
            )

        return cls._execute_host(
            ws,
            command,
            cfg.timeout_seconds,
            cfg.extra_env,
            run_fn=run_fn,
            fallback_reason=None,
        )

    @classmethod
    def _execute_host(
        cls,
        ws: Path,
        command: list[str],
        timeout_seconds: int,
        extra_env: dict[str, str],
        *,
        run_fn: Callable[..., subprocess.CompletedProcess[str]],
        fallback_reason: Optional[str],
    ) -> ContainerExecutionResult:
        env = sanitize_environment()
        env.update(extra_env)
        return cls._invoke(
            command,
            cwd=ws,
            env=env,
            timeout_seconds=timeout_seconds,
            mode_used=SandboxIsolationMode.HOST,
            runtime=None,
            fallback_reason=fallback_reason,
            run_fn=run_fn,
        )

    @classmethod
    def _invoke(
        cls,
        args: list[str],
        *,
        cwd: Path,
        env: dict[str, str],
        timeout_seconds: int,
        mode_used: SandboxIsolationMode,
        runtime: Optional[str],
        run_fn: Callable[..., subprocess.CompletedProcess[str]],
        fallback_reason: Optional[str] = None,
    ) -> ContainerExecutionResult:
        try:
            proc: Any = run_fn(
                args,
                cwd=cwd,
                env=env,
                capture_output=True,
                text=True,
                timeout=timeout_seconds,
                check=False,
            )
            return ContainerExecutionResult(
                mode_used=mode_used,
                runtime=runtime,
                command=args,
                returncode=int(proc.returncode),
                stdout=proc.stdout or "",
                stderr=proc.stderr or "",
                timed_out=False,
                fallback_reason=fallback_reason,
            )
        except subprocess.TimeoutExpired as exc:
            out = exc.stdout.decode(errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
            err = exc.stderr.decode(errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
            return ContainerExecutionResult(
                mode_used=mode_used,
                runtime=runtime,
                command=args,
                returncode=124,
                stdout=out,
                stderr=err or f"Timed out after {timeout_seconds}s",
                timed_out=True,
                fallback_reason=fallback_reason,
            )
