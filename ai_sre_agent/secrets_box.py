"""Credentials that workspaces give us: hashed when we only check them, sealed when we use them.

Ingest keys and invite links are stored as SHA-256 hashes. A workspace's own model key is
sealed with AES-256-GCM under DATA_KEY, which lives only in the server's environment, and
the workspace id is bound in, so a sealed key copied to another workspace will not open.
"""

import base64
import binascii
import hashlib
import hmac
import secrets

INGEST_PREFIX = "sre_"
SCRYPT = {"n": 16384, "r": 8, "p": 1, "dklen": 64}


def check_key(data_key) -> bytes:
    if data_key is None:
        raise ValueError("HOSTED_WORKSPACES requires DATA_KEY")
    try:
        raw = base64.b64decode(data_key.get_secret_value(), validate=True)
    except (binascii.Error, ValueError):
        raise ValueError("DATA_KEY must be base64 of 32 random bytes") from None
    if len(raw) != 32:
        raise ValueError("DATA_KEY must be base64 of 32 random bytes")
    return raw


def seal(data_key, workspace_id: int, plaintext: str) -> str:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    nonce = secrets.token_bytes(12)
    sealed = AESGCM(check_key(data_key)).encrypt(
        nonce, plaintext.encode(), f"workspace:{workspace_id}".encode()
    )
    return "v1." + base64.b64encode(nonce + sealed).decode()


def unseal(data_key, workspace_id: int, token: str) -> str:
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    try:
        version, body = token.split(".", 1)
        raw = base64.b64decode(body, validate=True)
        if version != "v1" or len(raw) < 29:
            raise ValueError
        return (
            AESGCM(check_key(data_key))
            .decrypt(raw[:12], raw[12:], f"workspace:{workspace_id}".encode())
            .decode()
        )
    except (InvalidTag, ValueError, binascii.Error):
        raise ValueError("Stored model key cannot be opened with this DATA_KEY") from None


def token_hash(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def new_ingest_key() -> tuple[str, str, str]:
    """Returns the key (shown once), its hash (stored) and a prefix to recognise it by."""
    key = INGEST_PREFIX + secrets.token_urlsafe(32)
    return key, token_hash(key), key[:10]


def new_invite_token() -> tuple[str, str]:
    token = secrets.token_urlsafe(24)
    return token, token_hash(token)


def hash_password(password: str) -> str:
    """Same format as the console's file accounts: scrypt$salt-hex$hash-hex."""
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, maxmem=64 * 1024 * 1024, **SCRYPT)
    return f"scrypt${salt.hex()}${digest.hex()}"


# Verifying an unknown username costs the same as a known one.
_DECOY = hash_password(secrets.token_hex(16))


def verify_password(password: str, stored: str | None) -> bool:
    try:
        _, salt, expected = (stored or _DECOY).split("$")
        digest = hashlib.scrypt(
            password.encode(), salt=bytes.fromhex(salt), maxmem=64 * 1024 * 1024, **SCRYPT
        )
        return hmac.compare_digest(digest.hex(), expected) and stored is not None
    except ValueError:
        return False
