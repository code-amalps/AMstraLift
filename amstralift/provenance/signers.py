"""Signature-agnostic Signer/Verifier interfaces and canonical serialization for P24 Provenance.

Supports:
- HmacSha256Signer / HmacSha256Verifier (reusing AMSTRALIFT_HMAC_SECRET from core.crypto)
- Ed25519Signer / Ed25519Verifier (using optional 'cryptography' dependency with clear error if absent)

Engineered by Amal P S for AMstraLift Generation 3 (Enterprise Scale).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
from abc import ABC, abstractmethod
from pathlib import Path

from amstralift.core.crypto import HMAC_SECRET_ENV_VAR, compute_sha256, load_hmac_secret
from amstralift.provenance.models import (
    SignatureBlock,
)
from amstralift.provenance.models import (
    canonical_json_bytes as canonical_json_bytes,
)
from amstralift.provenance.models import (
    canonical_statement_bytes as canonical_statement_bytes,
)

HMAC_ALGORITHM_ID = "hmac-sha256"
ED25519_ALGORITHM_ID = "ed25519"
ED25519_PRIVATE_KEY_ENV = "AMSTRALIFT_ED25519_PRIVATE_KEY"
ED25519_PUBLIC_KEY_ENV = "AMSTRALIFT_ED25519_PUBLIC_KEY"
ED25519_KEY_FILE_ENV = "AMSTRALIFT_ED25519_KEY_FILE"
ED25519_PUBLIC_KEY_FILE_ENV = "AMSTRALIFT_ED25519_PUBLIC_KEY_FILE"


class ProvenanceSigningError(Exception):
    """Raised when provenance signing fails or key material is unavailable."""


class MissingCryptoDependencyError(ProvenanceSigningError, ImportError):
    """Raised when Ed25519 signing/verification is requested without optional 'cryptography'."""


class ProvenanceVerificationError(Exception):
    """Raised when provenance envelope verification fails."""


def _import_ed25519():
    """Import cryptography's Ed25519 primitives or fail with an actionable message."""
    try:
        from cryptography.exceptions import InvalidSignature
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric.ed25519 import (
            Ed25519PrivateKey,
            Ed25519PublicKey,
        )

        return Ed25519PrivateKey, Ed25519PublicKey, serialization, InvalidSignature
    except ImportError as exc:
        raise MissingCryptoDependencyError(
            "Ed25519 provenance signing and verification require the optional 'cryptography' package. "
            "Install it with: pip install 'amstralift[ed25519]' (or pip install cryptography)."
        ) from exc


def _resolve_raw_key_input(value: str | Path | bytes | None) -> bytes | None:
    """Load raw bytes from bytes, a file path, or an inline string."""
    if value is None:
        return None
    if isinstance(value, bytes):
        return value
    if isinstance(value, Path):
        if not value.is_file():
            raise ProvenanceSigningError(f"Key file not found: {value}")
        return value.read_bytes()

    text = value.strip()
    if not text:
        return None
    # Treat PEM literal strings directly; otherwise check if text points to an existing file.
    if "-----BEGIN " in text:
        return text.encode("utf-8")
    p = Path(text)
    try:
        if p.is_file():
            return p.read_bytes()
    except OSError:
        pass
    return text.encode("utf-8")


class Signer(ABC):
    """Algorithm-agnostic cryptographic signer interface."""

    @property
    @abstractmethod
    def algorithm(self) -> str:
        """Canonical algorithm identifier stored in SignatureBlock.algorithm."""

    @abstractmethod
    def sign(self, payload_bytes: bytes) -> SignatureBlock:
        """Sign canonical payload bytes and return a populated SignatureBlock."""


class Verifier(ABC):
    """Algorithm-agnostic cryptographic verifier interface."""

    @property
    @abstractmethod
    def algorithm(self) -> str:
        """Canonical algorithm identifier handled by this verifier."""

    @abstractmethod
    def verify(self, payload_bytes: bytes, signature: SignatureBlock) -> bool:
        """Return True iff signature cryptographically matches payload_bytes."""


