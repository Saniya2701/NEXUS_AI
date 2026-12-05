import hashlib
import secrets
import threading
import time

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

RECOVERY_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
COMMON_PASSWORDS = {"password1", "password123", "qwerty123", "abc12345", "12345678a", "iloveyou1", "admin1234", "welcome1"}
MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 128

_hasher = PasswordHasher()
_unused_hash = _hasher.hash(secrets.token_urlsafe(24))


def hash_secret(value: str) -> str:
    return _hasher.hash(value)


def verify_secret(stored_hash: str | None, value: str) -> bool:
    try:
        _hasher.verify(stored_hash or _unused_hash, value)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False
    return stored_hash is not None


def password_problem(password: str, email: str = "") -> str | None:
    if len(password) < MIN_PASSWORD_LENGTH:
        return f"Password must be at least {MIN_PASSWORD_LENGTH} characters."
    if len(password) > MAX_PASSWORD_LENGTH:
        return f"Password must be at most {MAX_PASSWORD_LENGTH} characters."
    if not any(character.isalpha() for character in password) or not any(character.isdigit() for character in password):
        return "Password must contain at least one letter and one number."
    lowered = password.lower()
    if lowered in COMMON_PASSWORDS or (email and lowered in (email.lower(), email.lower().split("@")[0])):
        return "This password is too easy to guess."
    return None


def new_session_token() -> str:
    return secrets.token_urlsafe(32)


def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def new_recovery_code() -> str:
    groups = ("".join(secrets.choice(RECOVERY_ALPHABET) for _ in range(5)) for _ in range(4))
    return "-".join(groups)


def normalize_recovery_code(code: str) -> str:
    return "".join(character for character in code.upper() if character.isalnum())


class AttemptLimiter:
    def __init__(self, max_attempts: int = 5, window_seconds: int = 300) -> None:
        self._max_attempts = max_attempts
        self._window = window_seconds
        self._failures: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def acquire(self, key: str) -> int:
        with self._lock:
            recent = self._recent(key)
            if len(recent) >= self._max_attempts:
                return int(self._window - (time.monotonic() - recent[0])) + 1
            self._failures[key] = [*recent, time.monotonic()]
            return 0

    def reset(self, key: str) -> None:
        with self._lock:
            self._failures.pop(key, None)

    def _recent(self, key: str) -> list[float]:
        threshold = time.monotonic() - self._window
        recent = [moment for moment in self._failures.get(key, []) if moment > threshold]
        if recent:
            self._failures[key] = recent
        else:
            self._failures.pop(key, None)
        return recent
