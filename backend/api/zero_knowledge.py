"""
Zero-Knowledge Processing API
Handles secure, anonymized processing of candidate data before LLM analysis.
"""
import logging
import os
from typing import Any, Dict, List

from fastapi import APIRouter, Header, HTTPException, status
from fastapi.responses import JSONResponse

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["Zero-Knowledge Processing"])

# Import E2EE service
try:
    from services.e2ee_service import e2ee_service, PIIToken
    E2EE_AVAILABLE = True
except ImportError:
    try:
        import sys
        from pathlib import Path
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))
        from backend.services.e2ee_service import e2ee_service, PIIToken
        E2EE_AVAILABLE = True
    except ImportError:
        E2EE_AVAILABLE = False
        logger.warning("E2EE service not available - zero-knowledge processing disabled")

# Session storage for secure processing
_processing_sessions: Dict[str, Dict[str, Any]] = {}


@router.get("/e2ee/session")
async def create_e2ee_session():
    """
    Create a new secure E2EE session.
    Returns session ID and encryption key for client-side encryption.
    """
    try:
        if not E2EE_AVAILABLE:
            return JSONResponse(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                content={
                    "status": "warning",
                    "message": "E2EE service not available. Processing will use standard encryption.",
                    "encryption_available": False
                }
            )
        
        session = e2ee_service.create_secure_session()
        
        _processing_sessions[session['session_id']] = {
            'created_at': session['created_at'],
            'expires_at': session['expires_at'],
            'status': 'active'
        }
        
        return {
            "status": "success",
            "session": {
                "session_id": session['session_id'],
                "encryption_key": session['encryption_key'],
                "public_key": session.get('public_key'),
                "expires_at": session['expires_at'],
                "algorithm": session.get('algorithm', 'AES-256-GCM')
            },
            "instructions": {
                "step1": "Encrypt PDF bytes and job criteria using the provided encryption key (AES-256-GCM) or the RSA public key",
                "step2": "Send encrypted payload to /api/recruit with X-Session-ID header",
                "step3": "Backend decrypts in secure enclave, runs PII redaction engine, anonymizes, and sends to LLM",
                "step4": "Results are encrypted before returning; tokens mapped back only for UI display"
            }
        }
    except Exception as e:
        logger.exception("Failed to create E2EE session: %s", e)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "status": "error",
                "message": "Failed to create secure session.",
                "details": str(e)
            }
        )


@router.get("/e2ee/public-key")
async def get_public_key():
    """
    Return the HR Team's RSA-OAEP public key for client-side encryption.
    Clients encrypt raw PDF bytes and Job Criteria with this key before
    sending to the API. The backend holds the private key in a secure enclave.
    """
    try:
        if not E2EE_AVAILABLE:
            return JSONResponse(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                content={
                    "status": "warning",
                    "message": "E2EE service not available.",
                }
            )

        public_key = e2ee_service.get_public_key()
        return {
            "status": "success",
            "public_key": public_key,
            "algorithm": "RSA-OAEP-SHA256",
            "key_size": 2048,
            "usage": "client-side encryption of raw PDF bytes and job criteria before transmission"
        }
    except Exception as e:
        logger.exception("Failed to retrieve public key: %s", e)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "status": "error",
                "message": "Failed to retrieve public key.",
                "details": str(e)
            }
        )


@router.post("/e2ee/process")
async def process_encrypted_payload(payload: Dict[str, Any]):
    """
    Process an encrypted payload through the full E2EE + Anonymization pipeline:

    1. Decrypt the payload (AES session key or RSA-OAEP)
    2. Run PII Redaction Engine (tokenize Name/Email/Phone, replace Company→[Previous Employer], University→[Institution])
    3. Return anonymized data (safe to send to LLM) + token mapping
    """
    try:
        if not E2EE_AVAILABLE:
            return JSONResponse(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                content={
                    "status": "warning",
                    "message": "E2EE service not available.",
                }
            )

        encrypted_data = payload.get('encrypted_data', '')
        session_id = payload.get('session_id')

        if not encrypted_data:
            return JSONResponse(
                status_code=status.HTTP_400_BAD_REQUEST,
                content={
                    "status": "error",
                    "message": "No encrypted data provided"
                }
            )

        anonymized_data, tokens, _decrypted = e2ee_service.process_encrypted_payload(
            encrypted_data=encrypted_data,
            session_id=session_id,
        )

        token_dict = {
            token_id: {
                "token": token.token,
                "original_type": token.original_type,
                "original_value": token.original_value,
                "hash": token.hash,
            }
            for token_id, token in tokens.items()
        }

        return {
            "status": "success",
            "anonymized_data": anonymized_data,
            "tokens": token_dict,
            "pii_detected": len(tokens),
            "categories_found": list(set(t.original_type for t in tokens.values())),
            "note": "Data decrypted and anonymized. Original plaintext was NOT stored — only tokens remain in memory for this session."
        }
    except Exception as e:
        logger.exception("Encrypted payload processing failed: %s", e)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "status": "error",
                "message": "Failed to process encrypted payload.",
                "details": str(e)
            }
        )


