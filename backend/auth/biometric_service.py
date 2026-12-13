"""Biometric Authentication Service for Phase 13.

Provides authentication methods:
- PIN authentication
- Face recognition
- Voice recognition
- WebAuthn/Passkeys

All biometric templates are encrypted and never stored in raw form.
"""
from __future__ import annotations

import base64
import hashlib
import json
import logging
import math
import os
import secrets
import uuid
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from auth.biometric_models import (
    AuthAuditEvent,
    FaceTemplate,
    PINCredential,
    VoiceTemplate,
    WebAuthnCredential,
)
from auth.config import auth_config
from auth.jwt_manager import JWTManager, jwt_manager
from auth.models import TokenPair, User
from auth.password_hasher import PasswordHasher, password_hasher
from auth.session_manager import SessionManager, session_manager


class BiometricError(Exception):
    """Base biometric error."""


class InvalidPINError(BiometricError):
    """Raised when PIN is invalid."""


class PINLockedError(BiometricError):
    """Raised when PIN is locked due to too many attempts."""


class FaceVerificationError(BiometricError):
    """Raised when face verification fails."""


class VoiceVerificationError(BiometricError):
    """Raised when voice verification fails."""


class WebAuthnError(BiometricError):
    """Raised when WebAuthn operation fails."""


