import os

os.environ.setdefault("SECRET_KEY", "test-only-secret-key-that-is-never-used-outside-tests")
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")

import pytest
from fastapi.testclient import TestClient

from database import Base, configure_database, get_db
from main import app
from limiter import limiter as rate_limiter


@pytest.fixture
def client():
    rate_limiter.reset()
    engine = configure_database("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    def override_db():
        from database import _SessionLocal
        session = _SessionLocal()
        try:
            yield session
        finally:
            session.close()
    app.dependency_overrides[get_db] = override_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    Base.metadata.drop_all(engine)
    engine.dispose()
    rate_limiter.reset()


def signup(client, email="user@example.com", password="correct-horse-123"):
    response = client.post("/auth/register", json={"email": email, "password": password})
    assert response.status_code == 201, response.text
    return response.json()


def token(client, email="user@example.com", password="correct-horse-123"):
    response = client.post("/auth/login", data={"username": email, "password": password})
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


def auth(token_value):
    return {"Authorization": f"Bearer {token_value}"}


def create_line(client, token_value, name="Line A"):
    response = client.post("/lines", headers=auth(token_value), json={"name": name, "stations": [
        {"name": "Cutting", "base_rate": 100, "base_defect_rate": 0.1},
        {"name": "Packing", "base_rate": 60, "base_defect_rate": 0.05},
    ]})
    assert response.status_code == 201, response.text
    return response.json()
