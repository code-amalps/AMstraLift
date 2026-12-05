"""Unit tests for P24 provenance data models, canonical envelopes, and signers.

Engineered by Amal P S for AMstraLift Generation 3 (Enterprise Scale).
"""

from __future__ import annotations

import builtins
import json
from pathlib import Path

import pytest

from amstralift.core.crypto import compute_sha256
from amstralift.provenance.models import (
    IN_TOTO_STATEMENT_V1,
    SLSA_PROVENANCE_V1,
    AuthorizingRuleRef,
    BuildDefinition,
    BuilderInfo,
    BuildMetadata,
    FileLineageRecord,
    GateProofReceipt,
    InTotoStatement,
    PolicySummary,
    ProvenanceEnvelope,
    ResourceDescriptor,
    RunDetails,
    SlsaProvenancePredicate,
)
from amstralift.provenance.signers import (
    ED25519_ALGORITHM_ID,
    HMAC_ALGORITHM_ID,
    Ed25519Signer,
    Ed25519Verifier,
    HmacSha256Signer,
    HmacSha256Verifier,
    MissingCryptoDependencyError,
    ProvenanceSigningError,
    ProvenanceVerificationError,
    canonical_statement_bytes,
    create_signer,
    create_verifier,
    generate_ed25519_keypair,
)


def _sample_statement(timestamp: str = "2026-12-05T12:00:00+00:00") -> InTotoStatement:
    return InTotoStatement(
        subject=[
            ResourceDescriptor(
                name="src/app/app.component.ts",
                uri="file://src/app/app.component.ts",
                digest={"sha256": "a" * 64},
            )
        ],
        predicate=SlsaProvenancePredicate(
            buildDefinition=BuildDefinition(
                externalParameters={"ecosystem": "angular", "target": "18"},
                internalParameters={"tool_version": "0.3.0"},
                resolvedDependencies=[
                    ResourceDescriptor(
                        name="@angular/core",
                        uri="pkg:npm/%40angular/core@18.2.0",
                        digest={"version": "18.2.0"},
                    )
                ],
            ),
            runDetails=RunDetails(
                builder=BuilderInfo(
                    id="https://amstralift.dev/engine/v0.3.0",
                    version={"amstralift": "0.3.0"},
                ),
                metadata=BuildMetadata(
                    invocationId="inv-abc123",
                    startedOn=timestamp,
                    finishedOn=timestamp,
                ),
            ),
            repository_name="demo-angular-app",
            ecosystem="angular",
            source_commit_sha="1" * 40,
            head_commit_sha="2" * 40,
            tool_version="0.3.0",
            policy=PolicySummary(policy_name="corp-policy", policy_sha256="c" * 64, verdict="allow"),
            resolved_versions={"@angular/core": "18.2.0", "rxjs": "7.8.1"},
            gate_receipts=[
                GateProofReceipt(gate_number=1, gate_name="clean_install", status="passed"),
                GateProofReceipt(gate_number=2, gate_name="build", status="passed"),
            ],
            lineage=[
                FileLineageRecord(
                    file_path="src/app/app.component.ts",
                    change_type="modified",
                    input_sha256="0" * 64,
                    output_sha256="a" * 64,
                    authorizing_rules=[
                        AuthorizingRuleRef(rule_id="angular:standalone", adapter="angular")
                    ],
                    policy_decision="allow",
                    gate_proof_refs=["gate-1:clean_install:passed", "gate-2:build:passed"],
                )
            ],
        ),
    )


