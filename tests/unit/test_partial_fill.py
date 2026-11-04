"""2026-11-04 AMD incident: a partial fill must stay protected, not be flattened."""

from datetime import timedelta
from decimal import Decimal

from tests.unit.fakes import NOW, Rig
from trading_desk.contracts.execution import Intent
from trading_desk.execution.protection import protected


def partial_bracket(rig: Rig, filled: int = 3) -> Intent:
    """Parent filled `filled` of its quantity; its legs (full qty, held) cannot protect the filled shares."""
    intent = rig.executor.enter(rig.proposal(), NOW)
    assert filled < intent.qty
    rig.broker.fill(intent, filled, protection=True)
    parent = rig.broker.book[intent.client_id]
    legs = tuple(
        leg.model_copy(update={"qty": Decimal(intent.qty), "status": "held"}) for leg in parent.legs
    )
    rig.broker.book[intent.client_id] = parent.model_copy(update={"legs": legs})
    return intent


def assert_protected_not_flattened(rig: Rig, intent: Intent) -> None:
    assert not rig.store.get("kill"), rig.store.get("kill")
    assert [i for i in rig.broker.submitted if i.kind == "exit"] == []
    (oco,) = [i for i in rig.broker.submitted if i.kind == "protect"]
    assert oco.qty == 3 and oco.side == "sell"
    assert (oco.stop, oco.target) == (intent.stop, intent.target)
    stored = next(i for i in rig.store.intents() if i.intent_id == intent.intent_id)
    assert stored.state == "canceled" and stored.filled_qty == 3
    position = rig.broker.positions()[0]
    assert position.qty == 3
    orders = list(rig.broker.book.values())
    flat = [leg for o in orders for leg in (o, *o.legs) if o.status != "canceled" or leg is not o]
    assert protected(position, flat, stored)
    assert rig.store.get("ready") == "1"


def test_partial_fill_protection_deadline_attaches_oco_and_does_not_flatten(rig: Rig) -> None:
    intent = partial_bracket(rig)
    rig.broker.now = NOW + timedelta(seconds=8)  # past protection_at, before the entry window
    rig.executor.tick(NOW + timedelta(seconds=8))
    assert_protected_not_flattened(rig, intent)


def test_partial_fill_entry_window_expiry_leaves_filled_qty_protected(rig: Rig) -> None:
    intent = partial_bracket(rig)
    late = NOW + timedelta(seconds=rig.settings.entry_seconds + 1)
    rig.broker.now = late
    rig.executor.tick(late)
    assert_protected_not_flattened(rig, intent)
    rig.executor.tick(late + timedelta(seconds=2))  # steady state: no second OCO, no kill
    assert len([i for i in rig.broker.submitted if i.kind == "protect"]) == 1
    assert not rig.store.get("kill")


def test_rejected_oco_falls_back_to_kill_and_flatten(rig: Rig) -> None:
    partial_bracket(rig)
    real_submit = rig.broker.submit

    def reject_protect(intent: Intent):  # type: ignore[no-untyped-def]
        if intent.kind == "protect":
            rig.broker.submitted.append(intent)
            raise TimeoutError("synthetic")
        return real_submit(intent)

    rig.broker.submit = reject_protect  # type: ignore[method-assign]
    rig.executor.tick(NOW + timedelta(seconds=8))
    assert rig.store.get("kill")
    assert any(i.kind == "protect" for i in rig.broker.submitted)


def test_grace_window_does_not_flag_partial_as_missing_protection(rig: Rig) -> None:
    partial_bracket(rig)
    _, _, problems = rig.executor.refresh(NOW + timedelta(seconds=8))
    assert problems == []
    _, _, problems = rig.executor.refresh(NOW + timedelta(seconds=40))
    assert any(p.startswith("protection recovery") for p in problems)


def test_full_fill_missing_legs_still_kills_and_flattens(rig: Rig) -> None:
    intent = rig.executor.enter(rig.proposal(), NOW)
    rig.broker.fill(intent, intent.qty, protection=False)
    rig.executor.tick(NOW + timedelta(seconds=8))
    assert rig.store.get("kill")
    assert [i for i in rig.broker.submitted if i.kind == "exit"]
