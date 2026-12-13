"""Authentication & Authorization API endpoints (Phase 9 Part 1 + Phase 13 Biometric).

Public auth surface (NOT protected by auth dependencies):
  - POST /api/auth/login      : exchange credentials for a token pair
  - POST /api/auth/refresh    : rotate a refresh token, issue new access token
  - POST /api/auth/logout     : revoke a refresh token (session)

  # Biometric Authentication (Phase 13)
  - POST /api/auth/pin/login           : authenticate with PIN
  - POST /api/auth/pin/register        : register a new PIN (authenticated)
  - POST /api/auth/pin/change          : change PIN (authenticated)
  - POST /api/auth/pin/reset           : reset PIN (admin only)
  - POST /api/auth/face/register       : register face template (authenticated)
  - POST /api/auth/face/verify         : verify face for login
  - POST /api/auth/voice/register      : register voice template (authenticated)
  - POST /api/auth/voice/verify        : verify voice for login
  - POST /api/auth/webauthn/register/options    : get WebAuthn registration options
  - POST /api/auth/webauthn/register/verify     : verify WebAuthn registration
  - POST /api/auth/webauthn/login/options       : get WebAuthn login challenge
  - POST /api/auth/webauthn/login/verify        : verify WebAuthn login assertion

Authenticated endpoints (require a valid Bearer token):
  - GET  /api/auth/me         : current user + permissions
  - GET  /api/auth/users      : list users (admin)
  - POST /api/auth/users      : create user (admin)
  - PATCH /api/auth/users/{id}/role : change role (admin)
  - POST /api/auth/users/{id}/deactivate : deactivate user (admin)
  - GET  /api/auth/audit      : get audit events (admin)

These endpoints are additive; they do NOT change any existing API contract.
"""
from __future__ import annotations

import base64
import logging
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Cookie, Depends, File, Header, HTTPException, Request, Response, status, UploadFile
from fastapi.responses import JSONResponse

from auth import (
    AuthError,
    InvalidCredentialsError,
    InvalidTokenError,
    PermissionDeniedError,
    auth_service,
    get_current_user,
    require_permissions,
)
from auth.config import auth_config
from auth.biometric_service import (
    biometric_service,
    FaceVerificationError,
    InvalidPINError,
    PINLockedError,
    VoiceVerificationError,
    WebAuthnError,
)
from auth.models import User
from auth.schemas import (
    LoginRequest,
    MeResponse,
    RefreshRequest,
    TokenResponse,
    UserCreateRequest,
    UserResponse,
    UserUpdateRoleRequest,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/auth", tags=["Authentication"])


def _to_user_response(user: User) -> Dict[str, Any]:
    return user.to_dict()


def _token_response(pair, user: User, response: Response) -> Dict[str, Any]:
    """Return access credentials and keep refresh credentials out of JS by default."""
    payload = {
        "status": "success",
        "access_token": pair.access_token,
        "token_type": pair.token_type,
        "expires_in": pair.expires_in,
        "user": _to_user_response(user),
    }
    if auth_config.use_http_only_cookie:
        response.set_cookie(
            key="refresh_token",
            value=pair.refresh_token,
            max_age=auth_config.refresh_token_expiry_days * 24 * 60 * 60,
            httponly=True,
            secure=auth_config.cookie_secure,
            samesite="strict",
            path="/api/auth",
        )
    else:
        payload["refresh_token"] = pair.refresh_token
    return payload


def _clear_refresh_cookie(response: Response) -> None:
    if auth_config.use_http_only_cookie:
        response.delete_cookie(
            key="refresh_token",
            httponly=True,
            secure=auth_config.cookie_secure,
            samesite="strict",
            path="/api/auth",
        )


def _validate_cookie_origin(request: Request, refresh_cookie: Optional[str]) -> None:
    if not auth_config.use_http_only_cookie or not refresh_cookie:
        return
    origin = (request.headers.get("origin") or "").rstrip("/")
    if origin not in auth_config.cookie_allowed_origins:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Untrusted origin for cookie-authenticated request.",
        )


