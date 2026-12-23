"""API-key authenticated, rate-limited public endpoints."""
from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from apikeys import get_current_user_from_api_key
from database import get_db
from helpers import get_owned_line
from limiter import limiter
from models import User
from schemas import LineStatusResponse
from simulation import compute_status
from usage import increment_usage


def require_public_api_quota(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user_from_api_key),
) -> User:
    increment_usage(db, user, "api_calls")
    return user


router = APIRouter(
    prefix="/api/v1",
    tags=["public API"],
    dependencies=[Depends(require_public_api_quota)],
)


@router.get("/lines/{line_id}/status", response_model=LineStatusResponse)
@limiter.limit("30/minute")
def public_line_status(
    request: Request,
    line_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user_from_api_key),
):
    line = get_owned_line(db, line_id, user)
    return compute_status(db, line)
