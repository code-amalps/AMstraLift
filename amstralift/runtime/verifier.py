"""Runtime Verification Engine & Synthetic Workload Runner (P26).

Proves behavioral equivalence under synthetic workloads (not just build success):
  Static Verification (Gates 1-6) -> Sandbox Deployment -> Synthetic Traffic ->
  Runtime Telemetry -> Behavior Comparison -> EQUIVALENT / DIVERGENT

Engineered by Amal P S for AMstraLift Generation 3 (Enterprise Scale).
"""

from __future__ import annotations

import json
import shlex
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Callable, Optional

import httpx
import yaml

from amstralift.core.crypto import compute_sha256
from amstralift.core.workspace import sanitize_environment
from amstralift.runtime.models import (
    BehaviorComparisonItem,
    EndpointTelemetry,
    ProbeComparisonStatus,
    ProbeRequest,
    RuntimeEquivalenceVerdict,
    RuntimeVerificationReport,
)
from amstralift.semantic.extractors.route_extractor import RouteExtractor


def _sanitize_json_value(value: Any, ignore_fields: set[str]) -> Any:
    """Recursively remove volatile fields (e.g. timestamps, trace IDs) before deterministic comparison."""
    if isinstance(value, dict):
        return {
            k: _sanitize_json_value(v, ignore_fields)
            for k, v in sorted(value.items())
            if k not in ignore_fields
        }
    if isinstance(value, list):
        return [_sanitize_json_value(item, ignore_fields) for item in value]
    return value


def _extract_payload_shape(value: Any, prefix: str = "") -> dict[str, str]:
    """Flatten JSON payload structure into path -> scalar/container type map."""
    shape: dict[str, str] = {}
    if isinstance(value, dict):
        if not value and prefix:
            shape[prefix] = "object"
        for k in sorted(value.keys()):
            sub_prefix = f"{prefix}.{k}" if prefix else str(k)
            shape.update(_extract_payload_shape(value[k], sub_prefix))
    elif isinstance(value, list):
        arr_key = f"{prefix}[]" if prefix else "[]"
        if not value:
            shape[arr_key] = "array(empty)"
        else:
            shape.update(_extract_payload_shape(value[0], arr_key))
    else:
        shape[prefix or "$"] = type(value).__name__
    return shape


