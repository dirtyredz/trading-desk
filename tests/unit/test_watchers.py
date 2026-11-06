"""Watchers: durable crossings, coverage-gated moves, outbox delivery and supervisor priority."""

import json
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from tests.unit.fakes import NOW, D, Rig
from tests.unit.ingestion_fakes import RUN, quote
from trading_desk.config.gates import GatePolicy
from trading_desk.config.settings import Settings
from trading_desk.config.strategy import StrategyPolicy
from trading_desk.contracts.execution import Order, Position
from trading_desk.contracts.market_data import MarketObservation
from trading_desk.contracts.watchers import DailyPlan, Level, MoveRule, Trigger
from trading_desk.runtime.health import status
from trading_desk.runtime.pipeline import SignalPipeline
from trading_desk.runtime.supervisor import run
from trading_desk.signals.strategy.daily_plan import PlanError, load_plan, parse_plan, problems
from trading_desk.signals.strategy.opportunities import OpportunityBuilder
from trading_desk.signals.watchers import positions
from trading_desk.signals.watchers.runner import Watchers
from trading_desk.storage.ingestion.blob_store import BlobStore
from trading_desk.storage.ingestion.feed_store import FeedStore
from trading_desk.storage.ingestion.ingestion_store import IngestionStore
from trading_desk.storage.signals.gate_store import GateStore
from trading_desk.storage.signals.watcher_store import WatcherStore

ROOT = Path(__file__).resolve().parents[2]


def plan(**changes: object) -> DailyPlan:
    base = DailyPlan(
        label="owner",
        session=NOW.date(),
        created_at=NOW - timedelta(hours=3),
        expires_at=NOW + timedelta(hours=6),
        watchlist=("AAA",),
        levels=(Level(symbol="AAA", price=D(101), direction="above", reset_pct=D(".01")),),
        moves=(
            MoveRule(symbol="SPY", window_minutes=5, threshold_pct=D(".01"), min_volume=D(500)),
        ),
    )
    return base.model_copy(update=changes)


def mid(symbol: str, price: str, at: datetime) -> MarketObservation:
    q = quote(symbol, at)
    return q.model_copy(update={"bid": Decimal(price), "ask": Decimal(price)})


def bar(symbol: str, at: datetime, open_: str, close: str, volume: str) -> MarketObservation:
    return MarketObservation.model_validate(
        {
            "correlation_id": "b",
            "run_id": RUN,
            "observation_id": f"bar:{symbol}:{at.isoformat()}",
            "symbol": symbol,
            "feed": "iex",
            "kind": "bar",
            "purpose": "live",
            "event_at": at,
            "acquired_at": at + timedelta(minutes=1),
            "available_at": at + timedelta(minutes=1),
            "bar_seconds": 60,
            "open": open_,
            "high": max(open_, close),
            "low": min(open_, close),
            "close": close,
            "volume": volume,
        }
    )


class Desk:
    """The rig's executor plus the Phase 1 stores and one signal pipeline over them."""

    def __init__(self, rig: Rig, daily: DailyPlan | None = None):
        self.rig = rig
        self.journal = IngestionStore(rig.db, BlobStore(rig.root / "blobs"))
        self.outbox = WatcherStore(rig.db)
        self.gates = GateStore(rig.db)
        self.watchers = Watchers(rig.db, self.journal, self.outbox, RUN, daily or plan())
        self.pipeline = SignalPipeline(
            rig.executor,
            rig.db,
            rig.opportunities,
            OpportunityBuilder(
                rig.db,
                self.journal,
                FeedStore(rig.db),
                rig.opportunities,
                rig.settings,
                StrategyPolicy(),
                rig.broker.sessions,
            ),
            self.watchers,
            self.outbox,
            self.gates,
            GatePolicy(),
        )

    def observe(self, *observations: MarketObservation) -> None:
        for observation in observations:
            self.journal.append_market(observation, observation.acquired_at)


def test_level_fires_once_and_survives_restart(rig: Rig) -> None:
    desk = Desk(rig)
    desk.observe(mid("AAA", "100", NOW), mid("AAA", "101.5", NOW + timedelta(seconds=1)))
    desk.watchers.market()
    assert [t.kind for t in desk.outbox.triggers()] == ["level"]
    rig.restart()
    desk = Desk(rig)  # state, checkpoint and outbox come back from storage
    desk.observe(
        mid("AAA", "100.5", NOW + timedelta(seconds=2)),  # inside the reset band: still disarmed
        mid("AAA", "101.2", NOW + timedelta(seconds=3)),
    )
    assert desk.watchers.market() == 2
    assert len(desk.outbox.triggers()) == 1
    later = NOW + timedelta(minutes=20)
    desk.observe(mid("AAA", "99", later), mid("AAA", "101.1", later + timedelta(seconds=1)))
    desk.watchers.market()
    assert len(desk.outbox.triggers()) == 2  # reset band and cooldown passed: re-armed


def test_sip_enrichment_never_triggers(rig: Rig) -> None:
    desk = Desk(rig)
    old = NOW - timedelta(minutes=30)
    desk.observe(
        quote("AAA", old, feed="sip", acquired=NOW).model_copy(
            update={"bid": D(100), "ask": D(100)}
        ),
        quote("AAA", old + timedelta(seconds=1), feed="sip", acquired=NOW).model_copy(
            update={"bid": D(102), "ask": D(102)}
        ),
    )
    desk.watchers.market()
    assert desk.outbox.triggers() == []


