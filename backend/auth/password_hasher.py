"""PasswordHasher for the Enterprise Authentication layer (Phase 9).

Uses bcrypt for secure password hashing/verification. Falls back to PBKDF2
(SHA-256 via hashlib) if the `bcrypt` package is unavailable so the auth layer
never crashes on a missing optional dependency.

Single responsibility (SOLID): password hashing ONLY.
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import secrets
from typing import Optional

logger = logging.getLogger(__name__)

_BCRYPT_AVAILABLE = False
try:
    import bcrypt  # type: ignore
    _BCRYPT_AVAILABLE = True
except ImportError:  # pragma: no cover - fallback path
    logger.warning("bcrypt not installed - falling back to PBKDF2-SHA256 hashing")


class PasswordHasher:
    """Secure password hashing and verification (bcrypt preferred)."""

    # PBKDF2 fallback parameters (OWASP recommended).
    _PBKDF2_ITERATIONS = 600_000

    def __init__(self) -> None:
        self._bcrypt = _BCRYPT_AVAILABLE

    def hash_password(self, password: str) -> str:
        """Hash a plaintext password and return a self-contained string.

        The returned string carries its own algorithm/salt metadata so
        `verify_password` can validate it regardless of the method used.
        """
        if self._bcrypt:
            salt = bcrypt.gensalt(rounds=12)
            return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")

        # PBKDF2 fallback: format => pbkdf2$iterations$salt_hex$hash_hex
        salt = secrets.token_hex(16)
        digest = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), bytes.fromhex(salt), self._PBKDF2_ITERATIONS
        )
        return f"pbkdf2${self._PBKDF2_ITERATIONS}${salt}${digest.hex()}"

    def verify_password(self, password: str, password_hash: str) -> bool:
        """Verify a plaintext password against a stored hash."""
        if not password_hash:
            return False

        if password_hash.startswith("pbkdf2$"):
            return self._verify_pbkdf2(password, password_hash)

        if self._bcrypt:
            try:
                return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
            except Exception as exc:  # pragma: no cover - defensive
                logger.warning("bcrypt verification failed: %s", exc)
                return False

        return False

    def _verify_pbkdf2(self, password: str, password_hash: str) -> bool:
        """Verify a PBKDF2-formatted hash (used when bcrypt is unavailable)."""
        try:
            _algo, iterations, salt_hex, hash_hex = password_hash.split("$")
            digest = hashlib.pbkdf2_hmac(
                "sha256",
                password.encode("utf-8"),
                bytes.fromhex(salt_hex),
                int(iterations),
            )
            return hmac.compare_digest(digest.hex(), hash_hex)
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning("PBKDF2 verification failed: %s", exc)
            return False

    @property
    def backend(self) -> str:
        """Return the active hashing backend (for status endpoints)."""
        return "bcrypt" if self._bcrypt else "pbkdf2-sha256"


# Module-level singleton.
password_hasher = PasswordHasher()
