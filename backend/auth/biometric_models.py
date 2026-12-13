"""Biometric authentication models for Phase 13.

Extends the auth layer with support for:
- PIN authentication
- Face recognition
- Voice recognition  
- WebAuthn/Passkeys

All biometric templates are stored encrypted and never in raw form.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional


@dataclass
class PINCredential:
    """Secure PIN credential for a user."""
    
    credential_id: str
    user_id: str
    pin_hash: str  # bcrypt hashed PIN
    salt: str  # additional salt for PIN
    failed_attempts: int = 0
    locked_until: Optional[datetime] = None
    created_at: datetime = field(default_factory=datetime.utcnow)
    updated_at: datetime = field(default_factory=datetime.utcnow)
    last_used_at: Optional[datetime] = None
    
    def to_dict(self, include_secret: bool = False) -> dict:
        data = {
            "credential_id": self.credential_id,
            "user_id": self.user_id,
            "failed_attempts": self.failed_attempts,
            "locked_until": self.locked_until.isoformat() if self.locked_until else None,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
            "last_used_at": self.last_used_at.isoformat() if self.last_used_at else None,
        }
        if include_secret:
            data["pin_hash"] = self.pin_hash
            data["salt"] = self.salt
        return data


@dataclass
class FaceTemplate:
    """Encrypted face embedding template for a user."""
    
    template_id: str
    user_id: str
    embedding_hash: str  # hashed embedding for verification
    embedding_iv: str  # initialization vector for encryption
    algorithm: str = "face_recognition_v1"
    threshold: float = 0.6  # similarity threshold
    quality_score: float = 0.0
    created_at: datetime = field(default_factory=datetime.utcnow)
    updated_at: datetime = field(default_factory=datetime.utcnow)
    last_used_at: Optional[datetime] = None
    metadata: Dict[str, Any] = field(default_factory=dict)
    
    def to_dict(self, include_secret: bool = False) -> dict:
        data = {
            "template_id": self.template_id,
            "user_id": self.user_id,
            "algorithm": self.algorithm,
            "threshold": self.threshold,
            "quality_score": self.quality_score,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
            "last_used_at": self.last_used_at.isoformat() if self.last_used_at else None,
            "metadata": self.metadata,
        }
        if include_secret:
            data["embedding_hash"] = self.embedding_hash
            data["embedding_iv"] = self.embedding_iv
        return data


@dataclass
class VoiceTemplate:
    """Encrypted voice embedding template for a user."""
    
    template_id: str
    user_id: str
    voiceprint_hash: str  # hashed voiceprint for verification
    voiceprint_iv: str  # initialization vector for encryption
    algorithm: str = "voice_recognition_v1"
    threshold: float = 0.7  # similarity threshold
    duration_seconds: float = 0.0
    sample_rate: int = 16000
    created_at: datetime = field(default_factory=datetime.utcnow)
    updated_at: datetime = field(default_factory=datetime.utcnow)
    last_used_at: Optional[datetime] = None
    metadata: Dict[str, Any] = field(default_factory=dict)
    
    def to_dict(self, include_secret: bool = False) -> dict:
        data = {
            "template_id": self.template_id,
            "user_id": self.user_id,
            "algorithm": self.algorithm,
            "threshold": self.threshold,
            "duration_seconds": self.duration_seconds,
            "sample_rate": self.sample_rate,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
            "last_used_at": self.last_used_at.isoformat() if self.last_used_at else None,
            "metadata": self.metadata,
        }
        if include_secret:
            data["voiceprint_hash"] = self.voiceprint_hash
            data["voiceprint_iv"] = self.voiceprint_iv
        return data


@dataclass
class WebAuthnCredential:
    """WebAuthn credential for passkeys/biometric authentication."""
    
    credential_id: str
    user_id: str
    public_key: str  # PEM encoded public key
    sign_count: int = 0
    authenticator_type: str = "platform"  # platform, roaming
    transports: List[str] = field(default_factory=list)  # internal, usb, nfc, ble
    aaguid: Optional[str] = None  # Authenticator GUID
    created_at: datetime = field(default_factory=datetime.utcnow)
    updated_at: datetime = field(default_factory=datetime.utcnow)
    last_used_at: Optional[datetime] = None
    metadata: Dict[str, Any] = field(default_factory=dict)
    
    def to_dict(self, include_secret: bool = False) -> dict:
        data = {
            "credential_id": self.credential_id,
            "user_id": self.user_id,
            "sign_count": self.sign_count,
            "authenticator_type": self.authenticator_type,
            "transports": self.transports,
            "aaguid": self.aaguid,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
            "last_used_at": self.last_used_at.isoformat() if self.last_used_at else None,
            "metadata": self.metadata,
        }
        if include_secret:
            data["public_key"] = self.public_key
        return data


@dataclass
class AuthAuditEvent:
    """Audit log entry for authentication events."""
    
    event_id: str
    event_type: str  # login_success, login_failure, pin_login, face_login, voice_login, webauthn_login, logout
    user_id: Optional[str]
    email: Optional[str]
    ip_address: Optional[str]
    user_agent: Optional[str]
    device_id: Optional[str]
    auth_method: str  # password, pin, face, voice, webauthn
    success: bool
    error_message: Optional[str] = None
    timestamp: datetime = field(default_factory=datetime.utcnow)
    metadata: Dict[str, Any] = field(default_factory=dict)
    
    def to_dict(self) -> dict:
        return {
            "event_id": self.event_id,
            "event_type": self.event_type,
            "user_id": self.user_id,
            "email": self.email,
            "ip_address": self.ip_address,
            "user_agent": self.user_agent,
            "device_id": self.device_id,
            "auth_method": self.auth_method,
            "success": self.success,
            "error_message": self.error_message,
            "timestamp": self.timestamp.isoformat(),
            "metadata": self.metadata,
        }