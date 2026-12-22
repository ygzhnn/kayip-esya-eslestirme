import bcrypt

MIN_LENGTH = 8
MAX_BYTES = 72  # bcrypt sınırı

# kayıtlı olmayan e-postada da aynı süre harcansın
_DUMMY = bcrypt.hashpw(b"yok", bcrypt.gensalt()).decode()


def password_error(password: str) -> str | None:
    if len(password) < MIN_LENGTH:
        return f"Şifre en az {MIN_LENGTH} karakter olmalı."
    if len(password.encode()) > MAX_BYTES:
        return "Şifre çok uzun."
    return None


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def verify_password(password: str, password_hash: str | None) -> bool:
    raw = password.encode()
    if len(raw) > MAX_BYTES:
        return False
    return bcrypt.checkpw(raw, (password_hash or _DUMMY).encode()) and password_hash is not None
