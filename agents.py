"""Scheduler and quality agents: Python computes metrics; Groq writes advice."""
import json
import os
from typing import Any

from dotenv import load_dotenv
from sqlalchemy.orm import Session

from models import AgentRun, FactoryLine, ProductionEvent
from simulation import get_active_disruptions, get_next_tick_number, get_recent_events

load_dotenv()


class AIProviderError(Exception):
    def __init__(self, message: str, status_code: int = 502):
        super().__init__(message)
        self.status_code = status_code


class NoProductionDataError(Exception):
    pass


def _station_totals(line: FactoryLine, events: list[ProductionEvent]) -> list[dict[str, Any]]:
    totals: dict[str, dict[str, Any]] = {}
    for station in line.stations:
        totals.setdefault(station["name"], {"station": station["name"], "units_produced": 0, "defective_units": 0})
    for event in events:
        station_totals = totals.setdefault(
            event.station_name,
            {"station": event.station_name, "units_produced": 0, "defective_units": 0},
        )
        station_totals["units_produced"] += event.units_produced
        station_totals["defective_units"] += event.defective_units
    for station_totals in totals.values():
        units = station_totals["units_produced"]
        station_totals["defect_rate"] = station_totals["defective_units"] / units if units else 0.0
    return list(totals.values())


def _call_llm(agent_type: str, based_on: dict[str, Any]) -> str:
    api_key = os.getenv("GROQ_API_KEY", "").strip()
    model = os.getenv("GROQ_MODEL", "").strip()
    if not api_key:
        raise AIProviderError("AI provider is not configured", status_code=503)
    if not model:
        raise AIProviderError("AI model is not configured", status_code=503)

    task_instructions = ""
    if agent_type == "coordinator":
        task_instructions = (
            " Organize the combined plan under production scheduling priorities, quality risks, "
            "maintenance priorities, conflicts between recommendations, and the action that "
            "should take priority with a data-supported reason."
        )

    try:
        from groq import Groq

        client = Groq(api_key=api_key)
        response = client.chat.completions.create(
            model=model,
            temperature=0.2,
            max_tokens=600,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are an industrial operations advisor. Use only the supplied data. "
                        "Do not invent measurements, percentages, thresholds, or fault claims. "
                        "If evidence is insufficient, say so. Return a concise actionable recommendation."
                        + task_instructions
                    ),
                },
                {
                    "role": "user",
                    "content": f"Agent: {agent_type}\nStructured data calculated by Python:\n{json.dumps(based_on, sort_keys=True)}",
                },
            ],
        )
        content = response.choices[0].message.content
        if not content or not content.strip():
            raise AIProviderError("AI provider returned an empty recommendation")
        return content.strip()
    except AIProviderError:
        raise
    except Exception as exc:
        status_code = 503 if type(exc).__name__ == "RateLimitError" else 502
        # Never include provider exception text: SDK errors may contain request
        # metadata, and credentials must not leak into API responses or logs.
        raise AIProviderError("AI provider request failed", status_code=status_code) from exc


def _save(db: Session, line: FactoryLine, agent_type: str, based_on: dict[str, Any], report: str) -> dict[str, Any]:
    run = AgentRun(
        line_id=line.id,
        agent_type=agent_type,
        input_data=based_on,
        output_data={"report": report},
        status="completed",
    )
    db.add(run)
    db.commit()
    db.refresh(run)
    return {
        "run_id": run.id,
        "agent_type": run.agent_type,
        "report": report,
        "based_on": based_on,
        "created_at": run.created_at,
    }


def _recent_summary(db: Session, line: FactoryLine) -> tuple[list[ProductionEvent], list[dict[str, Any]]]:
    events = get_recent_events(db, line.id, ticks=10)
    if not events:
        raise NoProductionDataError("No production data is available for this factory line")
    return events, _station_totals(line, events)


def run_scheduler_agent(db: Session, line: FactoryLine) -> dict[str, Any]:
    events, stations = _recent_summary(db, line)
    latest_tick = get_next_tick_number(db, line.id) - 1
    disruptions = get_active_disruptions(db, line.id, latest_tick)
    based_on = {
        "line_name": line.name,
        "latest_tick": latest_tick,
        "ticks_considered": len({event.tick_number for event in events}),
        "station_totals": stations,
        "active_disruptions": [
            {"type": d.disruption_type, "severity": d.severity, "remaining_ticks": max(0, d.started_at_tick + d.duration_ticks - 1 - latest_tick)}
            for d in disruptions
        ],
    }
    report = _call_llm("scheduler", based_on)
    return _save(db, line, "scheduler", based_on, report)


def run_quality_agent(db: Session, line: FactoryLine) -> dict[str, Any]:
    events, stations = _recent_summary(db, line)
    based_on = {
        "line_name": line.name,
        "ticks_considered": len({event.tick_number for event in events}),
        "station_totals": stations,
        "quality_threshold": 0.05,
        "stations_above_threshold": [station for station in stations if station["defect_rate"] > 0.05],
    }
    report = _call_llm("quality", based_on)
    return _save(db, line, "quality", based_on, report)
