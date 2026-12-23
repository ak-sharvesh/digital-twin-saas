"""Deterministic-by-injection, tick-based production and disruption logic."""
import random
from typing import Any

from sqlalchemy.orm import Session

from models import Disruption, FactoryLine, ProductionEvent


def get_next_tick_number(db: Session, line_id: int) -> int:
    latest = db.query(ProductionEvent.tick_number).filter(ProductionEvent.line_id == line_id).order_by(ProductionEvent.tick_number.desc()).first()
    return (latest[0] if latest else 0) + 1


def get_recent_events(db: Session, line_id: int, ticks: int = 10) -> list[ProductionEvent]:
    latest_tick = get_next_tick_number(db, line_id) - 1
    if latest_tick == 0:
        return []
    first_tick = max(1, latest_tick - max(1, ticks) + 1)
    return (db.query(ProductionEvent).filter(ProductionEvent.line_id == line_id, ProductionEvent.tick_number >= first_tick)
            .order_by(ProductionEvent.tick_number, ProductionEvent.id).all())


def get_active_disruptions(db: Session, line_id: int, tick_number: int | None = None) -> list[Disruption]:
    tick = tick_number if tick_number is not None else get_next_tick_number(db, line_id)
    candidates = db.query(Disruption).filter(Disruption.line_id == line_id, Disruption.is_active.is_(True)).all()
    active = []
    for disruption in candidates:
        end_exclusive = disruption.started_at_tick + disruption.duration_ticks
        if tick >= end_exclusive:
            disruption.is_active = False
        elif disruption.started_at_tick <= tick:
            active.append(disruption)
    return active


def apply_disruption_effects(disruptions: list[Disruption]) -> tuple[float, float]:
    production_multiplier = 1.0
    defect_multiplier = 1.0
    for disruption in disruptions:
        if disruption.disruption_type == "machine_breakdown":
            production_multiplier *= max(0.0, 1.0 - disruption.severity)
        elif disruption.disruption_type == "supply_delay":
            production_multiplier *= max(0.0, 1.0 - disruption.severity * 0.6)
        elif disruption.disruption_type == "quality_drop":
            defect_multiplier *= 1.0 + disruption.severity * 3.0
    return production_multiplier, defect_multiplier


def run_tick(db: Session, line: FactoryLine) -> list[ProductionEvent]:
    """Persist all station results atomically for one tick."""
    tick_number = get_next_tick_number(db, line.id)
    try:
        disruptions = get_active_disruptions(db, line.id, tick_number)
        production_multiplier, defect_multiplier = apply_disruption_effects(disruptions)
        created: list[ProductionEvent] = []
        for station in line.stations:
            raw_production = float(station["base_rate"]) * random.uniform(0.9, 1.1) * production_multiplier
            produced = max(0, round(raw_production))
            raw_defect_rate = float(station["base_defect_rate"]) * random.uniform(0.8, 1.3) * defect_multiplier
            defect_rate = min(1.0, max(0.0, raw_defect_rate))
            defective = min(produced, max(0, round(produced * defect_rate)))
            event = ProductionEvent(line_id=line.id, tick_number=tick_number, station_name=station["name"],
                                    units_produced=produced, defective_units=defective)
            db.add(event)
            created.append(event)
        db.flush()
        # Disruptions whose final tick just ran become inactive immediately.
        get_active_disruptions(db, line.id, tick_number + 1)
        db.commit()
        for event in created:
            db.refresh(event)
        return created
    except Exception:
        db.rollback()
        raise


def compute_status(db: Session, line: FactoryLine, ticks: int = 10) -> dict[str, Any]:
    events = get_recent_events(db, line.id, ticks)
    produced = sum(event.units_produced for event in events)
    defective = sum(event.defective_units for event in events)
    considered_ticks = len({event.tick_number for event in events})
    latest_tick = get_next_tick_number(db, line.id) - 1
    active = get_active_disruptions(db, line.id, latest_tick)
    db.commit()  # persist any elapsed disruption expiry discovered while reading status
    disruptions = []
    for d in active:
        end_tick = d.started_at_tick + d.duration_ticks - 1
        disruptions.append({"id": d.id, "disruption_type": d.disruption_type, "severity": d.severity,
                            "started_at_tick": d.started_at_tick, "duration_ticks": d.duration_ticks,
                            "is_active": d.is_active, "remaining_ticks": max(0, end_tick - latest_tick)})
    return {"line_name": line.name, "latest_tick": latest_tick, "ticks_considered": considered_ticks,
            "recent_units_produced": produced, "recent_defective_units": defective,
            "recent_defect_rate": defective / produced if produced else 0.0,
            "active_disruptions": disruptions}
