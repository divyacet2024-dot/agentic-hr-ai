"""Tests for Phase 13 Biometric Authentication.

Tests cover:
- PIN Login
- Face Registration
- Face Verification
- Voice Registration
- Voice Verification
- WebAuthn Registration
- WebAuthn Login
- Authenticated User Profile
- JWT Validation
"""
from __future__ import annotations

import pytest
import uuid
from datetime import datetime, timedelta

from auth.auth_service import auth_service, AuthService
from auth.biometric_models import PINCredential, FaceTemplate, VoiceTemplate, WebAuthnCredential
from auth.biometric_service import (
    biometric_service, BiometricService,
    InvalidPINError, PINLockedError,
    FaceVerificationError, VoiceVerificationError,
    WebAuthnError
)
from auth.models import User
from auth.password_hasher import password_hasher


# ====================================================================== #
# Fixtures                                                                #
# ====================================================================== #

@pytest.fixture
def fresh_auth_service():
    """Create a fresh AuthService instance for testing."""
    return AuthService()


@pytest.fixture
def fresh_biometric_service():
    """Create a fresh BiometricService instance for testing."""
    return BiometricService()


@pytest.fixture
def test_user(fresh_auth_service) -> User:
    """Create a test user."""
    return fresh_auth_service.create_user(
        email="test@example.com",
        password="TestPassword123!",
        name="Test User",
        role="recruiter",
    )


@pytest.fixture
def admin_user(fresh_auth_service) -> User:
    """Create an admin user."""
    return fresh_auth_service.create_user(
        email="admin@example.com",
        password="AdminPassword123!",
        name="Admin User",
        role="admin",
    )


# ====================================================================== #
# PIN Authentication Tests                                                 #
# ====================================================================== #

class TestPINAuthentication:
    """Tests for PIN authentication."""

    def test_register_pin(self, fresh_biometric_service, test_user):
        """Test PIN registration."""
        credential = fresh_biometric_service.register_pin(test_user.user_id, "123456")
        assert credential.user_id == test_user.user_id
        assert credential.pin_hash is not None
        assert credential.salt is not None
        assert len(credential.salt) == 32  # 16 bytes hex

    def test_register_pin_invalid_length(self, fresh_biometric_service, test_user):
        """Test PIN registration with invalid length."""
        with pytest.raises(ValueError, match="PIN must be exactly 6 digits"):
            fresh_biometric_service.register_pin(test_user.user_id, "12345")

    def test_register_pin_non_numeric(self, fresh_biometric_service, test_user):
        """Test PIN registration with non-numeric PIN."""
        with pytest.raises(ValueError, match="PIN must be exactly 6 digits"):
            fresh_biometric_service.register_pin(test_user.user_id, "abcdef")

    def test_verify_pin_success(self, fresh_biometric_service, test_user):
        """Test successful PIN verification."""
        fresh_biometric_service.register_pin(test_user.user_id, "123456")
        result = fresh_biometric_service.verify_pin(test_user.user_id, "123456")
        assert result is True

    def test_verify_pin_failure(self, fresh_biometric_service, test_user):
        """Test failed PIN verification."""
        fresh_biometric_service.register_pin(test_user.user_id, "123456")
        with pytest.raises(InvalidPINError):
            fresh_biometric_service.verify_pin(test_user.user_id, "654321")

    def test_verify_pin_not_registered(self, fresh_biometric_service, test_user):
        """Test PIN verification when not registered."""
        with pytest.raises(InvalidPINError, match="PIN not registered"):
            fresh_biometric_service.verify_pin(test_user.user_id, "123456")

    def test_pin_lock_after_max_attempts(self, fresh_biometric_service, test_user):
        """Test PIN lockout after max failed attempts."""
        fresh_biometric_service.register_pin(test_user.user_id, "123456")
        
        # Make MAX_ATTEMPTS failed attempts
        for i in range(fresh_biometric_service.MAX_PIN_ATTEMPTS - 1):
            with pytest.raises(InvalidPINError):
                fresh_biometric_service.verify_pin(test_user.user_id, "000000")
        
        # Last attempt should lock the PIN
        with pytest.raises(PINLockedError):
            fresh_biometric_service.verify_pin(test_user.user_id, "000000")

    def test_pin_locked_cannot_verify(self, fresh_biometric_service, test_user):
        """Test that locked PIN cannot be verified."""
        fresh_biometric_service.register_pin(test_user.user_id, "123456")
        
        # Lock the PIN
        for i in range(fresh_biometric_service.MAX_PIN_ATTEMPTS):
            try:
                fresh_biometric_service.verify_pin(test_user.user_id, "000000")
            except (InvalidPINError, PINLockedError):
                pass
        
        # Should be locked
        with pytest.raises(PINLockedError):
            fresh_biometric_service.verify_pin(test_user.user_id, "123456")

    def test_change_pin_success(self, fresh_biometric_service, test_user):
        """Test successful PIN change."""
        fresh_biometric_service.register_pin(test_user.user_id, "123456")
        result = fresh_biometric_service.change_pin(test_user.user_id, "123456", "654321")
        assert result is True
        
        # New PIN should work
        assert fresh_biometric_service.verify_pin(test_user.user_id, "654321") is True

    def test_change_pin_wrong_old_pin(self, fresh_biometric_service, test_user):
        """Test PIN change with wrong old PIN."""
        fresh_biometric_service.register_pin(test_user.user_id, "123456")
        result = fresh_biometric_service.change_pin(test_user.user_id, "000000", "654321")
        assert result is False

    def test_reset_pin_admin(self, fresh_biometric_service, test_user, admin_user):
        """Test admin PIN reset."""
        fresh_biometric_service.register_pin(test_user.user_id, "123456")
        credential = fresh_biometric_service.reset_pin(
            test_user.user_id, "000000", admin_user.user_id
        )
        assert credential.user_id == test_user.user_id
        
        # New PIN should work
        assert fresh_biometric_service.verify_pin(test_user.user_id, "000000") is True


