"""Password hashing and login tokens.

Both formats match the Node server, so the two backends can share users during the migration:
- passwords: Node's `crypto.scryptSync(password, saltHex, 64)` stored as `"<saltHex>:<hashHex>"`
- tokens: HS256 JWT with a `userId` claim
"""

import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta

import jwt

# Node's scrypt defaults: N=16384, r=8, p=1.
_SCRYPT_N = 16384
_SCRYPT_R = 8
_SCRYPT_P = 1
_KEY_LENGTH = 64


def _scrypt(password: str, salt_hex: str) -> bytes:
    # Node passes the salt as a string, so the salt bytes are the ASCII of the hex text.
    return hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt_hex.encode("utf-8"),
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        dklen=_KEY_LENGTH,
        maxmem=64 * 1024 * 1024,
    )


def hash_password(password: str) -> str:
    salt_hex = secrets.token_hex(16)
    return f"{salt_hex}:{_scrypt(password, salt_hex).hex()}"


def verify_password(password: str, stored: str) -> bool:
    salt_hex, _, hash_hex = stored.partition(":")
    if not salt_hex or not hash_hex:
        return False
    try:
        expected = bytes.fromhex(hash_hex)
    except ValueError:
        return False
    return hmac.compare_digest(expected, _scrypt(password, salt_hex))


def create_access_token(user_id: str, secret: str, expires_days: int) -> str:
    now = datetime.now(UTC)
    payload = {"userId": user_id, "iat": now, "exp": now + timedelta(days=expires_days)}
    return jwt.encode(payload, secret, algorithm="HS256")


def decode_access_token(token: str, secret: str) -> str | None:
    """Return the user id from a valid token, or None."""
    try:
        payload = jwt.decode(token, secret, algorithms=["HS256"])
    except jwt.PyJWTError:
        return None
    user_id = payload.get("userId")
    return user_id if isinstance(user_id, str) and user_id else None
