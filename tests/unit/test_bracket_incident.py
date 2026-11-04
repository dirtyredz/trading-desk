"""2026-11-04 AMGN incident: held stop leg misread as missing, then OCO cancel aborted reduce."""

from collections.abc import Callable
from datetime import timedelta

from tests.unit.fakes import NOW, Rig
from trading_desk.broker.errors import describe_error
from trading_desk.contracts.execution import Intent, Order


class Refused(Exception):
    status_code = 422
    message = "order is already in terminal state"


def live_bracket(rig: Rig) -> Intent:
    """Filled entry whose stop leg is 'held' (Alpaca's resting state) and target is 'new'."""
    intent = rig.executor.enter(rig.proposal(), NOW)
    rig.broker.fill(intent, intent.qty, protection=True)
    parent = rig.broker.book[intent.client_id]
    legs = tuple(
        leg.model_copy(update={"status": "held" if leg.order_type == "stop" else "new"})
        for leg in parent.legs
    )
    rig.broker.book[intent.client_id] = parent.model_copy(update={"legs": legs})
    return intent


def oco_cancel(rig: Rig) -> Callable[[str], None]:
    def cancel(order_id: str) -> None:
        for key, order in list(rig.broker.book.items()):
            ids = {leg.order_id for leg in order.legs}
            if order_id not in ids:
                continue
            if any(leg.status == "canceled" for leg in order.legs):
                raise Refused("terminal")
            legs: tuple[Order, ...] = tuple(
                leg.model_copy(update={"status": "canceled"}) for leg in order.legs
            )
            rig.broker.book[key] = order.model_copy(update={"legs": legs})

    return cancel


def test_held_stop_leg_counts_as_protection(rig: Rig) -> None:
    live_bracket(rig)
    rig.executor.tick(NOW)
    assert not rig.store.get("kill")
    assert rig.store.get("ready") == "1"
    assert [i for i in rig.broker.submitted if i.kind == "exit"] == []


def test_reduce_survives_refused_sibling_cancel_and_still_exits(rig: Rig) -> None:
    intent = live_bracket(rig)
    rig.broker.cancel = oco_cancel(rig)  # type: ignore[assignment,method-assign]
    rig.executor.reduce("AAA", NOW)
    exits = [i for i in rig.broker.submitted if i.kind == "exit"]
    assert len(exits) == 1 and exits[0].qty == intent.qty and exits[0].side == "sell"
    assert rig.store.count("cancel_refused", NOW - timedelta(minutes=1)) == 1


def test_describe_error_includes_status_and_message_without_secrets() -> None:
    text = describe_error(Refused("x"))
    assert text == "Refused: HTTP 422 order is already in terminal state"

    class Leaky(Exception):
        status_code = 403
        message = 'forbidden secret: "abc123" for key=XYZ'

    out = describe_error(Leaky())
    assert "HTTP 403" in out and "abc123" not in out and "XYZ" not in out
    assert describe_error(ValueError("boom")) == "ValueError"
