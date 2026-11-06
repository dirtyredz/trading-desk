"""SIP enrichment: historical SIP bars for a recorded session, strictly after the free delay.

Bars are journaled with purpose `enrichment` after the capture; they are exported separately
and are never an operational input. Entitlement or network failures are reported in the
coverage text, never substituted; a refused background budget waits and retries the page.
"""

import time
from collections.abc import Callable, Iterable
from datetime import datetime, timedelta

from trading_desk.broker.errors import describe_error
from trading_desk.contracts.execution import Session
from trading_desk.contracts.feeds import BudgetDeferred, MarketHistory
from trading_desk.contracts.market_data import SIP_DELAY
from trading_desk.storage.ingestion.ingestion_store import IngestionStore


def enrich(
    journal: IngestionStore,
    history: MarketHistory,
    symbols: Iterable[str],
    session: Session,
    now: datetime,
    sleep: Callable[[float], None] = time.sleep,
    max_pages: int = 50,
) -> str:
    """Journal the session's SIP bars; returns the coverage text for the manifest."""
    if now - session.closes <= SIP_DELAY:
        return "not yet available: data must be strictly older than 15 minutes"
    wanted = sorted(set(symbols))
    if not wanted:
        return "no symbols observed"
    token: str | None = None
    bars = 0
    for _ in range(max_pages):
        try:
            page, token = history.sip_bars(
                wanted, session.opens, session.closes - timedelta(minutes=1), token
            )
        except BudgetDeferred:
            sleep(4)
            continue
        except Exception as exc:  # entitlement, network: reported, never substituted
            return f"unavailable: {describe_error(exc)}"
        for bar in page:
            journal.append_market(bar, now)
            bars += 1
        if token is None:
            return f"complete: {bars} bars for {len(wanted)} symbols"
    return f"partial: {bars} bars; page limit reached"