class HmacSha256Signer(Signer):
    """HMAC-SHA256 signer reusing AMSTRALIFT_HMAC_SECRET resolution from core.crypto."""

    def __init__(
        self,
        secret_key: str | bytes | Path | None = None,
        *,
        allow_ephemeral: bool = True,
    ) -> None:
        raw_input: str | bytes | None
        if isinstance(secret_key, Path):
            if not secret_key.is_file():
                raise ProvenanceSigningError(f"HMAC key file not found: {secret_key}")
            raw_input = str(secret_key)
        else:
            raw_input = secret_key

        try:
            self._secret_key = load_hmac_secret(raw_input, allow_ephemeral=allow_ephemeral)
        except ValueError as exc:
            raise ProvenanceSigningError(str(exc)) from exc

    @property
    def algorithm(self) -> str:
        return HMAC_ALGORITHM_ID

    @property
    def key_id(self) -> str:
        # Non-reversible fingerprint so verifiers can identify keys without leaking secret bytes.
        return f"hmac:{hashlib.sha256(self._secret_key).hexdigest()[:16]}"

    def sign(self, payload_bytes: bytes) -> SignatureBlock:
        digest = hmac.new(self._secret_key, payload_bytes, hashlib.sha256).hexdigest()
        return SignatureBlock(
            algorithm=self.algorithm,
            key_id=self.key_id,
            value=digest,
            public_key=None,
        )


class HmacSha256Verifier(Verifier):
    """Constant-time HMAC-SHA256 verifier."""

    def __init__(self, secret_key: str | bytes | Path | None = None) -> None:
        raw_input: str | bytes | None
        if isinstance(secret_key, Path):
            if not secret_key.is_file():
                raise ProvenanceVerificationError(f"HMAC key file not found: {secret_key}")
            raw_input = str(secret_key)
        else:
            raw_input = secret_key

        try:
            self._secret_key = load_hmac_secret(raw_input, allow_ephemeral=False)
        except ValueError as exc:
            raise ProvenanceVerificationError(
                f"Cannot verify HMAC-SHA256 provenance without key or {HMAC_SECRET_ENV_VAR}: {exc}"
            ) from exc

    @property
    def algorithm(self) -> str:
        return HMAC_ALGORITHM_ID

    def verify(self, payload_bytes: bytes, signature: SignatureBlock) -> bool:
        if signature.algorithm != self.algorithm:
            return False
        expected = hmac.new(self._secret_key, payload_bytes, hashlib.sha256).hexdigest()
        return hmac.compare_digest(signature.value.strip().lower(), expected.lower())


def generate_ed25519_keypair() -> tuple[bytes, bytes]:
    """Generate a fresh PEM-encoded (private_pem, public_pem) Ed25519 key pair."""
    Ed25519PrivateKey, _, serialization, _ = _import_ed25519()
    priv = Ed25519PrivateKey.generate()
    pub = priv.public_key()
    priv_pem = priv.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    pub_pem = pub.public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    return priv_pem, pub_pem


class Ed25519Signer(Signer):
    """Asymmetric Ed25519 signer loading private key from file, env var, or explicit bytes."""

    def __init__(
        self,
        private_key: str | bytes | Path | None = None,
        *,
        embed_public_key: bool = True,
    ) -> None:
        Ed25519PrivateKey, _, serialization, _ = _import_ed25519()

        if hasattr(private_key, "sign") and isinstance(private_key, Ed25519PrivateKey):
            self._private_key = private_key
        else:
            raw_key = _resolve_raw_key_input(private_key)
            if raw_key is None:
                env_file = os.environ.get(ED25519_KEY_FILE_ENV, "").strip()
                env_val = os.environ.get(ED25519_PRIVATE_KEY_ENV, "").strip()
                if env_file:
                    raw_key = _resolve_raw_key_input(Path(env_file))
                elif env_val:
                    raw_key = _resolve_raw_key_input(env_val)

            if not raw_key:
                raise ProvenanceSigningError(
                    f"Ed25519 private key not provided. Pass --key <pem-file> or set "
                    f"{ED25519_PRIVATE_KEY_ENV} / {ED25519_KEY_FILE_ENV}."
                )

            try:
                loaded = serialization.load_pem_private_key(raw_key, password=None)
            except Exception as exc:
                raise ProvenanceSigningError(f"Invalid Ed25519 private key: {exc}") from exc

            if not isinstance(loaded, Ed25519PrivateKey):
                raise ProvenanceSigningError(
                    f"Expected Ed25519 private key, got {type(loaded).__name__}."
                )
            self._private_key = loaded

        self._public_key = self._private_key.public_key()
        self._embed_public_key = embed_public_key
        self._public_pem = self._public_key.public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        ).decode("utf-8")
        raw_pub = self._public_key.public_bytes(
            encoding=serialization.Encoding.Raw,
            format=serialization.PublicFormat.Raw,
        )
        self._key_id = f"ed25519:{compute_sha256(raw_pub)[:16]}"

    @property
    def algorithm(self) -> str:
        return ED25519_ALGORITHM_ID

    @property
    def public_key_pem(self) -> str:
        return self._public_pem

    def sign(self, payload_bytes: bytes) -> SignatureBlock:
        sig_bytes = self._private_key.sign(payload_bytes)
        sig_b64 = base64.b64encode(sig_bytes).decode("ascii")
        return SignatureBlock(
            algorithm=self.algorithm,
            key_id=self._key_id,
            value=sig_b64,
            public_key=self._public_pem if self._embed_public_key else None,
        )


