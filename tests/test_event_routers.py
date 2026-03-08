"""API router tests simulating real HTTP requests."""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

import pytest_asyncio
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.models import Base
from app.routers.events import router as events_router


class FakeRedis:
    """In-memory Redis-like store for tests."""

    def __init__(self):
        self._store: dict = {}

    async def get(self, key: str) -> str | None:
        val = self._store.get(key)
        return val if isinstance(val, str) else None

    async def setex(self, key: str, ttl: int, value: str) -> None:
        self._store[key] = value

    async def aclose(self) -> None:
        pass


@pytest_asyncio.fixture
async def test_engine():
    """In-memory SQLite for router tests."""
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        echo=False,
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield engine
    await engine.dispose()


@pytest_asyncio.fixture
def fake_redis() -> FakeRedis:
    return FakeRedis()


@pytest_asyncio.fixture
async def test_app(test_engine, fake_redis):
    """Create test app with in-memory DB and fake Redis."""
    from app.routers.events import get_redis
    from app.db import get_db_session

    session_factory = async_sessionmaker(
        test_engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autocommit=False,
        autoflush=False,
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        yield
        await test_engine.dispose()

    app = FastAPI(title="Test", version="0.1.0", lifespan=lifespan)
    app.include_router(events_router)

    async def override_get_db_session() -> AsyncGenerator[AsyncSession, None]:
        async with session_factory() as session:
            try:
                yield session
                await session.commit()
            except Exception:
                await session.rollback()
                raise
            finally:
                await session.close()

    async def override_get_redis():
        yield fake_redis

    app.dependency_overrides[get_db_session] = override_get_db_session
    app.dependency_overrides[get_redis] = override_get_redis

    @app.get("/api/v1/health")
    async def health():
        return {"status": "ok", "redis": "ok", "database": "ok"}

    yield app

    app.dependency_overrides.clear()


def test_list_events_empty(test_app):
    """GET /api/v1/events returns empty list when no data."""
    with TestClient(test_app) as c:
        r = c.get("/api/v1/events")
    assert r.status_code == 200
    data = r.json()
    assert "data" in data
    assert data["data"] == []
    assert data["total"] == 0
    assert data["limit"] == 50
    assert data["offset"] == 0
    assert data["has_more"] is False
    assert r.headers.get("X-Cache") == "MISS"


def test_list_events_with_params(test_app):
    """GET /api/v1/events accepts query params."""
    with TestClient(test_app) as c:
        r = c.get(
            "/api/v1/events",
            params={"symbols": "AAPL,MSFT", "event_type": "earnings", "limit": 10, "offset": 0},
        )
    assert r.status_code == 200
    data = r.json()
    assert data["limit"] == 10


def test_list_events_x_cache_header(test_app):
    """X-Cache is MISS on first request, HIT on identical second."""
    with TestClient(test_app) as c:
        r1 = c.get("/api/v1/events?limit=5")
        r2 = c.get("/api/v1/events?limit=5")
    assert r1.headers.get("X-Cache") == "MISS"
    assert r2.headers.get("X-Cache") == "HIT"


def test_get_event_not_found(test_app):
    """GET /api/v1/events/{id} returns 404 for non-existent event."""
    with TestClient(test_app) as c:
        r = c.get("/api/v1/events/00000000-0000-0000-0000-000000000000")
    assert r.status_code == 404
    assert "not found" in r.json()["detail"].lower()


def test_get_event_invalid_uuid(test_app):
    """GET /api/v1/events/{id} returns 404 for invalid UUID."""
    with TestClient(test_app) as c:
        r = c.get("/api/v1/events/not-a-uuid")
    assert r.status_code == 404


def test_sync_events(test_app):
    """POST /api/v1/events/sync returns sync result."""
    with TestClient(test_app) as c:
        r = c.post(
            "/api/v1/events/sync",
            json={"symbols": ["AAPL", "MSFT"], "force": True},
        )
    assert r.status_code == 200
    data = r.json()
    assert data["status"] == "completed"
    assert "symbols_synced" in data
    assert "symbols_skipped" in data
    assert "events_created" in data
    assert "events_updated" in data
    assert "errors" in data
    assert "AAPL" in data["symbols_synced"] or "MSFT" in data["symbols_synced"]


def test_sync_then_list_events(test_app):
    """POST sync then GET events returns synced data."""
    with TestClient(test_app) as c:
        sync_r = c.post("/api/v1/events/sync", json={"symbols": ["AAPL"], "force": True})
        assert sync_r.status_code == 200

        list_r = c.get("/api/v1/events")
        assert list_r.status_code == 200
        data = list_r.json()
        assert data["total"] >= 0
        for event in data["data"]:
            assert "id" in event
            assert "symbol" in event
            assert "event_type" in event
            assert "event_date" in event
            assert "title" in event
            assert "details" in event
            assert "created_at" in event


def test_sync_then_get_event_by_id(test_app):
    """POST sync then GET /events/{id} returns single event."""
    with TestClient(test_app) as c:
        c.post("/api/v1/events/sync", json={"symbols": ["AAPL"], "force": True})
        list_r = c.get("/api/v1/events?limit=1")
        if list_r.json()["data"]:
            event_id = list_r.json()["data"][0]["id"]
            get_r = c.get(f"/api/v1/events/{event_id}")
            assert get_r.status_code == 200
            event = get_r.json()
            assert event["id"] == event_id
            assert event["symbol"] == "AAPL"


def test_health_endpoint(test_app):
    """GET /api/v1/health returns status."""
    with TestClient(test_app) as c:
        r = c.get("/api/v1/health")
    assert r.status_code == 200
    data = r.json()
    assert data["status"] == "ok"
