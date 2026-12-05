"""Signed Software Bill of Materials (SBOM) exporter for CycloneDX v1.5 and SPDX v2.3 (P24).

Links resolved dependency inventory back to SLSA v1.0 provenance attestations and
cryptographically signs the exported SBOM using the configured Signer (HMAC-SHA256 or Ed25519).

Engineered by Amal P S for AMstraLift Generation 3 (Enterprise Scale).
"""

from __future__ import annotations

import json
import re
import uuid
from pathlib import Path
from typing import Any, Literal

from amstralift import __author__, __version__
from amstralift.core.crypto import compute_sha256
from amstralift.provenance.models import ProvenanceEnvelope, SignatureBlock, build_purl
from amstralift.provenance.signers import (
    HMAC_ALGORITHM_ID,
    Signer,
    Verifier,
    canonical_json_bytes,
    create_signer,
    create_verifier,
)

SBOMFormat = Literal["cyclonedx", "spdx"]


def _sanitize_spdx_id(raw: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9.-]", "-", raw)
    return cleaned.strip("-") or "pkg"


class SBOMExporter:
    """Exports cryptographically signed CycloneDX v1.5 and SPDX v2.3 SBOM documents."""

    @classmethod
    def export(
        cls,
        envelope: ProvenanceEnvelope,
        *,
        fmt: SBOMFormat = "cyclonedx",
        signer: Signer | None = None,
        algorithm: str | None = None,
        key: str | bytes | Path | None = None,
    ) -> dict[str, Any]:
        """Build and cryptographically sign a CycloneDX v1.5 or SPDX v2.3 SBOM dictionary."""
        normalized_fmt = fmt.strip().lower()
        active_algo = algorithm or envelope.signature.algorithm or HMAC_ALGORITHM_ID
        active_signer = signer or create_signer(algorithm=active_algo, key=key)

        if normalized_fmt == "cyclonedx":
            unsigned_doc = cls._build_cyclonedx(envelope)
        elif normalized_fmt == "spdx":
            unsigned_doc = cls._build_spdx(envelope)
        else:
            raise ValueError(f"Unsupported SBOM format '{fmt}'. Supported formats: cyclonedx, spdx.")

        sig_block = active_signer.sign(canonical_json_bytes(unsigned_doc))
        signed_doc = dict(unsigned_doc)
        sig_payload: dict[str, Any] = {
            "algorithm": sig_block.algorithm,
            "keyId": sig_block.key_id,
            "value": sig_block.value,
        }
        if sig_block.public_key:
            sig_payload["publicKey"] = sig_block.public_key
        signed_doc["signature"] = sig_payload
        return signed_doc

    @classmethod
    def export_to_json(
        cls,
        envelope: ProvenanceEnvelope,
        *,
        fmt: SBOMFormat = "cyclonedx",
        signer: Signer | None = None,
        algorithm: str | None = None,
        key: str | bytes | Path | None = None,
        indent: int | None = 2,
    ) -> str:
        """Export deterministic canonical JSON string of signed SBOM."""
        doc = cls.export(
            envelope,
            fmt=fmt,
            signer=signer,
            algorithm=algorithm,
            key=key,
        )
        if indent is None:
            return json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        return json.dumps(doc, sort_keys=True, indent=indent, ensure_ascii=False) + "\n"

    @classmethod
    def save(
        cls,
        envelope: ProvenanceEnvelope,
        output_path: Path | str,
        *,
        fmt: SBOMFormat = "cyclonedx",
        signer: Signer | None = None,
        algorithm: str | None = None,
        key: str | bytes | Path | None = None,
    ) -> Path:
        """Write signed SBOM JSON to disk cleanly."""
        target = Path(output_path).resolve()
        target.parent.mkdir(parents=True, exist_ok=True)
        content = cls.export_to_json(
            envelope,
            fmt=fmt,
            signer=signer,
            algorithm=algorithm,
            key=key,
        )
        target.write_text(content, encoding="utf-8")
        return target

    @classmethod
    def verify_sbom(
        cls,
        sbom_doc: dict[str, Any],
        *,
        verifier: Verifier | None = None,
        key: str | bytes | Path | None = None,
        allow_embedded_key: bool = False,
    ) -> bool:
        """Verify the cryptographic signature of an exported CycloneDX or SPDX SBOM."""
        sig_raw = sbom_doc.get("signature")
        if not isinstance(sig_raw, dict):
            return False

        algo = str(sig_raw.get("algorithm", "")).strip()
        val = str(sig_raw.get("value", "")).strip()
        if not algo or not val:
            return False

        sig_block = SignatureBlock(
            algorithm=algo,
            key_id=str(sig_raw.get("keyId", "")),
            value=val,
            public_key=sig_raw.get("publicKey"),
        )
        unsigned_doc = {k: v for k, v in sbom_doc.items() if k != "signature"}
        payload_bytes = canonical_json_bytes(unsigned_doc)

        active_verifier = verifier or create_verifier(
            algorithm=algo,
            key=key,
            embedded_public_key=sig_block.public_key,
            allow_embedded_key=allow_embedded_key,
        )
        return active_verifier.verify(payload_bytes, sig_block)

    @staticmethod
    def _build_cyclonedx(envelope: ProvenanceEnvelope) -> dict[str, Any]:
        pred = envelope.statement.predicate
        ts = pred.run_details.metadata.finished_on
        prov_sha = envelope.payload_sha256 or compute_sha256(
            json.dumps(envelope.statement.model_dump(mode="json", by_alias=True), sort_keys=True)
        )
        serial_uuid = uuid.uuid5(
            uuid.NAMESPACE_URL,
            f"https://amstralift.dev/cyclonedx/{pred.repository_name}/{prov_sha}",
        )
        root_ref = f"root:{pred.repository_name}"

        components: list[dict[str, Any]] = []
        depends_on: list[str] = []
        for idx, (pkg_name, pkg_ver) in enumerate(sorted(pred.resolved_versions.items())):
            comp_ref = f"pkg:{idx}:{pkg_name}@{pkg_ver}"
            depends_on.append(comp_ref)
            components.append(
                {
                    "bom-ref": comp_ref,
                    "name": pkg_name,
                    "properties": [
                        {
                            "name": "amstralift:resolved_by_provenance_sha256",
                            "value": prov_sha,
                        }
                    ],
                    "purl": build_purl(pred.ecosystem, pkg_name, pkg_ver),
                    "type": "library",
                    "version": pkg_ver,
                }
            )

        dependencies_graph: list[dict[str, Any]] = [
            {"ref": root_ref, "dependsOn": depends_on},
            *[{"ref": ref, "dependsOn": []} for ref in depends_on],
        ]

        passed_count = sum(
            1 for g in pred.gate_receipts if g.status in ("passed", "passed_with_expected_changes")
        )
        return {
            "annotations": [
                {
                    "annotator": {
                        "component": {
                            "name": "amstralift",
                            "type": "application",
                            "version": pred.tool_version or __version__,
                        }
                    },
                    "bom-ref": f"annotation:{root_ref}",
                    "subjects": [root_ref],
                    "text": (
                        f"SLSA v1.0 Provenance {prov_sha}; Gates {passed_count}/"
                        f"{len(pred.gate_receipts)} passed; Policy {pred.policy.policy_name}="
                        f"{pred.policy.verdict}"
                    ),
                    "timestamp": ts,
                }
            ],
            "bomFormat": "CycloneDX",
            "components": components,
            "dependencies": dependencies_graph,
            "externalReferences": [
                {
                    "comment": (
                        f"predicateType={envelope.statement.predicate_type}; "
                        f"provenanceSig={envelope.signature.algorithm}:{envelope.signature.key_id}"
                    ),
                    "type": "attestation",
                    "url": f"urn:sha256:{prov_sha}",
                }
            ],
            "metadata": {
                "component": {
                    "bom-ref": root_ref,
                    "name": pred.repository_name,
                    "properties": [
                        {"name": "amstralift:ecosystem", "value": pred.ecosystem},
                        {"name": "amstralift:source_commit", "value": pred.source_commit_sha},
                        {"name": "amstralift:head_commit", "value": pred.head_commit_sha},
                        {"name": "amstralift:provenance_sha256", "value": prov_sha},
                        {
                            "name": "amstralift:provenance_signature",
                            "value": f"{envelope.signature.algorithm}:{envelope.signature.value}",
                        },
                    ],
                    "type": "application",
                    "version": pred.head_commit_sha[:12] or "0.0.0",
                },
                "timestamp": ts,
                "tools": {
                    "components": [
                        {
                            "author": __author__,
                            "name": "amstralift",
                            "type": "application",
                            "version": pred.tool_version or __version__,
                        }
                    ]
                },
            },
            "serialNumber": f"urn:uuid:{serial_uuid}",
            "specVersion": "1.5",
            "version": 1,
        }

    @staticmethod
    def _build_spdx(envelope: ProvenanceEnvelope) -> dict[str, Any]:
        pred = envelope.statement.predicate
        ts = pred.run_details.metadata.finished_on
        prov_sha = envelope.payload_sha256 or compute_sha256(
            json.dumps(envelope.statement.model_dump(mode="json", by_alias=True), sort_keys=True)
        )
        root_spdx_id = "SPDXRef-RootPackage"
        packages: list[dict[str, Any]] = [
            {
                "SPDXID": root_spdx_id,
                "copyrightText": "NOASSERTION",
                "downloadLocation": "NOASSERTION",
                "filesAnalyzed": False,
                "licenseConcluded": "NOASSERTION",
                "licenseDeclared": "NOASSERTION",
                "name": pred.repository_name,
                "versionInfo": pred.head_commit_sha[:12] or "0.0.0",
            }
        ]
        relationships: list[dict[str, Any]] = [
            {
                "relatedSpdxElement": root_spdx_id,
                "relationshipType": "DESCRIBES",
                "spdxElementId": "SPDXRef-DOCUMENT",
            }
        ]

        for idx, (pkg_name, pkg_ver) in enumerate(sorted(pred.resolved_versions.items())):
            spdx_id = f"SPDXRef-Pkg-{idx}-{_sanitize_spdx_id(pkg_name)}"
            packages.append(
                {
                    "SPDXID": spdx_id,
                    "copyrightText": "NOASSERTION",
                    "downloadLocation": "NOASSERTION",
                    "externalRefs": [
                        {
                            "referenceCategory": "PACKAGE-MANAGER",
                            "referenceLocator": build_purl(pred.ecosystem, pkg_name, pkg_ver),
                            "referenceType": "purl",
                        }
                    ],
                    "filesAnalyzed": False,
                    "licenseConcluded": "NOASSERTION",
                    "licenseDeclared": "NOASSERTION",
                    "name": pkg_name,
                    "versionInfo": pkg_ver,
                }
            )
            relationships.append(
                {
                    "relatedSpdxElement": spdx_id,
                    "relationshipType": "DEPENDS_ON",
                    "spdxElementId": root_spdx_id,
                }
            )

        return {
            "SPDXID": "SPDXRef-DOCUMENT",
            "annotations": [
                {
                    "annotationDate": ts,
                    "annotationType": "OTHER",
                    "annotator": f"Tool: amstralift-{pred.tool_version or __version__}",
                    "comment": (
                        f"attestation=urn:sha256:{prov_sha}; "
                        f"provenance_signature={envelope.signature.algorithm}:{envelope.signature.key_id}"
                    ),
                }
            ],
            "attestation": {
                "predicateType": envelope.statement.predicate_type,
                "provenancePayloadSha256": prov_sha,
                "provenanceSignature": {
                    "algorithm": envelope.signature.algorithm,
                    "keyId": envelope.signature.key_id,
                    "value": envelope.signature.value,
                },
            },
            "creationInfo": {
                "created": ts,
                "creators": [
                    f"Tool: amstralift-{pred.tool_version or __version__}",
                    f"Person: {__author__}",
                ],
            },
            "dataLicense": "CC0-1.0",
            "documentDescribes": [root_spdx_id],
            "documentNamespace": (
                f"https://amstralift.dev/spdx/{_sanitize_spdx_id(pred.repository_name)}/{prov_sha[:16]}"
            ),
            "name": f"{pred.repository_name}-sbom",
            "packages": packages,
            "relationships": relationships,
            "spdxVersion": "SPDX-2.3",
        }