def find_free_port() -> int:
    """Return an available ephemeral localhost TCP port."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


class SyntheticTrafficGenerator:
    """Builds synthetic probe suites from repository routes or explicit YAML/JSON definitions."""

    @classmethod
    def discover_probes(
        cls,
        repo_path: Path | str,
        *,
        include_methods: tuple[str, ...] = ("GET", "HEAD", "OPTIONS"),
    ) -> list[ProbeRequest]:
        """Discover observable HTTP endpoints using Gate 6 RouteExtractor and synthesize safe probes."""
        root = Path(repo_path).resolve()
        if not root.is_dir():
            return []

        routes = RouteExtractor().extract_from_directory(root)
        probes: list[ProbeRequest] = []
        seen: set[tuple[str, str]] = set()
        for r in routes:
            meth = r.method.upper()
            if meth not in include_methods:
                continue
            # Replace parameterized segments like {id} or :id with deterministic stub values
            clean_path = r.path if r.path.startswith("/") else f"/{r.path}"
            if (meth, clean_path) in seen:
                continue
            seen.add((meth, clean_path))
            probes.append(
                ProbeRequest(
                    name=f"{meth} {clean_path}",
                    method=meth,
                    path=clean_path,
                )
            )

        if not probes:
            probes.append(ProbeRequest(name="GET /health", method="GET", path="/health"))
        return probes

    @classmethod
    def load_probes(cls, probes_file: Path | str) -> list[ProbeRequest]:
        """Load synthetic traffic probes from YAML or JSON specification."""
        path = Path(probes_file).resolve()
        if not path.is_file():
            raise FileNotFoundError(f"Probes file not found: {path}")
        raw = path.read_text(encoding="utf-8")
        data = yaml.safe_load(raw)
        items = data.get("probes", data) if isinstance(data, dict) else data
        if not isinstance(items, list):
            raise ValueError("Probes file must contain a list of probes or a 'probes' mapping.")
        return [ProbeRequest.model_validate(item) for item in items]


class SubprocessSandboxDeployment:
    """Manages an isolated localhost sandbox service process for runtime behavioral probing."""

    def __init__(
        self,
        command: str | list[str],
        cwd: Path | str,
        *,
        port: Optional[int] = None,
        health_path: str = "/",
        startup_timeout_seconds: float = 15.0,
    ) -> None:
        self.command = command
        self.cwd = Path(cwd).resolve()
        self.port = port or find_free_port()
        self.health_path = health_path if health_path.startswith("/") else f"/{health_path}"
        self.startup_timeout_seconds = startup_timeout_seconds
        self.process: Optional[subprocess.Popen[str]] = None

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def _build_args(self) -> list[str]:
        if isinstance(self.command, list):
            return [a.replace("{port}", str(self.port)) for a in self.command]
        expanded = self.command.replace("{port}", str(self.port))
        parts = shlex.split(expanded, posix=(sys.platform != "win32"))
        if sys.platform == "win32":
            return [
                p[1:-1] if len(p) >= 2 and p[0] == p[-1] and p[0] in ('"', "'") else p
                for p in parts
            ]
        return parts

    def __enter__(self) -> "SubprocessSandboxDeployment":
        args = self._build_args()
        env = sanitize_environment()
        env["PORT"] = str(self.port)
        self.process = subprocess.Popen(
            args,
            cwd=self.cwd,
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
        )

        deadline = time.monotonic() + self.startup_timeout_seconds
        url = f"{self.base_url}{self.health_path}"
        last_err: Optional[str] = None
        with httpx.Client(
            trust_env=False,
            proxy=None,
            timeout=httpx.Timeout(5.0, connect=2.0),
        ) as hc:
            while time.monotonic() < deadline:
                if self.process.poll() is not None:
                    stderr = self.process.stderr.read() if self.process.stderr else ""
                    raise RuntimeError(
                        f"Sandbox service exited early (code {self.process.returncode}): {stderr.strip()}"
                    )
                try:
                    resp = hc.get(url)
                    if resp.status_code < 500:
                        return self
                except Exception as exc:
                    last_err = f"{type(exc).__name__}: {exc}"
                time.sleep(0.1)

        proc_stderr = ""
        try:
            if self.process and self.process.poll() is not None and self.process.stderr:
                proc_stderr = self.process.stderr.read().strip()
        except Exception:
            pass
        self.__exit__(None, None, None)
        raise TimeoutError(
            f"Sandbox service did not become ready at {url} within {self.startup_timeout_seconds}s "
            f"(last error: {last_err}" + (f"; stderr: {proc_stderr}" if proc_stderr else "") + ")"
        )

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        if self.process is not None:
            try:
                if self.process.poll() is None:
                    self.process.terminate()
                    try:
                        self.process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        self.process.kill()
            finally:
                self.process = None


class RuntimeVerifier:
    """Executes synthetic probes against pre- and post-modernization targets and proves equivalence."""

    @classmethod
    def _execute_probe(
        cls,
        client: httpx.Client,
        probe: ProbeRequest,
    ) -> EndpointTelemetry:
        start = time.perf_counter()
        try:
            kwargs: dict[str, Any] = {"headers": probe.headers}
            if probe.body is not None:
                if isinstance(probe.body, (dict, list)):
                    kwargs["json"] = probe.body
                else:
                    kwargs["content"] = str(probe.body)
            resp = client.request(probe.method.upper(), probe.path, **kwargs)
            elapsed_ms = round((time.perf_counter() - start) * 1000.0, 2)

            shape: dict[str, str] = {}
            ignore_set = set(probe.ignore_fields)
            try:
                parsed = resp.json()
                sanitized = _sanitize_json_value(parsed, ignore_set)
                shape = _extract_payload_shape(sanitized)
                canonical_body = json.dumps(sanitized, sort_keys=True, separators=(",", ":"))
                body_sha = compute_sha256(canonical_body)
                preview = canonical_body[:200]
            except Exception:
                text_body = resp.text
                body_sha = compute_sha256(text_body)
                preview = text_body[:200]

            return EndpointTelemetry(
                probe_name=probe.name,
                method=probe.method.upper(),
                path=probe.path,
                status_code=resp.status_code,
                latency_ms=elapsed_ms,
                body_sha256=body_sha,
                payload_shape=shape,
                body_preview=preview,
            )
        except Exception as exc:
            elapsed_ms = round((time.perf_counter() - start) * 1000.0, 2)
            return EndpointTelemetry(
                probe_name=probe.name,
                method=probe.method.upper(),
                path=probe.path,
                latency_ms=elapsed_ms,
                error=str(exc),
            )

    @classmethod
    def run_probes_against_client(
        cls,
        client: httpx.Client,
        probes: list[ProbeRequest],
    ) -> list[EndpointTelemetry]:
        """Run synthetic probes cleanly using a configured httpx.Client."""
        return [cls._execute_probe(client, p) for p in probes]

    @classmethod
    def compare_telemetry(
        cls,
        before_target: str,
        after_target: str,
        probes: list[ProbeRequest],
        before_telemetry: list[EndpointTelemetry],
        after_telemetry: list[EndpointTelemetry],
    ) -> RuntimeVerificationReport:
        """Compare telemetry emitted by before and after deployments for behavioral equivalence."""
        comparisons: list[BehaviorComparisonItem] = []
        eq_count = 0
        div_count = 0
        has_drift = False
        has_error = False

        for probe, b_tel, a_tel in zip(probes, before_telemetry, after_telemetry, strict=True):
            latency_delta = round(a_tel.latency_ms - b_tel.latency_ms, 2)

            if b_tel.error or a_tel.error:
                has_error = True
                div_count += 1
                comparisons.append(
                    BehaviorComparisonItem(
                        probe_name=probe.name,
                        method=probe.method.upper(),
                        path=probe.path,
                        status_match=False,
                        shape_match=False,
                        body_match=False,
                        before_status=b_tel.status_code,
                        after_status=a_tel.status_code,
                        before_latency_ms=b_tel.latency_ms,
                        after_latency_ms=a_tel.latency_ms,
                        latency_delta_ms=latency_delta,
                        verdict=ProbeComparisonStatus.ERROR,
                        details=f"before_err={b_tel.error}; after_err={a_tel.error}",
                    )
                )
                continue

            status_ok = b_tel.status_code == a_tel.status_code
            if probe.expected_status is not None and a_tel.status_code != probe.expected_status:
                status_ok = False
            shape_ok = b_tel.payload_shape == a_tel.payload_shape
            body_ok = b_tel.body_sha256 == a_tel.body_sha256

            if not status_ok:
                div_count += 1
                verdict = ProbeComparisonStatus.STATUS_MISMATCH
                details = f"HTTP status changed from {b_tel.status_code} to {a_tel.status_code}"
            elif not shape_ok:
                div_count += 1
                verdict = ProbeComparisonStatus.SCHEMA_MISMATCH
                details = "Response JSON payload shape diverged"
            elif probe.strict_body and not body_ok:
                div_count += 1
                verdict = ProbeComparisonStatus.BODY_MISMATCH
                details = (
                    f"Response body changed (before sha={b_tel.body_sha256[:12]}, "
                    f"after sha={a_tel.body_sha256[:12]})"
                )
            elif (
                probe.max_latency_regression_ms is not None
                and latency_delta > probe.max_latency_regression_ms
            ):
                has_drift = True
                eq_count += 1
                verdict = ProbeComparisonStatus.LATENCY_DRIFT
                details = (
                    f"Behavioral response equivalent, latency increased by {latency_delta:.1f}ms "
                    f"(limit {probe.max_latency_regression_ms:.1f}ms)"
                )
            else:
                eq_count += 1
                verdict = ProbeComparisonStatus.EQUIVALENT
                details = (
                    f"EQUIVALENT: HTTP {a_tel.status_code}, "
                    f"latency {b_tel.latency_ms:.1f}ms -> {a_tel.latency_ms:.1f}ms"
                )

            comparisons.append(
                BehaviorComparisonItem(
                    probe_name=probe.name,
                    method=probe.method.upper(),
                    path=probe.path,
                    status_match=status_ok,
                    shape_match=shape_ok,
                    body_match=body_ok,
                    before_status=b_tel.status_code,
                    after_status=a_tel.status_code,
                    before_latency_ms=b_tel.latency_ms,
                    after_latency_ms=a_tel.latency_ms,
                    latency_delta_ms=latency_delta,
                    verdict=verdict,
                    details=details,
                )
            )

        mean_b = (
            round(sum(t.latency_ms for t in before_telemetry) / len(before_telemetry), 2)
            if before_telemetry
            else 0.0
        )
        mean_a = (
            round(sum(t.latency_ms for t in after_telemetry) / len(after_telemetry), 2)
            if after_telemetry
            else 0.0
        )

        if div_count > 0:
            overall = (
                RuntimeEquivalenceVerdict.ERROR
                if has_error and div_count == sum(1 for c in comparisons if c.verdict == ProbeComparisonStatus.ERROR)
                else RuntimeEquivalenceVerdict.DIVERGENT
            )
            summary = f"Runtime verification {overall.value.upper()}: {div_count}/{len(probes)} probe(s) diverged."
        elif has_drift:
            overall = RuntimeEquivalenceVerdict.EQUIVALENT_WITH_DRIFT
            summary = f"Runtime verification EQUIVALENT_WITH_DRIFT across {len(probes)} probe(s)."
        else:
            overall = RuntimeEquivalenceVerdict.EQUIVALENT
            summary = f"Runtime verification EQUIVALENT: all {len(probes)} synthetic probe(s) matched."

        return RuntimeVerificationReport(
            verdict=overall,
            before_target=before_target,
            after_target=after_target,
            probes_executed=len(probes),
            equivalent_count=eq_count,
            divergent_count=div_count,
            mean_before_latency_ms=mean_b,
            mean_after_latency_ms=mean_a,
            before_telemetry=before_telemetry,
            after_telemetry=after_telemetry,
            comparisons=comparisons,
            summary=summary,
        )

    @classmethod
    def verify_urls(
        cls,
        before_url: str,
        after_url: str,
        probes: list[ProbeRequest],
        *,
        timeout_seconds: float = 10.0,
    ) -> RuntimeVerificationReport:
        """Execute synthetic probes against two live HTTP base URLs."""
        use_env_b = "127.0.0.1" not in before_url and "localhost" not in before_url
        use_env_a = "127.0.0.1" not in after_url and "localhost" not in after_url
        with (
            httpx.Client(
                base_url=before_url.rstrip("/"),
                timeout=timeout_seconds,
                trust_env=use_env_b,
                **({"proxy": None} if not use_env_b else {}),
            ) as b_client,
            httpx.Client(
                base_url=after_url.rstrip("/"),
                timeout=timeout_seconds,
                trust_env=use_env_a,
                **({"proxy": None} if not use_env_a else {}),
            ) as a_client,
        ):
            b_tel = cls.run_probes_against_client(b_client, probes)
            a_tel = cls.run_probes_against_client(a_client, probes)
        return cls.compare_telemetry(before_url, after_url, probes, b_tel, a_tel)

    @classmethod
    def verify_asgi_apps(
        cls,
        before_app: Any,
        after_app: Any,
        probes: list[ProbeRequest],
        *,
        before_label: str = "asgi://before",
        after_label: str = "asgi://after",
    ) -> RuntimeVerificationReport:
        """Execute synthetic probes directly against two Python ASGI apps (e.g. FastAPI)."""
        from fastapi.testclient import TestClient

        with (
            TestClient(before_app, base_url="http://before.local") as b_client,
            TestClient(after_app, base_url="http://after.local") as a_client,
        ):
            b_tel = cls.run_probes_against_client(b_client, probes)
            a_tel = cls.run_probes_against_client(a_client, probes)
        return cls.compare_telemetry(before_label, after_label, probes, b_tel, a_tel)

    @classmethod
    def verify_sandbox_commands(
        cls,
        before_cmd: str | list[str],
        before_cwd: Path | str,
        after_cmd: str | list[str],
        after_cwd: Path | str,
        probes: list[ProbeRequest],
        *,
        health_path: str = "/",
        startup_timeout_seconds: float = 15.0,
        request_timeout_seconds: float = 10.0,
        before_client_factory: Optional[Callable[[str], httpx.Client]] = None,
    ) -> RuntimeVerificationReport:
        """Launch pre- and post-upgrade sandbox processes on ephemeral ports, probe both, and clean up."""
        with (
            SubprocessSandboxDeployment(
                before_cmd,
                before_cwd,
                health_path=health_path,
                startup_timeout_seconds=startup_timeout_seconds,
            ) as b_env,
            SubprocessSandboxDeployment(
                after_cmd,
                after_cwd,
                health_path=health_path,
                startup_timeout_seconds=startup_timeout_seconds,
            ) as a_env,
        ):
            if before_client_factory is not None:
                with before_client_factory(b_env.base_url) as b_c, before_client_factory(a_env.base_url) as a_c:
                    b_tel = cls.run_probes_against_client(b_c, probes)
                    a_tel = cls.run_probes_against_client(a_c, probes)
                return cls.compare_telemetry(b_env.base_url, a_env.base_url, probes, b_tel, a_tel)
            return cls.verify_urls(
                b_env.base_url,
                a_env.base_url,
                probes,
                timeout_seconds=request_timeout_seconds,
            )
