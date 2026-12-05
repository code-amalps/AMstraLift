"""CLI integration tests for P24 Supply-Chain Attestation & Provenance (`amstralift provenance`).

Engineered by Amal P S for AMstraLift Generation 3 (Enterprise Scale).
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
from typer.testing import CliRunner

from amstralift.cli import app
from amstralift.provenance import generate_ed25519_keypair

runner = CliRunner()


def _init_git_repo(repo: Path) -> None:
    repo.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Test User"], cwd=repo, check=True, capture_output=True)
    subprocess.run(
        ["git", "config", "user.email", "test@example.com"], cwd=repo, check=True, capture_output=True
    )
    (repo / "requirements.txt").write_text("pydantic==2.13.5\n", encoding="utf-8")
    (repo / "service.py").write_text("def run():\n    return 1\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "initial"], cwd=repo, check=True, capture_output=True)


def test_cli_provenance_generate_and_verify_hmac(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    repo = tmp_path / "hmac-repo"
    _init_git_repo(repo)
    monkeypatch.setenv("AMSTRALIFT_HMAC_SECRET", "cli-test-hmac-secret-123")

    out_file = tmp_path / "out-provenance.json"
    gen_res = runner.invoke(
        app,
        [
            "provenance",
            "generate",
            "--repo",
            str(repo),
            "--out",
            str(out_file),
            "--signer",
            "hmac",
            "--timestamp",
            "2026-12-05T12:00:00+00:00",
        ],
    )
    assert gen_res.exit_code == 0, gen_res.output
    assert out_file.is_file()

    ver_res = runner.invoke(
        app,
        ["provenance", "verify", "--repo", str(repo), "--in", str(out_file), "--json"],
    )
    assert ver_res.exit_code == 0, ver_res.output
    payload = json.loads(ver_res.stdout)
    assert payload["valid"] is True
    assert payload["algorithm"] == "hmac-sha256"

    # Mutate file -> non-zero exit
    (repo / "service.py").write_text("def run():\n    return 999\n", encoding="utf-8")
    fail_res = runner.invoke(
        app,
        ["provenance", "verify", "--repo", str(repo), "--in", str(out_file)],
    )
    assert fail_res.exit_code != 0


def test_cli_provenance_generate_and_verify_ed25519(tmp_path: Path):
    repo = tmp_path / "ed-repo"
    _init_git_repo(repo)
    priv_pem, pub_pem = generate_ed25519_keypair()
    priv_file = tmp_path / "priv.pem"
    pub_file = tmp_path / "pub.pem"
    _, wrong_pub = generate_ed25519_keypair()
    wrong_file = tmp_path / "wrong.pem"
    priv_file.write_bytes(priv_pem)
    pub_file.write_bytes(pub_pem)
    wrong_file.write_bytes(wrong_pub)

    gen_res = runner.invoke(
        app,
        [
            "provenance",
            "generate",
            "--repo",
            str(repo),
            "--signer",
            "ed25519",
            "--key",
            str(priv_file),
        ],
    )
    assert gen_res.exit_code == 0, gen_res.output

    ver_res = runner.invoke(
        app,
        ["provenance", "verify", "--repo", str(repo), "--key", str(pub_file)],
    )
    assert ver_res.exit_code == 0, ver_res.output

    wrong_res = runner.invoke(
        app,
        ["provenance", "verify", "--repo", str(repo), "--key", str(wrong_file)],
    )
    assert wrong_res.exit_code != 0
