from __future__ import annotations

import base64
import hashlib
import hmac
import os
import time

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

_MAGIC = b"RDG1"
_NONCE_LEN = 12


class CryptoError(ValueError):
    pass


def generate_master_key_b64() -> str:
    return base64.b64encode(os.urandom(32)).decode("ascii")


class Vault:
    """AES-256-GCM encryption at rest plus HMAC-SHA256 capability URLs."""

    def __init__(self, master_key: bytes) -> None:
        if len(master_key) != 32:
            raise ValueError("master key must be 32 bytes")
        self._aead = AESGCM(master_key)
        signing = HKDF(
            algorithm=hashes.SHA256(),
            length=32,
            salt=b"residential-design/3dgs-gateway/v1",
            info=b"signed-url-hmac",
        ).derive(master_key)
        self._signing_key = signing

    def encrypt(self, plaintext: bytes, aad: str) -> bytes:
        nonce = os.urandom(_NONCE_LEN)
        sealed = self._aead.encrypt(nonce, plaintext, aad.encode("utf-8"))
        return _MAGIC + nonce + sealed

    def decrypt(self, blob: bytes, aad: str) -> bytes:
        if len(blob) < len(_MAGIC) + _NONCE_LEN + 16 or not blob.startswith(_MAGIC):
            raise CryptoError("invalid encrypted record")
        nonce = blob[len(_MAGIC) : len(_MAGIC) + _NONCE_LEN]
        sealed = blob[len(_MAGIC) + _NONCE_LEN :]
        try:
            return self._aead.decrypt(nonce, sealed, aad.encode("utf-8"))
        except InvalidTag as exc:
            raise CryptoError("encrypted record failed authentication") from exc

    def sign(self, kind: str, ident: str, expires: int) -> str:
        message = f"{kind}\x00{ident}\x00{int(expires)}".encode()
        return hmac.new(self._signing_key, message, hashlib.sha256).hexdigest()

    def verify(self, kind: str, ident: str, expires: object, signature: str | None) -> bool:
        if not isinstance(signature, str) or len(signature) != 64:
            return False
        try:
            exp = int(str(expires))
        except (TypeError, ValueError):
            return False
        if exp < int(time.time()):
            return False
        expected = self.sign(kind, ident, exp)
        return hmac.compare_digest(expected, signature)
