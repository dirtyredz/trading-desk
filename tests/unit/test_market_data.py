from datetime import timedelta

import pytest
from pydantic import ValidationError

from tests.unit.fakes import NOW
from tests.unit.ingestion_fakes import quote
from trading_desk.contracts.market_data import SIP_DELAY, MarketObservation, executable_quote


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
