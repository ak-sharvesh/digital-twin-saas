from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from jose import jwt
from models import FactoryLine
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateTable

from tests.conftest import auth, create_line, signup, token


def test_auth_register_login_profile_and_token_validation(client):
    user = signup(client, " User@Example.com ")
    assert user["email"] == "user@example.com"
    assert "hashed_password" not in user
    assert client.post("/auth/register", json={"email": "USER@example.com", "password": "correct-horse-123"}).status_code == 409
    access = token(client)
    assert client.get("/auth/me", headers=auth(access)).json()["email"] == "user@example.com"
    assert client.post("/auth/login", data={"username": "user@example.com", "password": "wrong-password"}).status_code == 401
    assert client.get("/auth/me", headers=auth("invalid.token.value")).status_code == 401
    expired = jwt.encode({"sub": "1", "exp": datetime.now(timezone.utc) - timedelta(minutes=1)}, "test-only-secret-key-that-is-never-used-outside-tests", algorithm="HS256")
    assert client.get("/auth/me", headers=auth(expired)).status_code == 401


def test_lines_tenant_isolation_and_free_limit(client):
    signup(client)
    a = token(client)
    line = create_line(client, a)
    assert len(client.get("/lines", headers=auth(a)).json()) == 1
    assert client.post("/lines", headers=auth(a), json={"name": "second", "stations": [{"name": "S", "base_rate": 1, "base_defect_rate": 0}]}).status_code == 403
    update_body = {"name": "Updated line", "stations": [{"name": "Assembly", "base_rate": 25, "base_defect_rate": 0.02}]}
    assert client.put(f"/lines/{line['id']}", headers=auth(a), json=update_body).status_code == 200
    signup(client, "other@example.com")
    b = token(client, "other@example.com")
    assert client.get(f"/lines/{line['id']}", headers=auth(b)).status_code == 404
    assert client.put(f"/lines/{line['id']}", headers=auth(b), json=update_body).status_code == 404
    assert client.delete(f"/lines/{line['id']}", headers=auth(b)).status_code == 404
    assert client.get(f"/lines/{line['id']}", headers=auth(a)).json()["name"] == "Updated line"
    assert client.delete(f"/lines/{line['id']}", headers=auth(a)).status_code == 204


def test_station_validation(client):
    signup(client)
    access = token(client)
    bad = client.post("/lines", headers=auth(access), json={"name": "Line", "stations": [{"name": " ", "base_rate": 0, "base_defect_rate": 1.5}]})
    assert bad.status_code == 422


def test_factory_line_maps_legacy_supabase_column_names():
    assert FactoryLine.__table__.c.owner_id is FactoryLine.__table__.c["owner_id"]
    assert FactoryLine.__table__.c.config is FactoryLine.__table__.c["config"]
    assert FactoryLine.user_id.property.columns[0].name == "owner_id"
    assert FactoryLine.stations.property.columns[0].name == "config"
    ddl = str(CreateTable(FactoryLine.__table__).compile(dialect=postgresql.dialect()))
    assert "owner_id INTEGER NOT NULL" in ddl
    assert "config JSON NOT NULL" in ddl
    assert "FOREIGN KEY(owner_id) REFERENCES users (id)" in ddl
    assert "user_id INTEGER" not in ddl


def test_simulation_persists_sequential_ticks_and_status(client):
    signup(client)
    access = token(client)
    line = create_line(client, access)
    with patch("simulation.random.uniform", side_effect=[1.0, 1.0] * 4):
        result = client.post(f"/lines/{line['id']}/simulate/tick?ticks=2", headers=auth(access))
    assert result.status_code == 200
    assert result.json()["ticks_run"] == 2
    events = result.json()["results"]
    assert [event["tick_number"] for event in events] == [1, 1, 2, 2]
    assert all(e["defective_units"] <= e["units_produced"] for e in events)
    status = client.get(f"/lines/{line['id']}/status", headers=auth(access)).json()
    assert status["latest_tick"] == 2 and status["ticks_considered"] == 2
    assert status["recent_units_produced"] == 320
    assert status["recent_defective_units"] == 26
    assert status["recent_defect_rate"] == 26 / 320


def test_disruption_effects_and_tick_expiry(client):
    signup(client)
    access = token(client)
    line = create_line(client, access)
    created = client.post(f"/lines/{line['id']}/disruptions", headers=auth(access), json={"disruption_type": "machine_breakdown", "severity": 0.5, "duration_ticks": 1})
    assert created.status_code == 201 and created.json()["started_at_tick"] == 1
    with patch("simulation.random.uniform", return_value=1.0):
        result = client.post(f"/lines/{line['id']}/simulate/tick?ticks=2", headers=auth(access)).json()
    station_results = result["results"]
    assert station_results[0]["units_produced"] == 50
    assert station_results[2]["units_produced"] == 100
    disruptions = client.get(f"/lines/{line['id']}/disruptions", headers=auth(access)).json()
    assert disruptions[0]["is_active"] is False


def test_disruption_types_math_and_disruption_tenant_isolation(client):
    signup(client)
    access = token(client)
    line = create_line(client, access)
    for kind, severity in [("machine_breakdown", 0.5), ("supply_delay", 0.5), ("quality_drop", 0.5)]:
        assert client.post(f"/lines/{line['id']}/disruptions", headers=auth(access), json={"disruption_type": kind, "severity": severity, "duration_ticks": 2}).status_code == 201
    with patch("simulation.random.uniform", return_value=1.0):
        result = client.post(f"/lines/{line['id']}/simulate/tick", headers=auth(access)).json()["results"]
    assert result[0]["units_produced"] == 100 * 0.5 * 0.7
    assert result[0]["defective_units"] <= result[0]["units_produced"]
    signup(client, "other@example.com")
    other = token(client, "other@example.com")
    assert client.get(f"/lines/{line['id']}/disruptions", headers=auth(other)).status_code == 404
    invalid = client.post(f"/lines/{line['id']}/disruptions", headers=auth(access), json={"disruption_type": "fire", "severity": 1.2, "duration_ticks": 0})
    assert invalid.status_code == 422


def test_supply_delay_and_quality_drop_individually(client):
    signup(client)
    access = token(client)
    line = create_line(client, access)
    client.post(f"/lines/{line['id']}/disruptions", headers=auth(access), json={"disruption_type": "supply_delay", "severity": 1, "duration_ticks": 2})
    with patch("simulation.random.uniform", return_value=1.0):
        supply = client.post(f"/lines/{line['id']}/simulate/tick", headers=auth(access)).json()["results"]
    assert supply[0]["units_produced"] == 40
    assert supply[0]["defective_units"] == 4

    line2 = create_line_for_pro(client, access)
    client.post(f"/lines/{line2['id']}/disruptions", headers=auth(access), json={"disruption_type": "quality_drop", "severity": 1, "duration_ticks": 2})
    with patch("simulation.random.uniform", return_value=1.0):
        quality = client.post(f"/lines/{line2['id']}/simulate/tick", headers=auth(access)).json()["results"]
    assert quality[0]["units_produced"] == 100
    assert quality[0]["defective_units"] == 40


def create_line_for_pro(client, access):
    from database import get_engine
    from sqlalchemy.orm import Session
    from models import User
    with Session(get_engine()) as db:
        user = db.query(User).filter(User.email == "user@example.com").first()
        user.plan = "pro"
        db.commit()
    return create_line(client, access, "Second line")
