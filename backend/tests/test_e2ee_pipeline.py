"""Quick integration test for the E2EE & Anonymization pipeline."""
import sys
import os

_backend_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _backend_dir)
_project_root = os.path.dirname(_backend_dir)
sys.path.insert(0, _project_root)

from services.e2ee_service import e2ee_service, PIIToken, AnonymizationResult


def test_rsa_keypair():
    pub_key = e2ee_service.get_public_key()
    assert pub_key is not None, "Public key should be available"
    assert "BEGIN PUBLIC KEY" in pub_key
    print(f"Test 1 PASSED: RSA public key available ({len(pub_key)} chars)")


def test_session_creation():
    session = e2ee_service.create_secure_session()
    assert session["session_id"]
    assert session["encryption_key"]
    assert session["public_key"] is not None
    print(f"Test 2 PASSED: Secure session created with session_id, encryption_key, public_key")
    return session


def test_aes_roundtrip():
    session = e2ee_service.create_secure_session()
    test_data = "Hello, this is a secret message"
    encrypted = e2ee_service.encrypt_data(test_data, session["encryption_key"])
    decrypted = e2ee_service.decrypt_data(encrypted, session["encryption_key"])
    assert decrypted == test_data, f"Round-trip failed: {decrypted} != {test_data}"
    print(f"Test 3 PASSED: AES-256-GCM encrypt/decrypt round-trip")


def test_rsa_roundtrip():
    pub_key = e2ee_service.get_public_key()
    rsa_encrypted = e2ee_service.rsa_encrypt("Test RSA encryption", pub_key)
    rsa_decrypted = e2ee_service.rsa_decrypt(rsa_encrypted)
    assert rsa_decrypted == "Test RSA encryption", f"RSA round-trip failed: {rsa_decrypted}"
    print(f"Test 4 PASSED: RSA-OAEP encrypt/decrypt round-trip")


def test_pii_anonymization():
    test_candidate = {
        "name": "John Doe",
        "email": "john.doe@example.com",
        "phone": "+1-555-123-4567",
        "company": "Acme Technologies Inc",
        "university": "Stanford University",
        "skills": ["Python", "SQL", "AWS"],
    }
    anon_data, tokens = e2ee_service.anonymize_candidate_data(test_candidate)
    print(f"Test 5 PASSED: Anonymized candidate data")
    print(f"  name: {test_candidate['name']} -> {anon_data['name']}")
    print(f"  company: {test_candidate['company']} -> {anon_data['company']}")
    print(f"  university: {test_candidate['university']} -> {anon_data['university']}")

    assert "[Previous Employer]" in anon_data["company"], f"Company should be [Previous Employer]"
    assert "[Institution]" in anon_data["university"], f"University should be [Institution]"
    assert "PII_" in anon_data["name"], "Name should be tokenized"
    assert "PII_" in anon_data["email"], "Email should be tokenized"
    assert "PII_" in anon_data["phone"], "Phone should be tokenized"
    print(f"  Tokens generated: {len(tokens)}")
    token_types = set(t.original_type for t in tokens.values())
    print(f"  Token types: {token_types}")
    return tokens


def test_pii_restoration():
    """Test that token-based PII can be restored, while company/university labels remain."""
    test_candidate = {
        "name": "John Doe",
        "email": "john.doe@example.com",
        "phone": "+1-555-123-4567",
        "company": "Acme Technologies Inc",
        "university": "Stanford University",
        "skills": ["Python", "SQL", "AWS"],
    }
    anon_data, tokens = e2ee_service.anonymize_candidate_data(test_candidate)
    restored = e2ee_service.restore_candidate_data(anon_data, tokens)
    assert restored["name"] == "John Doe", f"Restore name failed: {restored['name']}"
    assert restored["email"] == "john.doe@example.com"
    assert restored["phone"] == "+1-555-123-4567"
    assert restored["company"] == "[Previous Employer]"
    assert restored["university"] == "[Institution]"
    print(f"Test 6 PASSED: Token-based PII restored, company/university labels preserved")


def test_session_cleanup():
    session = e2ee_service.create_secure_session()
    e2ee_service.cleanup_session(session["session_id"])
    assert session["session_id"] not in e2ee_service._session_keys
    print(f"Test 7 PASSED: Session cleanup cleared keys from memory")


def test_encryption_status():
    status = e2ee_service.get_encryption_status()
    assert status["rsa_key_configured"] == True
    assert "RSA-OAEP" in status["supported_algorithms"]
    print(f"Test 8 PASSED: Encryption status reports RSA-OAEP support")


def test_process_encrypted_payload():
    """Test the full encrypted payload processing pipeline."""
    session = e2ee_service.create_secure_session()
    import json
    
    raw_payload = json.dumps({
        "name": "Jane Smith",
        "email": "jane.smith@corp.com",
        "company": "Global Solutions Ltd",
        "university": "MIT University",
    })
    
    encrypted = e2ee_service.encrypt_data(raw_payload, session["encryption_key"])
    anon_data, tokens, decrypted = e2ee_service.process_encrypted_payload(
        encrypted_data=encrypted, session_id=session["session_id"]
    )
    
    assert decrypted == raw_payload
    assert "[Previous Employer]" in anon_data["company"]
    assert "[Institution]" in anon_data["university"]
    assert "PII_" in anon_data["name"]
    
    print(f"Test 9 PASSED: Full encrypted payload processing pipeline")
    e2ee_service.cleanup_session(session["session_id"])


if __name__ == "__main__":
    test_rsa_keypair()
    session = test_session_creation()
    test_aes_roundtrip(session)
    test_rsa_roundtrip()
    test_pii_anonymization()
    test_pii_restoration()
    test_session_cleanup(session)
    test_encryption_status()
    test_process_encrypted_payload()
    print()
    print("ALL E2EE TESTS PASSED")
