import base64
import hashlib
import hmac
import secrets

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from app.config import SECRET_KEY

_serializer = URLSafeTimedSerializer(SECRET_KEY, salt="pakklip-session")


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("ascii"), 120_000)
    return f"pbkdf2${salt}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, salt, digest = stored.split("$", 2)
    except ValueError:
        return False
    if scheme != "pbkdf2":
        return False
    check = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("ascii"), 120_000)
    return hmac.compare_digest(check.hex(), digest)


def _aes_key() -> bytes:
    return hashlib.sha256(SECRET_KEY.encode("utf-8")).digest()


def encrypt_text(value: str) -> str:
    nonce = secrets.token_bytes(12)
    token = AESGCM(_aes_key()).encrypt(nonce, value.encode("utf-8"), None)
    return base64.b64encode(nonce + token).decode("ascii")


def decrypt_text(value: str) -> str:
    raw = base64.b64decode(value.encode("ascii"))
    nonce, token = raw[:12], raw[12:]
    return AESGCM(_aes_key()).decrypt(nonce, token, None).decode("utf-8")


def dump_session(user_id: int) -> str:
    return _serializer.dumps({"uid": user_id})


def load_session(token: str, max_age: int = 60 * 60 * 24 * 14) -> int | None:
    try:
        data = _serializer.loads(token, max_age=max_age)
    except (BadSignature, SignatureExpired):
        return None
    uid = data.get("uid")
    return int(uid) if uid else None
