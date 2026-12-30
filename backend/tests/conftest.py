"""Shared pytest fixtures: in-memory DB, TestClient, auth headers."""

import os
import sys
from pathlib import Path

# Allow running pytest from the repository root (`pytest backend/tests`).
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

os.environ.setdefault(
    "SECRET_KEY", "test-secret-key-0123456789abcdef0123456789abcdef"
)
os.environ.setdefault(
    "NEBULA_MASTER_KEY", "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY="
)
os.environ.setdefault("DATABASE_URL", "sqlite://")

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import models
from app.database import Base, get_db
from app.main import app
from app.utils.security import create_access_token


@pytest.fixture()
def db_engine():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    yield engine
    engine.dispose()


@pytest.fixture()
def session_factory(db_engine):
    return sessionmaker(
        autocommit=False, autoflush=False, bind=db_engine
    )


@pytest.fixture()
def client(session_factory):
    def override_get_db():
        db = session_factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture()
def user_headers(session_factory):
    with session_factory() as session:
        admin = models.User(
            username="admin", password_hash="x", is_admin=True
        )
        user = models.User(
            username="viewer", password_hash="x", is_admin=False
        )
        session.add_all([admin, user])
        session.commit()
        admin_id, user_id = admin.id, user.id

    def headers_for(user_id: int, *, step_up: bool = False) -> dict[str, str]:
        token = create_access_token({"sub": str(user_id)})
        headers = {"Authorization": f"Bearer {token}"}
        if step_up:
            headers["X-Step-Up-Token"] = create_access_token(
                {"sub": str(user_id), "purpose": "step_up"}
            )
        return headers

    return {
        "admin": headers_for(admin_id, step_up=True),
        "user": headers_for(user_id),
    }
