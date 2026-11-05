"""Ingestion readiness, independent of the executor's broker-reconciliation flag. Pure."""

from dataclasses import dataclass

from trading_desk.broker.feeds.market_stream import FEED as MARKET_FEED
from trading_desk.contracts.ingestion import FeedGap, FeedState
from trading_desk.signals.data.subscriptions import Selection


@dataclass(frozen=True)
class Readiness:
    news_ready: bool
    market_ready: bool
    reasons: tuple[str, ...]

    @property
    def entries_allowed(self) -> bool:
        """New exposure needs both feeds caught up and full mandatory coverage."""
        return not self.reasons


def readiness(
    news: FeedState,
    news_connected: bool,
    gaps: list[FeedGap],
    market_connected: bool,
    selection: Selection | None,
) -> Readiness:
    reasons: list[str] = []
    news_ready = news_connected and news.status == "caught_up"
    if not news_connected:
        reasons.append("news stream not connected")
    elif news.status != "caught_up":
        reasons.append(f"news {news.status}")
    open_gaps = sorted({g.feed for g in gaps if g.ended_at is None})
    if open_gaps:
        reasons.append("open gap: " + ", ".join(open_gaps))
    news_ready = news_ready and news.feed not in open_gaps
    market_ready = (
        market_connected
        and selection is not None
        and not selection.degraded
        and MARKET_FEED not in open_gaps
    )
    if not market_connected:
        reasons.append("market stream not connected")
    if selection is None:
        reasons.append("no stream subscription selected")
    elif selection.degraded:
        reasons.append("held symbols and index exceed stream capacity")
    return Readiness(news_ready, market_ready, tuple(reasons))
