"""Disruption injection and history endpoints."""
from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from auth import get_current_user
from database import get_db
from helpers import get_owned_line
from models import Disruption, User
from schemas import DisruptionCreate, DisruptionResponse
from simulation import get_next_tick_number

router = APIRouter(prefix="/lines", tags=["disruptions"])


def serialize_disruption(disruption: Disruption, latest_tick: int) -> dict:
    last_tick = disruption.started_at_tick + disruption.duration_ticks - 1
    return {"id": disruption.id, "disruption_type": disruption.disruption_type, "severity": disruption.severity,
            "started_at_tick": disruption.started_at_tick, "duration_ticks": disruption.duration_ticks,
            "is_active": disruption.is_active, "remaining_ticks": max(0, last_tick - latest_tick) if disruption.is_active else 0}


@router.post("/{line_id}/disruptions", response_model=DisruptionResponse, status_code=status.HTTP_201_CREATED)
def create_disruption(line_id: int, payload: DisruptionCreate, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    line = get_owned_line(db, line_id, user)
    disruption = Disruption(line_id=line.id, disruption_type=payload.disruption_type, severity=payload.severity,
                            started_at_tick=get_next_tick_number(db, line.id), duration_ticks=payload.duration_ticks, is_active=True)
    db.add(disruption)
    db.commit()
    db.refresh(disruption)
    return serialize_disruption(disruption, disruption.started_at_tick - 1)


@router.get("/{line_id}/disruptions", response_model=list[DisruptionResponse])
def list_disruptions(line_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    line = get_owned_line(db, line_id, user)
    latest_tick = get_next_tick_number(db, line.id) - 1
    items = db.query(Disruption).filter(Disruption.line_id == line.id).order_by(Disruption.id).all()
    return [serialize_disruption(item, latest_tick) for item in items]
