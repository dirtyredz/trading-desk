"""Price/volume moves over explicit windows of streamed one-minute IEX bars. Pure.

Only bars count: they carry volume, quotes do not. A move fires when the window has enough
bars (coverage) and volume, and |close / first open - 1| reaches the threshold; it re-arms once
the move falls back under half the threshold. SPY uses the same rule as `index_move`.
"""

from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

from trading_desk.contracts.market_data import MarketObservation
from trading_desk.contracts.watchers import MoveRule, Trigger, TriggerKind

WATCHER = "moves"
TRIGGER_MINUTES = 15


def key(rule: MoveRule) -> str:
    return f"{rule.symbol}:{rule.window_minutes}m:{rule.threshold_pct}"


def step(
    rule: MoveRule,
    state: dict[str, Any],
    observation: MarketObservation,
    index_symbol: str,
    run_id: str,
) -> tuple[dict[str, Any], Trigger | None]:
    if (
        observation.symbol != rule.symbol
        or observation.kind != "bar"
        or observation.feed != "iex"
        or observation.purpose != "live"
    ):
        return state, None
    assert observation.open is not None and observation.close is not None
    assert observation.volume is not None
    end = observation.covered_until
    start = end - timedelta(minutes=rule.window_minutes)
    bars = [b for b in state.get("bars", []) if datetime.fromisoformat(b[0]) > start]
    bars = [b for b in bars if b[0] != observation.event_at.isoformat()]  # a bar is final once
    bars.append(
        [
            observation.event_at.isoformat(),
            str(observation.open),
            str(observation.close),
            str(observation.volume),
        ]
    )
    bars.sort(key=lambda b: b[0])
    armed = state.get("armed", True)
    coverage = Decimal(len(bars)) / rule.window_minutes
    volume = sum((Decimal(b[3]) for b in bars), Decimal(0))
    first_open, last_close = Decimal(bars[0][1]), Decimal(bars[-1][2])
    change = last_close / first_open - 1
    trigger = None
    adequate = coverage >= rule.min_coverage and volume >= rule.min_volume
    if adequate and abs(change) >= rule.threshold_pct and armed:
        kind: TriggerKind = "index_move" if rule.symbol == index_symbol else "move"
        trigger = Trigger(
            correlation_id=f"{WATCHER}:{key(rule)}",
            run_id=run_id,
            trigger_id=f"{WATCHER}:{key(rule)}:{observation.observation_id}",
            watcher=WATCHER,
            kind=kind,
            symbol=rule.symbol,
            at=end,
            deadline=end + timedelta(minutes=TRIGGER_MINUTES),
            detail=(
                f"{rule.symbol} moved {change * 100:.2f}% over {rule.window_minutes}m "
                f"({len(bars)} bars, volume {volume})"
            ),
        )
        armed = False
    elif abs(change) < rule.threshold_pct / 2:
        armed = True
    return {"bars": bars, "armed": armed}, trigger