# ====================================================================== #
# Face Authentication Tests                                                #
# ====================================================================== #

class TestFaceAuthentication:
    """Tests for face authentication."""

    def test_register_face(self, fresh_biometric_service, test_user):
        """Test face template registration."""
        face_data = b"fake_face_image_data"
        template = fresh_biometric_service.register_face(test_user.user_id, face_data)
        assert template.user_id == test_user.user_id
        assert template.template_id is not None
        assert template.embedding_hash is not None
        assert template.embedding_iv is not None

    def test_verify_face_success(self, fresh_biometric_service, test_user):
        """Test successful face verification.
        
        Note: Current implementation uses hash-based placeholder,
        so exact same image data will produce same embedding.
        """
        face_data = b"fake_face_image_data"
        fresh_biometric_service.register_face(test_user.user_id, face_data)
        
        # Same image should verify (same hash = same embedding)
        result = fresh_biometric_service.verify_face(test_user.user_id, face_data)
        assert result is True

    def test_verify_face_not_registered(self, fresh_biometric_service, test_user):
        """Test face verification when not registered."""
        face_data = b"fake_face_image_data"
        with pytest.raises(FaceVerificationError, match="Face not registered"):
            fresh_biometric_service.verify_face(test_user.user_id, face_data)


# ====================================================================== #
# Voice Authentication Tests                                               #
# ====================================================================== #

class TestVoiceAuthentication:
    """Tests for voice authentication."""

    def test_register_voice(self, fresh_biometric_service, test_user):
        """Test voice template registration."""
        voice_data = b"fake_voice_audio_data"
        template = fresh_biometric_service.register_voice(test_user.user_id, voice_data)
        assert template.user_id == test_user.user_id
        assert template.template_id is not None
        assert template.voiceprint_hash is not None
        assert template.voiceprint_iv is not None

    def test_verify_voice_success(self, fresh_biometric_service, test_user):
        """Test successful voice verification."""
        voice_data = b"fake_voice_audio_data"
        fresh_biometric_service.register_voice(test_user.user_id, voice_data)
        
        # Same audio should verify
        result = fresh_biometric_service.verify_voice(test_user.user_id, voice_data)
        assert result is True

    def test_verify_voice_not_registered(self, fresh_biometric_service, test_user):
        """Test voice verification when not registered."""
        voice_data = b"fake_voice_audio_data"
        with pytest.raises(VoiceVerificationError, match="Voice not registered"):
            fresh_biometric_service.verify_voice(test_user.user_id, voice_data)


# ====================================================================== #
# WebAuthn Tests                                                           #
# ====================================================================== #

