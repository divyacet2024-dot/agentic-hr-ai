"""Authenticated encryption for persisted bearer and OAuth tokens."""
from __future__ import annotations

import os

from cryptography.fernet import Fernet, InvalidToken


class TokenCipher:
    def __init__(self, environment_variable: str) -> None:
        key = os.getenv(environment_variable, "").strip()
        if not key:
            raise RuntimeError(f"{environment_variable} must be configured before storing tokens.")
        try:
            self._fernet = Fernet(key.encode("ascii"))
        except (ValueError, UnicodeEncodeError) as exc:
            raise RuntimeError(f"{environment_variable} must be a valid Fernet key.") from exc

    def encrypt(self, value: str) -> str:
        return self._fernet.encrypt(value.encode("utf-8")).decode("ascii")

    def decrypt(self, value: str) -> str:
        try:
            return self._fernet.decrypt(value.encode("ascii")).decode("utf-8")
        except (InvalidToken, UnicodeEncodeError) as exc:
            raise RuntimeError("Stored token could not be decrypted; check the configured encryption key.") from exc


def generate_fernet_key() -> str:
    """Return a URL-safe key suitable for an environment variable."""
    return Fernet.generate_key().decode("ascii")
