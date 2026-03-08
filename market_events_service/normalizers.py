"""Normalize provider-specific event formats into unified schema."""

from datetime import datetime

from market_events_service.schemas import NormalizedEvent

PROVIDER_B_TYPE_MAP = {
    "earnings_release": "earnings",
    "dividend_payment": "dividend",
    "stock_split": "split",
    "economic_indicator": "economic",
}


def normalize_provider_a(raw: dict) -> NormalizedEvent:
    """Normalize Provider A flat format to unified schema."""
    event_date = datetime.strptime(raw["date"], "%Y-%m-%d").date()
    event_type = raw["type"]
    if event_type not in ("earnings", "dividend", "split"):
        event_type = "economic"
    return NormalizedEvent(
        symbol=raw["ticker"],
        event_type=event_type,
        event_date=event_date,
        title=raw["title"],
        details=raw.get("details", {}),
        provider_source_id=raw["event_id"],
    )


def normalize_provider_b(raw: dict) -> NormalizedEvent:
    """Normalize Provider B nested format to unified schema."""
    instrument = raw.get("instrument", {})
    event = raw.get("event", {})
    symbol = instrument.get("symbol", "")

    category = event.get("category", "")
    event_type = PROVIDER_B_TYPE_MAP.get(category, "economic")

    scheduled_at = event.get("scheduled_at", "")
    if "T" in scheduled_at:
        event_date = datetime.fromisoformat(scheduled_at.replace("Z", "+00:00")).date()
    else:
        event_date = datetime.strptime(scheduled_at[:10], "%Y-%m-%d").date()

    title = event.get("title", f"{symbol} {event_type}")

    details: dict = {}
    if "earnings_data" in event:
        details = dict(event["earnings_data"])
    elif "dividend_data" in event:
        details = dict(event["dividend_data"])
    elif "economic_data" in event:
        details = dict(event["economic_data"])

    return NormalizedEvent(
        symbol=symbol,
        event_type=event_type,
        event_date=event_date,
        title=title,
        details=details,
        provider_source_id=raw["id"],
    )
