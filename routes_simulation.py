"""Production tick and status endpoints."""
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from auth import get_current_user
from database import get_db
from helpers import get_owned_line
from models import User
from schemas import LineStatusResponse, TickResponse
from simulation import compute_status, run_tick

router = APIRouter(prefix="/lines", tags=["simulation"])


@router.post("/{line_id}/simulate/tick", response_model=TickResponse)
def simulate_ticks(line_id: int, ticks: int = Query(1, ge=1, le=50), db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    line = get_owned_line(db, line_id, user)
    results = []
    for _ in range(ticks):
        results.extend(run_tick(db, line))
    return {"line_id": line.id, "ticks_run": ticks, "results": results}


@router.get("/{line_id}/status", response_model=LineStatusResponse)
def line_status(line_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    line = get_owned_line(db, line_id, user)
    return compute_status(db, line)
