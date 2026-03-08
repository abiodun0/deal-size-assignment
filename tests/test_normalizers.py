"""Tests for event normalizers."""

import pytest

from market_events_service.normalizers import normalize_provider_a, normalize_provider_b


def test_normalize_provider_a():
    raw = {
        "event_id": "pa-AAPL-earnings-202602",
        "ticker": "AAPL",
        "type": "earnings",
        "date": "2026-02-20",
        "title": "Q1 2026 Earnings Release",
        "details": {"eps_estimate": 1.5},
    }
    n = normalize_provider_a(raw)
    assert n.symbol == "AAPL"
    assert n.event_type == "earnings"
    assert n.event_date.isoformat() == "2026-02-20"
    assert n.title == "Q1 2026 Earnings Release"
    assert n.details == {"eps_estimate": 1.5}
    assert n.provider_source_id == "pa-AAPL-earnings-202602"


def test_normalize_provider_b():
    raw = {
        "id": "pb_AAPL_earnings_20260220_1234",
        "instrument": {"symbol": "AAPL", "exchange": "NASDAQ"},
        "event": {
            "category": "earnings_release",
            "scheduled_at": "2026-02-20T14:00:00Z",
            "title": "AAPL - Earnings Release",
        },
    }
    n = normalize_provider_b(raw)
    assert n.symbol == "AAPL"
    assert n.event_type == "earnings"
    assert n.event_date.isoformat() == "2026-02-20"
    assert "Earnings" in n.title
    assert n.provider_source_id == "pb_AAPL_earnings_20260220_1234"


def test_normalize_provider_b_economic():
    raw = {
        "id": "pb_eco_123",
        "instrument": {"symbol": "SPY"},
        "event": {
            "category": "economic_indicator",
            "scheduled_at": "2026-03-01T09:00:00Z",
            "title": "CPI Release",
        },
    }
    n = normalize_provider_b(raw)
    assert n.event_type == "economic"
