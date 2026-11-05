"""SDK order to broker-neutral Order; the only place SDK order models are read."""

from decimal import Decimal

from alpaca.trading.models import Order as SDKOrder

from trading_desk.contracts.execution import Order


def translate(order: SDKOrder) -> Order:
    if order.side is None or order.type is None:
        raise ValueError("broker order lacks side/type")
    qty = Decimal(order.filled_qty or "0")
    return Order(
        correlation_id=str(order.id),
        order_id=str(order.id),
        client_id=order.client_order_id,
        symbol=order.symbol or "",
        side=order.side.value,
        qty=Decimal(order.qty or "0"),
        filled_qty=qty,
        filled_notional=qty * Decimal(order.filled_avg_price or "0"),
        status=order.status.value,
        order_type=order.type.value,
        limit_price=Decimal(order.limit_price) if order.limit_price else None,
        stop_price=Decimal(order.stop_price) if order.stop_price else None,
        updated_at=order.updated_at or order.created_at,
        legs=tuple(translate(leg) for leg in order.legs or []),
    )
