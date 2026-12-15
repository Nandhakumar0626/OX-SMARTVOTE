import base64
import hashlib
import json
import os
import secrets
from cryptography.fernet import Fernet
from flask import current_app


def _get_fernet() -> Fernet:
    """Load persistent Fernet key from env var, file, or test config."""
    if current_app.config.get("TESTING"):
        key = current_app.config.get("_TEST_FERNET_KEY")
        if not key:
            key = Fernet.generate_key()
            current_app.config["_TEST_FERNET_KEY"] = key
        return Fernet(key)

    env_key = (current_app.config.get("BALLOT_ENCRYPTION_KEY") or "").strip()
    if env_key:
        try:
            return Fernet(env_key.encode("utf-8"))
        except Exception:
            derived = base64.urlsafe_b64encode(hashlib.sha256(env_key.encode("utf-8")).digest())
            return Fernet(derived)

    key_path = current_app.config["ENCRYPTION_KEY_FILE"]
    if os.path.exists(key_path):
        with open(key_path, "rb") as f:
            key = f.read().strip()
    else:
        key = Fernet.generate_key()
        with open(key_path, "wb") as f:
            f.write(key)
    return Fernet(key)


def encrypt_ballot(election_id: int, candidate_code: str) -> tuple[str, str]:
    """
    Encrypt ballot choice with a random nonce so identical choices produce
    completely distinct ciphertexts. Returns (encrypted_token, ballot_hash).
    """
    nonce = secrets.token_hex(12)
    payload = json.dumps({
        "election_id": election_id,
        "candidate_code": candidate_code,
        "nonce": nonce,
    }).encode("utf-8")

    token = _get_fernet().encrypt(payload).decode("utf-8")
    ballot_hash = hashlib.sha256(f"{election_id}|{token}|{nonce}".encode("utf-8")).hexdigest()
    return token, ballot_hash


def decrypt_ballot(encrypted_token: str) -> dict:
    """Decrypt an anonymous ballot record for aggregate tally counting."""
    raw = _get_fernet().decrypt(encrypted_token.encode("utf-8"))
    return json.loads(raw.decode("utf-8"))