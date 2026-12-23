from datetime import datetime, timezone
from unittest.mock import patch

import pytest
from fastapi import HTTPException
from sqlalchemy.orm import Session

import agents
import agents_plus
from apikeys import hash_api_key
from database import get_engine
from limiter import rate_limit_identity
from models import AgentRun, ApiKey, ProductionEvent, UsageCounter, User
from plan_limits import get_plan_limits
from tests.conftest import auth, create_line, signup, token
from usage import increment_usage, utc_usage_date


def make_station(name="Press", rate=100, defects=0.1):
    return {"name": name, "base_rate": rate, "base_defect_rate": defects}


def get_user(email="user@example.com"):
    with Session(get_engine()) as db:
        return db.query(User).filter(User.email == email).one()


def test_scheduler_and_quality_agents_use_calculated_data(client, monkeypatch):
    signup(client)
    access = token(client)
    line = create_line(client, access)
    with patch("simulation.random.uniform", return_value=1.0):
        assert client.post(f"/lines/{line['id']}/simulate/tick", headers=auth(access)).status_code == 200
    monkeypatch.setattr(agents, "_call_llm", lambda agent_type, based_on: f"Advice for {agent_type}")

    scheduler = client.post(f"/lines/{line['id']}/agents/scheduler", headers=auth(access))
    assert scheduler.status_code == 200
    assert scheduler.json()["based_on"]["station_totals"][0]["units_produced"] == 100
    assert scheduler.json()["report"] == "Advice for scheduler"

    quality = client.post(f"/lines/{line['id']}/agents/quality", headers=auth(access))
    assert quality.status_code == 200
    data = quality.json()["based_on"]
    assert data["station_totals"][0]["defect_rate"] == 0.1
    assert data["stations_above_threshold"][0]["station"] == "Cutting"
    with Session(get_engine()) as db:
        saved = db.query(AgentRun).filter(AgentRun.line_id == line["id"]).all()
        assert len(saved) == 2
        assert saved[0].input_data == scheduler.json()["based_on"]
        assert saved[0].output_data == {"report": "Advice for scheduler"}


def test_maintenance_threshold_and_no_data_provider_error(client, monkeypatch):
    signup(client)
    access = token(client)
    line = create_line(client, access)
    empty = client.post(f"/lines/{line['id']}/agents/maintenance", headers=auth(access))
    assert empty.status_code == 400

    with Session(get_engine()) as db:
        db.add(ProductionEvent(line_id=line["id"], tick_number=1, station_name="Cutting", units_produced=5000, defective_units=0))
        db.commit()
    monkeypatch.setattr(agents_plus, "_call_llm", lambda agent_type, based_on: "Schedule maintenance review")
    response = client.post(f"/lines/{line['id']}/agents/maintenance", headers=auth(access))
    assert response.status_code == 200
    assert response.json()["based_on"]["stations_at_or_above_threshold"] == [
        {"station": "Cutting", "lifetime_units_produced": 5000}
    ]

    with patch("simulation.random.uniform", return_value=1.0):
        client.post(f"/lines/{line['id']}/simulate/tick", headers=auth(access))
    monkeypatch.setattr(agents, "_call_llm", lambda *_: (_ for _ in ()).throw(agents.AIProviderError("AI provider request failed", 503)))
    failed = client.post(f"/lines/{line['id']}/agents/quality", headers=auth(access))
    assert failed.status_code == 503


def test_llm_missing_credentials_and_provider_errors_are_safe(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "")
    monkeypatch.setenv("GROQ_MODEL", "test-model")
    with pytest.raises(agents.AIProviderError) as missing_key:
        agents._call_llm("quality", {"units": 1})
    assert missing_key.value.status_code == 503

    monkeypatch.setenv("GROQ_API_KEY", "test-only-not-a-real-key")

    class BrokenClient:
        class chat:
            class completions:
                @staticmethod
                def create(**_kwargs):
                    raise RuntimeError("provider detail must not be returned")

    monkeypatch.setattr("groq.Groq", lambda **_kwargs: BrokenClient())
    with pytest.raises(agents.AIProviderError) as provider_error:
        agents._call_llm("quality", {"units": 1})
    assert provider_error.value.status_code == 502
    assert "provider detail" not in str(provider_error.value)


def test_run_all_saves_four_agent_runs_and_charges_one_quota(client, monkeypatch):
    user = signup(client)
    access = token(client)
    line = create_line(client, access)
    with patch("simulation.random.uniform", return_value=1.0):
        client.post(f"/lines/{line['id']}/simulate/tick", headers=auth(access))
    monkeypatch.setattr(agents, "_call_llm", lambda agent_type, based_on: f"{agent_type} report")
    monkeypatch.setattr(agents_plus, "_call_llm", lambda agent_type, based_on: f"{agent_type} report")

    response = client.post(f"/lines/{line['id']}/agents/run-all", headers=auth(access))
    assert response.status_code == 200
    body = response.json()
    assert set(body["specialists"]) == {"scheduler", "quality", "maintenance"}
    assert body["coordinator"]["agent_type"] == "coordinator"
    with Session(get_engine()) as db:
        runs = db.query(AgentRun).filter(AgentRun.line_id == line["id"]).all()
        assert sorted(run.agent_type for run in runs) == ["coordinator", "maintenance", "quality", "scheduler"]
        usage = db.query(UsageCounter).filter(UsageCounter.user_id == user["id"]).one()
        assert usage.agent_runs_today == 1
    history = client.get(f"/lines/{line['id']}/agents/reports", headers=auth(access))
    assert history.status_code == 200 and len(history.json()) == 4
    signup(client, "other@example.com")
    other = token(client, "other@example.com")
    assert client.get(f"/lines/{line['id']}/agents/reports", headers=auth(other)).status_code == 404