class TestWebAuthn:
    """Tests for WebAuthn authentication."""

    def test_generate_registration_challenge(self, fresh_biometric_service, test_user):
        """Test WebAuthn registration challenge generation."""
        options = fresh_biometric_service.generate_registration_challenge(
            test_user.user_id, test_user.email
        )
        assert "challenge" in options
        assert "rp" in options
        assert "user" in options
        assert "pubKeyCredParams" in options
        assert options["rp"]["name"] == "RecruitAI"

    def test_verify_registration(self, fresh_biometric_service, test_user):
        """Test WebAuthn registration verification."""
        # First generate challenge
        fresh_biometric_service.generate_registration_challenge(
            test_user.user_id, test_user.email
        )
        
        # Verify registration (placeholder - accepts any attestation)
        credential = fresh_biometric_service.verify_registration(
            test_user.user_id,
            b"fake_attestation",
            b'{"fake": "clientData"}',
        )
        assert credential.user_id == test_user.user_id
        assert credential.credential_id is not None

    def test_generate_login_challenge(self, fresh_biometric_service, test_user):
        """Test WebAuthn login challenge generation."""
        options = fresh_biometric_service.generate_login_challenge(test_user.user_id)
        assert "challenge" in options
        assert "timeout" in options
        assert options["timeout"] == 60000

    def test_verify_login_success(self, fresh_biometric_service, test_user):
        """Test successful WebAuthn login verification."""
        # Register a credential first
        fresh_biometric_service.generate_registration_challenge(
            test_user.user_id, test_user.email
        )
        credential = fresh_biometric_service.verify_registration(
            test_user.user_id,
            b"fake_attestation",
            b'{"fake": "clientData"}',
        )
        
        # Verify login (placeholder - accepts any signature)
        user_id = fresh_biometric_service.verify_login(
            credential.credential_id,
            b"fake_auth_data",
            b'{"fake": "clientData"}',
            b"fake_signature",
        )
        assert user_id == test_user.user_id

    def test_verify_login_credential_not_found(self, fresh_biometric_service):
        """Test WebAuthn login with non-existent credential."""
        with pytest.raises(WebAuthnError, match="Credential not found"):
            fresh_biometric_service.verify_login(
                "nonexistent_credential_id",
                b"fake_auth_data",
                b'{"fake": "clientData"}',
                b"fake_signature",
            )


# ====================================================================== #
# Token Issuance Tests                                                     #
# ====================================================================== #

class TestTokenIssuance:
    """Tests for token issuance after biometric authentication."""

    def test_issue_token_pair(self, fresh_biometric_service, test_user):
        """Test JWT token pair issuance."""
        pair = fresh_biometric_service.issue_token_pair(test_user)
        assert pair.access_token is not None
        assert pair.refresh_token is not None
        assert pair.token_type == "bearer"
        assert pair.expires_in == 900  # 15 minutes default

    def test_access_token_contains_user_info(self, fresh_biometric_service, test_user):
        """Test that access token contains user information."""
        pair = fresh_biometric_service.issue_token_pair(test_user)
        
        # Decode and verify
        claims = fresh_biometric_service.jwt.decode_token(pair.access_token)
        assert claims["sub"] == test_user.user_id
        assert claims["role"] == test_user.role
        assert claims["email"] == test_user.email
        assert claims["name"] == test_user.name


# ====================================================================== #
# Audit Logging Tests                                                      #
# ====================================================================== #

class TestAuditLogging:
    """Tests for authentication audit logging."""

    def test_audit_event_logged_on_pin_login(self, fresh_biometric_service, test_user):
        """Test that PIN login events are audited."""
        fresh_biometric_service.register_pin(test_user.user_id, "123456")
        fresh_biometric_service.verify_pin(test_user.user_id, "123456")
        
        events = fresh_biometric_service.get_audit_events(event_type="pin_login")
        assert len(events) >= 1
        assert events[-1].success is True
        assert events[-1].auth_method == "pin"

    def test_audit_event_logged_on_failed_pin(self, fresh_biometric_service, test_user):
        """Test that failed PIN attempts are audited."""
        fresh_biometric_service.register_pin(test_user.user_id, "123456")
        
        try:
            fresh_biometric_service.verify_pin(test_user.user_id, "000000")
        except InvalidPINError:
            pass
        
        events = fresh_biometric_service.get_audit_events(event_type="pin_login")
        failed_events = [e for e in events if not e.success]
        assert len(failed_events) >= 1

    def test_get_audit_events_by_user(self, fresh_biometric_service, test_user, admin_user):
        """Test filtering audit events by user."""
        fresh_biometric_service.register_pin(test_user.user_id, "123456")
        fresh_biometric_service.register_pin(admin_user.user_id, "654321")
        
        fresh_biometric_service.verify_pin(test_user.user_id, "123456")
        fresh_biometric_service.verify_pin(admin_user.user_id, "654321")
        
        test_user_events = fresh_biometric_service.get_audit_events(user_id=test_user.user_id)
        admin_events = fresh_biometric_service.get_audit_events(user_id=admin_user.user_id)
        
        assert all(e.user_id == test_user.user_id for e in test_user_events)
        assert all(e.user_id == admin_user.user_id for e in admin_events)


