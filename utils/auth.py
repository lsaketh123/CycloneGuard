"""
utils/auth.py — Secure password hashing and admin authentication.

Uses bcrypt for password storage. Admin password is stored ONLY as a
bcrypt hash in the ADMIN_PASSWORD_HASH environment variable — never plaintext.

Comparison uses secrets.compare_digest to prevent timing attacks.
"""

from __future__ import annotations

import secrets

import bcrypt


def hash_password(plain: str) -> str:
    """
    Hash a plaintext password with bcrypt.
    Returns the hash as a UTF-8 string suitable for storing in .env.

    Usage (one-time setup):
        from utils.auth import hash_password
        print(hash_password("my_secure_password"))
    """
    hashed = bcrypt.hashpw(plain.encode("utf-8"), bcrypt.gensalt())
    return hashed.decode("utf-8")


def verify_password(plain: str, hashed: str) -> bool:
    """
    Verify a plaintext password against a stored bcrypt hash.
    Returns True if they match, False otherwise.
    Never raises; returns False on any error.
    """
    try:
        return bcrypt.checkpw(plain.encode("utf-8"), hashed.encode("utf-8"))
    except Exception:  # noqa: BLE001
        return False


def check_admin(provided: str) -> bool:
    """
    Verify an admin password attempt against the hash stored in settings.

    Uses secrets.compare_digest on the boolean result to prevent timing
    side-channels. Returns True only if the password is correct and the
    hash is configured.
    """
    from config import settings  # noqa: PLC0415 — deferred to avoid circular import

    stored_hash = settings.admin_password_hash
    if not stored_hash or stored_hash in {"", "PASTE_BCRYPT_HASH_HERE"}:
        # Hash not configured — admin access disabled
        return False

    # verify_password returns bool; use secrets.compare_digest on the
    # string representations to maintain constant-time comparison.
    is_valid = verify_password(provided, stored_hash)
    return secrets.compare_digest(str(is_valid), str(True))
