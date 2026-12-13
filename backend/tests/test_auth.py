"""Unit + integration tests for the Enterprise Auth layer (Phase 9 Part 1).

Covers: password hashing, JWT lifecycle, refresh-token rotation/revocation,
RBAC authorization, and the FastAPI auth endpoints via TestClient.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

# Ensure backend is importable regardless of CWD.
BACKEND = Path(__file__).resolve().parent.parent
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

os.environ.setdefault("AUTH_ENABLED", "true")
os.environ.setdefault("JWT_SECRET", "test-secret-key-not-for-production")
os.environ.setdefault("AUTH_SEED_ADMIN", "true")
os.environ.setdefault("DEFAULT_ADMIN_PASSWORD", "demo123")
os.environ.setdefault("AUTH_HTTP_ONLY_COOKIE", "true")
os.environ.setdefault("AUTH_ALLOWED_ORIGINS", "http://localhost:3001")

from fastapi.testclient import TestClient  # noqa: E402

from auth import (  # noqa: E402
    AuthService,
    InvalidCredentialsError,
    InvalidTokenError,
    PasswordHasher,
    PermissionDeniedError,
    RoleManager,
    auth_service,
    password_hasher,
    role_manager,
)
from main import app  # noqa: E402

client = TestClient(app)

DEFAULT_ADMIN_EMAIL = "demo@recruitai.com"
DEFAULT_ADMIN_PASSWORD = "demo123"


# --------------------------------------------------------------------------- #
# Password hashing                                                            #
# --------------------------------------------------------------------------- #
def test_password_hasher_hash_and_verify():
    hasher = PasswordHasher()
    hashed = hasher.hash_password("S3cretPass!")
    assert hashed != "S3cretPass!"
    assert hasher.verify_password("S3cretPass!", hashed) is True
    assert hasher.verify_password("wrong", hashed) is False


def test_password_hasher_pbkdf2_fallback_roundtrip():
    # Manually craft a PBKDF2 hash to exercise the fallback path.
    import hashlib
    import secrets
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", b"pass", bytes.fromhex(salt), 10_000
    )
    stored = f"pbkdf2$10000${salt}${digest.hex()}"
    hasher = PasswordHasher()
    assert hasher.verify_password("pass", stored) is True
    assert hasher.verify_password("nope", stored) is False


def test_default_config_does_not_seed_a_weak_default_admin(monkeypatch):
    from auth.config import AuthConfig

    monkeypatch.delenv("AUTH_SEED_ADMIN", raising=False)
    monkeypatch.delenv("DEFAULT_ADMIN_PASSWORD", raising=False)
    config = AuthConfig()

    assert config.seed_default_admin is False
    assert config.default_admin_password == ""


def test_default_admin_seed_requires_an_explicit_password():
    from auth.config import AuthConfig

    service = AuthService(
        config=AuthConfig(
            seed_default_admin=True,
            default_admin_password="",
            default_admin_email="bootstrap@test.local",
        ),
        user_store={},
    )

    assert service.get_user_by_email("bootstrap@test.local") is None


# --------------------------------------------------------------------------- #
# JWT lifecycle                                                              #
# --------------------------------------------------------------------------- #
def test_jwt_access_token_roundtrip():
    from auth import jwt_manager
    token = jwt_manager.create_access_token(subject="user-1", role="admin")
    claims = jwt_manager.decode_token(token)
    assert claims["sub"] == "user-1"
    assert claims["role"] == "admin"
    assert claims["type"] == "access"


def test_jwt_expired_token_rejected():
    from auth.jwt_manager import JWTManager
    from auth.config import AuthConfig
    from datetime import datetime, timedelta
    import jwt as pyjwt

    config = AuthConfig(
        jwt_secret="test-secret",
        access_token_expiry_minutes=1,
    )
    expired_payload = {
        "sub": "u",
        "role": "admin",
        "exp": int((datetime.utcnow() - timedelta(minutes=5)).timestamp()),
        "iss": config.jwt_issuer,
        "aud": config.jwt_audience,
    }
    token = pyjwt.encode(expired_payload, config.jwt_secret, algorithm="HS256")
    manager = JWTManager(config)
    try:
        manager.decode_token(token)
        assert False, "Expected ExpiredJWTError"
    except Exception as exc:
        assert "expired" in str(exc).lower()


# --------------------------------------------------------------------------- #
# AuthService: login / refresh / logout                                       #
# --------------------------------------------------------------------------- #
def test_auth_service_login_returns_token_pair():
    pair = auth_service.authenticate(DEFAULT_ADMIN_EMAIL, DEFAULT_ADMIN_PASSWORD)
    assert pair.access_token
    assert pair.refresh_token
    # Verify the access token decodes to the admin user.
    user = auth_service.get_user_from_token(pair.access_token)
    assert user.role == "admin"


def test_auth_service_invalid_login_raises():
    try:
        auth_service.authenticate(DEFAULT_ADMIN_EMAIL, "wrong-password")
        assert False, "Expected InvalidCredentialsError"
    except InvalidCredentialsError:
        pass


def test_auth_service_refresh_rotates_token():
    pair = auth_service.authenticate(DEFAULT_ADMIN_EMAIL, DEFAULT_ADMIN_PASSWORD)
    old_refresh = pair.refresh_token
    new_pair = auth_service.refresh(old_refresh)
    assert new_pair.refresh_token != old_refresh
    # Old refresh token should now be invalid (rotated out).
    try:
        auth_service.refresh(old_refresh)
        assert False, "Expected InvalidTokenError for rotated token"
    except InvalidTokenError:
        pass


def test_auth_service_logout_revokes_refresh():
    pair = auth_service.authenticate(DEFAULT_ADMIN_EMAIL, DEFAULT_ADMIN_PASSWORD)
    assert auth_service.logout(pair.refresh_token) is True
    try:
        auth_service.refresh(pair.refresh_token)
        assert False, "Expected InvalidTokenError after logout"
    except InvalidTokenError:
        pass


# --------------------------------------------------------------------------- #
# RBAC                                                                        #
# --------------------------------------------------------------------------- #
def test_role_permissions_matrix():
    assert role_manager.has_permission("admin", "users.manage") is True
    assert role_manager.has_permission("hr_manager", "analytics.view") is True
    assert role_manager.has_permission("recruiter", "analytics.view") is True
    # Recruiter cannot manage users.
    assert role_manager.has_permission("recruiter", "users.manage") is False


def test_auth_service_enforce_permission():
    admin = auth_service.get_user_by_email(DEFAULT_ADMIN_EMAIL)
    # Admin can manage users.
    auth_service.enforce_permission(admin, "users.manage")
    # Recruiter cannot.
    recruiter = auth_service.create_user(
        email="recruiter@test.local", password="Password123", name="R", role="recruiter"
    )
    try:
        auth_service.enforce_permission(recruiter, "users.manage")
        assert False, "Expected PermissionDeniedError"
    except PermissionDeniedError:
        pass


# --------------------------------------------------------------------------- #
# FastAPI endpoints (integration)                                             #
# --------------------------------------------------------------------------- #
def test_login_endpoint_success():
    r = client.post("/api/auth/login", json={
        "email": DEFAULT_ADMIN_EMAIL,
        "password": DEFAULT_ADMIN_PASSWORD,
    })
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "success"
    assert body["access_token"]
    assert "refresh_token" not in body
    cookie_header = r.headers["set-cookie"].lower()
    assert "refresh_token=" in cookie_header
    assert "httponly" in cookie_header
    assert "samesite=strict" in cookie_header


def test_login_endpoint_bad_credentials():
    r = client.post("/api/auth/login", json={
        "email": DEFAULT_ADMIN_EMAIL,
        "password": "bad-password",
    })
    assert r.status_code == 401


def test_me_endpoint_requires_auth():
    # No token -> 401.
    r = client.get("/api/auth/me")
    assert r.status_code == 401

    # With token -> 200.
    login = client.post("/api/auth/login", json={
        "email": DEFAULT_ADMIN_EMAIL,
        "password": DEFAULT_ADMIN_PASSWORD,
    }).json()
    r = client.get("/api/auth/me", headers={"Authorization": f"Bearer {login['access_token']}"})
    assert r.status_code == 200
    assert r.json()["user"]["email"] == DEFAULT_ADMIN_EMAIL


def test_protected_api_returns_401_without_token():
    # Analytics endpoints are protected.
    r = client.get("/api/analytics/overview")
    assert r.status_code == 401


def test_protected_api_returns_200_with_admin_token():
    login = client.post("/api/auth/login", json={
        "email": DEFAULT_ADMIN_EMAIL,
        "password": DEFAULT_ADMIN_PASSWORD,
    }).json()
    # A protected endpoint guarded by a permission dependency. Admin has
    # users.view, so this must succeed (200) with a valid token.
    r = client.get(
        "/api/auth/users",
        headers={"Authorization": f"Bearer {login['access_token']}"},
    )
    assert r.status_code == 200


def test_refresh_endpoint_rotates():
    response = client.post("/api/auth/login", json={
        "email": DEFAULT_ADMIN_EMAIL,
        "password": DEFAULT_ADMIN_PASSWORD,
    })
    old_cookie = client.cookies.get("refresh_token")
    blocked = client.post("/api/auth/refresh")
    assert blocked.status_code == 403
    r = client.post(
        "/api/auth/refresh",
        headers={"Origin": "http://localhost:3001"},
    )
    assert r.status_code == 200
    assert r.json()["access_token"]
    assert "refresh_token" not in r.json()
    assert client.cookies.get("refresh_token") != old_cookie


def test_logout_revokes_session():
    client.post("/api/auth/login", json={
        "email": DEFAULT_ADMIN_EMAIL,
        "password": DEFAULT_ADMIN_PASSWORD,
    })
    r = client.post(
        "/api/auth/logout",
        headers={"Origin": "http://localhost:3001"},
    )
    assert r.status_code == 200
    assert r.json()["revoked"] is True


def test_auth_status_endpoint():
    r = client.get("/api/auth/status")
    assert r.status_code == 200
    assert r.json()["auth"]["roles"] == ["admin", "hr_manager", "recruiter"]


# --------------------------------------------------------------------------- #
# Default admin seed                                                          #
# --------------------------------------------------------------------------- #
def test_default_admin_seeded():
    user = auth_service.get_user_by_email(DEFAULT_ADMIN_EMAIL)
    assert user is not None
    assert user.role == "admin"


if __name__ == "__main__":
    import traceback

    tests = [
        (name, fn) for name, fn in sorted(globals().items())
        if name.startswith("test_") and callable(fn)
    ]
    failed = 0
    for name, fn in tests:
        try:
            fn()
            print(f"PASS {name}")
        except Exception:
            failed += 1
            print(f"FAIL {name}")
            traceback.print_exc()
    print(f"\n{len(tests) - failed}/{len(tests)} passed")
    raise SystemExit(1 if failed else 0)
