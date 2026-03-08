"""Events API router."""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from redis import asyncio as aioredis
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db_session
from market_events_service.schemas import EventsListResponse, SyncRequest, SyncResponse
from market_events_service.service import MarketEventsService

router = APIRouter(prefix="/api/v1/events", tags=["events"])


def _parse_date(s: str | None) -> date | None:
    if not s:
        return None
    return date.fromisoformat(s)


async def get_redis():
    from app.config import settings
    client = aioredis.from_url(settings.redis_url)
    try:
        yield client
    finally:
        await client.aclose()


async def get_events_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
    redis: Annotated[aioredis.Redis, Depends(get_redis)],
) -> MarketEventsService:
    from providers.provider_a import ProviderA
    from providers.provider_b import ProviderB
    from app.config import settings
    return MarketEventsService(
        db_session=session,
        redis_client=redis,
        providers=[
            ProviderA(api_key=settings.provider_a_api_key),
            ProviderB(api_key=settings.provider_b_api_key),
        ],
    )


@router.get("", response_model=EventsListResponse)
async def list_events(
    response: Response,
    symbols: Annotated[str | None, Query(description="Comma-separated e.g. AAPL,MSFT")] = None,
    event_type: Annotated[str | None, Query(description="earnings, dividend, economic, split")] = None,
    from_date: Annotated[str | None, Query(description="YYYY-MM-DD")] = None,
    to_date: Annotated[str | None, Query(description="YYYY-MM-DD")] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    service: MarketEventsService = Depends(get_events_service),
):
    """List market events with optional filters."""
    symbol_list = [s.strip() for s in symbols.split(",")] if symbols else None
    fdate = _parse_date(from_date)
    tdate = _parse_date(to_date)

    result, cache_hit = await service.get_events(
        symbols=symbol_list,
        event_type=event_type,
        from_date=fdate,
        to_date=tdate,
        limit=limit,
        offset=offset,
    )
    response.headers["X-Cache"] = "HIT" if cache_hit else "MISS"
    return result


@router.get("/{event_id}")
async def get_event(
    event_id: str,
    service: MarketEventsService = Depends(get_events_service),
):
    """Get single event by ID."""
    event = await service.get_event_by_id(event_id)
    if not event:
        raise HTTPException(status_code=404, detail="Event not found")
    return event.model_dump(mode="json")


@router.post("/sync", response_model=SyncResponse)
async def sync_events(
    body: SyncRequest,
    service: MarketEventsService = Depends(get_events_service),
):
    """Sync events from providers. force=false skips symbols synced in last hour."""
    return await service.sync_events(symbols=body.symbols, force=body.force)
