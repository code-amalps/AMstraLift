"""Unit tests for P24 Signed CycloneDX v1.5 and SPDX v2.3 SBOM export.

Engineered by Amal P S for AMstraLift Generation 3 (Enterprise Scale).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from amstralift.provenance import (
    ProvenanceGenerator,
    SBOMExporter,
    generate_ed25519_keypair,
)


def _create_sample_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "sbom-repo"
    repo.mkdir()
    (repo / "package.json").write_text(
        '{"name": "sbom-app", "dependencies": {"@angular/core": "^18.2.0"}}\n',
        encoding="utf-8",
    )
    (repo / "package-lock.json").write_text(
        json.dumps(
            {
                "name": "sbom-app",
                "lockfileVersion": 3,
                "packages": {
                    "node_modules/@angular/core": {"version": "18.2.0"},
                    "node_modules/rxjs": {"version": "7.8.1"},
                },
            }
        ),
        encoding="utf-8",
    )
    return repo


def test_cyclonedx_v15_schema_signing_and_determinism(tmp_path: Path):
    repo = _create_sample_repo(tmp_path)
    priv_pem, pub_pem = generate_ed25519_keypair()

    env = ProvenanceGenerator.generate(
        repo_path=repo,
        ecosystem="angular",
        algorithm="ed25519",
        key=priv_pem,
        timestamp="2026-12-05T15:00:00+00:00",
    )

    json_a = SBOMExporter.export_to_json(env, fmt="cyclonedx", algorithm="ed25519", key=priv_pem)
    json_b = SBOMExporter.export_to_json(env, fmt="cyclonedx", algorithm="ed25519", key=priv_pem)
    assert json_a == json_b

    doc = json.loads(json_a)
    assert doc["bomFormat"] == "CycloneDX"
    assert doc["specVersion"] == "1.5"
    assert doc["serialNumber"].startswith("urn:uuid:")
    assert doc["version"] == 1
    assert doc["metadata"]["timestamp"] == "2026-12-05T15:00:00+00:00"
    assert doc["metadata"]["tools"]["components"][0]["name"] == "amstralift"

    comp_names = [c["name"] for c in doc["components"]]
    assert comp_names == ["@angular/core", "rxjs"]
    assert doc["components"][0]["purl"] == "pkg:npm/%40angular/core@18.2.0"

    ext_refs = doc["externalReferences"]
    assert any(
        ref["type"] == "attestation" and ref["url"] == f"urn:sha256:{env.payload_sha256}"
        for ref in ext_refs
    )

    assert doc["signature"]["algorithm"] == "ed25519"
    assert SBOMExporter.verify_sbom(doc, key=pub_pem) is True

    # Tampering breaks SBOM signature
    doc["components"][0]["version"] = "99.0.0"
    assert SBOMExporter.verify_sbom(doc, key=pub_pem) is False


def test_spdx_v23_schema_signing_and_hmac_verification(tmp_path: Path):
    repo = _create_sample_repo(tmp_path)
    secret = b"sbom-hmac-secret-999"

    env = ProvenanceGenerator.generate(
        repo_path=repo,
        ecosystem="angular",
        algorithm="hmac",
        key=secret,
        timestamp="2026-12-05T15:00:00+00:00",
    )

    doc = SBOMExporter.export(env, fmt="spdx", algorithm="hmac", key=secret)
    assert doc["spdxVersion"] == "SPDX-2.3"
    assert doc["dataLicense"] == "CC0-1.0"
    assert doc["SPDXID"] == "SPDXRef-DOCUMENT"
    assert doc["documentNamespace"].startswith("https://amstralift.dev/spdx/")
    assert doc["creationInfo"]["created"] == "2026-12-05T15:00:00+00:00"
    assert doc["attestation"]["provenancePayloadSha256"] == env.payload_sha256

    pkg_names = [p["name"] for p in doc["packages"]]
    assert "sbom-repo" in pkg_names
    assert "@angular/core" in pkg_names
    assert "rxjs" in pkg_names
    assert len(doc["relationships"]) >= 3

    assert doc["signature"]["algorithm"] == "hmac-sha256"
    assert SBOMExporter.verify_sbom(doc, key=secret) is True
    assert SBOMExporter.verify_sbom(doc, key=b"wrong-secret") is False


def test_sbom_unsupported_format_raises(tmp_path: Path):
    repo = _create_sample_repo(tmp_path)
    env = ProvenanceGenerator.generate(
        repo_path=repo,
        ecosystem="angular",
        algorithm="hmac",
        key=b"secret",
        timestamp="2026-12-05T15:00:00+00:00",
    )
    with pytest.raises(ValueError, match="Unsupported SBOM format"):
        SBOMExporter.export(env, fmt="invalid-format", key=b"secret")  # type: ignore[arg-type]