@router.post("/login", response_model=None)
async def login(request: LoginRequest, response: Response):
    """Authenticate a user and return an access + refresh token pair."""
    try:
        pair = auth_service.authenticate(request.email, request.password)
        user = auth_service.get_user_by_email(request.email)
        return _token_response(pair, user, response) if user else JSONResponse(
            status_code=status.HTTP_401_UNAUTHORIZED,
            content={"status": "error", "message": "Invalid email or password"},
        )
    except InvalidCredentialsError as exc:
        return JSONResponse(
            status_code=status.HTTP_401_UNAUTHORIZED,
            content={"status": "error", "message": str(exc)},
        )
    except Exception as exc:
        logger.exception("Login failed: %s", exc)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"status": "error", "message": "Login failed.", "details": str(exc)},
        )


@router.post("/refresh", response_model=None)
async def refresh(
    request: Request,
    response: Response,
    body: Optional[RefreshRequest] = None,
    refresh_cookie: Optional[str] = Cookie(default=None, alias="refresh_token"),
):
    """Rotate a refresh token and issue a new access token."""
    _validate_cookie_origin(request, refresh_cookie)
    try:
        token = refresh_cookie or (body.refresh_token if body else None)
        if not token:
            raise InvalidTokenError("A refresh token is required")
        pair = auth_service.refresh(token)
        user = auth_service.get_user(auth_service.jwt.decode_token(pair.access_token).get("sub", ""))
        if user is None:
            raise InvalidTokenError("User account not found or inactive")
        return _token_response(pair, user, response)
    except InvalidTokenError as exc:
        error_response = JSONResponse(
            status_code=status.HTTP_401_UNAUTHORIZED,
            content={"status": "error", "message": str(exc)},
        )
        _clear_refresh_cookie(error_response)
        return error_response
    except Exception as exc:
        logger.exception("Refresh failed: %s", exc)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"status": "error", "message": "Refresh failed.", "details": str(exc)},
        )


@router.post("/logout", response_model=None)
async def logout(
    request: Request,
    response: Response,
    refresh_cookie: Optional[str] = Cookie(default=None, alias="refresh_token"),
    refresh_token: str = Header(default="", alias="X-Refresh-Token"),
    body: Optional[Dict[str, Any]] = None,
):
    """Revoke a session/refresh token (logout)."""
    _validate_cookie_origin(request, refresh_cookie)
    try:
        # Accept the token from the header or the JSON body.
        token = refresh_cookie or refresh_token
        if body and body.get("refresh_token"):
            token = body.get("refresh_token")
        if not token:
            error_response = JSONResponse(
                status_code=status.HTTP_400_BAD_REQUEST,
                content={"status": "error", "message": "refresh_token is required."},
            )
            _clear_refresh_cookie(error_response)
            return error_response
        revoked = auth_service.logout(token)
        _clear_refresh_cookie(response)
        return {"status": "success", "revoked": revoked}
    except Exception as exc:
        logger.exception("Logout failed: %s", exc)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"status": "error", "message": "Logout failed.", "details": str(exc)},
        )


@router.get("/me", response_model=None)
async def me(user: User = Depends(get_current_user)):
    """Return the currently authenticated user + their permissions."""
    permissions = auth_service.roles.permissions_for(user.role)
    return {
        "status": "success",
        "user": _to_user_response(user),
        "permissions": permissions,
    }


@router.get("/users", response_model=None, dependencies=[Depends(require_permissions(["users.view"]))])
async def list_users():
    """List all users (admin / hr_manager)."""
    try:
        users = auth_service.list_users()
        return {
            "status": "success",
            "users": [_to_user_response(u) for u in users],
        }
    except Exception as exc:
        logger.exception("List users failed: %s", exc)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"status": "error", "message": "Failed to list users.", "details": str(exc)},
        )


@router.post("/users", response_model=None, dependencies=[Depends(require_permissions(["users.manage"]))])
async def create_user(request: UserCreateRequest):
    """Create a new user (admin only)."""
    try:
        user = auth_service.create_user(
            email=request.email,
            password=request.password,
            name=request.name,
            role=request.role,
        )
        return {"status": "success", "user": _to_user_response(user)}
    except ValueError as exc:
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content={"status": "error", "message": str(exc)},
        )
    except Exception as exc:
        logger.exception("Create user failed: %s", exc)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"status": "error", "message": "Failed to create user.", "details": str(exc)},
        )


