"""UTC daily usage accounting and quota dependencies."""
from datetime import datetime, timezone

from fastapi import Depends, HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from auth import get_current_user
from database import get_db
from helpers import get_owned_line
from models import FactoryLine, UsageCounter, User
from plan_limits import get_plan_limits, normalize_plan


def utc_usage_date(now: datetime | None = None) -> str:
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    return current.astimezone(timezone.utc).date().isoformat()


def _get_or_create_daily_counter(db: Session, user_id: int, day: str) -> UsageCounter:
    record = (
        db.query(UsageCounter)
        .filter(UsageCounter.user_id == user_id, UsageCounter.usage_date == day)
        .with_for_update()
        .first()
    )
    if record:
        return record

    record = UsageCounter(user_id=user_id, usage_date=day, agent_runs=0, api_calls=0)
    db.add(record)
    try:
        db.flush()
    except IntegrityError:
        # Concurrent first use can race on uq_usage_user_date. Roll back this
        # transaction and reuse the row created by the other request.
        db.rollback()
        record = (
            db.query(UsageCounter)
            .filter(UsageCounter.user_id == user_id, UsageCounter.usage_date == day)
            .with_for_update()
            .first()
        )
        if record is None:
            raise
    return record


def get_or_create_today(db: Session, user: User, now: datetime | None = None) -> UsageCounter:
    record = _get_or_create_daily_counter(db, user.id, utc_usage_date(now))
    db.commit()
    db.refresh(record)
    return record


def increment_usage(
    db: Session,
    user: User,
    usage_type: str,
    now: datetime | None = None,
) -> UsageCounter:
    if usage_type not in {"agent_runs", "api_calls"}:
        raise ValueError("usage_type must be agent_runs or api_calls")

    plan = normalize_plan(user.plan)
    limits = get_plan_limits(plan)
    limit_key = "daily_agent_runs" if usage_type == "agent_runs" else "daily_api_calls"
    limit = limits[limit_key]
    record = _get_or_create_daily_counter(db, user.id, utc_usage_date(now))
    current = getattr(record, usage_type)
    if current >= limit:
        raise HTTPException(status_code=429, detail=f"Daily {usage_type.replace('_', ' ')} quota reached")
    setattr(record, usage_type, current + 1)
    db.commit()
    db.refresh(record)
    return record


def usage_snapshot(db: Session, user: User, now: datetime | None = None) -> dict:
    plan = normalize_plan(user.plan)
    limits = get_plan_limits(plan)
    counter = get_or_create_today(db, user, now)
    line_count = db.query(FactoryLine).filter(FactoryLine.user_id == user.id).count()
    return {
        "plan": plan,
        "factory_lines_used": line_count,
        "factory_line_limit": limits["factory_lines"],
        "agent_runs_today": counter.agent_runs_today,
        "daily_agent_run_limit": limits["daily_agent_runs"],
        "api_calls_today": counter.api_calls_today,
        "daily_api_call_limit": limits["daily_api_calls"],
        "last_reset_date": counter.last_reset_date,
    }


def require_agent_run_quota(
    line_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> FactoryLine:
    line = get_owned_line(db, line_id, user)
    increment_usage(db, user, "agent_runs")
    return line
