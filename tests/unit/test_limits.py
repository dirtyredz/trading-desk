from datetime import timedelta
from decimal import Decimal

import pytest
from pydantic import ValidationError

from tests.unit.fakes import NOW, D, Rig
from trading_desk.config.settings import Settings
from trading_desk.contracts.decisions import Quote
from trading_desk.contracts.execution import Intent, Position
from trading_desk.execution.limits import (
    capacity,
    entry_reasons,
    may_exit,
    quote_reasons,
    submission_deadline,
)
from trading_desk.execution.sizing import size


@pytest.mark.parametrize(
    "price,capacity_value,multi,expected",
    [
        ("100", "25000", False, 12),
        ("100", "25000", True, 6),
        ("1250", "25000", False, 1),
        ("1250.01", "25000", False, 0),
        ("626", "25000", True, 0),
        ("100", "99", False, 0),
        ("100", "250", False, 2),
        ("100", "-1", False, 0),
    ],
)
def test_sizing(price: str, capacity_value: str, multi: bool, expected: int) -> None:
    qty, stop, target = size(Settings(), D(price), D(capacity_value), multi)
    assert qty == expected
    assert stop < D(price) < target


@pytest.mark.parametrize("price", ["0", "-1", "NaN", "Infinity", ".00001"])
def test_invalid_prices(price: str) -> None:
    with pytest.raises(ValueError):
        size(Settings(), D(price), D(1000))


def test_stop_risk_tightest() -> None:
    assert size(Settings(stop_pct=D(".2")), D(100), D(10000))[0] == 3


@pytest.mark.parametrize(
    "field,value",
    [
        ("mode", "live"),
        ("endpoint", "https://api.alpaca.markets"),
        ("max_entries", 5),
        ("max_positions", 4),
        ("position_cap", ".06"),
        ("multi_day_cap", ".03"),
        ("gross_cap", ".16"),
        ("risk_cap", ".003"),
        ("turnover_cap", ".21"),
        ("loss_cap", ".02"),
        ("cooldown_minutes", 59),
        ("minimum_hold_minutes", 29),
        ("max_margin_multiplier", 2),
        ("feed", "sip"),
        ("equity", "NaN"),
    ],
)
def test_settings_reject_unsafe(field: str, value: object) -> None:
    with pytest.raises(ValidationError):
        Settings.model_validate({field: value})


@pytest.mark.parametrize(
    "case,reason",
    [
        ("kill", "kill switch"),
        ("ready", "reconciliation required"),
        ("universe", "outside universe"),
        ("event", "eligible primary numeric news required"),
        ("early_news", "ineligible event"),
        ("expired", "expired proposal"),
        ("stale_quote", "stale IEX quote: AAA age 11.00s exceeds 10s"),
        ("future_quote", "AAA timestamp is 3.00s in the future, beyond 2s clock-skew"),
        ("quote_symbol", "symbol BBB does not match AAA"),
        ("crossed", "crossed bid 101 > ask"),
        ("no_session", "outside entry window"),
        ("cutoff", "outside entry window"),
        ("fomc", "FOMC no-entry window"),
        ("calendar", "unknown multi-day calendar"),
        ("daily", "daily entries"),
        ("symbol", "no pyramiding or unresolved symbol"),
        ("positions", "concurrent exposure"),
        ("cooldown", "cooldown"),
    ],
)
def test_each_entry_limit(rig: Rig, case: str, reason: str) -> None:
    s, p = rig.settings, rig.proposal()
    quote = rig.broker.quote("AAA")
    event = rig.events.get("e")
    assert event
    now = NOW
    session = rig.broker.calendar[0]
    intents: list[Intent] = []
    positions: list[Position] = []
    if case == "universe":
        p = p.model_copy(update={"symbol": "NO"})
    if case == "event":
        event = None
    if case == "early_news":
        now -= timedelta(microseconds=1)
    if case == "expired":
        p = p.model_copy(update={"expires_at": now})
    if case == "stale_quote":
        quote = quote.model_copy(update={"at": now - timedelta(seconds=11)})
    if case == "future_quote":
        quote = quote.model_copy(update={"at": now + timedelta(seconds=3)})
    if case == "quote_symbol":
        quote = quote.model_copy(update={"symbol": "BBB"})
    if case == "crossed":
        quote = quote.model_copy(update={"bid": D(101)})
    if case == "cutoff":
        now = session.closes - timedelta(minutes=45)
    if case == "fomc":
        now = now.replace(hour=18, minute=45)
        s = s.model_copy(update={"fomc_days": (now.date(),)})
    if case == "calendar":
        p = p.model_copy(update={"holding": "multi_day"})
    if case in {"daily", "cooldown"}:
        intent = rig.executor.enter(p, NOW)
        intents = [
            intent.model_copy(
                update={
                    "intent_id": str(n),
                    "state": "canceled",
                    "closed_at": NOW - timedelta(minutes=1),
                }
            )
            for n in range(4 if case == "daily" else 1)
        ]
    if case in {"symbol", "positions"}:
        positions = [
            Position(correlation_id=str(n), symbol=symbol, qty=D(1), market_value=D(100))
            for n, symbol in enumerate(("AAA",) if case == "symbol" else ("BBB", "CCC", "DDD"))
        ]
    reasons = entry_reasons(
        s,
        p,
        event,
        quote,
        now,
        None if case == "no_session" else session,
        intents,
        positions,
        case == "kill",
        case != "ready",
        False,
    )
    assert any(reason in r for r in reasons), reasons


