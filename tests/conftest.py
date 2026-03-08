"""Pytest fixtures for integration testing with in-memory SQLite and FakeRedis."""

from collections.abc import AsyncGenerator

import pytest
import pytest_asyncio
from fakeredis import FakeAsyncRedis
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.models import Base


@pytest_asyncio.fixture
async def test_engine():
    """In-memory SQLite engine for tests."""
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        echo=False,
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield engine
    await engine.dispose()


@pytest_asyncio.fixture
async def db_session(test_engine) -> AsyncGenerator[AsyncSession, None]:
    """Transactional DB session for tests."""
    factory = async_sessionmaker(
        test_engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autocommit=False,
        autoflush=False,
    )
    async with factory() as session:
        yield session
        await session.rollback()


@pytest_asyncio.fixture
async def redis_client() -> FakeAsyncRedis:
    """Fake Redis for tests."""
    client = FakeAsyncRedis()
    yield client
    await client.aclose()


class MockProviderA:
    """Mock Provider A returning fixed data."""

    async def fetch_events(self, symbols: list[str], days_ahead: int = 30) -> list[dict]:
        return [
            {
                "event_id": "pa-AAPL-earnings-202602",
                "ticker": "AAPL",
                "type": "earnings",
                "date": "2026-02-20",
                "title": "Q1 2026 Earnings Release",
                "details": {"eps_estimate": 1.5},
            },
            {
                "event_id": "pa-MSFT-dividend-202603",
                "ticker": "MSFT",
                "type": "dividend",
                "date": "2026-03-15",
                "title": "MSFT Dividend",
                "details": {"amount": 0.75},
            },
        ]


class MockProviderB:
    """Mock Provider B returning fixed nested data (no pagination)."""

    async def fetch_events(
        self,
        symbols: list[str],
        days_ahead: int = 30,
        cursor: str | None = None,
    ) -> dict:
        return {
            "events": [
                {
                    "id": "pb_AAPL_earnings_20260220_1234",
                    "instrument": {"symbol": "AAPL", "exchange": "NASDAQ"},
                    "event": {
                        "category": "earnings_release",
                        "scheduled_at": "2026-02-20T14:00:00Z",
                        "title": "AAPL - Earnings Release",
                    },
                },
            ],
            "pagination": {"has_next": False, "next_cursor": None},
            "meta": {},
        }
