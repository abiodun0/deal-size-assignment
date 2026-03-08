"""Tests for MarketEventsService."""

import pytest

from market_events_service.service import MarketEventsService


@pytest.mark.asyncio
async def test_sync_events_creates_events(db_session, redis_client):
    """Sync stores normalized events from mock providers."""
    from tests.conftest import MockProviderA, MockProviderB

    service = MarketEventsService(
        db_session=db_session,
        redis_client=redis_client,
        providers=[MockProviderA(), MockProviderB()],
    )

    result = await service.sync_events(symbols=["AAPL", "MSFT"], force=True)

    assert result.status == "completed"
    assert "AAPL" in result.symbols_synced
    assert "MSFT" in result.symbols_synced
    assert result.events_created >= 2
    assert result.errors == []


@pytest.mark.asyncio
async def test_sync_skips_recently_synced_without_force(db_session, redis_client):
    """Without force, symbols synced in last hour are skipped."""
    from tests.conftest import MockProviderA, MockProviderB

    await redis_client.setex("sync:last:AAPL", 3600, "1")

    service = MarketEventsService(
        db_session=db_session,
        redis_client=redis_client,
        providers=[MockProviderA(), MockProviderB()],
    )
    result = await service.sync_events(symbols=["AAPL", "MSFT"], force=False)

    assert result.symbols_skipped == ["AAPL"]
    assert "MSFT" in result.symbols_synced


@pytest.mark.asyncio
async def test_sync_with_force_ignores_cooldown(db_session, redis_client):
    """With force=True, all symbols are synced regardless of cooldown."""
    from tests.conftest import MockProviderA, MockProviderB

    await redis_client.setex("sync:last:AAPL", 3600, "1")

    service = MarketEventsService(
        db_session=db_session,
        redis_client=redis_client,
        providers=[MockProviderA(), MockProviderB()],
    )
    result = await service.sync_events(symbols=["AAPL"], force=True)

    assert result.symbols_skipped == []
    assert "AAPL" in result.symbols_synced


@pytest.mark.asyncio
async def test_get_events_empty_returns_pagination(db_session, redis_client):
    """get_events returns correct structure when no events."""
    from tests.conftest import MockProviderA

    service = MarketEventsService(
        db_session=db_session,
        redis_client=redis_client,
        providers=[MockProviderA()],
    )
    response, cache_hit = await service.get_events()

    assert response.total == 0
    assert response.data == []
    assert response.limit == 50
    assert response.offset == 0
    assert response.has_more is False
    assert cache_hit is False


@pytest.mark.asyncio
async def test_get_events_with_filters(db_session, redis_client):
    """get_events filters by symbols, event_type, date range."""
    from tests.conftest import MockProviderA, MockProviderB

    # Pre-populate
    service = MarketEventsService(
        db_session=db_session,
        redis_client=redis_client,
        providers=[MockProviderA(), MockProviderB()],
    )
    await service.sync_events(symbols=["AAPL", "MSFT"], force=True)
    await db_session.commit()

    response, _ = await service.get_events(symbols=["AAPL"], limit=10)
    assert all(e.symbol == "AAPL" for e in response.data)

    response, _ = await service.get_events(event_type="earnings", limit=10)
    assert all(e.event_type == "earnings" for e in response.data)


@pytest.mark.asyncio
async def test_get_events_cache_hit(db_session, redis_client):
    """Second identical query returns cache hit."""
    from tests.conftest import MockProviderA

    service = MarketEventsService(
        db_session=db_session,
        redis_client=redis_client,
        providers=[MockProviderA()],
    )
    _, hit1 = await service.get_events(limit=10)
    _, hit2 = await service.get_events(limit=10)

    assert hit1 is False
    assert hit2 is True


@pytest.mark.asyncio
async def test_get_event_by_id_not_found(db_session, redis_client):
    """get_event_by_id returns None for non-existent UUID."""
    from tests.conftest import MockProviderA

    service = MarketEventsService(
        db_session=db_session,
        redis_client=redis_client,
        providers=[MockProviderA()],
    )
    result = await service.get_event_by_id("00000000-0000-0000-0000-000000000000")
    assert result is None


@pytest.mark.asyncio
async def test_get_event_by_id_invalid_uuid(db_session, redis_client):
    """get_event_by_id returns None for invalid UUID string."""
    from tests.conftest import MockProviderA

    service = MarketEventsService(
        db_session=db_session,
        redis_client=redis_client,
        providers=[MockProviderA()],
    )
    assert await service.get_event_by_id("not-a-uuid") is None


@pytest.mark.asyncio
async def test_get_event_by_id_found(db_session, redis_client):
    """get_event_by_id returns event when it exists."""
    from tests.conftest import MockProviderA, MockProviderB

    service = MarketEventsService(
        db_session=db_session,
        redis_client=redis_client,
        providers=[MockProviderA(), MockProviderB()],
    )
    await service.sync_events(symbols=["AAPL"], force=True)
    response, _ = await service.get_events(limit=1)
    assert len(response.data) >= 1
    event_id = str(response.data[0].id)
    fetched = await service.get_event_by_id(event_id)
    assert fetched is not None
    assert fetched.id == response.data[0].id
    assert fetched.symbol == "AAPL"
