# Installation and Implementation

## Setup Instructions

```bash
docker compose up -d
cp .env.example .env
poetry install
poetry run uvicorn app.main:app --reload --port 8000
```

Then open http://localhost:8000/docs for the interactive API documentation.

---

## Summary of the Implementation

### `market_events_service/`

- **`schemas.py`** – Pydantic models:
  - `NormalizedEvent` – internal normalized event
  - `MarketEventResponse` – single event response
  - `EventsListResponse` – paginated list response
  - `SyncRequest` / `SyncResponse` – sync endpoint models

- **`normalizers.py`** – Provider-specific normalization:
  - `normalize_provider_a()` – flat format → unified schema
  - `normalize_provider_b()` – nested format, maps categories (`earnings_release` → `earnings`, etc.)

- **`service.py`** – `MarketEventsService`:
  - `sync_events()` – fetches from both providers, normalizes, upserts with deduplication; respects 1-hour cooldown unless `force=True`
  - `get_events()` – queries with filters (symbols, event_type, from_date, to_date, limit, offset) and Redis caching
  - `get_event_by_id()` – single event by ID
  - Deduplication via `(symbol, event_type, event_date)`

### `app/`

- **`config.py`** – settings via pydantic-settings

- **`models.py`** – `MarketEvent` with unique index on `(symbol, event_type, event_date)`

- **`db.py`** – async engine, session factory, `get_db_session` FastAPI dependency

- **`routers/events.py`** – REST API:
  - `GET /api/v1/events` – query params, `X-Cache: HIT` or `MISS`
  - `GET /api/v1/events/{event_id}`
  - `POST /api/v1/events/sync`

- **`main.py`** – app wiring, lifespan (init DB), `/api/v1/health` with Redis/DB status
