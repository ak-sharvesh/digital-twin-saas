"""JWT-authenticated API key management endpoints."""
from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from apikeys import generate_api_key
from auth import get_current_user
from database import get_db
from models import ApiKey, User
from schemas import ApiKeyCreate, ApiKeyCreatedResponse, ApiKeyResponse

router = APIRouter(prefix="/api-keys", tags=["API keys"])


@router.post("", response_model=ApiKeyCreatedResponse, status_code=status.HTTP_201_CREATED)
def create_key(payload: ApiKeyCreate, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    plaintext, digest, prefix = generate_api_key()
    key = ApiKey(
        user_id=user.id,
        name=payload.name,
        key_hash=digest,
        key_prefix=prefix,
        is_active=True,
    )
    db.add(key)
    db.commit()
    db.refresh(key)
    return {
        "id": key.id,
        "name": key.name,
        "key_prefix": key.key_prefix,
        "api_key": plaintext,
        "is_active": key.is_active,
        "created_at": key.created_at,
    }


@router.get("", response_model=list[ApiKeyResponse])
def list_keys(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return (
        db.query(ApiKey)
        .filter(ApiKey.user_id == user.id)
        .order_by(ApiKey.id)
        .all()
    )


@router.delete("/{key_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_key(key_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    key = (
        db.query(ApiKey)
        .filter(ApiKey.id == key_id, ApiKey.user_id == user.id)
        .first()
    )
    if key is None:
        raise HTTPException(status_code=404, detail="API key not found")
    key.is_active = False
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
