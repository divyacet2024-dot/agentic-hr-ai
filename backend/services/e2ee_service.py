"""
E2EE & Anonymization Service
Handles encryption/decryption, PII redaction, and zero-knowledge tokenization.

Pipeline (per architecture blueprint):
1. Client-Side Encryption  — HR browser encrypts raw PDF bytes & Job Criteria
   with the HR Team's RSA-OAEP public key (via /api/e2ee/public-key).
2. Backend Decryption      — Backend decrypts inside secure memory using the
   private key (from AWS KMS / Hashicorp Vault or environment).
3. Zero-Knowledge Tokenization — PII Redaction Engine replaces Name, Email,
   Phone with tokens ({PII_1}, {PII_2}); Company with [Previous Employer];
   University with [Institution]. Only anonymized JSON/text is sent to Gemini.
4. Response Mapping        — Token references in LLM responses are mapped back
   to real values only at UI display time, then keys are destroyed.
"""
import base64
import hashlib
import logging
import os
import re
import secrets
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

from services.pii_token_store import pii_token_store

logger = logging.getLogger(__name__)

CRYPTOGRAPHY_AVAILABLE = False
try:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa, padding
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
    from cryptography.hazmat.backends import default_backend
    CRYPTOGRAPHY_AVAILABLE = True
except ImportError:
    logger.warning("cryptography library not available - using fallback encryption")
    AESGCM = None
    rsa = None
    padding = None
    serialization = None
    hashes = None
    ec = None
    default_backend = None


@dataclass
class PIIToken:
    """Represents a tokenized PII field."""
    token: str
    original_type: str  # 'name', 'email', 'phone', 'company', 'university', etc.
    original_value: str
    hash: str


@dataclass
class AnonymizationResult:
    """Result of anonymization process."""
    anonymized_text: str
    tokens: Dict[str, PIIToken]
    pii_count: int
    categories_found: List[str]


