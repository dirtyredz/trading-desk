"""Latency summary: separate measures, honest gaps, nothing invented."""

import json
from datetime import timedelta
from typing import Any

from tests.unit.fakes import NOW
from tests.unit.ingestion_fakes import article, quote
from trading_desk.evaluation.replay.latency import distribution, summarize


def news_row(
    seq: int, article_id: str, published: Any, updated: Any, received: Any, written: Any
) -> dict[str, Any]:
    envelope, _ = article(article_id, updated=updated, published=published, received=received)
    return {
        "seq": seq,
        "kind": "news",
        "received_at": received.isoformat(),
        "written_at": written.isoformat(),
        "payload": envelope.model_dump_json(),
    }


def market_row(seq: int, observation: Any, written: Any) -> dict[str, Any]:
    return {
        "seq": seq,
        "kind": "market",
        "received_at": observation.acquired_at.isoformat(),
        "written_at": written.isoformat(),
        "payload": observation.model_dump_json(),
    }


def test_measures_are_separate_and_target_is_reported() -> None:
    s = timedelta(seconds=1)
    rows = [
        news_row(1, "a", NOW, NOW, NOW + 30 * s, NOW + 30.2 * s),
        news_row(2, "a", NOW, NOW + 60 * s, NOW + 62 * s, NOW + 62.5 * s),  # a revision
        market_row(3, quote("AAA", NOW), NOW + 0.1 * s),
        market_row(
            4, quote("SPY", NOW - 20 * s, feed="sip", acquired=NOW + 3600 * s), NOW + 3600 * s
        ),
    ]
    gaps: list[dict[str, Any]] = [
        {
            "feed": "alpaca-news",
            "started_at": NOW.isoformat(),
            "ended_at": (NOW + 90 * s).isoformat(),
        },
        {"feed": "iex-stream", "started_at": NOW.isoformat(), "ended_at": None},
    ]
    report = summarize(rows, gaps)
    assert report["publication_to_first_receipt"]["p50"] == 30.0
    assert report["revision_update_to_receipt"]["max"] == 2.0
    durable = report["receipt_to_durable_write"]
    assert durable["count"] == 3  # SIP enrichment is not a live input
    assert durable["target_met"] is True
    assert report["gap_duration"]["max"] == 90.0 and report["gap_duration"]["open"] == 1
    assert set(report["quote_age_by_feed"]) == {"iex"}
    assert report["durable_write_to_routing"]["estimable"] is False
    assert report["rest_waiting"]["estimable"] is False
    json.dumps(report)  # serializable as an artifact


def test_empty_measures_are_not_estimable() -> None:
    assert distribution([]) == {
        "count": 0,
        "estimable": False,
        "reason": "no samples in this capture",
    }
    assert distribution([3.0, 1.0, 2.0])["p95"] == 3.0
    report = summarize([], [])
    assert report["receipt_to_durable_write"]["target_met"] is None
