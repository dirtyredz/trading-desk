"""Whole-share sizing against the tightest independent constraint."""

from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal

from trading_desk.config.settings import Settings


def size(
    settings: Settings, price: Decimal, capacity: Decimal, multi_day: bool = False
) -> tuple[int, Decimal, Decimal]:
    if not price.is_finite() or price <= 0:
        raise ValueError("invalid entry price")
    tick = Decimal(".01") if price >= 1 else Decimal(".0001")
    stop = (price * (1 - settings.stop_pct)).quantize(tick, rounding=ROUND_FLOOR)
    target = (price * (1 + settings.target_pct)).quantize(tick, rounding=ROUND_CEILING)
    if not 0 < stop < price < target:
        raise ValueError("invalid bracket prices")
    cap = settings.multi_day_cap if multi_day else settings.position_cap
    qty = min(
        settings.equity * cap / price,
        settings.equity * settings.risk_cap / (price - stop),
        capacity / price,
    )
    return max(0, int(qty.to_integral_value(rounding=ROUND_FLOOR))), stop, target