def test_hmac_sign_and_verify_roundtrip(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("AMSTRALIFT_HMAC_SECRET", "enterprise-provenance-secret-key")
    stmt = _sample_statement()
    payload = canonical_statement_bytes(stmt)

    signer = create_signer()  # defaults to hmac-sha256
    assert signer.algorithm == HMAC_ALGORITHM_ID
    sig = signer.sign(payload)

    envelope = ProvenanceEnvelope(
        statement=stmt,
        payload_sha256=compute_sha256(payload),
        signature=sig,
    )
    parsed = ProvenanceEnvelope.from_json(envelope.to_canonical_json())
    assert parsed.statement.statement_type == IN_TOTO_STATEMENT_V1
    assert parsed.statement.predicate_type == SLSA_PROVENANCE_V1

    verifier = create_verifier(parsed.signature.algorithm)
    assert verifier.verify(canonical_statement_bytes(parsed.statement), parsed.signature) is True


def test_ed25519_sign_and_verify_roundtrip_file_and_env(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    priv_pem, pub_pem = generate_ed25519_keypair()
    priv_file = tmp_path / "ed25519_priv.pem"
    pub_file = tmp_path / "ed25519_pub.pem"
    priv_file.write_bytes(priv_pem)
    pub_file.write_bytes(pub_pem)

    stmt = _sample_statement()
    payload = canonical_statement_bytes(stmt)

    signer = Ed25519Signer(private_key=priv_file)
    sig = signer.sign(payload)
    assert sig.algorithm == ED25519_ALGORITHM_ID

    verifier = Ed25519Verifier(public_key=pub_file)
    assert verifier.verify(payload, sig) is True

    # Load from environment variables as well
    monkeypatch.setenv("AMSTRALIFT_ED25519_PRIVATE_KEY", priv_pem.decode("utf-8"))
    monkeypatch.setenv("AMSTRALIFT_ED25519_PUBLIC_KEY", pub_pem.decode("utf-8"))
    env_signer = create_signer("ed25519")
    env_sig = env_signer.sign(payload)
    env_verifier = create_verifier("ed25519")
    assert env_verifier.verify(payload, env_sig) is True


def test_algorithm_swap_without_schema_change():
    stmt = _sample_statement()
    payload = canonical_statement_bytes(stmt)
    payload_sha = compute_sha256(payload)

    hmac_signer = HmacSha256Signer(secret_key=b"shared-secret-123")
    priv_pem, pub_pem = generate_ed25519_keypair()
    ed_signer = Ed25519Signer(private_key=priv_pem)

    env_hmac = ProvenanceEnvelope(
        statement=stmt, payload_sha256=payload_sha, signature=hmac_signer.sign(payload)
    )
    env_ed = ProvenanceEnvelope(
        statement=stmt, payload_sha256=payload_sha, signature=ed_signer.sign(payload)
    )

    dict_hmac = json.loads(env_hmac.to_canonical_json())
    dict_ed = json.loads(env_ed.to_canonical_json())

    # Identical top-level and statement schema regardless of signing algorithm
    assert set(dict_hmac.keys()) == set(dict_ed.keys())
    assert set(dict_hmac["signature"].keys()) == set(dict_ed["signature"].keys())
    assert dict_hmac["signature"]["algorithm"] == "hmac-sha256"
    assert dict_ed["signature"]["algorithm"] == "ed25519"
    assert dict_hmac["statement"] == dict_ed["statement"]

    assert HmacSha256Verifier(b"shared-secret-123").verify(payload, env_hmac.signature) is True
    assert Ed25519Verifier(pub_pem).verify(payload, env_ed.signature) is True


def test_wrong_key_and_tampering_rejection():
    stmt = _sample_statement()
    payload = canonical_statement_bytes(stmt)

    # HMAC wrong key
    hmac_sig = HmacSha256Signer(b"key-one").sign(payload)
    assert HmacSha256Verifier(b"key-two").verify(payload, hmac_sig) is False

    # Ed25519 wrong key
    priv1, _ = generate_ed25519_keypair()
    _, pub2 = generate_ed25519_keypair()
    ed_sig = Ed25519Signer(priv1).sign(payload)
    assert Ed25519Verifier(pub2).verify(payload, ed_sig) is False

    # Statement tampering
    tampered_stmt = stmt.model_copy(deep=True)
    tampered_stmt.predicate.tool_version = "9.9.9-tampered"
    tampered_payload = canonical_statement_bytes(tampered_stmt)
    assert HmacSha256Verifier(b"key-one").verify(tampered_payload, hmac_sig) is False
    assert Ed25519Verifier(priv1).verify(tampered_payload, ed_sig) is False


def test_canonical_determinism_same_inputs_identical_bytes():
    s1 = _sample_statement(timestamp="2026-12-05T12:00:00+00:00")
    s2 = _sample_statement(timestamp="2026-12-05T12:00:00+00:00")
    # Reorder lists in s2 to ensure canonical normalization sorts stably
    s2.predicate.resolved_versions = {"rxjs": "7.8.1", "@angular/core": "18.2.0"}
    s2.predicate.gate_receipts.reverse()

    b1 = canonical_statement_bytes(s1)
    b2 = canonical_statement_bytes(s2)
    assert b1 == b2

    priv_pem, _ = generate_ed25519_keypair()
    env1 = ProvenanceEnvelope(
        statement=s1,
        payload_sha256=compute_sha256(b1),
        signature=Ed25519Signer(priv_pem).sign(b1),
    ).to_canonical_json()
    env2 = ProvenanceEnvelope(
        statement=s2,
        payload_sha256=compute_sha256(b2),
        signature=Ed25519Signer(priv_pem).sign(b2),
    ).to_canonical_json()
    assert env1 == env2


def test_ed25519_missing_cryptography_fails_clearly(monkeypatch: pytest.MonkeyPatch):
    real_import = builtins.__import__

    def fake_import(name, globals=None, locals=None, fromlist=(), level=0):
        if name == "cryptography" or name.startswith("cryptography."):
            raise ImportError("No module named 'cryptography'")
        return real_import(name, globals, locals, fromlist, level)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    with pytest.raises(MissingCryptoDependencyError, match="pip install 'amstralift\\[ed25519\\]'"):
        Ed25519Signer(private_key=b"dummy")

    with pytest.raises(MissingCryptoDependencyError, match="optional 'cryptography' package"):
        Ed25519Verifier(public_key=b"dummy")


def test_unknown_algorithm_rejected():
    with pytest.raises(ProvenanceSigningError, match="Unsupported provenance signing algorithm"):
        create_signer("rsa-pkcs1")
    with pytest.raises(ProvenanceVerificationError, match="Unknown provenance signature algorithm"):
        create_verifier("rsa-pkcs1")