class Ed25519Verifier(Verifier):
    """Asymmetric Ed25519 verifier accepting public or private PEM key from file, env, or bytes."""

    def __init__(self, public_key: str | bytes | Path | None = None) -> None:
        Ed25519PrivateKey, Ed25519PublicKey, serialization, InvalidSignature = _import_ed25519()
        self._invalid_sig_exc = InvalidSignature

        if hasattr(public_key, "verify") and isinstance(public_key, Ed25519PublicKey):
            self._public_key = public_key
        elif hasattr(public_key, "public_key") and isinstance(public_key, Ed25519PrivateKey):
            self._public_key = public_key.public_key()
        else:
            raw_key = _resolve_raw_key_input(public_key)
            if raw_key is None:
                for env_name in (
                    ED25519_PUBLIC_KEY_FILE_ENV,
                    ED25519_PUBLIC_KEY_ENV,
                    ED25519_KEY_FILE_ENV,
                    ED25519_PRIVATE_KEY_ENV,
                ):
                    val = os.environ.get(env_name, "").strip()
                    if val:
                        raw_key = _resolve_raw_key_input(
                            Path(val) if "FILE" in env_name else val
                        )
                        if raw_key is not None:
                            break

            if not raw_key:
                raise ProvenanceVerificationError(
                    f"Ed25519 public key not provided. Pass --key <pem-file> or set "
                    f"{ED25519_PUBLIC_KEY_ENV} / {ED25519_PUBLIC_KEY_FILE_ENV}."
                )

            loaded_pub = None
            try:
                loaded_pub = serialization.load_pem_public_key(raw_key)
            except Exception:
                try:
                    loaded_priv = serialization.load_pem_private_key(raw_key, password=None)
                    if isinstance(loaded_priv, Ed25519PrivateKey):
                        loaded_pub = loaded_priv.public_key()
                except Exception as exc:
                    raise ProvenanceVerificationError(f"Invalid Ed25519 key: {exc}") from exc

            if not isinstance(loaded_pub, Ed25519PublicKey):
                raise ProvenanceVerificationError("Key material is not a valid Ed25519 key.")
            self._public_key = loaded_pub

    @property
    def algorithm(self) -> str:
        return ED25519_ALGORITHM_ID

    def verify(self, payload_bytes: bytes, signature: SignatureBlock) -> bool:
        if signature.algorithm != self.algorithm:
            return False
        try:
            sig_bytes = base64.b64decode(signature.value.encode("ascii"), validate=True)
            self._public_key.verify(sig_bytes, payload_bytes)
            return True
        except Exception:
            return False


def create_signer(
    algorithm: str = HMAC_ALGORITHM_ID,
    key: str | bytes | Path | None = None,
    *,
    allow_ephemeral_hmac: bool = True,
) -> Signer:
    """Factory returning the requested Signer implementation (defaults to HMAC-SHA256)."""
    algo = algorithm.strip().lower()
    if algo in ("hmac", "hmac-sha256", "hmac_sha256"):
        return HmacSha256Signer(secret_key=key, allow_ephemeral=allow_ephemeral_hmac)
    if algo == "ed25519":
        return Ed25519Signer(private_key=key)
    raise ProvenanceSigningError(
        f"Unsupported provenance signing algorithm '{algorithm}'. Supported: hmac-sha256, ed25519."
    )


def create_verifier(
    algorithm: str,
    key: str | bytes | Path | None = None,
    *,
    embedded_public_key: str | None = None,
    allow_embedded_key: bool = False,
) -> Verifier:
    """Factory returning the Verifier for signature.algorithm; rejects unknown algorithms."""
    algo = algorithm.strip().lower()
    if algo in ("hmac", "hmac-sha256", "hmac_sha256"):
        return HmacSha256Verifier(secret_key=key)
    if algo == "ed25519":
        effective_key = key
        if effective_key is None and allow_embedded_key:
            has_env_key = any(
                os.environ.get(env_name, "").strip()
                for env_name in (
                    ED25519_PUBLIC_KEY_FILE_ENV,
                    ED25519_PUBLIC_KEY_ENV,
                    ED25519_KEY_FILE_ENV,
                    ED25519_PRIVATE_KEY_ENV,
                )
            )
            if not has_env_key:
                effective_key = embedded_public_key
        return Ed25519Verifier(public_key=effective_key)
    raise ProvenanceVerificationError(
        f"Unknown provenance signature algorithm: '{algorithm}'."
    )