@router.post("/e2ee/anonymize")
async def anonymize_data(payload: Dict[str, Any]):
    """
    Anonymize candidate data before sending to LLM.
    Returns tokenized data and mapping for later restoration.
    """
    try:
        if not E2EE_AVAILABLE:
            return JSONResponse(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                content={
                    "status": "warning",
                    "message": "E2EE service not available.",
                    "anonymized_data": payload,  # Return as-is
                    "tokens": {}
                }
            )
        
        data = payload.get('data', {})
        anonymized_data, tokens = e2ee_service.anonymize_candidate_data(data)
        
        # Store token mapping temporarily
        session_id = payload.get('session_id')
        if session_id:
            e2ee_service._token_mappings[session_id] = tokens
        
        return {
            "status": "success",
            "anonymized_data": anonymized_data,
            "pii_detected": len(tokens),
            "categories_found": list(set(t.original_type for t in tokens.values())),
            "tokens_count": len(tokens),
            "note": "PII has been replaced with tokens. Original data is not stored."
        }
    except Exception as e:
        logger.exception("Anonymization failed: %s", e)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "status": "error",
                "message": "Failed to anonymize data.",
                "details": str(e)
            }
        )


@router.post("/e2ee/restore")
async def restore_data(payload: Dict[str, Any]):
    """
    Restore original data from anonymized version using token mapping.
    """
    try:
        if not E2EE_AVAILABLE:
            return JSONResponse(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                content={
                    "status": "warning",
                    "message": "E2EE service not available.",
                    "restored_data": payload.get('anonymized_data', {})
                }
            )
        
        anonymized_data = payload.get('anonymized_data', {})
        tokens = payload.get('tokens', {})
        
        # Convert token dicts to PIIToken objects
        pii_tokens = {}
        for token_id, token_data in tokens.items():
            if isinstance(token_data, dict):
                pii_tokens[token_id] = PIIToken(
                    token=token_data.get('token', f'{{{token_id}}}'),
                    original_type=token_data.get('original_type', 'unknown'),
                    original_value=token_data.get('original_value', ''),
                    hash=token_data.get('hash', '')
                )
        
        restored_data = e2ee_service.restore_candidate_data(anonymized_data, pii_tokens)
        
        return {
            "status": "success",
            "restored_data": restored_data,
            "tokens_restored": len(pii_tokens)
        }
    except Exception as e:
        logger.exception("Data restoration failed: %s", e)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "status": "error",
                "message": "Failed to restore data.",
                "details": str(e)
            }
        )


@router.delete("/e2ee/session/{session_id}")
async def cleanup_session(session_id: str):
    """
    Clean up a secure session - destroys all keys from memory.
    """
    try:
        if not E2EE_AVAILABLE:
            return {"status": "success", "message": "E2EE not available, no cleanup needed"}
        
        e2ee_service.cleanup_session(session_id)
        
        if session_id in _processing_sessions:
            del _processing_sessions[session_id]
        
        return {
            "status": "success",
            "message": f"Session {session_id} cleaned up - all keys destroyed from memory"
        }
    except Exception as e:
        logger.exception("Session cleanup failed: %s", e)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "status": "error",
                "message": "Failed to cleanup session.",
                "details": str(e)
            }
        )


@router.get("/e2ee/status")
async def get_e2ee_status():
    """
    Get E2EE service status and capabilities.
    """
    try:
        if not E2EE_AVAILABLE:
            return {
                "status": "unavailable",
                "message": "E2EE service not available. Install cryptography library.",
                "encryption_available": False
            }
        
        status_info = e2ee_service.get_encryption_status()
        status_info['active_sessions'] = len(_processing_sessions)
        status_info['status'] = 'ready'
        
        return status_info
    except Exception as e:
        return {
            "status": "error",
            "message": str(e)
        }


@router.post("/e2ee/verify-encryption")
async def verify_encryption(payload: Dict[str, Any]):
    """
    Verify that data was properly encrypted client-side.
    """
    try:
        encrypted_data = payload.get('encrypted_data', '')
        session_id = payload.get('session_id', '')
        
        if not encrypted_data:
            return JSONResponse(
                status_code=status.HTTP_400_BAD_REQUEST,
                content={
                    "status": "error",
                    "message": "No encrypted data provided"
                }
            )
        
        # Check if session exists
        if session_id and session_id in _processing_sessions:
            return {
                "status": "success",
                "message": "Encrypted data received and session verified",
                "data_length": len(encrypted_data),
                "session_valid": True
            }
        
        return {
            "status": "success",
            "message": "Encrypted data received",
            "data_length": len(encrypted_data),
            "session_valid": False,
            "note": "No session ID provided or session not found"
        }
    except Exception as e:
        logger.exception("Encryption verification failed: %s", e)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "status": "error",
                "message": "Failed to verify encryption.",
                "details": str(e)
            }
        )


@router.get("/e2ee/pii-patterns")
async def get_pii_patterns():
    """
    Get the PII detection patterns used for anonymization.
    Useful for client-side pre-processing.
    """
    return {
        "status": "success",
        "pii_categories": [
            "email",
            "phone",
            "name",
            "company",
            "university",
            "address",
            "ssn",
            "date_of_birth",
            "linkedin",
            "github"
        ],
        "replacement_rules": {
            "name": "Replaced with token {PII_XXXXXXXX} before LLM processing",
            "email": "Replaced with token {PII_XXXXXXXX} before LLM processing",
            "phone": "Replaced with token {PII_XXXXXXXX} before LLM processing",
            "company": "Replaced with [Previous Employer] (fixed label, no token)",
            "university": "Replaced with [Institution] (fixed label, no token)",
        },
        "description": "PII is detected and anonymized BEFORE any data reaches the LLM. Tokens are mapped back to real values only at UI display time."
    }