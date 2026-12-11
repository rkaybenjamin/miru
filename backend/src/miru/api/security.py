"""Contraseñas, tokens de sesión y límite de intentos."""

import hashlib
import secrets
import threading
import time
from collections import defaultdict, deque

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

_hasher = PasswordHasher()  # Argon2id con los parámetros recomendados por la librería

# Hash de una contraseña cualquiera: se verifica contra él cuando el correo no
# existe, para que la respuesta tarde lo mismo y no revele qué correos tienen cuenta.
_DUMMY_HASH = _hasher.hash("miru-dummy-password")

MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 128


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    try:
        return _hasher.verify(password_hash or _DUMMY_HASH, password) and password_hash is not None
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def needs_rehash(password_hash: str) -> bool:
    return _hasher.check_needs_rehash(password_hash)


def new_session_token() -> str:
    """Token aleatorio de 256 bits para la cookie."""
    return secrets.token_urlsafe(32)


def token_hash(token: str) -> str:
    """En la base solo se guarda el hash: un token robado de la base no sirve."""
    return hashlib.sha256(token.encode()).hexdigest()


class RateLimiter:
    """Ventana deslizante en memoria: N intentos por clave cada `window` segundos.

    Suficiente para una sola instancia de la API. Con varias instancias habría
    que llevarlo a la base de datos o a Redis.
    """

    def __init__(self, limit: int, window_seconds: float = 15 * 60) -> None:
        self.limit = limit
        self.window = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def hit(self, key: str) -> bool:
        """Registra un intento. Devuelve False si se superó el límite."""
        now = time.monotonic()
        with self._lock:
            hits = self._hits[key]
            while hits and now - hits[0] > self.window:
                hits.popleft()
            if len(hits) >= self.limit:
                return False
            hits.append(now)
            return True

    def reset(self, key: str) -> None:
        with self._lock:
            self._hits.pop(key, None)