class E2EEService:
    """
    End-to-End Encryption and Anonymization Service.

    Implements:
    - RSA-OAEP asymmetric key pair for client-side public-key encryption
    - AES-256-GCM symmetric session encryption
    - PII detection and tokenization (zero-knowledge)
    - Secure key management with in-memory cleanup
    """

    def __init__(self):
        self.encryption_key = os.getenv("E2EE_ENCRYPTION_KEY")
        self.private_key_path = os.getenv("E2E_PRIVATE_KEY_PATH")
        self._session_keys: Dict[str, Dict[str, Any]] = {}
        # Token mappings live in a shared store (Redis) rather than a local dict
        # so any worker can restore PII for any session. See pii_token_store.py.
        self._pii_store = pii_token_store

        self._rsa_private_key = None
        self._rsa_public_key_pem: Optional[str] = None
        self._rsa_private_key_path = os.getenv("E2EE_RSA_PRIVATE_KEY_PATH")

        self._init_rsa_keypair()

        self.pii_patterns = {
            'email': r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b',
            'phone': r'(?:\+?\d{1,3}[\s.-]?)?(?:\(\d{1,4}\)[\s.-]?)?(?:\d{3,4}[\s.-]?\d{3,4}[\s.-]?\d{3,4})',
            'name': self._detect_names,
            'company': r'\b(?:at|from|in|for)\s+([A-Z][A-Za-z0-9\s&.,]+(?:Inc|LLC|Ltd|Corp|Company|Technologies|Solutions|Systems|Software|Services|Group|Holdings|International|Global|Digital|Labs|Studio|Works|Partners|Associates|Consulting))\b',
            'university': r'\b(?:from|at|in|University|College|Institute|IIT|NIT|IIIT|IIM|BITS|VIT|SRM|Manipal|Amity)\s+([A-Za-z\s&.,]+)\b',
            'address': r'\b\d+\s+[A-Za-z\s,]+(?:Street|St|Avenue|Ave|Road|Rd|Boulevard|Blvd|Lane|Ln|Drive|Dr|Court|Ct|Place|Pl|Way|Circle|Cir|Parkway|Park)\b',
            'ssn': r'\b\d{3}[-\s]?\d{2}[-\s]?\d{4}\b',
            'date_of_birth': r'\b(?:DOB|Date of Birth|Birth Date)[:\s]*(\d{1,2}[/-]\d{1,2}[/-]\d{2,4})\b',
            'linkedin': r'(?:linkedin\.com/in/|linkedin\.com/pub/|linkedin\.com/profile/view\?id=)([A-Za-z0-9_-]+)',
            'github': r'(?:github\.com/|github\.com/)([A-Za-z0-9_-]+)',
        }

    # ------------------------------------------------------------------ #
    # RSA-OAEP Key Pair Management (Client-Side Encryption)               #
    # ------------------------------------------------------------------ #

    def _init_rsa_keypair(self) -> None:
        """Initialize or load the RSA-OAEP key pair used for client-side encryption."""
        if not CRYPTOGRAPHY_AVAILABLE:
            self._rsa_private_key = None
            self._rsa_public_key_pem = None
            return

        try:
            if self._rsa_private_key_path and os.path.exists(self._rsa_private_key_path):
                with open(self._rsa_private_key_path, "rb") as handle:
                    pem_data = handle.read()
                self._rsa_private_key = serialization.load_pem_private_key(
                    pem_data, password=None, backend=default_backend()
                )
            elif os.getenv("E2EE_RSA_PRIVATE_KEY_PEM"):
                pem = os.getenv("E2EE_RSA_PRIVATE_KEY_PEM")
                self._rsa_private_key = serialization.load_pem_private_key(
                    pem.encode("utf-8"), password=None, backend=default_backend()
                )
            else:
                self._rsa_private_key = rsa.generate_private_key(
                    public_exponent=65537,
                    key_size=2048,
                    backend=default_backend(),
                )
        except Exception as exc:
            logger.warning("Could not load/generate RSA key pair: %s", exc)
            self._rsa_private_key = None

        self._rsa_public_key_pem = self._get_public_key_pem()

    def _get_public_key_pem(self) -> Optional[str]:
        """Return the DER/PEM-encoded public key for client-side encryption."""
        if self._rsa_private_key is None:
            return None
        try:
            public_key = self._rsa_private_key.public_key()
            pem = public_key.public_bytes(
                encoding=serialization.Encoding.PEM,
                format=serialization.PublicFormat.SubjectPublicKeyInfo,
            )
            return pem.decode("utf-8")
        except Exception:
            return None

    def get_public_key(self) -> str:
        """Return the HR Team's RSA public key PEM for client-side encryption."""
        if self._rsa_public_key_pem is None:
            raise RuntimeError("RSA key pair not initialized. Install the cryptography library and configure E2EE_RSA_PRIVATE_KEY_PEM.")
        return self._rsa_public_key_pem

    def rsa_encrypt(self, plaintext: str, public_key_pem: Optional[str] = None) -> str:
        """Encrypt data using RSA-OAEP with the provided PEM public key."""
        if not CRYPTOGRAPHY_AVAILABLE:
            raise RuntimeError("Cryptography library required for RSA encryption.")
        key_pem = public_key_pem or self._rsa_public_key_pem
        if key_pem is None:
            raise RuntimeError("No public key available for RSA encryption.")

        public_key = serialization.load_pem_public_key(key_pem.encode("utf-8"), backend=default_backend())
        ciphertext = public_key.encrypt(
            plaintext.encode("utf-8"),
            padding.OAEP(
                mgf=padding.MGF1(algorithm=hashes.SHA256()),
                algorithm=hashes.SHA256(),
                label=None,
            ),
        )
        return base64.b64encode(ciphertext).decode("utf-8")

    def rsa_decrypt(self, encrypted_data: str) -> str:
        """Decrypt RSA-OAEP encrypted data using the backend's private key (secure enclave)."""
        if not CRYPTOGRAPHY_AVAILABLE:
            raise RuntimeError("Cryptography library required for RSA decryption.")
        if self._rsa_private_key is None:
            raise RuntimeError("RSA private key not loaded. Cannot decrypt.")

        raw = base64.b64decode(encrypted_data)
        plaintext = self._rsa_private_key.decrypt(
            raw,
            padding.OAEP(
                mgf=padding.MGF1(algorithm=hashes.SHA256()),
                algorithm=hashes.SHA256(),
                label=None,
            ),
        )
        return plaintext.decode("utf-8")

    # ------------------------------------------------------------------ #
    # Session Key Management                                              #
    # ------------------------------------------------------------------ #

    def generate_session_key(self) -> Tuple[str, str]:
        """Generate a unique session key and AES-256 encryption key."""
        session_id = str(uuid.uuid4())
        key = secrets.token_hex(32)

        self._session_keys[session_id] = {
            'key': key,
            'created_at': datetime.now(),
            'expires_at': datetime.now() + timedelta(hours=24),
            'algorithm': 'AES-256-GCM',
        }

        return session_id, key

    def get_session_key(self, session_id: str) -> Optional[str]:
        """Retrieve the session encryption key if the session is still valid."""
        session = self._session_keys.get(session_id)
        if session is None:
            return None
        if datetime.now() > session['expires_at']:
            self.cleanup_session(session_id)
            return None
        return session['key']

    # ------------------------------------------------------------------ #
    # AES Symmetric Encryption                                          #
    # ------------------------------------------------------------------ #

    def encrypt_data(self, data: str, key: Optional[str] = None) -> str:
        """Encrypt data using AES-256-GCM (used for response encryption)."""
        if not key:
            key = secrets.token_hex(32)

        if CRYPTOGRAPHY_AVAILABLE and AESGCM:
            try:
                aes_key = bytes.fromhex(key)
                aesgcm = AESGCM(aes_key)
                nonce = os.urandom(12)
                plaintext = data.encode('utf-8')
                ciphertext = aesgcm.encrypt(nonce, plaintext, None)

                encrypted = base64.b64encode(nonce + ciphertext).decode('utf-8')
                return encrypted
            except Exception as e:
                logger.error(f"Encryption failed: {e}")

        key_bytes = key.encode('utf-8')[:32]
        data_bytes = data.encode('utf-8')
        encrypted = bytes([b ^ key_bytes[i % len(key_bytes)] for i, b in enumerate(data_bytes)])
        return base64.b64encode(encrypted).decode('utf-8')

    def decrypt_data(self, encrypted_data: str, key: str) -> str:
        """Decrypt data using AES-256-GCM."""
        if CRYPTOGRAPHY_AVAILABLE and AESGCM:
            try:
                aes_key = bytes.fromhex(key)
                aesgcm = AESGCM(aes_key)
                raw = base64.b64decode(encrypted_data)
                nonce = raw[:12]
                ciphertext = raw[12:]
                plaintext = aesgcm.decrypt(nonce, ciphertext, None)
                return plaintext.decode('utf-8')
            except Exception as e:
                logger.error(f"Decryption failed: {e}")

        key_bytes = key.encode('utf-8')[:32]
        encrypted_bytes = base64.b64decode(encrypted_data)
        decrypted = bytes([b ^ key_bytes[i % len(key_bytes)] for i, b in enumerate(encrypted_bytes)])
        return decrypted.decode('utf-8')

    # ------------------------------------------------------------------ #
    # PII Detection & Tokenization                                       #
    # ------------------------------------------------------------------ #

    def _detect_names(self, text: str) -> List[Tuple[str, str, str]]:
        matches = []
        name_indicators = [
            r'(?:Name|Candidate|Applicant)[:\s]+([A-Z][a-z]+(?:\s[A-Z][a-z]+)+)',
            r'(?:Mr\.|Mrs\.|Ms\.|Dr\.|Prof\.)\s+([A-Z][a-z]+(?:\s[A-Z][a-z]+)*)',
            r'Resume[:\s]*\n.*?([A-Z][a-z]+(?:\s[A-Z][a-z]+)+)',
        ]

        for pattern in name_indicators:
            for match in re.finditer(pattern, text, re.IGNORECASE | re.MULTILINE):
                matches.append((match.group(0), match.group(1) if match.lastindex else match.group(0), 'name'))

        return matches

    def detect_pii(self, text: str) -> AnonymizationResult:
        """
        Detect and tokenize all PII in the given text.
        Returns anonymized text with tokens and mapping.

        Per blueprint:
        - Name, Email, Phone → tokens ({PII_1}, {PII_2})
        - Company → [Previous Employer]
        - University → [Institution]
        """
        tokens: Dict[str, PIIToken] = {}
        pii_count = 0
        categories_found = set()
        anonymized_text = text

        for category, pattern in self.pii_patterns.items():
            if callable(pattern):
                matches = pattern(anonymized_text)
                for match_info in matches:
                    original = match_info[1]
                    replacement, token = self._tokenize_value(original, category)
                    if token is not None:
                        tokens[token.token] = token
                    anonymized_text = anonymized_text.replace(original, replacement)
                    categories_found.add(category)
                    pii_count += 1
            else:
                for match in re.finditer(pattern, anonymized_text, re.IGNORECASE):
                    original = match.group(0)
                    replacement, token = self._tokenize_value(original, category)
                    if token is not None:
                        tokens[token.token] = token
                    anonymized_text = anonymized_text.replace(original, replacement)
                    categories_found.add(category)
                    pii_count += 1

        anonymized_text, additional_tokens, additional_count, additional_cats = self._detect_additional_pii(anonymized_text)
        tokens.update(additional_tokens)
        pii_count += additional_count
        categories_found.update(additional_cats)

        return AnonymizationResult(
            anonymized_text=anonymized_text,
            tokens=tokens,
            pii_count=pii_count,
            categories_found=list(categories_found)
        )

    def _tokenize_value(self, value: str, category: str) -> Tuple[str, Optional[PIIToken]]:
        """
        Convert a PII value to its replacement.

        - company → "[Previous Employer]"
        - university → "[Institution]"
        - name/email/phone/etc → token ({PII_XXXXXXXX})
        """
        if category in ('company', 'company_name'):
            return "[Previous Employer]", None
        if category in ('university', 'college'):
            return "[Institution]", None

        token_id = f"PII_{uuid.uuid4().hex[:8].upper()}"
        token = PIIToken(
            token=token_id,
            original_type=category,
            original_value=value,
            hash=hashlib.sha256(value.encode()).hexdigest(),
        )
        return f"{{{token_id}}}", token

    def _detect_additional_pii(self, text: str) -> Tuple[str, Dict[str, PIIToken], int, set]:
        """Additional PII detection heuristics."""
        tokens = {}
        count = 0
        categories = set()

        phone_patterns = [
            r'\+?\d{1,3}[\s.-]?\d{3,4}[\s.-]?\d{3,4}[\s.-]?\d{3,4}',
            r'\(\d{3}\)\s*\d{3}[-.\s]?\d{4}',
        ]

        for pattern in phone_patterns:
            for match in re.finditer(pattern, text):
                original = match.group(0)
                if len(original) >= 10:
                    token_id = f"PHONE_{uuid.uuid4().hex[:6].upper()}"
                    tokens[token_id] = PIIToken(
                        token=f"{{{token_id}}}",
                        original_type='phone',
                        original_value=original,
                        hash=hashlib.sha256(original.encode()).hexdigest()
                    )
                    text = text.replace(original, f"{{{token_id}}}")
                    count += 1
                    categories.add('phone')

        return text, tokens, count, categories

    def anonymize_candidate_data(self, candidate_data: Dict[str, Any]) -> Tuple[Dict[str, Any], Dict[str, PIIToken]]:
        """
        Anonymize candidate data dictionary before sending to LLM.

        Per blueprint:
        - Name, Email, Phone → tokens ({PII_1}, {PII_2})
        - Company → [Previous Employer]
        - University → [Institution]
        Returns anonymized data and token mapping.
        """
        tokens: Dict[str, PIIToken] = {}
        anonymized = {}

        tokenized_fields = ['name', 'email', 'phone', 'contact_email', 'contact_phone',
                            'address', 'linkedin', 'github', 'linkedin_url', 'github_url',
                            'candidate_name']
        label_fields = {
            'company': 'company', 'company_name': 'company',
            'university': 'university', 'college': 'university',
            'school': 'university', 'degree_program': 'university',
        }

        for key, value in candidate_data.items():
            lower_key = key.lower()
            if lower_key in tokenized_fields:
                if isinstance(value, str) and value:
                    token_id = f"PII_{key.upper()}_{uuid.uuid4().hex[:6].upper()}"
                    tokens[token_id] = PIIToken(
                        token=f"{{{token_id}}}",
                        original_type=lower_key,
                        original_value=value,
                        hash=hashlib.sha256(value.encode()).hexdigest()
                    )
                    anonymized[key] = f"{{{token_id}}}"
                else:
                    anonymized[key] = value
            elif lower_key in label_fields:
                if isinstance(value, str) and value:
                    category = label_fields[lower_key]
                    anonymized[key] = "[Previous Employer]" if category == 'company' else "[Institution]"
                else:
                    anonymized[key] = value
            elif isinstance(value, str):
                result = self.detect_pii(value)
                anonymized[key] = result.anonymized_text
                tokens.update(result.tokens)
            elif isinstance(value, dict):
                anon_value, sub_tokens = self.anonymize_candidate_data(value)
                anonymized[key] = anon_value
                tokens.update(sub_tokens)
            elif isinstance(value, list):
                anon_list = []
                for item in value:
                    if isinstance(item, str):
                        result = self.detect_pii(item)
                        anon_list.append(result.anonymized_text)
                        tokens.update(result.tokens)
                    elif isinstance(item, dict):
                        anon_item, sub_tokens = self.anonymize_candidate_data(item)
                        anon_list.append(anon_item)
                        tokens.update(sub_tokens)
                    else:
                        anon_list.append(item)
                anonymized[key] = anon_list
            else:
                anonymized[key] = value

        return anonymized, tokens

    def restore_llm_response(self, anonymized_text: str, tokens: Dict[str, PIIToken]) -> str:
        """Map token references back to real values in an LLM text response, for UI display only."""
        restored = anonymized_text
        for token_id, token in tokens.items():
            restored = restored.replace(f"{{{token_id}}}", token.original_value)
        return restored

    def restore_candidate_data(self, anonymized_data: Dict[str, Any], tokens: Dict[str, PIIToken]) -> Dict[str, Any]:
        """
        Restore original data from anonymized version using token mapping.
        Only used when displaying final UI results.
        """
        restored = {}

        for key, value in anonymized_data.items():
            if isinstance(value, str):
                restored_value = value
                for token_id, token in tokens.items():
                    restored_value = restored_value.replace(f"{{{token_id}}}", token.original_value)
                restored[key] = restored_value
            elif isinstance(value, dict):
                restored[key] = self.restore_candidate_data(value, tokens)
            elif isinstance(value, list):
                restored_list = []
                for item in value:
                    if isinstance(item, str):
                        restored_item = item
                        for token_id, token in tokens.items():
                            restored_item = restored_item.replace(f"{{{token_id}}}", token.original_value)
                        restored_list.append(restored_item)
                    elif isinstance(item, dict):
                        restored_list.append(self.restore_candidate_data(item, tokens))
                    else:
                        restored_list.append(item)
                restored[key] = restored_list
            else:
                restored[key] = value

        return restored

    # ------------------------------------------------------------------ #
    # Secure Payload Processing (Full Pipeline)                           #
    # ------------------------------------------------------------------ #

    def process_encrypted_payload(self, encrypted_data: str, session_id: Optional[str] = None) -> Tuple[Dict[str, Any], Dict[str, PIIToken], str]:
        """
        Full E2EE pipeline:
        1. Decrypt payload (AES session key or RSA-OAEP)
        2. Run PII Redaction Engine (anonymize)
        3. Return anonymized data + token mapping + decrypted raw payload

        Returns: (anonymized_data, tokens, decrypted_raw_payload)
        """
        session_key = self.get_session_key(session_id) if session_id else None

        if session_key:
            decrypted = self.decrypt_data(encrypted_data, session_key)
        elif CRYPTOGRAPHY_AVAILABLE and self._rsa_private_key is not None:
            decrypted = self.rsa_decrypt(encrypted_data)
        else:
            raise RuntimeError("No valid decryption key available (no active session and no RSA private key).")

        import json
        try:
            payload = json.loads(decrypted)
        except json.JSONDecodeError:
            payload = {"raw_text": decrypted}
        if session_id:
            # Start clean so a reused session id can never inherit a previous
            # candidate's tokens from a different request or worker.
            self._pii_store.delete(session_id)

        data_to_anonymize = payload.get('data', payload.get('candidate_data', payload))
        anonymized_data, tokens = self.anonymize_candidate_data(data_to_anonymize)
        if session_id:
            self.store_token_mapping(session_id, tokens)

        return anonymized_data, tokens, decrypted

    def get_token_mapping(self, session_id: str) -> Dict[str, PIIToken]:
        """Retrieve stored token mapping for a session (for response mapping)."""
        return self._deserialize_tokens(self._pii_store.get(session_id))


    def store_token_mapping(self, session_id: str, tokens: Dict[str, PIIToken]) -> None:
        """Persist a token mapping so any worker can restore PII later.

        Public entry point for services that build their own mappings, such as
        ``RecruitmentService`` accumulating tokens across many candidates.
        """
        if not session_id:
            return
        self._pii_store.save(session_id, self._serialize_tokens(tokens))

    @staticmethod
    def _serialize_tokens(tokens: Dict[str, PIIToken]) -> Dict[str, Dict[str, str]]:
        return {
            key: {
                "token": value.token,
                "original_type": value.original_type,
                "original_value": value.original_value,
                "hash": value.hash,
            }
            for key, value in tokens.items()
        }

    @staticmethod
    def _deserialize_tokens(raw: Dict[str, Dict[str, str]]) -> Dict[str, PIIToken]:
        restored: Dict[str, PIIToken] = {}
        for key, value in (raw or {}).items():
            try:
                restored[key] = PIIToken(
                    token=value.get("token", key),
                    original_type=value.get("original_type", ""),
                    original_value=value.get("original_value", ""),
                    hash=value.get("hash", ""),
                )
            except Exception:
                continue
        return restored


    def decrypt_payload(self, encrypted_data: str, session_id: Optional[str] = None) -> Dict[str, Any]:
        """
        Decrypt an encrypted payload (AES session key or RSA-OAEP) and return
        the parsed JSON. Unlike *process_encrypted_payload*, this does NOT
        anonymize — use it for non-PII payloads like job criteria.
        """
        session_key = self.get_session_key(session_id) if session_id else None

        if session_key:
            decrypted = self.decrypt_data(encrypted_data, session_key)
        elif CRYPTOGRAPHY_AVAILABLE and self._rsa_private_key is not None:
            decrypted = self.rsa_decrypt(encrypted_data)
        else:
            raise RuntimeError("No valid decryption key available (no active session and no RSA private key).")

        import json
        try:
            payload = json.loads(decrypted)
        except json.JSONDecodeError:
            payload = {"raw_text": decrypted}

        if isinstance(payload, dict) and "data" in payload:
            return payload["data"]
        return payload

    # ------------------------------------------------------------------ #
    # Session Lifecycle                                                   #
    # ------------------------------------------------------------------ #

    def create_secure_session(self) -> Dict[str, Any]:
        """Create a secure processing session."""
        session_id, encryption_key = self.generate_session_key()

        public_key = None
        if self._rsa_public_key_pem:
            public_key = self._rsa_public_key_pem

        return {
            'session_id': session_id,
            'encryption_key': encryption_key,
            'public_key': public_key,
            'algorithm': 'AES-256-GCM + RSA-OAEP',
            'created_at': datetime.now().isoformat(),
            'expires_at': (datetime.now() + timedelta(hours=24)).isoformat()
        }

    def cleanup_session(self, session_id: str) -> None:
        """Clean up session keys from memory after processing."""
        if session_id in self._session_keys:
            session_data = self._session_keys[session_id]
            session_data['key'] = '0' * len(session_data['key'])
            del self._session_keys[session_id]

        # Deleting from the shared store is stronger than zeroing an in-memory
        # copy: the mapping disappears for every worker, not just this one.
        self._pii_store.delete(session_id)

        logger.info(f"Session {session_id} cleaned up - keys destroyed from memory")

    def get_encryption_status(self) -> Dict[str, Any]:
        """Get current encryption status and capabilities."""
        return {
            'cryptography_available': CRYPTOGRAPHY_AVAILABLE,
            'encryption_key_configured': bool(self.encryption_key),
            'rsa_key_configured': self._rsa_private_key is not None,
            'private_key_configured': bool(self.private_key_path),
            'active_sessions': len(self._session_keys),
            'supported_algorithms': ['AES-256-GCM', 'RSA-OAEP'] if CRYPTOGRAPHY_AVAILABLE else ['XOR (fallback)'],
            'rsa_public_key_available': self._rsa_public_key_pem is not None,
            'pii_token_store': self._pii_store.status(),
        }



e2ee_service = E2EEService()
