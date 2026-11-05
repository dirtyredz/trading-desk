"""2026-11-05 live run: paper-check --submit never returned; close failed on a 1 s fill lag."""

from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from tests.unit.fakes import NOW, Rig
from tests.unit.test_partial_fill import partial_bracket
from trading_desk.runtime.paper_check import ProtectionWatch, await_flat
from trading_desk.runtime.supervisor import run


class Limited(Exception):
    status_code = 429
    message = "rate limit exceeded"


def observe_only(rig: Rig) -> None:
    """Ticks only refresh broker state, so the test controls what the broker does."""

    def tick(now: datetime) -> None:
        rig.executor.refresh(NOW)

    rig.executor.tick = tick  # type: ignore[method-assign]


def supervise(rig: Rig, tmp_path: Path, intent_id: str) -> ProtectionWatch:
    lines: list[str] = []
    watch = ProtectionWatch(rig.executor, intent_id, lines.append)
    ticks = {"n": 0}

    def sleep(_: float) -> None:
        ticks["n"] += 1
        assert ticks["n"] < 20, "supervisor never reached its exit condition"

    run(rig.executor, tmp_path, sleep=sleep, until=watch)
    assert lines  # progress was printed
    return watch


def test_exits_once_full_fill_is_protected(rig: Rig, tmp_path: Path) -> None:
    intent = rig.executor.enter(rig.proposal(), NOW)
    rig.broker.fill(intent, intent.qty, protection=True)
    observe_only(rig)
    watch = supervise(rig, tmp_path, intent.intent_id)
    assert watch.message.startswith("AAA protected: filled ")
    assert (
        f"stop {intent.stop}" in watch.message and f"take-profit {intent.target}" in watch.message
    )
    assert "avg 100" in watch.message
    assert not rig.store.get("kill")


def test_held_stop_leg_counts_as_protection(rig: Rig, tmp_path: Path) -> None:
    intent = rig.executor.enter(rig.proposal(), NOW)
    rig.broker.fill(intent, intent.qty, protection=True)
    parent = rig.broker.book[intent.client_id]
    legs = tuple(
        leg.model_copy(update={"status": "held"}) if leg.order_type == "stop" else leg
        for leg in parent.legs
    )
    rig.broker.book[intent.client_id] = parent.model_copy(update={"legs": legs})
    observe_only(rig)
    assert supervise(rig, tmp_path, intent.intent_id).message.startswith("AAA protected")


def test_partial_fill_exits_after_oco_replaces_the_remainder(rig: Rig, tmp_path: Path) -> None:
    intent = partial_bracket(rig)
    later = NOW + timedelta(seconds=8)
    rig.broker.now = later
    rig.executor.tick = lambda now: rig.executor.__class__.tick(rig.executor, later)  # type: ignore[method-assign]
    watch = supervise(rig, tmp_path, intent.intent_id)
    assert "filled 3 at avg" in watch.message
    assert [i.kind for i in rig.broker.submitted].count("protect") == 1
    assert not rig.store.get("kill")


def test_unfilled_expiry_reports_flat(rig: Rig, tmp_path: Path) -> None:
    intent = rig.executor.enter(rig.proposal(), NOW)
    later = NOW + timedelta(seconds=31)
    rig.broker.now = later
    rig.executor.tick = lambda now: rig.executor.__class__.tick(rig.executor, later)  # type: ignore[method-assign]
    watch = supervise(rig, tmp_path, intent.intent_id)
    assert "unfilled" in watch.message and "flat" in watch.message
    assert rig.broker.positions() == []


def test_timeout_without_protection_fails(rig: Rig, tmp_path: Path) -> None:
    intent = rig.executor.enter(rig.proposal(), NOW)
    observe_only(rig)
    watch = ProtectionWatch(rig.executor, intent.intent_id, lambda m: None)
    with pytest.raises(RuntimeError, match="deadline"):
        run(rig.executor, tmp_path, sleep=lambda s: None, until=watch, deadline=NOW)
    assert watch.message == ""


def test_kill_during_check_fails(rig: Rig, tmp_path: Path) -> None:
    intent = rig.executor.enter(rig.proposal(), NOW)
    rig.executor.store.set("kill", "test")
    watch = ProtectionWatch(rig.executor, intent.intent_id, lambda m: None)
    with pytest.raises(RuntimeError, match="killed"):
        watch()


class Timeline:
    """Fake clock that advances only when the code under test sleeps."""

    def __init__(self) -> None:
        self.t = 0.0
        self.sleeps: list[float] = []

    def clock(self) -> float:
        return self.t

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.t += seconds


def held_position(rig: Rig) -> None:
    intent = rig.executor.enter(rig.proposal(), NOW)
    rig.broker.fill(intent, intent.qty, protection=True)


def test_close_waits_for_the_exit_fill(rig: Rig) -> None:
    held_position(rig)
    line = Timeline()

    def sleep(seconds: float) -> None:
        line.sleep(seconds)
        if len(line.sleeps) == 3:  # market sell fills a few polls later
            rig.broker.holdings["AAA"] = rig.broker.holdings["AAA"].model_copy(
                update={"qty": Decimal(0)}
            )

    assert await_flat(rig.executor, sleep=sleep, clock=line.clock, timeout=30)
    assert len(line.sleeps) == 3


def test_close_fails_when_still_not_flat_at_the_bound(rig: Rig) -> None:
    held_position(rig)
    line = Timeline()
    assert not await_flat(rig.executor, sleep=line.sleep, clock=line.clock, timeout=30)
    assert 0 < line.t <= 30


def test_close_backs_off_on_rate_limit_then_succeeds(rig: Rig) -> None:
    held_position(rig)
    rig.broker.holdings["AAA"] = rig.broker.holdings["AAA"].model_copy(update={"qty": Decimal(0)})
    real = rig.broker.account
    left = {"n": 2}

    def flaky():  # type: ignore[no-untyped-def]
        if left["n"]:
            left["n"] -= 1
            raise Limited("429")
        return real()

    rig.broker.account = flaky  # type: ignore[method-assign]
    line = Timeline()
    assert await_flat(rig.executor, sleep=line.sleep, clock=line.clock, timeout=30)
    assert line.sleeps == [2.0, 4.0]