class BiometricService:
    """Handles biometric authentication operations."""

    MAX_PIN_ATTEMPTS = 5
    PIN_LOCK_DURATION_MINUTES = 15
    DEFAULT_FACE_THRESHOLD = 0.6
    DEFAULT_VOICE_THRESHOLD = 0.7

    def __init__(
        self,
        hasher: Optional[PasswordHasher] = None,
        jwt: Optional[JWTManager] = None,
        sessions: Optional[SessionManager] = None,
        logger: Optional[logging.Logger] = None,
    ) -> None:
        self.hasher = hasher or password_hasher
        self.jwt = jwt or jwt_manager
        self.sessions = sessions or session_manager
        self.logger = logger or logging.getLogger(__name__)

        # In-memory stores (swap for DB later)
        self._pin_credentials: Dict[str, PINCredential] = {}  # user_id -> PINCredential
        self._face_templates: Dict[str, FaceTemplate] = {}  # user_id -> FaceTemplate
        self._voice_templates: Dict[str, VoiceTemplate] = {}  # user_id -> VoiceTemplate
        self._webauthn_credentials: Dict[str, WebAuthnCredential] = {}  # credential_id -> WebAuthnCredential
        self._webauthn_by_user: Dict[str, List[str]] = {}  # user_id -> [credential_ids]
        self._audit_events: List[AuthAuditEvent] = []

        # Rate limiting (IP-based)
        self._rate_limits: Dict[str, List[datetime]] = {}

    # ------------------------------------------------------------------ #
    # PIN Authentication                                                   #
    # ------------------------------------------------------------------ #

    def register_pin(self, user_id: str, pin: str) -> PINCredential:
        """Register a PIN for a user."""
        if len(pin) != 6 or not pin.isdigit():
            raise ValueError("PIN must be exactly 6 digits")

        salt = secrets.token_hex(16)
        pin_hash = self.hasher.hash_password(f"{pin}:{salt}")

        credential = PINCredential(
            credential_id=str(uuid.uuid4()),
            user_id=user_id,
            pin_hash=pin_hash,
            salt=salt,
        )
        self._pin_credentials[user_id] = credential
        self._audit_event("pin_registered", user_id, None, "pin", True)
        return credential

    def verify_pin(self, user_id: str, pin: str, ip_address: str = None) -> bool:
        """Verify a PIN for a user."""
        credential = self._pin_credentials.get(user_id)
        if not credential:
            self._audit_event("pin_login", None, None, "pin", False, "PIN not registered")
            raise InvalidPINError("PIN not registered for this user")

        # Check if locked
        if credential.locked_until and datetime.utcnow() < credential.locked_until:
            self._audit_event("pin_login", user_id, None, "pin", False, "PIN locked")
            raise PINLockedError(f"PIN locked until {credential.locked_until.isoformat()}")

        # Verify PIN
        salted_pin = f"{pin}:{credential.salt}"
        if self.hasher.verify_password(salted_pin, credential.pin_hash):
            credential.failed_attempts = 0
            credential.locked_until = None
            credential.last_used_at = datetime.utcnow()
            credential.updated_at = datetime.utcnow()
            self._audit_event("pin_login", user_id, None, "pin", True, ip_address=ip_address)
            return True

        # Increment failed attempts
        credential.failed_attempts += 1
        credential.updated_at = datetime.utcnow()

        if credential.failed_attempts >= self.MAX_PIN_ATTEMPTS:
            credential.locked_until = datetime.utcnow() + timedelta(minutes=self.PIN_LOCK_DURATION_MINUTES)
            self._audit_event("pin_login", user_id, None, "pin", False, "PIN locked after max attempts")
            raise PINLockedError("PIN locked due to too many failed attempts")

        self._audit_event("pin_login", user_id, None, "pin", False, "Invalid PIN")
        raise InvalidPINError("Invalid PIN")

    def change_pin(self, user_id: str, old_pin: str, new_pin: str) -> bool:
        """Change a user's PIN."""
        if len(new_pin) != 6 or not new_pin.isdigit():
            raise ValueError("PIN must be exactly 6 digits")
        try:
            verified = self.verify_pin(user_id, old_pin)
        except InvalidPINError:
            return False
        if verified:
            self.register_pin(user_id, new_pin)
            return True
        return False

    def reset_pin(self, user_id: str, new_pin: str, admin_user_id: str) -> PINCredential:
        """Reset a user's PIN (admin only)."""
        # In production, verify admin permissions
        credential = self.register_pin(user_id, new_pin)
        self._audit_event("pin_reset", user_id, admin_user_id, "pin", True)
        return credential

    # ------------------------------------------------------------------ #
    # Face Authentication                                                  #
    # ------------------------------------------------------------------ #

    def register_face(
        self,
        user_id: str,
        face_image_data: bytes,
        quality_score: float = 0.0,
    ) -> FaceTemplate:
        """Register a face template for a user."""
        # Generate face embedding (placeholder - integrate with face recognition model)
        embedding = self._generate_face_embedding(face_image_data)
        
        # Encrypt and hash the embedding
        embedding_hash, iv = self._encrypt_embedding(embedding)

        template = FaceTemplate(
            template_id=str(uuid.uuid4()),
            user_id=user_id,
            embedding_hash=embedding_hash,
            embedding_iv=iv,
            threshold=self.DEFAULT_FACE_THRESHOLD,
            quality_score=quality_score,
        )
        self._face_templates[user_id] = template
        self._audit_event("face_registered", user_id, None, "face", True)
        return template

    def verify_face(
        self,
        user_id: str,
        face_image_data: bytes,
        ip_address: str = None,
    ) -> bool:
        """Verify a face against stored template."""
        template = self._face_templates.get(user_id)
        if not template:
            self._audit_event("face_login", None, None, "face", False, "Face not registered")
            raise FaceVerificationError("Face not registered for this user")

        # Generate embedding from input image
        input_embedding = self._generate_face_embedding(face_image_data)
        
        # Decrypt stored embedding
        stored_embedding = self._decrypt_embedding(template.embedding_hash, template.embedding_iv)
        
        # Calculate similarity
        similarity = self._calculate_similarity(input_embedding, stored_embedding)

        if similarity >= template.threshold:
            template.last_used_at = datetime.utcnow()
            template.updated_at = datetime.utcnow()
            self._audit_event("face_login", user_id, None, "face", True, ip_address=ip_address)
            return True

        self._audit_event("face_login", user_id, None, "face", False, f"Low similarity: {similarity:.3f}")
        raise FaceVerificationError(f"Face verification failed (similarity: {similarity:.3f})")

    def _generate_face_embedding(self, image_data: bytes) -> List[float]:
        """Return a deterministic placeholder vector for repeatable test input."""
        return self._generate_deterministic_embedding(b"face", image_data)

    def _calculate_similarity(self, embedding1: List[float], embedding2: List[float]) -> float:
        """Calculate cosine similarity between two embeddings."""
        if len(embedding1) != len(embedding2):
            return 0.0
        if not embedding1:
            return 0.0
        if any(not math.isfinite(value) for value in (*embedding1, *embedding2)):
            return 0.0

        dot_product = sum(a * b for a, b in zip(embedding1, embedding2))
        magnitude1 = sum(a * a for a in embedding1) ** 0.5
        magnitude2 = sum(b * b for b in embedding2) ** 0.5

        if magnitude1 == 0 or magnitude2 == 0:
            return 0.0

        return max(-1.0, min(1.0, dot_product / (magnitude1 * magnitude2)))

    # ------------------------------------------------------------------ #
    # Voice Authentication                                                 #
    # ------------------------------------------------------------------ #

    def register_voice(
        self,
        user_id: str,
        voice_audio_data: bytes,
        duration_seconds: float = 0.0,
        sample_rate: int = 16000,
    ) -> VoiceTemplate:
        """Register a voice template for a user."""
        # Generate voice embedding (placeholder - integrate with voice recognition model)
        voiceprint = self._generate_voice_embedding(voice_audio_data)
        
        # Encrypt and hash the voiceprint
        voiceprint_hash, iv = self._encrypt_embedding(voiceprint)

        template = VoiceTemplate(
            template_id=str(uuid.uuid4()),
            user_id=user_id,
            voiceprint_hash=voiceprint_hash,
            voiceprint_iv=iv,
            threshold=self.DEFAULT_VOICE_THRESHOLD,
            duration_seconds=duration_seconds,
            sample_rate=sample_rate,
        )
        self._voice_templates[user_id] = template
        self._audit_event("voice_registered", user_id, None, "voice", True)
        return template

    def verify_voice(
        self,
        user_id: str,
        voice_audio_data: bytes,
        ip_address: str = None,
    ) -> bool:
        """Verify a voice against stored template."""
        template = self._voice_templates.get(user_id)
        if not template:
            self._audit_event("voice_login", None, None, "voice", False, "Voice not registered")
            raise VoiceVerificationError("Voice not registered for this user")

        # Generate voiceprint from input audio
        input_voiceprint = self._generate_voice_embedding(voice_audio_data)
        
        # Decrypt stored voiceprint
        stored_voiceprint = self._decrypt_embedding(template.voiceprint_hash, template.voiceprint_iv)
        
        # Calculate similarity
        similarity = self._calculate_similarity(input_voiceprint, stored_voiceprint)

        if similarity >= template.threshold:
            template.last_used_at = datetime.utcnow()
            template.updated_at = datetime.utcnow()
            self._audit_event("voice_login", user_id, None, "voice", True, ip_address=ip_address)
            return True

        self._audit_event("voice_login", user_id, None, "voice", False, f"Low similarity: {similarity:.3f}")
        raise VoiceVerificationError(f"Voice verification failed (similarity: {similarity:.3f})")

    def _generate_voice_embedding(self, audio_data: bytes) -> List[float]:
        """Return a deterministic placeholder vector for repeatable test input."""
        return self._generate_deterministic_embedding(b"voice", audio_data)

    @staticmethod
    def _generate_deterministic_embedding(domain: bytes, sample: bytes) -> List[float]:
        digest = hashlib.shake_256(domain + b"\0" + sample).digest(128)
        return [(value - 127.5) / 127.5 for value in digest]

    # ------------------------------------------------------------------ #
    # WebAuthn / Passkeys                                                  #
    # ------------------------------------------------------------------ #

    def generate_registration_challenge(self, user_id: str, email: str) -> Dict[str, Any]:
        """Generate WebAuthn registration challenge."""
        challenge = secrets.token_bytes(32)
        # Store challenge temporarily (in production, use Redis with TTL)
        self._registration_challenges = getattr(self, '_registration_challenges', {})
        self._registration_challenges[user_id] = {
            'challenge': challenge,
            'email': email,
            'expires_at': datetime.utcnow() + timedelta(minutes=5),
        }

        return {
            'challenge': challenge,
            'rp': {'name': 'RecruitAI', 'id': 'localhost'},
            'user': {
                'id': user_id.encode(),
                'name': email,
                'displayName': email,
            },
            'pubKeyCredParams': [
                {'type': 'public-key', 'alg': -7},  # ES256
                {'type': 'public-key', 'alg': -257},  # RS256
            ],
            'timeout': 60000,
            'attestation': 'none',
            'authenticatorSelection': {
                'authenticatorAttachment': 'platform',
                'requireResidentKey': False,
                'userVerification': 'required',
            },
        }

    def verify_registration(
        self,
        user_id: str,
        attestation_object: bytes,
        client_data_json: bytes,
        ip_address: str = None,
    ) -> WebAuthnCredential:
        """Verify WebAuthn registration attestation."""
        # Get stored challenge
        challenge_data = getattr(self, '_registration_challenges', {}).get(user_id)
        if not challenge_data:
            raise WebAuthnError("No registration challenge found")

        if datetime.utcnow() > challenge_data['expires_at']:
            raise WebAuthnError("Registration challenge expired")

        # TODO: Verify attestation object and extract public key
        # For now, create a placeholder credential
        # In production, use webauthn library to verify attestation

        credential = WebAuthnCredential(
            credential_id=str(uuid.uuid4()),
            user_id=user_id,
            public_key="placeholder_public_key",  # Extract from attestation
            authenticator_type="platform",
            transports=["internal"],
        )
        self._webauthn_credentials[credential.credential_id] = credential
        if user_id not in self._webauthn_by_user:
            self._webauthn_by_user[user_id] = []
        self._webauthn_by_user[user_id].append(credential.credential_id)

        self._audit_event("webauthn_registered", user_id, None, "webauthn", True, ip_address=ip_address)
        return credential

    def generate_login_challenge(self, user_id: str = None) -> Dict[str, Any]:
        """Generate WebAuthn login challenge."""
        challenge = secrets.token_bytes(32)
        allow_credentials = []

        if user_id:
            credential_ids = self._webauthn_by_user.get(user_id, [])
            allow_credentials = [
                {'id': cid, 'type': 'public-key'}
                for cid in credential_ids
            ]

        # Store challenge temporarily
        self._login_challenges = getattr(self, '_login_challenges', {})
        self._login_challenges[challenge.hex()] = {
            'user_id': user_id,
            'expires_at': datetime.utcnow() + timedelta(minutes=5),
        }

        return {
            'challenge': challenge,
            'timeout': 60000,
            'rpId': 'localhost',
            'userVerification': 'required',
            'allowCredentials': allow_credentials,
        }

    def verify_login(
        self,
        credential_id: str,
        authenticator_data: bytes,
        client_data_json: bytes,
        signature: bytes,
        ip_address: str = None,
    ) -> Optional[str]:
        """Verify WebAuthn login assertion. Returns user_id if successful."""
        credential = self._webauthn_credentials.get(credential_id)
        if not credential:
            self._audit_event("webauthn_login", None, None, "webauthn", False, "Credential not found")
            raise WebAuthnError("Credential not found")

        # TODO: Verify signature using stored public key
        # For now, accept all signatures (placeholder)
        # In production, use webauthn library to verify signature

        credential.sign_count += 1
        credential.last_used_at = datetime.utcnow()
        credential.updated_at = datetime.utcnow()

        self._audit_event("webauthn_login", credential.user_id, None, "webauthn", True, ip_address=ip_address)
        return credential.user_id

    # ------------------------------------------------------------------ #
    # Token Issuance                                                      #
    # ------------------------------------------------------------------ #

    def issue_token_pair(self, user: User) -> TokenPair:
        """Issue a JWT token pair for an authenticated user."""
        access_token = self.jwt.create_access_token(
            subject=user.user_id,
            role=user.role,
            email=user.email,
            name=user.name,
        )
        session = self.sessions.create_session(user.user_id)
        return TokenPair(
            access_token=access_token,
            refresh_token=session.refresh_token,
            expires_in=auth_config.access_token_expiry_minutes * 60,
        )

    # ------------------------------------------------------------------ #
    # Encryption Helpers                                                  #
    # ------------------------------------------------------------------ #

    def _encrypt_embedding(self, embedding: List[float]) -> Tuple[str, str]:
        """Encrypt the reusable biometric vector with authenticated AES-GCM."""
        secret = os.environ.get("BIOMETRIC_ENCRYPTION_KEY", "dev-key").encode("utf-8")
        key = hashlib.sha256(secret).digest()
        nonce = secrets.token_bytes(12)
        payload = json.dumps(embedding, separators=(",", ":"), allow_nan=False).encode("utf-8")
        ciphertext = AESGCM(key).encrypt(nonce, payload, None)
        return base64.urlsafe_b64encode(ciphertext).decode("ascii"), nonce.hex()

    def _decrypt_embedding(self, encrypted_hash: str, iv: str) -> List[float]:
        """Authenticate and decrypt a stored biometric vector."""
        secret = os.environ.get("BIOMETRIC_ENCRYPTION_KEY", "dev-key").encode("utf-8")
        key = hashlib.sha256(secret).digest()
        try:
            nonce = bytes.fromhex(iv)
            ciphertext = base64.urlsafe_b64decode(encrypted_hash.encode("ascii"))
            plaintext = AESGCM(key).decrypt(nonce, ciphertext, None)
            embedding = json.loads(plaintext.decode("utf-8"))
        except (ValueError, UnicodeEncodeError, UnicodeDecodeError, json.JSONDecodeError, InvalidTag) as exc:
            raise BiometricError("Biometric template could not be decrypted.") from exc
        if not isinstance(embedding, list) or any(
            isinstance(value, bool) or not isinstance(value, (int, float))
            for value in embedding
        ):
            raise BiometricError("Biometric template is invalid.")
        return [float(value) for value in embedding]

    # ------------------------------------------------------------------ #
    # Audit Logging                                                       #
    # ------------------------------------------------------------------ #

    def _audit_event(
        self,
        event_type: str,
        user_id: Optional[str],
        actor_user_id: Optional[str],
        auth_method: str,
        success: bool,
        error_message: str = None,
        ip_address: str = None,
        user_agent: str = None,
        device_id: str = None,
    ) -> AuthAuditEvent:
        """Log an authentication audit event."""
        event = AuthAuditEvent(
            event_id=str(uuid.uuid4()),
            event_type=event_type,
            user_id=user_id,
            email=None,  # Would resolve from user_id in production
            ip_address=ip_address,
            user_agent=user_agent,
            device_id=device_id,
            auth_method=auth_method,
            success=success,
            error_message=error_message,
        )
        self._audit_events.append(event)
        self.logger.info(
            "Auth audit: %s - user=%s - method=%s - success=%s - ip=%s",
            event_type, user_id, auth_method, success, ip_address
        )
        return event

    def get_audit_events(
        self,
        user_id: str = None,
        event_type: str = None,
        limit: int = 100,
    ) -> List[AuthAuditEvent]:
        """Retrieve audit events with optional filtering."""
        events = self._audit_events
        
        if user_id:
            events = [e for e in events if e.user_id == user_id]
        if event_type:
            events = [e for e in events if e.event_type == event_type]
        
        return events[-limit:]

    # ------------------------------------------------------------------ #
    # Rate Limiting                                                       #
    # ------------------------------------------------------------------ #

    def check_rate_limit(self, ip_address: str, limit: int = 10, window_minutes: int = 5) -> bool:
        """Check if an IP has exceeded the rate limit."""
        now = datetime.utcnow()
        window_start = now - timedelta(minutes=window_minutes)
        
        if ip_address not in self._rate_limits:
            self._rate_limits[ip_address] = []
        
        # Clean old entries
        self._rate_limits[ip_address] = [
            t for t in self._rate_limits[ip_address] if t > window_start
        ]
        
        if len(self._rate_limits[ip_address]) >= limit:
            return False  # Rate limited
        
        self._rate_limits[ip_address].append(now)
        return True

    def get_user_webauthn_credentials(self, user_id: str) -> List[WebAuthnCredential]:
        """Get all WebAuthn credentials for a user."""
        credential_ids = self._webauthn_by_user.get(user_id, [])
        return [
            self._webauthn_credentials[cid]
            for cid in credential_ids
            if cid in self._webauthn_credentials
        ]


# Module-level singleton
biometric_service = BiometricService()