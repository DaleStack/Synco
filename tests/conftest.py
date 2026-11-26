import os
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

# Prevent core/agent.py from raising RuntimeError if .env isn't loaded in CI
os.environ.setdefault("OLLAMA_API_KEY", "test-dummy-key")

from core.database import Base, get_db
from core.models import User, RoleEnum, SubscriptionPlan, SystemConfig
from core.security import hash_password
import core.database
import core.background
import core.mcp_tools
import core.agent
import main


@pytest.fixture()
def test_session_factory(monkeypatch):
    """Creates an isolated in-memory SQLite engine and patches SessionLocal everywhere."""
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    # Patch SessionLocal everywhere it's imported directly
    monkeypatch.setattr(core.database, "SessionLocal", TestingSessionLocal)
    monkeypatch.setattr(core.background, "SessionLocal", TestingSessionLocal)
    monkeypatch.setattr(core.mcp_tools, "SessionLocal", TestingSessionLocal)
    monkeypatch.setattr(core.agent, "SessionLocal", TestingSessionLocal)

    # Prevent APScheduler from starting background threads during HTTP tests
    monkeypatch.setattr(main, "start_scheduler", lambda: None)
    monkeypatch.setattr(main, "shutdown_scheduler", lambda: None)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    main.app.dependency_overrides[get_db] = override_get_db

    try:
        yield TestingSessionLocal
    finally:
        main.app.dependency_overrides.clear()
        Base.metadata.drop_all(bind=engine)


@pytest.fixture()
def db_session(test_session_factory):
    """Direct SQLAlchemy session for unit tests and database assertions."""
    db = test_session_factory()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture()
def seed_base_data(db_session):
    """Seeds an admin, staff user, gym name config, and standard plans."""
    admin = User(
        id=1,
        username="admin",
        password_hash=hash_password("admin123"),
        role=RoleEnum.admin,
    )
    staff = User(
        id=2,
        username="staff",
        password_hash=hash_password("staff123"),
        role=RoleEnum.staff,
    )
    daily = SubscriptionPlan(
        name="Daily Pass", price=100.0, duration_days=1, is_active=True
    )
    monthly = SubscriptionPlan(
        name="30-Day Monthly", price=1000.0, duration_days=30, is_active=True
    )
    gym_cfg = SystemConfig(key="gym_name", value="LCD HydroGym")

    db_session.add_all([admin, staff, daily, monthly, gym_cfg])
    db_session.commit()
    return {"admin": admin, "staff": staff, "daily": daily, "monthly": monthly}


@pytest.fixture()
def client(test_session_factory, seed_base_data):
    """Unauthenticated TestClient."""
    with TestClient(main.app) as c:
        yield c


@pytest.fixture()
def admin_client(test_session_factory, seed_base_data):
    """Authenticated Admin TestClient with its own cookie jar."""
    with TestClient(main.app) as c:
        res = c.post(
            "/login",
            data={"username": "admin", "password": "admin123"},
            follow_redirects=False,
        )
        assert res.status_code == 303
        yield c


@pytest.fixture()
def staff_client(test_session_factory, seed_base_data):
    """Authenticated Staff TestClient with its own cookie jar."""
    with TestClient(main.app) as c:
        res = c.post(
            "/login",
            data={"username": "staff", "password": "staff123"},
            follow_redirects=False,
        )
        assert res.status_code == 303
        yield c