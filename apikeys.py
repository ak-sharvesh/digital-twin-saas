"""API key generation and authentication. Plaintext keys are never persisted."""
import hashlib
import hmac
import secrets

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy.orm import Session

from database import get_db
from models import ApiKey, User


def hash_api_key(api_key: str) -> str:
    return hashlib.sha256(api_key.encode("utf-8")).hexdigest()


def generate_api_key() -> tuple[str, str, str]:
    plaintext = f"dts_{secrets.token_urlsafe(32)}"
    prefix = plaintext[:12]
    return plaintext, hash_api_key(plaintext), prefix


def get_current_user_from_api_key(
    x_api_key: str | None = Header(default=None, alias="x-api-key"),
    db: Session = Depends(get_db),
) -> User:
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or revoked API key",
        headers={"WWW-Authenticate": "ApiKey"},
    )
    if not x_api_key:
        raise unauthorized
    supplied_hash = hash_api_key(x_api_key.strip())
    key = db.query(ApiKey).filter(ApiKey.key_hash == supplied_hash, ApiKey.is_active.is_(True)).first()
    if key is None or not hmac.compare_digest(key.key_hash, supplied_hash):
        raise unauthorized
    user = db.get(User, key.user_id)
    if user is None:
        raise unauthorized
    return user
