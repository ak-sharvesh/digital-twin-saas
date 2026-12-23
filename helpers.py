"""Shared route helpers, including mandatory tenant-scoped line lookup."""
from fastapi import HTTPException
from sqlalchemy.orm import Session

from models import FactoryLine, User


def get_owned_line(db: Session, line_id: int, user: User) -> FactoryLine:
    line = db.query(FactoryLine).filter(FactoryLine.id == line_id, FactoryLine.user_id == user.id).first()
    if line is None:
        raise HTTPException(status_code=404, detail="Factory line not found")
    return line
