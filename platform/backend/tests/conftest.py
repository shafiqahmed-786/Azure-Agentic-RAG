"""Test fixtures: temp sqlite DB, TestClient with get_db overridden, MockProvider."""
import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

os.environ.setdefault("SECRET_KEY", "test-secret-key")
os.environ.setdefault("LLM_PROVIDER", "mock")
os.environ.setdefault("DATABASE_URL", "sqlite:///./studio.db")

from app.database import Base  # noqa: E402
from app.deps import get_db  # noqa: E402
from app.main import app  # noqa: E402

def _make_engine(path: str):
    return create_engine(f"sqlite:///{path}", connect_args={"check_same_thread": False})


@pytest.fixture(autouse=True)
def _db(tmp_path):
    # Fresh temp DB per test (a shared path breaks: pooled SQLite connections
    # survive os.remove() and then report "attempt to write a readonly database").
    db_file = str(tmp_path / "test_studio.db")
    test_engine = _make_engine(db_file)
    TestingSession = sessionmaker(bind=test_engine, autoflush=False, autocommit=False, expire_on_commit=False)
    Base.metadata.create_all(bind=test_engine)

    def override():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override
    yield
    app.dependency_overrides.clear()
    test_engine.dispose()


@pytest.fixture
def client():
    return TestClient(app, raise_server_exceptions=False)


def make_user(client, email="a@test.com", password="password123"):
    r = client.post("/api/v1/auth/register", json={"email": email, "password": password, "full_name": "A"})
    assert r.status_code == 201, r.text
    r = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return r.json()["access_token"], r.json()["refresh_token"]


def auth_headers(token):
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def user_token(client):
    token, _ = make_user(client)
    return token


@pytest.fixture
def workspace(client, user_token):
    r = client.post("/api/v1/workspaces", json={"name": "WS"}, headers=auth_headers(user_token))
    assert r.status_code == 201, r.text
    return r.json()


@pytest.fixture
def kb(client, user_token, workspace):
    r = client.post(f"/api/v1/workspaces/{workspace['id']}/knowledge-bases",
                    json={"name": "KB"}, headers=auth_headers(user_token))
    assert r.status_code == 201, r.text
    return r.json()
