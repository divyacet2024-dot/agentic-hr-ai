"""JWTManager for the Enterprise Authentication layer (Phase 9).

Encodes and decodes stateless, signed JWT access tokens (HS256) using the
configured `JWT_SECRET`. Single responsibility: token lifecycle only.

Supports optional `PyJWT` (preferred) with a pure-Python HMAC-SHA256 fallback
so the auth layer works even if the dependency is missing.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import time
from typing import Any, Dict, Optional

from auth.config import AuthConfig, auth_config

logger = logging.getLogger(__name__)

_JWT_AVAILABLE = False
try:
    import jwt  # type: ignore
    _JWT_AVAILABLE = True
except ImportError:  # pragma: no cover - fallback path
    logger.warning("PyJWT not installed - using internal HMAC-SHA256 JWT implementation")


class JWTError(Exception):
    """Raised when a JWT cannot be encoded or decoded."""


class ExpiredJWTError(JWTError):
    """Raised when a JWT has expired."""


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + padding)


class JWTManager:
    """Encode and decode JWT access tokens (HS256)."""

    def __init__(self, config: Optional[AuthConfig] = None) -> None:
        self.config = config or auth_config

    def create_access_token(self, subject: str, role: str, **extra: Any) -> str:
        """Create a signed access token for the given subject/role."""
        now = int(time.time())
        payload: Dict[str, Any] = {
            "sub": str(subject),
            "role": role,
            "iat": now,
            "exp": now + (self.config.access_token_expiry_minutes * 60),
            "iss": self.config.jwt_issuer,
            "aud": self.config.jwt_audience,
            "type": "access",
        }
        payload.update(extra)
        return self._encode(payload)

    def decode_token(self, token: str) -> Dict[str, Any]:
        """Decode and validate a token, returning its claims.

        Raises:
            ExpiredJWTError if the token is expired.
            JWTError if the token is invalid (signature, issuer, audience).
        """
        if _JWT_AVAILABLE:
            try:
                return jwt.decode(
                    token,
                    self.config.jwt_secret,
                    algorithms=[self.config.jwt_algorithm],
                    audience=self.config.jwt_audience,
                    issuer=self.config.jwt_issuer,
                )
            except jwt.ExpiredSignatureError as exc:
                raise ExpiredJWTError("Token has expired") from exc
            except jwt.InvalidTokenError as exc:
                raise JWTError(str(exc)) from exc

        return self._decode_fallback(token)

    # ------------------------------------------------------------------ #
    # Internal implementations                                            #
    # ------------------------------------------------------------------ #

    def _encode(self, payload: Dict[str, Any]) -> str:
        if _JWT_AVAILABLE:
            return jwt.encode(
                payload,
                self.config.jwt_secret,
                algorithm=self.config.jwt_algorithm,
            )

        header = {"alg": "HS256", "typ": "JWT"}
        header_b64 = _b64url_encode(json.dumps(header, separators=(",", ":")).encode("utf-8"))
        payload_b64 = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
        signing_input = f"{header_b64}.{payload_b64}".encode("utf-8")
        signature = hmac.new(
            self.config.jwt_secret.encode("utf-8"),
            signing_input,
            hashlib.sha256,
        ).digest()
        return f"{header_b64}.{payload_b64}.{_b64url_encode(signature)}"

    def _decode_fallback(self, token: str) -> Dict[str, Any]:
        try:
            header_b64, payload_b64, signature_b64 = token.split(".")
            signing_input = f"{header_b64}.{payload_b64}".encode("utf-8")
            expected = hmac.new(
                self.config.jwt_secret.encode("utf-8"),
                signing_input,
                hashlib.sha256,
            ).digest()
            provided = _b64url_decode(signature_b64)
            if not hmac.compare_digest(expected, provided):
                raise JWTError("Invalid token signature")

            payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
            now = int(time.time())
            exp = payload.get("exp")
            if exp is not None and now > exp:
                raise ExpiredJWTError("Token has expired")
            if payload.get("iss") != self.config.jwt_issuer:
                raise JWTError("Invalid issuer")
            if self.config.jwt_audience not in payload.get("aud", ""):
                raise JWTError("Invalid audience")
            return payload
        except JWTError:
            raise
        except Exception as exc:
            raise JWTError(f"Invalid token: {exc}") from exc


# Module-level singleton.
jwt_manager = JWTManager()