@router.patch("/users/{user_id}/role", response_model=None, dependencies=[Depends(require_permissions(["users.manage"]))])
async def update_user_role(user_id: str, request: UserUpdateRoleRequest):
    """Change a user's role (admin only)."""
    try:
        user = auth_service.update_user_role(user_id, request.role)
        if user is None:
            return JSONResponse(
                status_code=status.HTTP_404_NOT_FOUND,
                content={"status": "error", "message": "User not found."},
            )
        return {"status": "success", "user": _to_user_response(user)}
    except ValueError as exc:
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content={"status": "error", "message": str(exc)},
        )
    except Exception as exc:
        logger.exception("Update role failed: %s", exc)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"status": "error", "message": "Failed to update role.", "details": str(exc)},
        )


@router.post("/users/{user_id}/deactivate", response_model=None, dependencies=[Depends(require_permissions(["users.manage"]))])
async def deactivate_user(user_id: str):
    """Deactivate a user and revoke sessions (admin only)."""
    try:
        user = auth_service.deactivate_user(user_id)
        if user is None:
            return JSONResponse(
                status_code=status.HTTP_404_NOT_FOUND,
                content={"status": "error", "message": "User not found."},
            )
        return {"status": "success", "user": _to_user_response(user)}
    except Exception as exc:
        logger.exception("Deactivate user failed: %s", exc)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"status": "error", "message": "Failed to deactivate user.", "details": str(exc)},
        )


@router.get("/status", response_model=None)
async def auth_status():
    """Return auth configuration status (no secrets)."""
    try:
        return {"status": "success", "auth": auth_service.status()}
    except Exception as exc:
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"status": "error", "message": str(exc)},
        )


# ====================================================================== #
# Biometric Authentication Endpoints (Phase 13)                          #
# ====================================================================== #

# --- PIN Authentication --- #

@router.post("/pin/login", response_model=None)
async def pin_login(request: Request, response: Response, pin_data: Dict[str, Any]):
    """Authenticate with PIN.
    
    Request body:
    {
        "employee_id": "user_id or email",
        "pin": "123456"
    }
    """
    try:
        # Rate limiting
        client_ip = request.client.host
        if not biometric_service.check_rate_limit(client_ip):
            return JSONResponse(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                content={"status": "error", "message": "Too many attempts. Please try again later."},
            )

        employee_id = pin_data.get("employee_id", "")
        pin = pin_data.get("pin", "")

        if not employee_id or not pin:
            return JSONResponse(
                status_code=status.HTTP_400_BAD_REQUEST,
                content={"status": "error", "message": "employee_id and pin are required."},
            )

        # Resolve user
        user = auth_service.get_user_by_email(employee_id)
        if not user:
            user = auth_service.get_user(employee_id)
        
        if not user or not user.is_active:
            return JSONResponse(
                status_code=status.HTTP_401_UNAUTHORIZED,
                content={"status": "error", "message": "Invalid credentials."},
            )

        # Verify PIN
        biometric_service.verify_pin(user.user_id, pin, ip_address=client_ip)

        # Issue tokens
        pair = biometric_service.issue_token_pair(user)
        return _token_response(pair, user, response)

    except PINLockedError as exc:
        return JSONResponse(
            status_code=status.HTTP_423_LOCKED,
            content={"status": "error", "message": str(exc)},
        )
    except InvalidPINError as exc:
        return JSONResponse(
            status_code=status.HTTP_401_UNAUTHORIZED,
            content={"status": "error", "message": str(exc)},
        )
    except Exception as exc:
        logger.exception("PIN login failed: %s", exc)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"status": "error", "message": "PIN authentication failed.", "details": str(exc)},
        )


@router.post("/pin/register", response_model=None, dependencies=[Depends(get_current_user)])
async def register_pin(request: Dict[str, Any], user: User = Depends(get_current_user)):
    """Register a PIN for the authenticated user."""
    try:
        pin = request.get("pin", "")
        if not pin:
            return JSONResponse(
                status_code=status.HTTP_400_BAD_REQUEST,
                content={"status": "error", "message": "PIN is required."},
            )

        credential = biometric_service.register_pin(user.user_id, pin)
        return {
            "status": "success",
            "message": "PIN registered successfully.",
            "credential_id": credential.credential_id,
        }
    except ValueError as exc:
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content={"status": "error", "message": str(exc)},
        )
    except Exception as exc:
        logger.exception("PIN registration failed: %s", exc)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"status": "error", "message": "PIN registration failed.", "details": str(exc)},
        )


