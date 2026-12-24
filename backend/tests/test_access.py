"""Who can do what: every write is admin-only and viewers can still read."""

import asyncio

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app import database
from app.api.v1.endpoints import auth
from app.config import settings
from app.core.security import create_demo_token, create_token, hash_password
from app.main import app
from app.models.auth import User
from app.models.signals import Alert

# Writes a viewer is allowed to make.
VIEWER_WRITES = {"/api/v1/auth/login", "/api/v1/auth/demo", "/api/v1/auth/logout", "/api/v1/chat"}


@pytest.fixture
def db(tmp_path, monkeypatch):
    engine = create_async_engine(f"sqlite+aiosqlite:///{(tmp_path / 'test.db').as_posix()}")
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(database, "engine", engine)
    monkeypatch.setattr(settings, "jwt_secret_key", "test-key")

    async def get_db():
        async with sessions() as session:
            yield session

    async def setup():
        await database.init_db()
        async with sessions() as session:
            session.add_all([
                User(username="admin", hashed_password="x", is_admin=True),
                User(username="viewer", hashed_password="x", is_admin=False),
                Alert(ticker="NAC", state="CA", alert_type="discount_wide", description="Test"),
            ])
            await session.commit()

    asyncio.run(setup())
    app.dependency_overrides[database.get_db] = get_db
    yield sessions
    app.dependency_overrides.clear()
    asyncio.run(engine.dispose())


def client(username=None):
    # Not used as a context manager, so the app's startup hook never runs.
    cookies = {"ff_token": create_token(username)} if username else {}
    return TestClient(app, cookies=cookies)


def acknowledged(sessions):
    async def read():
        async with sessions() as session:
            return (await session.execute(select(Alert.acknowledged))).scalar_one()
    return asyncio.run(read())


def test_viewer_can_read_but_not_acknowledge(db):
    viewer = client("viewer")
    assert len(viewer.get("/api/v1/signals/alerts").json()) == 1
    assert viewer.post("/api/v1/signals/alerts/1/acknowledge").status_code == 403
    assert acknowledged(db) is False


def test_admin_can_acknowledge(db):
    assert client("admin").post("/api/v1/signals/alerts/1/acknowledge").status_code == 200
    assert acknowledged(db) is True


def test_acknowledging_several_leaves_unlisted_alerts_open(db):
    async def add_two():
        async with db() as session:
            session.add_all([
                Alert(ticker=t, state="CA", alert_type="discount_wide", description="Test")
                for t in ("MUC", "PCQ")
            ])
            await session.commit()

    asyncio.run(add_two())
    url = "/api/v1/signals/alerts/acknowledge"
    assert client("viewer").post(url, json={"ids": [1, 2]}).status_code == 403
    assert client("admin").post(url, json={"ids": [1, 2]}).json() == {"acknowledged": 2}
    still_open = client("admin").get("/api/v1/signals/alerts?unacknowledged_only=true").json()
    assert [a["ticker"] for a in still_open] == ["PCQ"]


def test_every_other_write_is_admin_only(db):
    viewer, checked = client("viewer"), 0
    for route in app.routes:
        for method in getattr(route, "methods", None) or ():
            if method in {"GET", "HEAD", "OPTIONS"} or route.path in VIEWER_WRITES:
                continue
            url = route.path.replace("{user_id}", "1").replace("{alert_id}", "1")
            assert viewer.request(method, url).status_code == 403, f"{method} {route.path}"
            checked += 1
    assert checked >= 10


def test_reads_need_a_login(db):
    assert client().get("/api/v1/signals/alerts").status_code == 401


def test_demo_visitor_can_read_but_not_write_or_chat(db, monkeypatch):
    monkeypatch.setattr(settings, "demo_enabled", True)
    monkeypatch.setattr(settings, "anthropic_api_key", "test-key")
    visitor = client()
    assert visitor.post("/api/v1/auth/demo").status_code == 200
    assert visitor.get("/api/v1/auth/me").json() == {
        "username": "demo", "is_admin": False, "is_demo": True,
    }
    assert len(visitor.get("/api/v1/signals/alerts").json()) == 1
    question = {"messages": [{"role": "user", "content": "hi"}]}
    assert visitor.post("/api/v1/chat", json=question).status_code == 403
    assert visitor.post("/api/v1/signals/alerts/1/acknowledge").status_code == 403
    assert visitor.get("/api/v1/admin/users").status_code == 403
    assert visitor.get("/api/v1/auth/logins").status_code == 403


def test_demo_is_off_by_default_and_turning_it_off_ends_sessions(db, monkeypatch):
    monkeypatch.setattr(settings, "demo_enabled", False)
    assert client().get("/api/v1/auth/options").json() == {"demo": False}
    assert client().post("/api/v1/auth/demo").status_code == 404
    old_session = TestClient(app, cookies={"ff_token": create_demo_token()})
    assert old_session.get("/api/v1/signals/alerts").status_code == 401


def test_repeated_failed_logins_are_blocked_per_ip(db, monkeypatch):
    monkeypatch.setattr(auth, "_failures", auth.defaultdict(auth.deque))

    async def set_password():
        async with db() as session:
            user = (await session.execute(select(User).where(User.username == "admin"))).scalar_one()
            user.hashed_password = hash_password("right")
            await session.commit()

    asyncio.run(set_password())

    def login(password, ip):
        return client().post(
            "/api/v1/auth/login",
            data={"username": "admin", "password": password},
            headers={"cf-connecting-ip": ip},
        ).status_code

    for _ in range(auth.MAX_FAILURES):
        assert login("wrong", "203.0.113.1") == 401
    assert login("right", "203.0.113.1") == 429
    assert login("right", "203.0.113.2") == 200


def test_production_refuses_an_empty_signing_key(monkeypatch):
    monkeypatch.setattr(settings, "app_env", "production")
    monkeypatch.setattr(settings, "jwt_secret_key", "")
    with pytest.raises(RuntimeError, match="JWT_SECRET_KEY"):
        with TestClient(app):
            pass
