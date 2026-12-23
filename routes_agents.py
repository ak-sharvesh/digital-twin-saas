"""Tenant-scoped AI agent endpoints with one quota charge per request."""
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from agents import AIProviderError, NoProductionDataError, run_quality_agent, run_scheduler_agent
from agents_plus import run_maintenance_agent, run_coordinator_agent
from auth import get_current_user
from database import get_db
from helpers import get_owned_line
from models import AgentRun, User
from schemas import AgentReportHistoryItem, AgentReportItem, RunAllResponse
from usage import require_agent_run_quota

router = APIRouter(prefix="/lines", tags=["agents"])


@router.get("/{line_id}/agents/reports", response_model=list[AgentReportHistoryItem])
def list_agent_reports(
    line_id: int,
    limit: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """List saved reports for an owned line without consuming an agent quota."""
    line = get_owned_line(db, line_id, user)
    runs = (
        db.query(AgentRun)
        .filter(AgentRun.line_id == line.id)
        .order_by(AgentRun.created_at.desc(), AgentRun.id.desc())
        .limit(limit)
        .all()
    )
    items = []
    for run in runs:
        output = run.output_data if isinstance(run.output_data, dict) else {}
        items.append({
            "run_id": run.id,
            "line_id": run.line_id,
            "agent_type": run.agent_type,
            "report": output.get("report", ""),
            "based_on": run.input_data or {},
            "created_at": run.created_at,
        })
    return items


def _call_agent(agent_function, db: Session, line_id: int, user: User):
    line = get_owned_line(db, line_id, user)
    try:
        return agent_function(db, line)
    except NoProductionDataError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except AIProviderError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.post("/{line_id}/agents/scheduler", response_model=AgentReportItem, dependencies=[Depends(require_agent_run_quota)])
def scheduler_agent(line_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return _call_agent(run_scheduler_agent, db, line_id, user)


@router.post("/{line_id}/agents/quality", response_model=AgentReportItem, dependencies=[Depends(require_agent_run_quota)])
def quality_agent(line_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return _call_agent(run_quality_agent, db, line_id, user)


@router.post("/{line_id}/agents/maintenance", response_model=AgentReportItem, dependencies=[Depends(require_agent_run_quota)])
def maintenance_agent(line_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return _call_agent(run_maintenance_agent, db, line_id, user)


@router.post("/{line_id}/agents/run-all", response_model=RunAllResponse, dependencies=[Depends(require_agent_run_quota)])
def run_all_agents(line_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    line = get_owned_line(db, line_id, user)
    try:
        return run_coordinator_agent(db, line)
    except NoProductionDataError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except AIProviderError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
