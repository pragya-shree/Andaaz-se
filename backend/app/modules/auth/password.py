"""Argon2id password hashing and constant-time verification helpers."""

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

_PASSWORD_HASHER = PasswordHasher()
# Generated once per process so unknown-email logins still perform full Argon2id work.
_DUMMY_PASSWORD_HASH = _PASSWORD_HASHER.hash("andaaz-se-timing-mitigation-dummy-secret")


def hash_password(raw_password: str) -> str:
    """Hash a plaintext password using Argon2id."""
    return _PASSWORD_HASHER.hash(raw_password)


def verify_password(raw_password: str, stored_hash: str | None) -> bool:
    """Verify a plaintext password against a stored Argon2id hash safely."""
    if not stored_hash:
        try:
            _PASSWORD_HASHER.verify(_DUMMY_PASSWORD_HASH, raw_password)
        except (VerifyMismatchError, VerificationError, InvalidHashError):
            pass
        return False

    try:
        return bool(_PASSWORD_HASHER.verify(stored_hash, raw_password))
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def password_needs_rehash(stored_hash: str) -> bool:
    """Return True if the stored Argon2id hash uses outdated parameters."""
    try:
        return bool(_PASSWORD_HASHER.check_needs_rehash(stored_hash))
    except InvalidHashError:
        return False
