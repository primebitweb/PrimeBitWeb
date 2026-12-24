"""Password hashing, password policy and session tokens."""

import hashlib
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

# Argon2id with the library's recommended parameters (RFC 9106 low-memory profile).
_hasher = PasswordHasher()

# Used when the email does not exist, so a failed login takes the same time either way.
_DUMMY_HASH = _hasher.hash("timing-equalizer-not-a-real-password")

MIN_PASSWORD_LENGTH = 12
_COMMON = {
    "password", "password123", "123456789012", "qwertyuiopas", "admin1234567",
    "primebitweb", "primebitweb123", "letmein12345", "iloveyou1234",
}


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    """Constant-effort check; returns False for a missing or malformed hash."""
    try:
        return _hasher.verify(password_hash or _DUMMY_HASH, password) and password_hash is not None
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def needs_rehash(password_hash: str) -> bool:
    return _hasher.check_needs_rehash(password_hash)


def password_problems(password: str, email: str = "", name: str = "") -> list[str]:
    """Return what is wrong with a new password (empty list = acceptable)."""
    problems = []
    if len(password) < MIN_PASSWORD_LENGTH:
        problems.append(f"must be at least {MIN_PASSWORD_LENGTH} characters")
    if len(password) > 256:
        problems.append("must be at most 256 characters")
    if len(set(password)) < 5:
        problems.append("must contain at least 5 different characters")
    low = password.lower()
    if low in _COMMON:
        problems.append("is too common")
    local = email.split("@")[0].lower()
    if len(local) >= 4 and local in low:
        problems.append("must not contain your email name")
    for part in name.lower().split():
        if len(part) >= 4 and part in low:
            problems.append("must not contain your name")
            break
    return problems


def new_session_token() -> str:
    """256-bit random token for the session cookie."""
    return secrets.token_urlsafe(32)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()