@router.post("/pin/change", response_model=None, dependencies=[Depends(get_current_user)])
async def change_pin(request: Dict[str, Any], user: User = Depends(get_current_user)):
    """Change PIN for the authenticated user."""
    try:
        old_pin = request.get("old_pin", "")
        new_pin = request.get("new_pin", "")

        if not old_pin or not new_pin:
            return JSONResponse(
                status_code=status.HTTP_400_BAD_REQUEST,
                content={"status": "error", "message": "old_pin and new_pin are required."},
            )

        success = biometric_service.change_pin(user.user_id, old_pin, new_pin)
        if success:
            return {"status": "success", "message": "PIN changed successfully."}
        else:
            return JSONResponse(
                status_code=status.HTTP_401_UNAUTHORIZED,
                content={"status": "error", "message": "Invalid old PIN."},
            )
    except Exception as exc:
        logger.exception("PIN change failed: %s", exc)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"status": "error", "message": "PIN change failed.", "details": str(exc)},
        )


@router.post("/pin/reset", response_model=None, dependencies=[Depends(require_permissions(["users.manage"]))])
async def reset_pin(user_id: str, request: Dict[str, Any], admin: User = Depends(get_current_user)):
    """Reset a user's PIN (admin only)."""
    try:
        new_pin = request.get("pin", "")
        if not new_pin:
            return JSONResponse(
                status_code=status.HTTP_400_BAD_REQUEST,
                content={"status": "error", "message": "PIN is required."},
            )

        credential = biometric_service.reset_pin(user_id, new_pin, admin.user_id)
        return {
            "status": "success",
            "message": "PIN reset successfully.",
            "credential_id": credential.credential_id,
        }
    except Exception as exc:
        logger.exception("PIN reset failed: %s", exc)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"status": "error", "message": "PIN reset failed.", "details": str(exc)},
        )


# --- Face Authentication --- #

@router.post("/face/register", response_model=None, dependencies=[Depends(get_current_user)])
async def register_face(
    face_image: UploadFile = File(...),
    user: User = Depends(get_current_user),
):
    """Register face template for the authenticated user."""
    try:
        image_data = await face_image.read()
        if not image_data:
            return JSONResponse(
                status_code=status.HTTP_400_BAD_REQUEST,
                content={"status": "error", "message": "Face image is required."},
            )

        template = biometric_service.register_face(user.user_id, image_data)
        return {
            "status": "success",
            "message": "Face registered successfully.",
            "template_id": template.template_id,
            "algorithm": template.algorithm,
        }
    except Exception as exc:
        logger.exception("Face registration failed: %s", exc)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"status": "error", "message": "Face registration failed.", "details": str(exc)},
        )


@router.post("/face/verify", response_model=None)
async def verify_face(
    request: Request,
    response: Response,
    face_image: UploadFile = File(...),
    user_id: str = None,
):
    """Verify face for login.
    
    Note: user_id can be provided if the user identifies themselves first,
    or the system can attempt to identify from the face (requires additional ML).
    """
    try:
        # Rate limiting
        client_ip = request.client.host
        if not biometric_service.check_rate_limit(client_ip):
            return JSONResponse(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                content={"status": "error", "message": "Too many attempts. Please try again later."},
            )

        image_data = await face_image.read()
        if not image_data:
            return JSONResponse(
                status_code=status.HTTP_400_BAD_REQUEST,
                content={"status": "error", "message": "Face image is required."},
            )

        if not user_id:
            return JSONResponse(
                status_code=status.HTTP_400_BAD_REQUEST,
                content={"status": "error", "message": "user_id is required for face verification."},
            )

        user = auth_service.get_user(user_id)
        if not user or not user.is_active:
            return JSONResponse(
                status_code=status.HTTP_404_NOT_FOUND,
                content={"status": "error", "message": "User not found."},
            )

        # Verify face
        biometric_service.verify_face(user.user_id, image_data, ip_address=client_ip)

        # Issue tokens
        pair = biometric_service.issue_token_pair(user)
        return _token_response(pair, user, response)

    except FaceVerificationError as exc:
        return JSONResponse(
            status_code=status.HTTP_401_UNAUTHORIZED,
            content={"status": "error", "message": str(exc)},
        )
    except Exception as exc:
        logger.exception("Face verification failed: %s", exc)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"status": "error", "message": "Face verification failed.", "details": str(exc)},
        )