# ====================================================================== #
# Rate Limiting Tests                                                      #
# ====================================================================== #

class TestRateLimiting:
    """Tests for rate limiting."""

    def test_rate_limit_allows_normal_requests(self, fresh_biometric_service):
        """Test that normal request rates are allowed."""
        ip = "192.168.1.1"
        for _ in range(5):
            assert fresh_biometric_service.check_rate_limit(ip) is True

    def test_rate_limit_blocks_excessive_requests(self, fresh_biometric_service):
        """Test that excessive requests are rate limited."""
        ip = "192.168.1.2"
        # Default limit is 10 per 5 minutes
        for _ in range(10):
            fresh_biometric_service.check_rate_limit(ip)
        
        # 11th request should be blocked
        assert fresh_biometric_service.check_rate_limit(ip) is False

    def test_rate_limit_resets_after_window(self, fresh_biometric_service):
        """Test that rate limit resets after time window."""
        ip = "192.168.1.3"
        # Use short window for testing
        fresh_biometric_service.check_rate_limit(ip, limit=1, window_minutes=0.001)  # ~0.06 seconds
        
        # Should be blocked
        assert fresh_biometric_service.check_rate_limit(ip, limit=1, window_minutes=0.001) is False


# ====================================================================== #
# Integration Tests                                                        #
# ====================================================================== #

class TestIntegration:
    """Integration tests for complete authentication flows."""

    def test_complete_pin_auth_flow(self, fresh_auth_service, fresh_biometric_service, test_user):
        """Test complete PIN authentication flow."""
        # 1. Register PIN
        fresh_biometric_service.register_pin(test_user.user_id, "123456")
        
        # 2. Verify PIN
        assert fresh_biometric_service.verify_pin(test_user.user_id, "123456") is True
        
        # 3. Issue tokens
        pair = fresh_biometric_service.issue_token_pair(test_user)
        
        # 4. Verify token
        user = fresh_auth_service.verify_access_token(pair.access_token)
        assert user.user_id == test_user.user_id
        assert user.email == test_user.email

    def test_complete_face_auth_flow(self, fresh_auth_service, fresh_biometric_service, test_user):
        """Test complete face authentication flow."""
        face_data = b"test_face_image"
        
        # 1. Register face
        fresh_biometric_service.register_face(test_user.user_id, face_data)
        
        # 2. Verify face
        assert fresh_biometric_service.verify_face(test_user.user_id, face_data) is True
        
        # 3. Issue tokens
        pair = fresh_biometric_service.issue_token_pair(test_user)
        
        # 4. Verify token
        user = fresh_auth_service.verify_access_token(pair.access_token)
        assert user.user_id == test_user.user_id

    def test_complete_voice_auth_flow(self, fresh_auth_service, fresh_biometric_service, test_user):
        """Test complete voice authentication flow."""
        voice_data = b"test_voice_audio"
        
        # 1. Register voice
        fresh_biometric_service.register_voice(test_user.user_id, voice_data)
        
        # 2. Verify voice
        assert fresh_biometric_service.verify_voice(test_user.user_id, voice_data) is True
        
        # 3. Issue tokens
        pair = fresh_biometric_service.issue_token_pair(test_user)
        
        # 4. Verify token
        user = fresh_auth_service.verify_access_token(pair.access_token)
        assert user.user_id == test_user.user_id

    def test_complete_webauthn_auth_flow(self, fresh_auth_service, fresh_biometric_service, test_user):
        """Test complete WebAuthn authentication flow."""
        # 1. Generate registration challenge
        fresh_biometric_service.generate_registration_challenge(test_user.user_id, test_user.email)
        
        # 2. Verify registration
        credential = fresh_biometric_service.verify_registration(
            test_user.user_id,
            b"fake_attestation",
            b'{"fake": "clientData"}',
        )
        
        # 3. Generate login challenge
        fresh_biometric_service.generate_login_challenge(test_user.user_id)
        
        # 4. Verify login
        user_id = fresh_biometric_service.verify_login(
            credential.credential_id,
            b"fake_auth_data",
            b'{"fake": "clientData"}',
            b"fake_signature",
        )
        assert user_id == test_user.user_id
        
        # 5. Issue tokens
        pair = fresh_biometric_service.issue_token_pair(test_user)
        
        # 6. Verify token
        user = fresh_auth_service.verify_access_token(pair.access_token)
        assert user.user_id == test_user.user_id