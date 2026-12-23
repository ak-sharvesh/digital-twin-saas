"""Maintenance and coordinator agents."""
from typing import Any

from sqlalchemy import func
from sqlalchemy.orm import Session

from agents import AIProviderError, NoProductionDataError, _call_llm, _save
from models import FactoryLine, ProductionEvent

MAINTENANCE_THRESHOLD = 5000


def run_maintenance_agent(db: Session, line: FactoryLine) -> dict[str, Any]:
    rows = (
        db.query(ProductionEvent.station_name, func.sum(ProductionEvent.units_produced))
        .filter(ProductionEvent.line_id == line.id)
        .group_by(ProductionEvent.station_name)
        .all()
    )
    if not rows:
        raise NoProductionDataError("No production data is available for this factory line")
    totals = {name: int(units or 0) for name, units in rows}
    for station in line.stations:
        totals.setdefault(station["name"], 0)
    station_totals = [
        {"station": name, "lifetime_units_produced": units}
        for name, units in sorted(totals.items())
    ]
    based_on = {
        "line_name": line.name,
        "maintenance_threshold_units": MAINTENANCE_THRESHOLD,
        "station_lifetime_production": station_totals,
        "stations_at_or_above_threshold": [
            station for station in station_totals
            if station["lifetime_units_produced"] >= MAINTENANCE_THRESHOLD
        ],
    }
    report = _call_llm("maintenance", based_on)
    return _save(db, line, "maintenance", based_on, report)


def run_coordinator_agent(db: Session, line: FactoryLine) -> dict[str, Any]:
    from agents import run_quality_agent, run_scheduler_agent

    scheduler = run_scheduler_agent(db, line)
    quality = run_quality_agent(db, line)
    maintenance = run_maintenance_agent(db, line)
    specialist_reports = {
        "scheduler": {"report": scheduler["report"], "based_on": scheduler["based_on"]},
        "quality": {"report": quality["report"], "based_on": quality["based_on"]},
        "maintenance": {"report": maintenance["report"], "based_on": maintenance["based_on"]},
    }
    based_on = {"specialist_reports": specialist_reports}
    report = _call_llm("coordinator", based_on)
    coordinator = _save(db, line, "coordinator", based_on, report)
    return {"specialists": {"scheduler": scheduler, "quality": quality, "maintenance": maintenance}, "coordinator": coordinator}
