"""Intent construction for every kind: the bracket entry, the emergency/session market
reduction and the partial-fill OCO. Pure builders; persistence and submission stay in service."""

from datetime import date, datetime, timedelta
from decimal import Decimal

from trading_desk.contracts.decisions import Proposal
from trading_desk.contracts.events import session_day
from trading_desk.contracts.execution import Intent, Position, client_id_for


def entry_intent(
    proposal: Proposal,
    qty: int,
    limit: Decimal,
    stop: Decimal,
    target: Decimal,
    now: datetime,
    day: date,
    cancel_at: datetime,
    submit_before: datetime,
    exit_at: datetime,
) -> Intent:
    """The bracket entry; its intent and client IDs derive from the proposal ID."""
    return Intent(
        correlation_id=proposal.correlation_id,
        intent_id=proposal.proposal_id,
        client_id=client_id_for(proposal.proposal_id),
        symbol=proposal.symbol,
        qty=qty,
        limit=limit,
        stop=stop,
        target=target,
        created_at=now,
        session=day,
        cancel_at=cancel_at,
        submit_before=submit_before,
        exit_at=exit_at,
        holding=proposal.holding,
    )


def exit_intent(position: Position, serial: int, now: datetime) -> Intent:
    """Market reduction of the whole position; `serial` numbers this symbol's exits."""
    identifier = f"exit-{position.symbol}-{serial}"
    # Market reductions must remain available when market-data reads fail.
    reference = max(Decimal(".01"), abs(position.market_value / position.qty))
    return Intent(
        correlation_id=identifier,
        intent_id=identifier,
        client_id=client_id_for(identifier),
        symbol=position.symbol,
        kind="exit",
        side="sell" if position.qty > 0 else "buy",
        qty=int(abs(position.qty)),
        limit=reference,
        stop=reference,
        target=reference,
        created_at=now,
        session=session_day(now),
        cancel_at=now + timedelta(seconds=30),
        exit_at=now,
    )


def protect_intent(entry: Intent, held_qty: int, now: datetime) -> Intent:
    """GTC take-profit and stop OCO at the entry levels, for the shares actually filled."""
    protect_id = "protect-" + entry.intent_id
    return Intent(
        correlation_id=protect_id,
        intent_id=protect_id,
        client_id=client_id_for(protect_id),
        symbol=entry.symbol,
        kind="protect",
        side="sell",
        qty=held_qty,
        limit=entry.target,
        stop=entry.stop,
        target=entry.target,
        created_at=now,
        session=entry.session,
        cancel_at=entry.exit_at,
        exit_at=entry.exit_at,
        holding=entry.holding,
    )
