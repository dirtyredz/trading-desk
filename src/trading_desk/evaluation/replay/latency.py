"""Latency and coverage summary of a capture. Pure; reports what was measured, never fills in.

Each measure is a distribution (count, p50, p95, max in seconds) or an explicit
`not estimable` reason. Target: receipt-to-durable-write p95 under one second; reported as
met or not, never assumed.
"""

import json
import math
from collections import defaultdict
from collections.abc import Iterable, Sequence
from datetime import datetime
from decimal import Decimal
from typing import Any

TARGET_DURABLE_P95 = 1.0


def _seconds(later: Any, earlier: Any) -> float:
    delta = datetime.fromisoformat(str(later)) - datetime.fromisoformat(str(earlier))
    return delta.total_seconds()


def distribution(values: Sequence[float]) -> dict[str, Any]:
    if not values:
        return {"count": 0, "estimable": False, "reason": "no samples in this capture"}
    ordered = sorted(values)

    def rank(q: float) -> float:  # nearest-rank percentile
        return round(ordered[max(0, math.ceil(q * len(ordered)) - 1)], 6)

    return {
        "count": len(ordered),
        "estimable": True,
        "p50": rank(0.5),
        "p95": rank(0.95),
        "max": round(ordered[-1], 6),
    }


def summarize(
    observations: Iterable[dict[str, Any]],
    gaps: Iterable[dict[str, Any]],
    rest: dict[str, Any] | None = None,
    omitted: str | None = None,
) -> dict[str, Any]:
    rows = [r for r in observations if not is_enrichment(r)]  # live inputs only
    news = [r for r in rows if r["kind"] == "news"]
    market = [r for r in rows if r["kind"] == "market"]
    first_receipt, revision_receipt = [], []
    seen: set[str] = set()
    for row in sorted(news, key=lambda r: r["seq"]):
        envelope = json.loads(row["payload"])
        story = f"{envelope['provider']}:{envelope['article_id']}"
        if story in seen:
            revision_receipt.append(_seconds(envelope["received_at"], envelope["updated_at"]))
        else:
            seen.add(story)
            first_receipt.append(_seconds(envelope["received_at"], envelope["published_at"]))
    durable = [_seconds(r["written_at"], r["received_at"]) for r in rows]
    quote_age: dict[str, list[float]] = defaultdict(list)
    spread: dict[str, list[float]] = defaultdict(list)
    for row in market:
        payload = json.loads(row["payload"])
        if payload["kind"] != "quote":
            continue
        quote_age[payload["feed"]].append(_seconds(payload["acquired_at"], payload["event_at"]))
        bid, ask = Decimal(payload["bid"]), Decimal(payload["ask"])
        spread[payload["feed"]].append(float((ask - bid) / ask * 100))
    gap_rows = list(gaps)
    closed = [g for g in gap_rows if g["ended_at"]]
    durable_summary = distribution(durable)
    return {
        "publication_to_first_receipt": distribution(first_receipt),
        "revision_update_to_receipt": distribution(revision_receipt),
        "receipt_to_durable_write": durable_summary
        | {
            "target_p95_seconds": TARGET_DURABLE_P95,
            "target_met": bool(durable_summary.get("p95", float("inf")) < TARGET_DURABLE_P95)
            if durable_summary["estimable"]
            else None,
        },
        "durable_write_to_routing": {
            "estimable": False,
            "reason": "routing is stamped at the observation cutoff for deterministic replay",
        },
        "queue_delay": {
            "estimable": False,
            "reason": "stream receipt is stamped on arrival; queueing is inside receipt-to-write",
        },
        "gap_duration": distribution([_seconds(g["ended_at"], g["started_at"]) for g in closed])
        | {"open": len(gap_rows) - len(closed), "by_feed": _count(g["feed"] for g in gap_rows)},
        "quote_age_by_feed": {feed: distribution(v) for feed, v in sorted(quote_age.items())},
        "quote_spread_pct_by_feed": {feed: distribution(v) for feed, v in sorted(spread.items())},
        "subscription_omitted": omitted if omitted is not None else "not recorded in this capture",
        "rest_waiting": rest or {"estimable": False, "reason": "no budget stats recorded"},
        "market_symbols_observed": len({json.loads(r["payload"])["symbol"] for r in market}),
    }


def is_enrichment(row: dict[str, Any]) -> bool:
    """A journal row holding retrospective SIP enrichment rather than a live input."""
    return row["kind"] == "market" and bool(json.loads(row["payload"])["purpose"] == "enrichment")


def _count(values: Iterable[str]) -> dict[str, int]:
    counts: dict[str, int] = defaultdict(int)
    for value in values:
        counts[value] += 1
    return dict(sorted(counts.items()))
