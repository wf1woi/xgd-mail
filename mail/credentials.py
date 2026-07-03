import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken


class CredentialDecryptionError(Exception):
    """Raised when a stored credential cannot be decrypted (corrupted or wrong key)."""


class CredentialCipher:
    def __init__(self, secret_key: str) -> None:
        digest = hashlib.sha256(secret_key.encode("utf-8")).digest()
        self._fernet = Fernet(base64.urlsafe_b64encode(digest))

    def encrypt(self, value: str) -> str:
        return self._fernet.encrypt(value.encode("utf-8")).decode("utf-8")

    def decrypt(self, value: str) -> str:
        try:
            return self._fernet.decrypt(value.encode("utf-8")).decode("utf-8")
        except InvalidToken as exc:
            # Raised by Fernet when the token is tampered with, corrupted, or
            # was encrypted with a different key. Surface a domain-specific
            # error so callers can return a controlled response instead of a
            # raw 500 with internal details.
            raise CredentialDecryptionError(
                "Failed to decrypt credential: the stored token is invalid, "
                "corrupted, or was encrypted with a different key."
            ) from exc
