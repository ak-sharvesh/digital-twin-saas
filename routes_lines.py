"""Tenant-scoped factory line configuration endpoints."""
from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from auth import get_current_user
from database import get_db
from helpers import get_owned_line
from models import FactoryLine, User
from plan_limits import get_plan_limits
from schemas import FactoryLineCreate, FactoryLineResponse

router = APIRouter(prefix="/lines", tags=["factory lines"])


@router.post("", response_model=FactoryLineResponse, status_code=status.HTTP_201_CREATED)
def create_line(payload: FactoryLineCreate, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    count = db.query(FactoryLine).filter(FactoryLine.user_id == user.id).count()
    if count >= get_plan_limits(user.plan)["factory_lines"]:
        raise HTTPException(status_code=403, detail="Factory line limit reached for your plan")
    line = FactoryLine(user_id=user.id, name=payload.name, stations=[station.model_dump() for station in payload.stations])
    db.add(line)
    db.commit()
    db.refresh(line)
    return line


@router.get("", response_model=list[FactoryLineResponse])
def list_lines(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return db.query(FactoryLine).filter(FactoryLine.user_id == user.id).order_by(FactoryLine.id).all()


@router.get("/{line_id}", response_model=FactoryLineResponse)
def retrieve_line(line_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return get_owned_line(db, line_id, user)


@router.put("/{line_id}", response_model=FactoryLineResponse)
def update_line(line_id: int, payload: FactoryLineCreate, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    line = get_owned_line(db, line_id, user)
    line.name = payload.name
    line.stations = [station.model_dump() for station in payload.stations]
    db.commit()
    db.refresh(line)
    return line


@router.delete("/{line_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_line(line_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    line = get_owned_line(db, line_id, user)
    db.delete(line)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