# --- Voice Authentication --- #

@router.post("/voice/register", response_model=None, dependencies=[Depends(get_current_user)])
async def register_voice(
    voice_recording: UploadFile = File(...),
    user: User = Depends(get_current_user),
):
    """Register voice template for the authenticated user."""
    try:
        audio_data = await voice_recording.read()
        if not audio_data:
            return JSONResponse(
                status_code=status.HTTP_400_BAD_REQUEST,
                content={"status": "error", "message": "Voice recording is required."},
            )

        template = biometric_service.register_voice(user.user_id, audio_data)
        return {
            "status": "success",
            "message": "Voice registered successfully.",
            "template_id": template.template_id,
            "algorithm": template.algorithm,
            "duration_seconds": template.duration_seconds,
        }
    except Exception as exc:
        logger.exception("Voice registration failed: %s", exc)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"status": "error", "message": "Voice registration failed.", "details": str(exc)},
        )


@router.post("/voice/verify", response_model=None)
async def verify_voice(
    request: Request,
    response: Response,
    voice_recording: UploadFile = File(...),
    user_id: str = None,
):
    """Verify voice for login."""
    try:
        # Rate limiting
        client_ip = request.client.host
        if not biometric_service.check_rate_limit(client_ip):
            return JSONResponse(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                content={"status": "error", "message": "Too many attempts. Please try again later."},
            )

        audio_data = await voice_recording.read()
        if not audio_data:
            return JSONResponse(
                status_code=status.HTTP_400_BAD_REQUEST,
                content={"status": "error", "message": "Voice recording is required."},
            )

        if not user_id:
            return JSONResponse(
                status_code=status.HTTP_400_BAD_REQUEST,
                content={"status": "error", "message": "user_id is required for voice verification."},
            )

        user = auth_service.get_user(user_id)
        if not user or not user.is_active:
            return JSONResponse(
                status_code=status.HTTP_404_NOT_FOUND,
                content={"status": "error", "message": "User not found."},
            )

        # Verify voice
        biometric_service.verify_voice(user.user_id, audio_data, ip_address=client_ip)

        # Issue tokens
        pair = biometric_service.issue_token_pair(user)
        return _token_response(pair, user, response)

    except VoiceVerificationError as exc:
        return JSONResponse(
            status_code=status.HTTP_401_UNAUTHORIZED,
            content={"status": "error", "message": str(exc)},
        )
    except Exception as exc:
        logger.exception("Voice verification failed: %s", exc)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"status": "error", "message": "Voice verification failed.", "details": str(exc)},
        )


# --- WebAuthn --- #

@router.post("/webauthn/register/options", response_model=None)
async def webauthn_register_options(request: Dict[str, Any]):
    """Get WebAuthn registration options."""
    try:
        user_id = request.get("user_id")
        email = request.get("email")

        if not user_id or not email:
            return JSONResponse(
                status_code=status.HTTP_400_BAD_REQUEST,
                content={"status": "error", "message": "user_id and email are required."},
            )

        options = biometric_service.generate_registration_challenge(user_id, email)
        return {
            "status": "success",
            "options": {
                **options,
                "challenge": base64.b64encode(options["challenge"]).decode(),
                "user": {
                    **options["user"],
                    "id": base64.b64encode(options["user"]["id"]).decode(),
                },
            },
        }
    except Exception as exc:
        logger.exception("WebAuthn registration options failed: %s", exc)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"status": "error", "message": "Failed to generate registration options.", "details": str(exc)},
        )


