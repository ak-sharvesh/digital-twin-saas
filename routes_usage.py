"""Authenticated daily usage summary."""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from auth import get_current_user
from database import get_db
from models import User
from schemas import UsageResponse
from usage import usage_snapshot

router = APIRouter(tags=["usage"])


@router.get("/usage", response_model=UsageResponse)
def get_usage(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return usage_snapshot(db, user)
