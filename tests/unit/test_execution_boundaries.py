import asyncio
from datetime import timedelta
from unittest.mock import Mock

import pytest

from tests.unit.fakes import NOW, D, Rig
from trading_desk.broker.updates import Updates


def test_four_submitted_attempts_survive_restart(rig: Rig) -> None:
    for n, symbol in enumerate(rig.settings.universe):
        intent = rig.executor.enter(rig.proposal(symbol, str(n)), NOW)
        rig.broker.cancel(intent.client_id)
    rig.restart()
    with pytest.raises(ValueError, match="daily entries"):
        rig.executor.enter(rig.proposal("AAA", "fifth"), NOW)
    assert len(rig.broker.submitted) == 4


def test_three_pending_positions_no_pyramiding(rig: Rig) -> None:
    rig.executor.enter(rig.proposal(), NOW)
    with pytest.raises(ValueError, match="pyramiding"):
        rig.executor.enter(rig.proposal("AAA", "again"), NOW)
    rig.executor.enter(rig.proposal("BBB", "b"), NOW)
    rig.executor.enter(rig.proposal("CCC", "c"), NOW)
    with pytest.raises(ValueError, match="concurrent exposure"):
        rig.executor.enter(rig.proposal("DDD", "d"), NOW)


@pytest.mark.parametrize("field,value", [("cash", "99"), ("buying_power", "99"), ("blocked", True)])
def test_executor_account_limits(rig: Rig, field: str, value: str | bool) -> None:
    rig.broker.balance = rig.broker.balance.model_copy(
        update={field: D(value) if isinstance(value, str) else value}
    )
    with pytest.raises(ValueError, match="abstain|blocked"):
        rig.executor.enter(rig.proposal(), NOW)
    assert not rig.broker.submitted


def test_one_share_exceeds_position_cap_no_intent(rig: Rig) -> None:
    rig.broker.price = D("1250.01")
    with pytest.raises(ValueError, match="one share"):
        rig.executor.enter(rig.proposal(), NOW)
    assert not rig.store.intents()


def test_lower_actual_equity_tightens_modelled_caps(rig: Rig) -> None:
    rig.broker.balance = rig.broker.balance.model_copy(
        update={"equity": D(10000), "last_equity": D(10000)}
    )
    assert rig.executor.enter(rig.proposal(), NOW).qty == 5


def test_loss_already_present_at_startup(rig: Rig) -> None:
    rig.broker.balance = rig.broker.balance.model_copy(update={"equity": D(24750)})
    with pytest.raises(ValueError, match="kill switch"):
        rig.executor.enter(rig.proposal(), NOW)
    assert not rig.broker.submitted


def test_haircut_triggers_net_loss_halt(rig: Rig) -> None:
    intent = rig.executor.enter(rig.proposal(), NOW)
    rig.broker.fill(intent, intent.qty, protection=True)
    rig.broker.balance = rig.broker.balance.model_copy(update={"equity": D("24750.5")})
    rig.executor.tick(NOW)
    assert "loss halt" in rig.store.get("kill")


def test_minimum_hold_enforced_in_executor(rig: Rig) -> None:
    intent = rig.executor.enter(rig.proposal(), NOW)
    rig.broker.fill(intent, intent.qty, protection=True)
    with pytest.raises(ValueError, match="minimum hold"):
        rig.executor.reduce("AAA", NOW, "discretionary")
    assert not rig.broker.canceled
    rig.executor.reduce("AAA", NOW + timedelta(minutes=30), "discretionary")
    assert rig.broker.submitted[-1].kind == "exit"


def test_emergency_exit_does_not_need_quotes(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    intent = rig.executor.enter(rig.proposal(), NOW)
    rig.broker.fill(intent, intent.qty, protection=True)
    monkeypatch.setattr(rig.broker, "quote", Mock(side_effect=RuntimeError("data down")))
    rig.executor.reduce("AAA", NOW)
    assert rig.broker.submitted[-1].kind == "exit"


def test_close_then_cooldown_survives_restart(rig: Rig) -> None:
    intent = rig.executor.enter(rig.proposal(), NOW)
    rig.broker.fill(intent, intent.qty, protection=True)
    rig.executor.reduce("AAA", NOW)
    exit_intent = rig.broker.submitted[-1]
    rig.broker.fill(exit_intent, exit_intent.qty)
    rig.executor.refresh(NOW)
    rig.restart()
    with pytest.raises(ValueError, match="cooldown"):
        rig.executor.enter(rig.proposal("AAA", "again"), NOW)
    rig.broker.quote_at = NOW + timedelta(hours=1)
    rig.executor.reset_kill(NOW + timedelta(hours=1))
    rig.executor.enter(rig.proposal("AAA", "again"), NOW + timedelta(hours=1))


def test_identity_collision_halts(rig: Rig) -> None:
    rig.executor.enter(rig.proposal(), NOW)
    with pytest.raises(ValueError, match="identity collision"):
        rig.executor.enter(rig.proposal("BBB"), NOW)
    assert rig.store.get("kill")


def test_working_entry_expiration(rig: Rig) -> None:
    intent = rig.executor.enter(rig.proposal(), NOW)
    rig.restart()
    rig.executor.tick(NOW + timedelta(seconds=30))
    assert intent.client_id in rig.broker.canceled
    assert rig.store.intents()[0].state == "canceled"


def test_stream_and_rest_fill_deduplicate(rig: Rig) -> None:
    intent = rig.executor.enter(rig.proposal(), NOW)
    rig.broker.fill(intent, intent.qty, protection=True)
    rig.executor.ingest_update(rig.broker.book[intent.client_id])
    rig.executor.tick(NOW)
    assert rig.db.connection.execute("SELECT COUNT(*) FROM fills").fetchone()[0] == 1


def test_updates_thread_stops_without_network(monkeypatch: pytest.MonkeyPatch) -> None:
    feed = Updates("fake", "fake")

    async def block() -> None:
        await asyncio.Event().wait()

    monkeypatch.setattr(feed.stream, "_run_forever", block)
    feed.start()
    feed.close()
    assert feed.thread and not feed.thread.is_alive()


def test_stream_overflow_fails_closed() -> None:
    feed = Updates("fake", "fake")
    feed.overflow = True
    with pytest.raises(RuntimeError, match="overflow"):
        feed.drain()


def test_validation_time_advances_after_io(rig: Rig) -> None:
    rig.broker.now = NOW + timedelta(seconds=2)
    rig.broker.quote_at = rig.broker.now
    intent = rig.executor.enter(rig.proposal(), NOW)
    assert intent.created_at == rig.broker.now


def test_expired_validation_before_post_consumes_attempt(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    from trading_desk.broker.base import SubmissionExpired

    def expired(intent: object) -> None:
        raise SubmissionExpired("validation expired")

    monkeypatch.setattr(rig.broker, "submit", expired)
    intent = rig.executor.enter(rig.proposal(), NOW)
    assert intent.state == "rejected"
    assert not rig.broker.submitted
    assert len(rig.store.intents()) == 1
