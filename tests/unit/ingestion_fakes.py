"""Builders for Phase 1 ingestion records; no SDK objects, no network."""

import hashlib
import json
from datetime import datetime, timedelta

from tests.unit.fakes import NOW
from trading_desk.contracts.ingestion import EventEnvelope
from trading_desk.contracts.market_data import MarketObservation

RUN = "run-test"


def article(
    article_id: str = "100",
    headline: str = "AAA beats: EPS 1.10 vs 1.00",
    updated: datetime = NOW,
    published: datetime | None = None,
    received: datetime | None = None,
    transport: str = "stream",
) -> tuple[EventEnvelope, bytes]:
    """An envelope plus its raw payload, hashed the way an adapter would."""
    raw = json.dumps(
        {"id": article_id, "headline": headline, "updated_at": updated.isoformat()}
    ).encode()
    return (
        EventEnvelope.model_validate(
            {
                "correlation_id": f"news-{article_id}",
                "run_id": RUN,
                "provider": "benzinga",
                "feed": "alpaca-news",
                "article_id": article_id,
                "revision": updated.isoformat(),
                "published_at": published or updated,
                "updated_at": updated,
                "received_at": received or updated + timedelta(seconds=1),
                "symbols": ("AAA",),
                "transport": transport,
                "headline": headline,
                "content_hash": hashlib.sha256(headline.encode()).hexdigest(),
                "raw_hash": hashlib.sha256(raw).hexdigest(),
            }
        ),
        raw,
    )


def quote(
    symbol: str = "SPY", at: datetime = NOW, feed: str = "iex", acquired: datetime | None = None
) -> MarketObservation:
    acquired = acquired or at + timedelta(milliseconds=50)
    return MarketObservation.model_validate(
        {
            "correlation_id": f"q-{symbol}",
            "run_id": RUN,
            "observation_id": f"quote:{symbol}:{at.isoformat()}",
            "symbol": symbol,
            "feed": feed,
            "kind": "quote",
            "purpose": "live" if feed == "iex" else "enrichment",
            "event_at": at,
            "acquired_at": acquired,
            "available_at": acquired,
            "bid": "100.00",
            "ask": "100.05",
        }
    )