def test_api_key_lifecycle_hashing_and_tenant_isolation(client):
    signup(client)
    access = token(client)
    line = create_line(client, access)
    created = client.post("/api-keys", headers=auth(access), json={"name": "automation"})
    assert created.status_code == 201
    key = created.json()["api_key"]
    key_id = created.json()["id"]
    assert key.startswith("dts_")
    with Session(get_engine()) as db:
        stored = db.get(ApiKey, key_id)
        assert stored.key_hash == hash_api_key(key)
        assert stored.key_hash != key
        assert stored.key_prefix == key[:12]

    listed = client.get("/api-keys", headers=auth(access))
    assert listed.status_code == 200
    assert "api_key" not in listed.json()[0] and "key_hash" not in listed.json()[0]
    public = client.get(f"/api/v1/lines/{line['id']}/status", headers={"x-api-key": key})
    assert public.status_code == 200
    with Session(get_engine()) as db:
        api_usage = db.query(UsageCounter).filter(UsageCounter.user_id == get_user().id).one()
        assert api_usage.api_calls_today == 1
    assert client.get(f"/api/v1/lines/{line['id']}/status", headers={"x-api-key": "dts_invalid"}).status_code == 401

    signup(client, "other@example.com")
    other = token(client, "other@example.com")
    assert client.get("/api-keys", headers=auth(other)).json() == []
    assert client.delete(f"/api-keys/{key_id}", headers=auth(other)).status_code == 404
    assert client.delete(f"/api-keys/{key_id}", headers=auth(access)).status_code == 204
    assert client.get(f"/api/v1/lines/{line['id']}/status", headers={"x-api-key": key}).status_code == 401


def test_rate_limit_is_30_per_key_and_isolated_between_keys(client):
    signup(client)
    access = token(client)
    line = create_line(client, access)
    first_key = client.post("/api-keys", headers=auth(access), json={"name": "first"}).json()["api_key"]
    second_key = client.post("/api-keys", headers=auth(access), json={"name": "second"}).json()["api_key"]
    for _ in range(30):
        assert client.get(f"/api/v1/lines/{line['id']}/status", headers={"x-api-key": first_key}).status_code == 200
    assert client.get(f"/api/v1/lines/{line['id']}/status", headers={"x-api-key": first_key}).status_code == 429
    assert client.get(f"/api/v1/lines/{line['id']}/status", headers={"x-api-key": second_key}).status_code == 200


def test_rate_limit_identity_hashes_api_keys_and_falls_back_to_ip():
    class RequestStub:
        headers = {"x-api-key": "dts-test-secret"}
        client = type("Client", (), {"host": "192.0.2.44"})()

    keyed = rate_limit_identity(RequestStub())
    assert keyed.startswith("api-key:")
    assert "dts-test-secret" not in keyed
    RequestStub.headers = {}
    assert rate_limit_identity(RequestStub()) == "192.0.2.44"


def test_usage_utc_rollover_limits_and_tenant_isolation(client):
    signup(client)
    user = get_user()
    first_day = datetime(2026, 1, 1, 23, 59, tzinfo=timezone.utc)
    next_day = datetime(2026, 1, 2, 0, 1, tzinfo=timezone.utc)
    assert utc_usage_date(first_day) == "2026-01-01"
    with Session(get_engine()) as db:
        increment_usage(db, db.get(User, user.id), "agent_runs", now=first_day)
    with Session(get_engine()) as db:
        db_user = db.get(User, user.id)
        response = client.get("/usage", headers=auth(token(client)))
    assert response.status_code == 200
    assert response.json()["plan"] == "free"
    assert response.json()["factory_line_limit"] == 1
    assert response.json()["daily_agent_run_limit"] == 10
    assert response.json()["daily_api_call_limit"] == 200
    with Session(get_engine()) as db:
        db_user = db.get(User, user.id)
        day_two = increment_usage(db, db_user, "agent_runs", now=next_day)
        assert day_two.agent_runs_today == 1
        assert day_two.last_reset_date == "2026-01-02"
        assert db.query(UsageCounter).filter(
            UsageCounter.user_id == user.id,
            UsageCounter.usage_date.in_(["2026-01-01", "2026-01-02"]),
        ).count() == 2

        for _ in range(9):
            increment_usage(db, db_user, "agent_runs", now=next_day)
        with pytest.raises(HTTPException) as limited:
            increment_usage(db, db_user, "agent_runs", now=next_day)
        assert limited.value.status_code == 429
        db_user.plan = "pro"
        db.commit()
        assert increment_usage(db, db_user, "agent_runs", now=next_day).agent_runs_today == 11
        assert get_plan_limits(db_user.plan)["daily_agent_runs"] == 1000
        assert get_plan_limits(db_user.plan)["daily_api_calls"] == 50000

    signup(client, "other@example.com")
    other_user = get_user("other@example.com")
    with Session(get_engine()) as db:
        db_other = db.get(User, other_user.id)
        other_usage = increment_usage(db, db_other, "api_calls", now=next_day)
        assert other_usage.api_calls_today == 1
        day_two_counter = db.query(UsageCounter).filter(
            UsageCounter.user_id == user.id,
            UsageCounter.usage_date == "2026-01-02",
        ).one()
        assert day_two_counter.api_calls_today == 0

        other_usage.api_calls_today = get_plan_limits("free")["daily_api_calls"]
        db.commit()
        with pytest.raises(HTTPException) as api_limited:
            increment_usage(db, db_other, "api_calls", now=next_day)
        assert api_limited.value.status_code == 429
