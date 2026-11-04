from datetime import UTC, date, datetime, timedelta
from unittest.mock import Mock

import pytest
from alpaca.trading.enums import OrderClass, TimeInForce
from alpaca.trading.models import Calendar
from alpaca.trading.requests import LimitOrderRequest
from pydantic import SecretStr

from tests.unit.fakes import NOW, Rig
from trading_desk.broker.alpaca import Alpaca
from trading_desk.config.secrets import Credentials
from trading_desk.config.settings import Settings


def adapter() -> Alpaca:
    return Alpaca(
        Settings(expected_account_id="paper-id"),
        Credentials(key=SecretStr("fake"), secret=SecretStr("fake")),
    )


def test_paper_adapter_and_no_sdk_retry() -> None:
    broker = adapter()
    try:
        assert str(broker.trading._base_url) == "https://paper-api.alpaca.markets"
        assert broker.trading._retry == 0
        assert not broker.trading._session.trust_env
        assert broker.trading._sandbox
    finally:
        broker.close()


def test_calendar_dst_and_half_day(monkeypatch: pytest.MonkeyPatch) -> None:
    broker = adapter()
    monkeypatch.setattr(
        broker.trading,
        "get_calendar",
        Mock(
            return_value=[
                Calendar(date="2026-10-30", open="09:30", close="16:00"),
                Calendar(date="2026-11-27", open="09:30", close="13:00"),
            ]
        ),
    )
    try:
        days = broker.sessions(date(2026, 10, 30), date(2026, 11, 27))
        assert days[0].opens.utcoffset().total_seconds() == -4 * 3600  # type: ignore[union-attr]
        assert days[1].opens.utcoffset().total_seconds() == -5 * 3600  # type: ignore[union-attr]
        assert days[1].closes.hour == 13
    finally:
        broker.close()


def test_bracket_request_shape(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    intent = rig.executor.enter(rig.proposal(), NOW)
    intent = intent.model_copy(update={"submit_before": datetime.now(UTC) + timedelta(minutes=1)})
    broker = adapter()
    monkeypatch.setattr(broker, "account", rig.broker.account)
    monkeypatch.setattr(
        broker.trading,
        "get_asset",
        Mock(return_value=Mock(tradable=True, asset_class=Mock(value="us_equity"))),
    )
    request: list[LimitOrderRequest] = []

    def capture(value: LimitOrderRequest) -> None:
        request.append(value)
        raise TimeoutError("stop before translating response")

    monkeypatch.setattr(broker.trading, "submit_order", capture)
    try:
        with pytest.raises(TimeoutError):
            broker.submit(intent)
        assert request[0].order_class == OrderClass.BRACKET
        assert request[0].time_in_force == TimeInForce.GTC
        assert request[0].extended_hours is False
        assert request[0].client_order_id == intent.client_id
        assert request[0].limit_price == 100
        assert request[0].stop_loss and request[0].stop_loss.stop_price == 98
        assert request[0].take_profit and request[0].take_profit.limit_price == 104
    finally:
        broker.close()


def test_empty_expected_id_refuses_trading_client() -> None:
    with pytest.raises(ValueError, match="required"):
        Alpaca(Settings(), Credentials(key=SecretStr("fake"), secret=SecretStr("fake")))


def test_verify_account_names_observed_id_on_mismatch() -> None:
    with pytest.raises(ValueError, match="observed other-id"):
        Settings(expected_account_id="paper-id").verify_account("other-id")
    with pytest.raises(ValueError, match="empty"):
        Settings().verify_account("any-id")
