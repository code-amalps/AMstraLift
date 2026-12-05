"""Provenance envelope schema, signature, and working-tree verification engine (P24).

Engineered by Amal P S for AMstraLift Generation 3 (Enterprise Scale).
"""

from __future__ import annotations

import hmac
from pathlib import Path

from amstralift.core.crypto import compute_file_sha256, compute_sha256
from amstralift.provenance.models import (
    IN_TOTO_STATEMENT_V1,
    SUPPORTED_ENVELOPE_VERSIONS,
    SUPPORTED_SLSA_PREDICATE_TYPES,
    ProvenanceEnvelope,
    ProvenanceVerificationResult,
)
from amstralift.provenance.signers import (
    ProvenanceVerificationError,
    Verifier,
    canonical_statement_bytes,
    create_verifier,
)


class ProvenanceVerifier:
    """Validates provenance envelopes, cryptographic signatures, and working-tree file integrity."""

    @staticmethod
    def validate_schema(envelope: ProvenanceEnvelope) -> list[str]:
        """Validate envelope, in-toto Statement v1, and SLSA v1.0 schema fields."""
        errors: list[str] = []
        if envelope.envelope_version not in SUPPORTED_ENVELOPE_VERSIONS:
            errors.append(
                f"Unsupported envelope_version '{envelope.envelope_version}'. "
                f"Supported: {sorted(SUPPORTED_ENVELOPE_VERSIONS)}"
            )
        if envelope.payload_type != "application/vnd.in-toto+json":
            errors.append(f"Unsupported payload_type '{envelope.payload_type}'.")

        stmt = envelope.statement
        if stmt.statement_type != IN_TOTO_STATEMENT_V1:
            errors.append(f"Invalid in-toto statement _type '{stmt.statement_type}'.")
        if stmt.predicate_type not in SUPPORTED_SLSA_PREDICATE_TYPES:
            errors.append(f"Unsupported SLSA predicateType '{stmt.predicate_type}'.")

        if not envelope.signature.algorithm or not envelope.signature.algorithm.strip():
            errors.append("Missing signature.algorithm in envelope.")
        if not envelope.signature.value or not envelope.signature.value.strip():
            errors.append("Missing signature.value in envelope.")

        return errors

    @classmethod
    def verify_envelope(
        cls,
        envelope: ProvenanceEnvelope,
        *,
        verifier: Verifier | None = None,
        key: str | bytes | Path | None = None,
        repo_path: Path | str | None = None,
        check_working_tree: bool = True,
        allow_embedded_key: bool = False,
    ) -> ProvenanceVerificationResult:
        """Verify schema, payload SHA-256, cryptographic signature, and optionally file hashes."""
        errors = cls.validate_schema(envelope)
        schema_valid = len(errors) == 0

        canonical_bytes = canonical_statement_bytes(envelope.statement)
        actual_payload_sha = compute_sha256(canonical_bytes)
        payload_digest_valid = bool(
            envelope.payload_sha256
            and hmac.compare_digest(actual_payload_sha.lower(), envelope.payload_sha256.lower())
        )
        if not payload_digest_valid:
            errors.append(
                f"Payload SHA-256 mismatch: expected '{envelope.payload_sha256}', "
                f"computed '{actual_payload_sha}'."
            )

        signature_valid = False
        algo = envelope.signature.algorithm
        if not algo:
            errors.append("Signature algorithm missing.")
        else:
            try:
                active_verifier = verifier or create_verifier(
                    algorithm=algo,
                    key=key,
                    embedded_public_key=envelope.signature.public_key,
                    allow_embedded_key=allow_embedded_key,
                )
                if active_verifier.algorithm != algo.strip().lower():
                    errors.append(
                        f"Verifier algorithm mismatch: envelope uses '{algo}', "
                        f"verifier expects '{active_verifier.algorithm}'."
                    )
                else:
                    signature_valid = active_verifier.verify(canonical_bytes, envelope.signature)
                    if not signature_valid:
                        errors.append(
                            f"Cryptographic signature verification failed for algorithm '{algo}'."
                        )
            except ProvenanceVerificationError as exc:
                errors.append(str(exc))

        mismatched_files: list[str] = []
        missing_files: list[str] = []
        checked_files = 0
        working_tree_checked = False
        working_tree_valid = True

        if check_working_tree and repo_path is not None:
            working_tree_checked = True
            root = Path(repo_path).resolve()
            expected_hashes: dict[str, str | None] = {}

            for subj in envelope.statement.subject:
                sha = subj.digest.get("sha256")
                if sha:
                    expected_hashes[subj.name] = sha

            for rec in envelope.statement.predicate.lineage:
                if rec.change_type == "deleted":
                    expected_hashes[rec.file_path] = None
                elif rec.output_sha256:
                    expected_hashes[rec.file_path] = rec.output_sha256

            for rel_path, expected_sha in sorted(expected_hashes.items()):
                checked_files += 1
                target_file = (root / rel_path).resolve()
                try:
                    target_file.relative_to(root)
                except ValueError:
                    mismatched_files.append(rel_path)
                    errors.append(f"Path escapes repository root: {rel_path}")
                    continue

                if expected_sha is None:
                    if target_file.exists():
                        mismatched_files.append(rel_path)
                        errors.append(
                            f"File recorded as deleted in provenance still exists: {rel_path}"
                        )
                    continue

                if not target_file.is_file():
                    missing_files.append(rel_path)
                    errors.append(f"Attested file missing from working tree: {rel_path}")
                    continue

                actual_sha = compute_file_sha256(str(target_file))
                if not hmac.compare_digest(actual_sha.lower(), expected_sha.lower()):
                    mismatched_files.append(rel_path)
                    errors.append(
                        f"Working-tree SHA-256 mismatch for '{rel_path}': "
                        f"expected {expected_sha[:16]}..., got {actual_sha[:16]}..."
                    )

            working_tree_valid = len(mismatched_files) == 0 and len(missing_files) == 0

        overall_valid = (
            schema_valid
            and payload_digest_valid
            and signature_valid
            and (working_tree_valid if working_tree_checked else True)
        )

        if overall_valid:
            summary = (
                f"Provenance envelope verified ({algo}); checked {checked_files} working-tree file(s)."
                if working_tree_checked
                else f"Provenance envelope signature and schema verified ({algo})."
            )
        else:
            summary = f"Provenance verification FAILED with {len(errors)} error(s)."

        return ProvenanceVerificationResult(
            valid=overall_valid,
            algorithm=algo,
            schema_valid=schema_valid,
            signature_valid=signature_valid,
            payload_digest_valid=payload_digest_valid,
            working_tree_checked=working_tree_checked,
            working_tree_valid=working_tree_valid,
            checked_files=checked_files,
            mismatched_files=mismatched_files,
            missing_files=missing_files,
            errors=errors,
            summary=summary,
        )

    @classmethod
    def verify_file(
        cls,
        envelope_path: Path | str,
        *,
        verifier: Verifier | None = None,
        key: str | bytes | Path | None = None,
        repo_path: Path | str | None = None,
        check_working_tree: bool = True,
        allow_embedded_key: bool = False,
    ) -> ProvenanceVerificationResult:
        """Load a provenance envelope JSON file from disk and run full verification."""
        path = Path(envelope_path).resolve()
        if not path.is_file():
            return ProvenanceVerificationResult(
                valid=False,
                errors=[f"Provenance envelope file not found: {path}"],
                summary=f"Provenance verification FAILED: file not found at {path}",
            )

        try:
            envelope = ProvenanceEnvelope.from_json(path.read_text(encoding="utf-8"))
        except Exception as exc:
            return ProvenanceVerificationResult(
                valid=False,
                schema_valid=False,
                errors=[f"Invalid provenance envelope JSON/schema: {exc}"],
                summary="Provenance verification FAILED: malformed envelope JSON.",
            )

        return cls.verify_envelope(
            envelope,
            verifier=verifier,
            key=key,
            repo_path=repo_path,
            check_working_tree=check_working_tree,
            allow_embedded_key=allow_embedded_key,
        )
