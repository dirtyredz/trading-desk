from datetime import timedelta

import pytest

from tests.unit.fakes import NOW, D, Rig
from trading_desk.accounting.fills import total_cost
from trading_desk.contracts.execution import Position


def test_submission_reserved_before_network(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    original = rig.broker.submit

    def checking(intent: object) -> object:
        assert rig.store.intents()[0].state == "submitting"
        assert rig.store.intents()[0].qty == 12
        return original(rig.store.intents()[0])

    monkeypatch.setattr(rig.broker, "submit", checking)
    rig.executor.enter(rig.proposal(), NOW)


@pytest.mark.parametrize("accepted", [True, False])
def test_ambiguous_timeout_restart_no_duplicate(rig: Rig, accepted: bool) -> None:
    rig.broker.timeout = True
    rig.broker.accept = accepted
    intent = rig.executor.enter(rig.proposal(), NOW)
    assert intent.state == ("new" if accepted else "unknown")
    rig.restart()
    rig.executor.tick(NOW)
    rig.executor.enter(rig.proposal(), NOW)
    assert len(rig.broker.submitted) == 1
    if not accepted:
        assert rig.store.get("ready") == "0"
        with pytest.raises(ValueError, match="kill switch"):
            rig.executor.enter(rig.proposal("BBB", "p2"), NOW)


def test_crash_prepared_intent_is_not_resubmitted(rig: Rig) -> None:
    intent = rig.executor.enter(rig.proposal(), NOW)
    rig.broker.book.clear()
    rig.store.save(intent.model_copy(update={"state": "prepared"}))
    rig.restart()
    rig.executor.tick(NOW)
    assert rig.store.get("ready") == "0"
    assert len(rig.broker.submitted) == 1


def test_persistent_kill_and_reset(rig: Rig) -> None:
    intent = rig.executor.enter(rig.proposal(), NOW)
    rig.executor.kill("owner", NOW)
    assert intent.client_id in rig.broker.canceled
    rig.restart()
    with pytest.raises(ValueError, match="kill switch"):
        rig.executor.enter(rig.proposal("BBB", "p2"), NOW)
    rig.executor.reset_kill(NOW)
    assert rig.store.get("kill") == ""
    rig.executor.enter(rig.proposal("BBB", "p2"), NOW)


def test_kill_preserves_protection(rig: Rig) -> None:
    intent = rig.executor.enter(rig.proposal(), NOW)
    rig.broker.fill(intent, intent.qty, protection=True)
    rig.executor.refresh(NOW)
    rig.executor.kill("owner", NOW)
    assert not rig.broker.canceled
    assert rig.broker.positions()[0].qty == intent.qty


def test_duplicate_anomaly_kills(rig: Rig) -> None:
    for _ in range(4):
        rig.executor.enter(rig.proposal(), NOW)
    assert "duplicate" in rig.store.get("kill")
    assert len(rig.broker.submitted) == 1


def test_rejection_anomaly_and_daily_count(rig: Rig) -> None:
    rig.broker.reject = True
    for n, symbol in enumerate(("AAA", "BBB", "CCC")):
        rig.executor.enter(rig.proposal(symbol, str(n)), NOW)
    assert "three entry rejections" in rig.store.get("kill")
    assert len(rig.store.intents()) == 3
    rig.restart()
    with pytest.raises(ValueError, match="kill switch"):
        rig.executor.enter(rig.proposal("DDD", "4"), NOW)


def test_daily_loss_cancel_persists(rig: Rig) -> None:
    intent = rig.executor.enter(rig.proposal(), NOW)
    rig.broker.balance = rig.broker.balance.model_copy(update={"equity": D(24750)})
    rig.executor.tick(NOW)
    assert intent.client_id in rig.broker.canceled
    assert "loss halt" in rig.store.get("kill")
    rig.restart()
    with pytest.raises(ValueError, match="daily loss"):
        rig.executor.reset_kill(NOW)


@pytest.mark.parametrize("cancel_ack", [True, False])
def test_partial_fill_deadline_and_cancel_confirmation(rig: Rig, cancel_ack: bool) -> None:
    intent = rig.executor.enter(rig.proposal(), NOW)
    rig.broker.fill(intent, 3)
    rig.broker.cancel_ack = cancel_ack
    rig.executor.tick(NOW)
    assert len(rig.broker.submitted) == 1
    rig.restart()
    rig.executor.tick(NOW + timedelta(seconds=5))
    assert intent.client_id in rig.broker.canceled
    if cancel_ack:
        # Filled shares are re-protected with an OCO sized to the fill, not flattened.
        assert len(rig.broker.submitted) == 2
        assert rig.broker.submitted[-1].kind == "protect"
        assert rig.broker.submitted[-1].qty == 3
        assert rig.broker.submitted[-1].side == "sell"
        assert not rig.store.get("kill")
    else:
        # Cancellation unacknowledged: bounded wait inside the grace, then kill and flatten.
        assert len(rig.broker.submitted) == 1 and not rig.store.get("kill")
        rig.executor.tick(NOW + timedelta(seconds=45))
        assert rig.store.get("kill")
        with pytest.raises(ValueError, match="reconciliation"):
            rig.executor.reset_kill(NOW + timedelta(seconds=45))


def test_full_fill_missing_legs_recovers(rig: Rig) -> None:
    intent = rig.executor.enter(rig.proposal(), NOW)
    rig.broker.fill(intent, intent.qty)
    rig.executor.tick(NOW)
    assert rig.broker.submitted[-1].kind == "exit"
    assert rig.store.get("kill")


def test_healthy_restart_and_idempotent_ledger(rig: Rig) -> None:
    intent = rig.executor.enter(rig.proposal(), NOW)
    rig.broker.fill(intent, intent.qty, protection=True)
    rig.executor.tick(NOW)
    rig.restart()
    rig.executor.tick(NOW)
    assert rig.store.get("ready") == "1"
    assert total_cost(rig.store) == D(".6")
    assert rig.db.connection.execute("SELECT COUNT(*) FROM fills").fetchone()[0] == 1


def test_manual_position_change_halts(rig: Rig) -> None:
    rig.broker.holdings["BBB"] = Position(
        correlation_id="manual", symbol="BBB", qty=D(2), market_value=D(200)
    )
    rig.executor.tick(NOW)
    assert rig.store.get("ready") == "0"
    assert "unexpected position" in rig.store.get("kill")
    assert not rig.broker.submitted


def test_same_symbol_manual_quantity_change_halts(rig: Rig) -> None:
    intent = rig.executor.enter(rig.proposal(), NOW)
    rig.broker.fill(intent, intent.qty, protection=True)
    rig.broker.holdings["AAA"] = rig.broker.holdings["AAA"].model_copy(update={"qty": D(5)})
    rig.executor.tick(NOW)
    assert "position/fill discrepancy" in rig.store.get("kill")


def test_short_recovery_after_both_exits_fill(rig: Rig) -> None:
    intent = rig.executor.enter(rig.proposal(), NOW)
    rig.broker.fill(intent, intent.qty, protection=True)
    order = rig.broker.book[intent.client_id]
    legs = tuple(
        leg.model_copy(
            update={
                "status": "filled",
                "filled_qty": D(intent.qty),
                "filled_notional": D(intent.qty) * 100,
            }
        )
        for leg in order.legs
    )
    rig.broker.book[intent.client_id] = order.model_copy(update={"legs": legs})
    rig.broker.holdings["AAA"] = rig.broker.holdings["AAA"].model_copy(
        update={"qty": D(-intent.qty)}
    )
    rig.executor.tick(NOW)
    exits = [i for i in rig.broker.submitted if i.kind == "exit"]
    assert len(exits) == 1 and exits[0].side == "buy" and exits[0].qty == intent.qty
    assert rig.store.get("kill")


def test_forced_session_exit_overrides_hold_and_waits(rig: Rig) -> None:
    intent = rig.executor.enter(rig.proposal(), NOW)
    rig.store.save(intent.model_copy(update={"exit_at": NOW + timedelta(minutes=1)}))
    rig.broker.fill(intent, intent.qty, protection=True)
    rig.executor.tick(NOW + timedelta(minutes=1))
    exit_intent = rig.broker.submitted[-1]
    assert exit_intent.kind == "exit"
    rig.executor.tick(NOW + timedelta(minutes=11))
    assert rig.store.get("close_breach")
    assert len(rig.broker.submitted) == 2
    rig.broker.fill(exit_intent, exit_intent.qty)
    rig.executor.tick(NOW + timedelta(minutes=12))
    assert not rig.broker.positions()
    assert rig.store.intents()[0].closed_at is not None


def test_cancel_fill_race_uses_reconciled_quantity(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    intent = rig.executor.enter(rig.proposal(), NOW)
    rig.broker.fill(intent, 2)
    original = rig.broker.cancel

    def racing(order_id: str) -> None:
        if order_id == intent.client_id:
            rig.broker.fill(intent, intent.qty)
        original(order_id)

    monkeypatch.setattr(rig.broker, "cancel", racing)
    rig.executor.tick(NOW + timedelta(seconds=5))
    assert rig.broker.submitted[-1].kind == "exit"
    assert rig.broker.submitted[-1].qty == intent.qty


def test_account_mismatch_never_submits(rig: Rig) -> None:
    rig.broker.balance = rig.broker.balance.model_copy(update={"account_id": "live-or-other"})
    with pytest.raises(ValueError, match="mismatch: observed live-or-other"):
        rig.executor.enter(rig.proposal(), NOW)
    assert not rig.broker.submitted
