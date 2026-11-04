"""Pure executor checks; no caller can supply an approval override."""

from datetime import datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from trading_desk.config.settings import Settings
from trading_desk.contracts.decisions import Proposal, Quote
from trading_desk.contracts.events import Event
from trading_desk.contracts.execution import TERMINAL, Intent, Position, Session


def entry_reasons(
    s: Settings,
    p: Proposal,
    event: Event | None,
    quote: Quote,
    now: datetime,
    session: Session | None,
    intents: list[Intent],
    positions: list[Position],
    killed: bool,
    ready: bool,
    calendar_known: bool,
) -> list[str]:
    reasons: list[str] = []
    if killed:
        reasons.append("kill switch")
    if not ready:
        reasons.append("reconciliation required")
    if p.symbol not in s.universe:
        reasons.append("outside universe")
    if not event or not event.primary or not event.quantified or event.provider != "benzinga":
        reasons.append("eligible primary numeric news required")
    elif (
        p.symbol not in event.symbols
        or event.category == "other"
        or now < event.published_at + timedelta(minutes=15)
        or event.received_at > now
        or now - event.published_at > timedelta(hours=24)
        or (p.holding == "multi_day" and event.category not in {"earnings", "guidance"})
    ):
        reasons.append("ineligible event")
    if p.expires_at <= now:
        reasons.append("expired proposal")
    reasons.extend(quote_reasons(s, p.symbol, quote, now))
    if not session or not session.opens <= now < session.closes - timedelta(minutes=45):
        reasons.append("outside entry window")
    local = now.astimezone(ZoneInfo("America/New_York"))
    if local.date() in s.fomc_days and (local.hour, local.minute) >= (13, 45):
        reasons.append("FOMC no-entry window")
    if p.holding == "multi_day" and not calendar_known:
        reasons.append("unknown multi-day calendar")
    today = [i for i in intents if i.kind == "entry" and i.session == local.date()]
    if len(today) >= s.max_entries:
        reasons.append("daily entries")
    active = [
        i
        for i in intents
        if i.kind == "entry"
        and i.closed_at is None
        and (i.state not in TERMINAL or i.filled_qty > 0)
    ]
    symbols = {i.symbol for i in active} | {v.symbol for v in positions if v.qty != 0}
    if p.symbol in symbols:
        reasons.append("no pyramiding or unresolved symbol")
    if len(symbols) >= s.max_positions:
        reasons.append("concurrent exposure")
    if any(
        i.symbol == p.symbol
        and i.closed_at is not None
        and now - i.closed_at < timedelta(minutes=s.cooldown_minutes)
        for i in intents
    ):
        reasons.append("cooldown")
    return reasons


def quote_reasons(s: Settings, symbol: str, quote: Quote, now: datetime) -> list[str]:
    """Quote denials that name the failed check and its numbers (no secrets)."""
    reasons: list[str] = []
    if quote.symbol != symbol:
        reasons.append(f"invalid IEX quote: symbol {quote.symbol} does not match {symbol}")
    if quote.bid > quote.ask:
        reasons.append(f"invalid IEX quote: crossed bid {quote.bid} > ask {quote.ask}")
    age = (now - quote.at).total_seconds()
    if age < -s.clock_skew_seconds:
        reasons.append(
            f"invalid IEX quote: {symbol} timestamp is {-age:.2f}s in the future, beyond "
            f"{s.clock_skew_seconds}s clock-skew tolerance (bid {quote.bid} ask {quote.ask})"
        )
    elif age > s.quote_seconds:
        reasons.append(
            f"stale IEX quote: {symbol} age {age:.2f}s exceeds {s.quote_seconds}s "
            f"(bid {quote.bid} ask {quote.ask})"
        )
    return reasons


def capacity(
    s: Settings,
    intents: list[Intent],
    positions: list[Position],
    session: Session,
    cash: Decimal,
    buying_power: Decimal,
    start_equity: Decimal | None = None,
) -> Decimal:
    reserved = sum(
        (
            i.limit * (Decimal(i.qty) - i.filled_qty)
            for i in intents
            if i.kind == "entry" and i.state not in TERMINAL
        ),
        Decimal(0),
    )
    gross = sum((abs(p.market_value) for p in positions), Decimal(0)) + reserved
    turnover = sum(
        (i.limit * i.qty for i in intents if i.kind == "entry" and i.session == session.day),
        Decimal(0),
    )
    return max(
        Decimal(0),
        min(
            cash - reserved,
            buying_power - reserved,
            s.equity * s.gross_cap - gross,
            min(s.equity, start_equity if start_equity is not None else s.equity) * s.turnover_cap
            - turnover,
        ),
    )


def may_exit(opened: datetime, now: datetime, reason: str, settings: Settings) -> bool:
    return reason in {"protective", "take_profit", "session", "emergency"} or (
        reason == "discretionary"
        and now - opened >= timedelta(minutes=settings.minimum_hold_minutes)
    )


def submission_deadline(s: Settings, p: Proposal, quote: Quote, session: Session) -> datetime:
    deadlines = [
        p.expires_at,
        quote.at + timedelta(seconds=s.quote_seconds),
        session.closes - timedelta(minutes=45),
    ]
    if session.day in s.fomc_days:
        deadlines.append(datetime.combine(session.day, time(13, 45), ZoneInfo("America/New_York")))
    return min(deadlines)
