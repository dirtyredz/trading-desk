from datetime import datetime, timedelta
from decimal import Decimal

import pytest
from pydantic import ValidationError

from tests.unit.fakes import NOW
from tests.unit.ingestion_fakes import quote
from trading_desk.contracts.market_data import SIP_DELAY, MarketObservation, executable_quote
from trading_desk.signals.data.subscriptions import changes, select


def _sip_bar(age: timedelta) -> dict[str, object]:
    return {
        "correlation_id": "b",
        "run_id": "run-test",
        "observation_id": "bar:1Min:SPY",
        "symbol": "SPY",
        "feed": "sip",
        "kind": "bar",
        "purpose": "enrichment",
        "event_at": NOW,
        "bar_seconds": 60,
        "acquired_at": NOW + timedelta(seconds=60) + age,
        "available_at": NOW + timedelta(seconds=60) + age,
        "open": "1",
        "high": "1",
        "low": "1",
        "close": "1",
        "volume": "10",
    }


def test_historical_sip_must_be_strictly_older_than_fifteen_minutes() -> None:
    with pytest.raises(ValidationError, match="strictly older"):
        MarketObservation.model_validate(_sip_bar(SIP_DELAY))
    bar = MarketObservation.model_validate(_sip_bar(SIP_DELAY + timedelta(microseconds=1)))
    assert bar.covered_until == NOW + timedelta(seconds=60)


def test_sip_is_never_live_and_never_executable() -> None:
    with pytest.raises(ValidationError, match="enrichment only"):
        MarketObservation.model_validate(_sip_bar(timedelta(hours=1)) | {"purpose": "live"})
    sip_quote = quote(at=NOW - timedelta(hours=1), feed="sip", acquired=NOW)
    with pytest.raises(ValueError, match="only live IEX"):
        executable_quote(sip_quote)
    live = executable_quote(quote())
    assert live.feed == "iex" and live.at == NOW and live.bid < live.ask


def test_observations_carry_their_kind_fields_and_honest_availability() -> None:
    payload = quote().model_dump()
    with pytest.raises(ValidationError, match="lacks bid"):
        MarketObservation.model_validate(payload | {"bid": None})
    with pytest.raises(ValidationError, match="before it was received"):
        MarketObservation.model_validate(payload | {"available_at": NOW})
    with pytest.raises(ValidationError, match="lacks price, size"):
        MarketObservation.model_validate(payload | {"kind": "trade"})


def _expiring(n: int) -> list[tuple[str, datetime]]:
    return [(f"S{i:02d}", NOW + timedelta(minutes=i)) for i in range(n)]


def test_subscriptions_keep_held_and_index_first_then_earliest_expiry() -> None:
    held = ["HHH", "AAA"]
    picks = select(held, _expiring(40) + [("S05", NOW - timedelta(hours=1))], 30)
    assert picks.symbols[:3] == ("SPY", "AAA", "HHH")
    assert picks.symbols[3] == "S05"  # its earliest expiry wins the duplicate
    assert len(picks.symbols) == 30 and not picks.degraded
    assert picks.omitted == tuple(f"S{i:02d}" for i in range(27, 40))


@pytest.mark.parametrize(("held", "degraded"), [(29, False), (30, True)])
def test_subscriptions_flag_degraded_only_when_mandatory_names_overflow(
    held: int, degraded: bool
) -> None:
    names = [f"H{i:02d}" for i in range(held)]
    picks = select(names, _expiring(3), 30)
    assert len(picks.symbols) == 30 and picks.degraded is degraded
    assert len(picks.omitted) == held + 1 + 3 - 30


def test_subscription_changes_remove_before_adding() -> None:
    assert changes(["SPY", "AAA", "BBB"], ["SPY", "CCC"]) == (["AAA", "BBB"], ["CCC"])


def test_iex_stream_applies_removals_before_additions() -> None:
    from unittest.mock import Mock

    from trading_desk.broker.feeds.market_stream import IexStream

    stream = IexStream("fake", "fake", "run-test")
    sdk = Mock()
    stream.stream = sdk
    stream.change([], ["SPY", "AAA"])
    sdk.reset_mock()
    stream.change(["AAA"], ["BBB"])
    names = [c[0] for c in sdk.method_calls]
    assert names == ["unsubscribe_quotes", "unsubscribe_bars", "subscribe_quotes", "subscribe_bars"]
    assert stream.symbols == {"SPY", "BBB"}


def test_raw_quotes_and_bars_translate_with_provenance() -> None:
    from trading_desk.broker.feeds.market_data import observation_from_raw

    quote_raw = {"t": "2026-11-02T16:00:00.123456789Z", "bp": 99.5, "ap": 99.6}
    observed = observation_from_raw(quote_raw, "SPY", "quote", "iex", NOW, "run-test")
    assert observed.event_at.microsecond == 123456 and observed.bid == Decimal("99.5")
    assert executable_quote(observed).symbol == "SPY"
    bar_raw = {"t": "2026-11-02T15:00:00Z", "o": 1, "h": 2, "l": 1, "c": 2, "v": 300}
    bar = observation_from_raw(bar_raw, "SPY", "bar", "sip", NOW, "run-test")
    assert bar.purpose == "enrichment" and bar.volume == 300 and bar.bar_seconds == 60


def test_historical_sip_reads_are_refused_until_strictly_delayed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from trading_desk.broker.feeds.market_data import AlpacaMarketData
    from trading_desk.broker.throttle import RequestBudget

    data = AlpacaMarketData("fake", "fake", RequestBudget(), "run-test", clock=lambda: NOW)
    sent: list[dict[str, object]] = []

    def fake_get(path: str, fields: dict[str, object]) -> dict[str, object]:
        sent.append(fields | {"path": path})
        return {
            "bars": {
                "SPY": [{"t": "2026-11-02T15:00:00Z", "o": 1, "h": 1, "l": 1, "c": 1, "v": 5}]
            },
            "next_page_token": "p2",
        }

    monkeypatch.setattr(data.client, "get", fake_get)
    try:
        edge = NOW - SIP_DELAY - timedelta(minutes=1)  # bar ends exactly 15 minutes ago
        with pytest.raises(ValueError, match="15 minutes"):
            data.sip_bars(["SPY"], edge - timedelta(hours=1), edge)
        assert sent == []
        bars, token = data.sip_bars(["SPY"], edge - timedelta(hours=1), edge - timedelta(seconds=1))
        assert sent[0]["feed"] == "sip" and sent[0]["path"] == "/stocks/bars" and token == "p2"
        assert bars[0].feed == "sip" and bars[0].acquired_at == NOW
    finally:
        data.close()