def test_moves_need_bars_with_volume_coverage(rig: Rig) -> None:
    desk = Desk(rig)
    start = NOW.replace(minute=0)
    # Quotes alone never count as volume, and two thin bars are not coverage.
    desk.observe(mid("SPY", "500", start), mid("SPY", "510", start + timedelta(seconds=5)))
    desk.observe(
        bar("SPY", start, "500", "503", "150"),
        bar("SPY", start + timedelta(minutes=1), "503", "506", "150"),
    )
    desk.watchers.market()
    assert desk.outbox.triggers() == []
    desk.observe(
        *(bar("SPY", start + timedelta(minutes=n), "506", "506", "150") for n in range(2, 4))
    )
    desk.watchers.market()
    (trigger,) = desk.outbox.triggers()
    assert trigger.kind == "index_move" and "4 bars" in trigger.detail


def test_outbox_handoff_is_exactly_once_across_a_crash(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    desk = Desk(rig)
    desk.observe(mid("AAA", "100", NOW), mid("AAA", "101.5", NOW + timedelta(seconds=1)))
    desk.watchers.market()

    def crash(trigger_id: str, at: datetime) -> None:
        raise RuntimeError("crash between offer and acknowledgment")

    monkeypatch.setattr(desk.outbox, "acknowledge", crash)
    with pytest.raises(RuntimeError):
        desk.pipeline.deliver(set(), NOW)
    assert desk.gates.jobs() == [] and len(desk.outbox.pending()) == 1  # rolled back together
    monkeypatch.undo()
    assert desk.pipeline.deliver(set(), NOW) == 1
    assert desk.pipeline.deliver(set(), NOW) == 0
    (job,) = desk.gates.jobs()
    assert job.kind == "schedule" and job.source_ref.startswith("levels:AAA")


def test_position_and_order_changes_become_held_work(rig: Rig) -> None:
    held = [Position(correlation_id="p", symbol="AAA", qty=D(3), market_value=D(300))]
    order = Order(
        correlation_id="o",
        order_id="o1",
        client_id="c1",
        symbol="AAA",
        side="buy",
        qty=D(3),
        filled_qty=D(3),
        status="filled",
        updated_at=NOW,
    )
    state, triggers = positions.step({}, held, [order], NOW, RUN)
    assert [t.kind for t in triggers] == ["position", "order"]
    assert positions.step(state, held, [order], NOW, RUN)[1] == []
    desk = Desk(rig)
    desk.watchers.holdings(held, [order], NOW)
    desk.pipeline.deliver({"AAA"}, NOW)
    kinds = [j.kind for j in desk.gates.jobs()]
    assert kinds == ["held_position"]  # the order trigger is inside the same symbol's cooldown


def test_watcher_triggers_cannot_create_entries(rig: Rig) -> None:
    desk = Desk(rig)
    desk.observe(mid("AAA", "100", NOW), mid("AAA", "101.5", NOW + timedelta(seconds=1)))
    desk.pipeline.step(NOW)
    (trigger,) = desk.outbox.triggers()
    forged = rig.proposal().model_copy(update={"event_id": trigger.trigger_id})
    with pytest.raises(ValueError, match="eligible primary numeric news required"):
        rig.executor.enter(forged, NOW)
    assert not rig.broker.submitted
    assert Trigger.model_fields["authority"].default == "informational"


def test_background_failure_never_stops_protection(rig: Rig) -> None:
    def broken(now: datetime) -> None:
        raise OSError("ingestion persistence failed")

    run(rig.executor, rig.root, once=True, background=broken, clock=lambda: NOW)
    assert rig.store.get("heartbeat") == NOW.isoformat()
    assert rig.store.count("signals_error", NOW) == 1
    rig.store.set("ready", "1")
    health = status(rig.root / "test.sqlite3")
    assert "signals_error" in health and health["jobs_pending"] == "0"


def test_health_reports_ingestion_apart_from_reconciliation(rig: Rig) -> None:
    desk = Desk(rig)
    rig.executor.tick(NOW)
    desk.pipeline.step(NOW)
    health = status(rig.root / "test.sqlite3")
    assert health["ingestion_ready"] == "false"
    assert health["ingestion_reasons"] == "ingestion not running"
    assert "ready" in health and health["open_gaps"] == "none"


def test_plan_validation() -> None:
    universe = ("AAA",)
    assert problems(plan(), NOW.date(), NOW, universe) == []
    stale = plan(session=NOW.date() - timedelta(days=1))
    assert problems(stale, NOW.date(), NOW, universe)[0].startswith("plan is for")
    assert problems(plan(), NOW.date(), NOW + timedelta(hours=6), universe) == ["plan expired"]
    rogue = plan(watchlist=("AAA", "ZZZ"))
    assert problems(rogue, NOW.date(), NOW, universe) == ["unauthorized symbols: ZZZ"]
    example = load_plan(ROOT / "config/morning-plan.example.json")
    assert "plan is a labelled example, not an owner plan" in problems(
        example, example.session, example.created_at, Settings().universe or ("AAPL", "MSFT")
    )
    raw = json.loads(plan().model_dump_json())
    raw["levels"][0]["qty"] = 10
    with pytest.raises(PlanError, match="risk-setting fields are not allowed in a plan: qty"):
        parse_plan(json.dumps(raw))
