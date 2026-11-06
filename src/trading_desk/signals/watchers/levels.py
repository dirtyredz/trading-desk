"""Per-symbol level crossings from live IEX observations. Pure.

The first price only establishes which side of the level the market is on. A crossing in the
configured direction fires once; it re-arms only after price retreats `reset_pct` back through
the level and the cooldown has passed, so a price hovering at the level cannot repeat.
"""

from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

from trading_desk.contracts.market_data import MarketObservation
from trading_desk.contracts.watchers import Level, Trigger

WATCHER = "levels"
TRIGGER_MINUTES = 15  # gate deadline for level work


def price_of(observation: MarketObservation) -> Decimal | None:
    """Mid for quotes, price for trades, close for bars; never SIP enrichment."""
    if observation.feed != "iex" or observation.purpose != "live":
        return None
    if observation.kind == "quote" and observation.bid and observation.ask:
        return (observation.bid + observation.ask) / 2
    if observation.kind == "trade":
        return observation.price
    return observation.close


def key(level: Level) -> str:
    return f"{level.symbol}:{level.direction}:{level.price}"


def step(
    level: Level,
    state: dict[str, Any],
    observation: MarketObservation,
    cooldown: timedelta,
    run_id: str,
) -> tuple[dict[str, Any], Trigger | None]:
    """Next state for one level and one observation, plus the trigger it fired (if any)."""
    price = price_of(observation)
    if observation.symbol != level.symbol or price is None:
        return state, None
    above = price >= level.price
    side = "above" if above else "below"
    previous = state.get("side")
    armed = state.get("armed", True)
    fired_at = state.get("fired_at")
    at = observation.event_at
    band = level.price * level.reset_pct
    if level.direction == "above" and price < level.price - band:
        armed = armed or _cooled(fired_at, at, cooldown)
    if level.direction == "below" and price > level.price + band:
        armed = armed or _cooled(fired_at, at, cooldown)
    trigger = None
    crossed = previous is not None and previous != side and side == level.direction
    if crossed and armed:
        trigger = Trigger(
            correlation_id=f"{WATCHER}:{key(level)}",
            run_id=run_id,
            trigger_id=f"{WATCHER}:{key(level)}:{observation.observation_id}",
            watcher=WATCHER,
            kind="level",
            symbol=level.symbol,
            at=at,
            deadline=at + timedelta(minutes=TRIGGER_MINUTES),
            detail=f"{level.symbol} crossed {level.direction} {level.price} at {price}",
        )
        armed, fired_at = False, at.isoformat()
    return {"side": side, "armed": armed, "fired_at": fired_at}, trigger


def _cooled(fired_at: str | None, at: datetime, cooldown: timedelta) -> bool:
    return fired_at is None or at - datetime.fromisoformat(fired_at) >= cooldown