def test_quote_slightly_in_future_is_accepted(rig: Rig) -> None:
    quote = rig.broker.quote("AAA").model_copy(update={"at": NOW + timedelta(milliseconds=500)})
    assert quote_reasons(rig.settings, "AAA", quote, NOW) == []


@pytest.mark.parametrize("seconds", [-2, 10])
def test_quote_skew_and_age_boundaries_accepted(rig: Rig, seconds: int) -> None:
    quote = rig.broker.quote("AAA").model_copy(update={"at": NOW - timedelta(seconds=seconds)})
    assert quote_reasons(rig.settings, "AAA", quote, NOW) == []


def test_clock_skew_setting_is_bounded() -> None:
    with pytest.raises(ValidationError):
        Settings.model_validate({"clock_skew_seconds": 6})


@pytest.mark.parametrize("reason", ["protective", "take_profit", "session", "emergency"])
def test_protective_exits_exempt_minimum_hold(reason: str) -> None:
    assert may_exit(NOW, NOW, reason, Settings())


def test_hold_boundary() -> None:
    assert not may_exit(NOW, NOW + timedelta(minutes=29), "discretionary", Settings())
    assert may_exit(NOW, NOW + timedelta(minutes=30), "discretionary", Settings())
    assert not may_exit(NOW, NOW, "made_up", Settings())


@pytest.mark.parametrize("constraint", ["cash", "buying_power", "gross", "turnover"])
def test_reservations_capacity(rig: Rig, constraint: str) -> None:
    intent = rig.executor.enter(rig.proposal(), NOW)
    s = rig.settings
    positions: list[Position] = []
    cash, power = D(25000), D(100000)
    if constraint == "cash":
        cash = D(1250)
    if constraint == "buying_power":
        power = D(1250)
    if constraint == "gross":
        positions = [Position(correlation_id="pos", symbol="BBB", qty=D(25), market_value=D(2500))]
    if constraint == "turnover":
        s = s.model_copy(update={"turnover_cap": D(".05")})
    assert capacity(s, [intent], positions, rig.broker.calendar[0], cash, power) == Decimal(50)


def test_unknown_calendar_allows_intraday(rig: Rig) -> None:
    assert rig.executor.enter(rig.proposal(), NOW).qty == 12


def test_turnover_uses_start_of_session_equity(rig: Rig) -> None:
    assert capacity(
        rig.settings, [], [], rig.broker.calendar[0], D(25000), D(25000), start_equity=D(10000)
    ) == D(2000)


def test_submission_lease_stops_at_fomc_boundary(rig: Rig) -> None:
    s = rig.settings.model_copy(update={"fomc_days": (NOW.date(),)})
    quote = rig.broker.quote("AAA").model_copy(
        update={"at": NOW.replace(hour=18, minute=44, second=59)}
    )
    assert submission_deadline(s, rig.proposal(), quote, rig.broker.calendar[0]) == NOW.replace(
        hour=18, minute=45
    )


def _quote(rig: Rig, bid: str, ask: str, **extra: object):  # type: ignore[no-untyped-def]
    return rig.broker.quote("AAA").model_copy(
        update={"at": NOW, "bid": D(bid), "ask": D(ask), **extra}
    )


@pytest.mark.parametrize(
    "bid,ask",
    [("92.75", "92.87"), ("68.26", "68.32"), ("429.20", "429.37")],
)
def test_spread_guard_allows_tight_live_quotes(rig: Rig, bid: str, ask: str) -> None:
    assert quote_reasons(rig.settings, "AAA", _quote(rig, bid, ask), NOW) == []


@pytest.mark.parametrize(
    "bid,ask,pct",
    [("164.65", "169.00", "2.57"), ("480.35", "508.20", "5.48")],
)
def test_spread_guard_denies_wide_live_quotes(rig: Rig, bid: str, ask: str, pct: str) -> None:
    reasons = quote_reasons(rig.settings, "AAA", _quote(rig, bid, ask), NOW)
    assert reasons == [f"entry denied: spread {pct}% > max 0.25% (bid {bid} ask {ask})"]


def test_spread_guard_boundary_allowed(rig: Rig) -> None:
    assert quote_reasons(rig.settings, "AAA", _quote(rig, "99.75", "100"), NOW) == []


@pytest.mark.parametrize("bid,ask", [("0", "10"), ("10", "0")])
def test_spread_guard_denies_zero_book(bid: str, ask: str) -> None:
    from trading_desk.execution.limits import spread_reasons

    q = Quote.model_construct(symbol="AAA", at=NOW, bid=D(bid), ask=D(ask), feed="iex")
    assert spread_reasons(Settings(), q)[0].startswith("entry denied: invalid book")


def test_crossed_quote_denied_once(rig: Rig) -> None:
    reasons = quote_reasons(rig.settings, "AAA", _quote(rig, "10.05", "10"), NOW)
    assert len(reasons) == 1 and "crossed" in reasons[0]


def test_spread_limit_default_and_bounds() -> None:
    assert Settings().max_spread_stop_fraction == D(".125")
    with pytest.raises(ValidationError):
        Settings.model_validate({"max_spread_stop_fraction": 0})
