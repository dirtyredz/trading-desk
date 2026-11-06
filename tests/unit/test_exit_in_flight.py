"""An exit order working for the full held quantity is not missing protection (2026-11-06)."""

from datetime import timedelta
from decimal import Decimal

from tests.unit.fakes import NOW, Rig
from trading_desk.contracts.execution import Intent, Order, Position
from trading_desk.execution.protection import EXIT_GRACE


def bracketed_then_reduced(rig: Rig, reason: str = "session") -> tuple[Intent, Order]:
    """Filled, protected entry; `reduce` cancels the OCO and submits the market exit."""
    entry = rig.executor.enter(rig.proposal(), NOW)
    rig.broker.fill(entry, entry.qty, protection=True)
    rig.executor.reduce("AAA", NOW, reason)
    (exit_intent,) = [i for i in rig.broker.submitted if i.kind == "exit"]
    return exit_intent, rig.broker.book[exit_intent.client_id]


def recovery(rig: Rig, at=NOW) -> bool:  # type: ignore[no-untyped-def]
    _, _, problems = rig.executor.refresh(at)
    return any(p.startswith("protection recovery") for p in problems)


def edit_exit(rig: Rig, order: Order, **changes: object) -> None:
    rig.broker.book[order.client_id] = order.model_copy(update=changes)


def hold(rig: Rig, qty: int) -> None:
    rig.broker.holdings["AAA"] = Position(
        correlation_id="pos", symbol="AAA", qty=Decimal(qty), market_value=Decimal(qty) * 100
    )


def test_working_full_exit_does_not_latch_kill(rig: Rig) -> None:
    bracketed_then_reduced(rig)
    assert not recovery(rig)
    assert not rig.store.get("kill")
    assert rig.store.get("ready") == "1"


def test_emergency_reduction_is_exempt_too(rig: Rig) -> None:
    bracketed_then_reduced(rig, "emergency")
    assert not recovery(rig)
    assert not rig.store.get("kill")


def test_tick_with_exit_in_flight_neither_reattaches_oco_nor_kills(rig: Rig) -> None:
    bracketed_then_reduced(rig)
    rig.broker.now = NOW + timedelta(seconds=40)
    rig.executor.tick(rig.broker.now)
    assert not rig.store.get("kill")
    assert [i for i in rig.broker.submitted if i.kind == "protect"] == []


def test_rejected_cancelled_or_expired_exit_still_latches(rig: Rig) -> None:
    for status in ("rejected", "canceled", "expired"):
        sub = Rig(rig.root / status)  # fresh store per status
        _, order = bracketed_then_reduced(sub)
        edit_exit(sub, order, status=status)
        assert recovery(sub), status


def test_exit_covering_less_than_held_still_latches(rig: Rig) -> None:
    _, order = bracketed_then_reduced(rig)
    hold(rig, int(order.qty) + 1)  # more shares held than the exit order covers
    assert recovery(rig)


def test_partial_fill_rechecks_remaining_open_quantity(rig: Rig) -> None:
    _, order = bracketed_then_reduced(rig)
    qty = int(order.qty)
    assert qty >= 2
    edit_exit(
        rig,
        order,
        status="partially_filled",
        filled_qty=Decimal(1),
        filled_notional=Decimal(100),
    )
    hold(rig, qty - 1)  # remainder held == remaining open exit quantity: still in flight
    assert not recovery(rig)
    hold(rig, qty)  # fill not reflected in the position: open remainder is short of held
    assert recovery(rig)


def test_no_exit_order_latches(rig: Rig) -> None:
    entry = rig.executor.enter(rig.proposal(), NOW)
    rig.broker.fill(entry, entry.qty, protection=True)
    for leg in rig.broker.book[entry.client_id].legs:
        rig.broker.cancel(leg.order_id)
    assert recovery(rig)


def test_exit_on_wrong_side_latches(rig: Rig) -> None:
    _, order = bracketed_then_reduced(rig)
    edit_exit(rig, order, side="buy")
    assert recovery(rig)


def test_exemption_lapses_after_grace(rig: Rig) -> None:
    bracketed_then_reduced(rig)
    assert not recovery(rig, NOW + EXIT_GRACE - timedelta(seconds=1))
    assert recovery(rig, NOW + EXIT_GRACE)
