"""Market events service: fetch, normalize, store, cache."""

import hashlib
import json
from datetime import date
from typing import Any

from redis import asyncio as aioredis
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import MarketEvent
from market_events_service.normalizers import normalize_provider_a, normalize_provider_b
from market_events_service.schemas import (
    EventsListResponse,
    MarketEventResponse,
    NormalizedEvent,
    SyncResponse,
)


class MarketEventsService:
    """
    Service that fetches events from providers, normalizes, stores in PostgreSQL
    with deduplication, and caches with Redis.
    """

    SYNC_COOLDOWN_SEC = 3600  # 1 hour

    def __init__(
        self,
        db_session: AsyncSession,
        redis_client: aioredis.Redis,
        providers: list,
    ):
        self.db = db_session
        self.redis = redis_client
        self.providers = providers

    async def sync_events(
        self,
        symbols: list[str],
        force: bool = False,
    ) -> SyncResponse:
        """Sync events from providers. Skip symbols synced in last hour unless force."""
        symbols_to_sync: list[str] = []
        symbols_skipped: list[str] = []
        errors: list[str] = []

        if force:
            symbols_to_sync = symbols
        else:
            for sym in symbols:
                last = await self.redis.get(f"sync:last:{sym}")
                if last:
                    symbols_skipped.append(sym)
                else:
                    symbols_to_sync.append(sym)

        if not symbols_to_sync:
            return SyncResponse(
                status="completed",
                symbols_synced=[],
                symbols_skipped=symbols_skipped,
                events_created=0,
                events_updated=0,
                errors=[],
            )

        created, updated = await self._fetch_normalize_and_upsert(symbols_to_sync)

        for sym in symbols_to_sync:
            await self.redis.setex(f"sync:last:{sym}", self.SYNC_COOLDOWN_SEC, "1")

        return SyncResponse(
            status="completed",
            symbols_synced=symbols_to_sync,
            symbols_skipped=symbols_skipped,
            events_created=created,
            events_updated=updated,
            errors=errors,
        )

    async def _fetch_normalize_and_upsert(self, symbols: list[str]) -> tuple[int, int]:
        """Fetch from providers, normalize, upsert. Returns (created, updated)."""
        all_normalized: list[NormalizedEvent] = []
        days_ahead = 90

        for provider in self.providers:
            try:
                raw_list = await self._fetch_from_provider(provider, symbols, days_ahead)
                for raw in raw_list:
                    try:
                        if isinstance(raw, dict) and raw.get("event_id"):
                            norm = normalize_provider_a(raw)
                        else:
                            norm = normalize_provider_b(raw)
                        all_normalized.append(norm)
                    except (KeyError, ValueError, TypeError):
                        continue
            except Exception as e:
                continue

        return await self._upsert_events(all_normalized)

    async def _fetch_from_provider(
        self,
        provider: Any,
        symbols: list[str],
        days_ahead: int,
    ) -> list[dict]:
        """Fetch all events, handling Provider B pagination."""
        result = await provider.fetch_events(symbols, days_ahead)

        if isinstance(result, list):
            return result

        events = list(result.get("events", []))
        pagination = result.get("pagination", {})
        cursor = pagination.get("next_cursor")

        while pagination.get("has_next") and cursor:
            next_res = await provider.fetch_events(symbols, days_ahead, cursor=cursor)
            events.extend(next_res.get("events", []))
            pagination = next_res.get("pagination", {})
            cursor = pagination.get("next_cursor")

        return events

    async def _upsert_events(self, events: list[NormalizedEvent]) -> tuple[int, int]:
        """Upsert with deduplication. Returns (created, updated)."""
        existing_keys: set[tuple[str, str, date]] = set()
        if events:
            rows = await self.db.execute(
                select(MarketEvent.symbol, MarketEvent.event_type, MarketEvent.event_date)
            )
            for r in rows:
                existing_keys.add((r[0], r[1], r[2]))

        created = 0
        updated = 0
        for e in events:
            key = (e.symbol, e.event_type, e.event_date)
            stmt = insert(MarketEvent).values(
                symbol=e.symbol,
                event_type=e.event_type,
                event_date=e.event_date,
                title=e.title,
                details=e.details,
                provider_source_id=e.provider_source_id,
            )
            stmt = stmt.on_conflict_do_update(
                index_elements=["symbol", "event_type", "event_date"],
                set_={
                    "title": e.title,
                    "details": e.details,
                    "provider_source_id": e.provider_source_id,
                    "updated_at": func.now(),
                },
            )
            await self.db.execute(stmt)
            if key in existing_keys:
                updated += 1
            else:
                created += 1
                existing_keys.add(key)

        return created, updated

    async def get_events(
        self,
        symbols: list[str] | None = None,
        event_type: str | None = None,
        from_date: date | None = None,
        to_date: date | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[EventsListResponse, bool]:
        """Query events. Returns (response, cache_hit)."""
        limit = min(max(1, limit), 500)
        cache_key = self._cache_key(symbols, event_type, from_date, to_date, limit, offset)

        cached = await self.redis.get(cache_key)
        if cached:
            data = json.loads(cached)
            return EventsListResponse(**data), True

        q = select(MarketEvent)
        count_q = select(func.count()).select_from(MarketEvent)

        if symbols:
            q = q.where(MarketEvent.symbol.in_(symbols))
            count_q = count_q.where(MarketEvent.symbol.in_(symbols))
        if event_type:
            q = q.where(MarketEvent.event_type == event_type)
            count_q = count_q.where(MarketEvent.event_type == event_type)
        if from_date:
            q = q.where(MarketEvent.event_date >= from_date)
            count_q = count_q.where(MarketEvent.event_date >= from_date)
        if to_date:
            q = q.where(MarketEvent.event_date <= to_date)
            count_q = count_q.where(MarketEvent.event_date <= to_date)

        total_result = await self.db.execute(count_q)
        total = total_result.scalar_one()

        q = q.order_by(MarketEvent.event_date, MarketEvent.symbol).offset(offset).limit(limit)
        result = await self.db.execute(q)
        rows = result.scalars().all()

        data = [
            MarketEventResponse(
                id=r.id,
                symbol=r.symbol,
                event_type=r.event_type,
                event_date=r.event_date,
                title=r.title,
                details=r.details or {},
                created_at=r.created_at,
            )
            for r in rows
        ]

        response = EventsListResponse(
            data=data,
            total=total,
            limit=limit,
            offset=offset,
            has_more=(offset + len(data)) < total,
        )
        await self.redis.setex(cache_key, 300, response.model_dump_json())
        return response, False

    async def get_event_by_id(self, event_id: str) -> MarketEventResponse | None:
        """Fetch single event by ID."""
        from uuid import UUID
        try:
            uid = UUID(str(event_id))
        except ValueError:
            return None
        result = await self.db.execute(select(MarketEvent).where(MarketEvent.id == uid))
        row = result.scalar_one_or_none()
        if not row:
            return None
        return MarketEventResponse(
            id=row.id,
            symbol=row.symbol,
            event_type=row.event_type,
            event_date=row.event_date,
            title=row.title,
            details=row.details or {},
            created_at=row.created_at,
        )

    def _cache_key(
        self,
        symbols: list[str] | None,
        event_type: str | None,
        from_date: date | None,
        to_date: date | None,
        limit: int,
        offset: int,
    ) -> str:
        parts = [
            "events",
            ",".join(sorted(symbols)) if symbols else "",
            event_type or "",
            from_date.isoformat() if from_date else "",
            to_date.isoformat() if to_date else "",
            str(limit),
            str(offset),
        ]
        h = hashlib.sha256("|".join(parts).encode()).hexdigest()
        return f"market_events:{h}"
