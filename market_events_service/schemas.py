"""Pydantic schemas for market events."""

from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class MarketEventResponse(BaseModel):
    """API response schema for a single market event."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    symbol: str
    event_type: str
    event_date: date
    title: str
    details: dict = Field(default_factory=dict)
    created_at: datetime


class EventsListResponse(BaseModel):
    """API response schema for paginated events list."""

    data: list[MarketEventResponse]
    total: int
    limit: int
    offset: int
    has_more: bool


class NormalizedEvent(BaseModel):
    """Internal unified event schema after normalization."""

    symbol: str
    event_type: str
    event_date: date
    title: str
    details: dict = Field(default_factory=dict)
    provider_source_id: str


class SyncRequest(BaseModel):
    """Request body for POST /api/v1/events/sync."""

    symbols: list[str]
    force: bool = False


class SyncResponse(BaseModel):
    """Response for POST /api/v1/events/sync."""

    status: str
    symbols_synced: list[str]
    symbols_skipped: list[str]
    events_created: int
    events_updated: int
    errors: list[str]