@router.post("/webauthn/register/verify", response_model=None)
async def webauthn_register_verify(request: Request, body: Dict[str, Any]):
    """Verify WebAuthn registration."""
    try:
        client_ip = request.client.host
        user_id = body.get("user_id")
        attestation_object = body.get("attestationObject")
        client_data_json = body.get("clientDataJSON")

        if not user_id or not attestation_object or not client_data_json:
            return JSONResponse(
                status_code=status.HTTP_400_BAD_REQUEST,
                content={"status": "error", "message": "user_id, attestationObject, and clientDataJSON are required."},
            )

        # Decode base64 if needed
        try:
            attestation_bytes = base64.b64decode(attestation_object)
        except Exception:
            attestation_bytes = attestation_object.encode()

        try:
            client_data_bytes = base64.b64decode(client_data_json)
        except Exception:
            client_data_bytes = client_data_json.encode()

        credential = biometric_service.verify_registration(
            user_id, attestation_bytes, client_data_bytes, ip_address=client_ip
        )
        return {
            "status": "success",
            "message": "WebAuthn credential registered.",
            "credential_id": credential.credential_id,
        }
    except WebAuthnError as exc:
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content={"status": "error", "message": str(exc)},
        )
    except Exception as exc:
        logger.exception("WebAuthn registration failed: %s", exc)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"status": "error", "message": "WebAuthn registration failed.", "details": str(exc)},
        )


@router.post("/webauthn/login/options", response_model=None)
async def webauthn_login_options(request: Dict[str, Any] = None):
    """Get WebAuthn login challenge."""
    try:
        user_id = request.get("user_id") if request else None
        options = biometric_service.generate_login_challenge(user_id)
        return {
            "status": "success",
            "options": {
                **options,
                "challenge": base64.b64encode(options["challenge"]).decode(),
            },
        }
    except Exception as exc:
        logger.exception("WebAuthn login options failed: %s", exc)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"status": "error", "message": "Failed to generate login options.", "details": str(exc)},
        )


@router.post("/webauthn/login/verify", response_model=None)
async def webauthn_login_verify(request: Request, response: Response, body: Dict[str, Any]):
    """Verify WebAuthn login assertion."""
    try:
        client_ip = request.client.host
        
        # Rate limiting
        if not biometric_service.check_rate_limit(client_ip):
            return JSONResponse(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                content={"status": "error", "message": "Too many attempts. Please try again later."},
            )

        credential_id = body.get("id")
        authenticator_data = body.get("authenticatorData")
        client_data_json = body.get("clientDataJSON")
        signature = body.get("signature")

        if not credential_id or not authenticator_data or not client_data_json or not signature:
            return JSONResponse(
                status_code=status.HTTP_400_BAD_REQUEST,
                content={"status": "error", "message": "Credential data is required."},
            )

        # Decode base64 if needed
        try:
            auth_data_bytes = base64.b64decode(authenticator_data)
        except Exception:
            auth_data_bytes = authenticator_data.encode()

        try:
            cdj_bytes = base64.b64decode(client_data_json)
        except Exception:
            cdj_bytes = client_data_json.encode()

        try:
            sig_bytes = base64.b64decode(signature)
        except Exception:
            sig_bytes = signature.encode()

        user_id = biometric_service.verify_login(
            credential_id, auth_data_bytes, cdj_bytes, sig_bytes, ip_address=client_ip
        )

        if not user_id:
            return JSONResponse(
                status_code=status.HTTP_401_UNAUTHORIZED,
                content={"status": "error", "message": "WebAuthn verification failed."},
            )

        user = auth_service.get_user(user_id)
        if not user or not user.is_active:
            return JSONResponse(
                status_code=status.HTTP_404_NOT_FOUND,
                content={"status": "error", "message": "User not found."},
            )

        # Issue tokens
        pair = biometric_service.issue_token_pair(user)
        return _token_response(pair, user, response)

    except WebAuthnError as exc:
        return JSONResponse(
            status_code=status.HTTP_401_UNAUTHORIZED,
            content={"status": "error", "message": str(exc)},
        )
    except Exception as exc:
        logger.exception("WebAuthn login failed: %s", exc)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"status": "error", "message": "WebAuthn login failed.", "details": str(exc)},
        )


# --- Audit --- #

@router.get("/audit", response_model=None, dependencies=[Depends(require_permissions(["users.view"]))])
async def get_audit_events(
    user_id: str = None,
    event_type: str = None,
    limit: int = 100,
    admin: User = Depends(get_current_user),
):
    """Get authentication audit events (admin only)."""
    try:
        events = biometric_service.get_audit_events(user_id, event_type, limit)
        return {
            "status": "success",
            "events": [e.to_dict() for e in events],
            "total": len(events),
        }
    except Exception as exc:
        logger.exception("Get audit events failed: %s", exc)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"status": "error", "message": "Failed to retrieve audit events.", "details": str(exc)},
        )
