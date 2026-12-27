"""Tests for P26 Runtime Verification & Behavioral Equivalence Engine.

Engineered by Amal P S for AMstraLift Generation 3 (Enterprise Scale).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from fastapi import FastAPI
from typer.testing import CliRunner

from amstralift.cli import app
from amstralift.runtime import (
    ProbeRequest,
    RuntimeEquivalenceVerdict,
    RuntimeVerifier,
    SyntheticTrafficGenerator,
)

runner = CliRunner()


def test_runtime_equivalence_via_asgi_apps():
    before_app = FastAPI()
    after_app = FastAPI()

    @before_app.post("/orders", status_code=201)
    def create_order_before(payload: dict):
        return {"id": "ord-1", "status": "created", "request_id": "req-before"}

    @after_app.post("/orders", status_code=201)
    async def create_order_after(payload: dict):
        # Internally modernized async handler returning identical business fields (different trace field ignored)
        return {"id": "ord-1", "status": "created", "request_id": "req-after"}

    probes = [
        ProbeRequest(
            name="POST /orders",
            method="POST",
            path="/orders",
            body={"item": "widget"},
            expected_status=201,
        )
    ]
    report = RuntimeVerifier.verify_asgi_apps(before_app, after_app, probes)
    assert report.verdict == RuntimeEquivalenceVerdict.EQUIVALENT
    assert report.equivalent_count == 1
    assert report.divergent_count == 0
    assert report.comparisons[0].status_match is True
    assert report.comparisons[0].body_match is True


def test_runtime_divergence_status_and_schema_mismatch():
    before_app = FastAPI()
    after_app = FastAPI()

    @before_app.get("/orders")
    def orders_before():
        return {"orders": [{"id": 1, "amount": 50}]}

    @after_app.get("/orders")
    def orders_after():
        # Breaking schema rename: orders -> items
        return {"items": [{"id": 1, "price": 50}]}

    probes = [ProbeRequest(name="GET /orders", method="GET", path="/orders")]
    report = RuntimeVerifier.verify_asgi_apps(before_app, after_app, probes)
    assert report.verdict == RuntimeEquivalenceVerdict.DIVERGENT
    assert report.divergent_count == 1
    assert report.comparisons[0].shape_match is False


def test_runtime_sandbox_subprocess_e2e_and_cli(tmp_path: Path):
    before_dir = tmp_path / "srv_before"
    after_dir = tmp_path / "srv_after"
    before_dir.mkdir()
    after_dir.mkdir()

    server_script = """
import json, os, socket, socketserver
port = int(os.environ["PORT"])

class Handler(socketserver.BaseRequestHandler):
    def handle(self):
        data = b""
        while b"\\r\\n\\r\\n" not in data:
            chunk = self.request.recv(4096)
            if not chunk:
                break
            data += chunk
        first_line = data.split(b"\\r\\n", 1)[0].decode("ascii", "replace")
        path = first_line.split(" ")[1] if len(first_line.split(" ")) > 1 else "/"
        if path == "/api/status":
            body = json.dumps({"ok": True, "version": "1"}).encode()
            resp = (
                b"HTTP/1.1 200 OK\\r\\n"
                b"Content-Type: application/json\\r\\n"
                + f"Content-Length: {len(body)}\\r\\n".encode()
                + b"Connection: close\\r\\n\\r\\n"
                + body
            )
        else:
            resp = b"HTTP/1.1 404 Not Found\\r\\nContent-Length: 0\\r\\nConnection: close\\r\\n\\r\\n"
        self.request.sendall(resp)

class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

Server(("127.0.0.1", port), Handler).serve_forever()
"""
    (before_dir / "srv.py").write_text(server_script, encoding="utf-8")
    (after_dir / "srv.py").write_text(server_script, encoding="utf-8")

    probes_file = tmp_path / "probes.yaml"
    probes_file.write_text(
        "probes:\n  - name: status\n    method: GET\n    path: /api/status\n",
        encoding="utf-8",
    )

    py_exe = f'"{sys.executable}"'
    res = runner.invoke(
        app,
        [
            "runtime",
            "verify",
            "--before-cmd",
            f"{py_exe} srv.py",
            "--after-cmd",
            f"{py_exe} srv.py",
            "--before-dir",
            str(before_dir),
            "--after-dir",
            str(after_dir),
            "--probes",
            str(probes_file),
            "--health-path",
            "/api/status",
            "--startup-timeout",
            "25",
            "--json",
        ],
    )
    assert res.exit_code == 0, res.output
    data = json.loads(res.stdout)
    assert data["verdict"] == "equivalent"
    assert data["equivalent_count"] == 1

    # Also test automatic probe discovery from routes
    (after_dir / "api.py").write_text(
        "@app.get('/api/health')\ndef health(): return {}\n",
        encoding="utf-8",
    )
    discovered = SyntheticTrafficGenerator.discover_probes(after_dir)
    assert any(p.path == "/api/health" for p in discovered)
