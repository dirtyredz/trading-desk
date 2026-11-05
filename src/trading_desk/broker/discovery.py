"""Read-only paper-account discovery for first-time setup. Never trades or caches."""

from typing import cast

from alpaca.trading.client import TradingClient
from alpaca.trading.models import TradeAccount

from trading_desk.broker.transport import bounded
from trading_desk.config.secrets import Credentials
from trading_desk.config.settings import Settings


def discover_account(settings: Settings, credentials: Credentials) -> tuple[str, str]:
    """Return (account UUID, account number) from the paper endpoint only."""
    client = TradingClient(
        credentials.key.get_secret_value(),
        credentials.secret.get_secret_value(),
        paper=True,
        url_override=settings.endpoint,
    )
    bounded(client)
    try:
        account = cast(TradeAccount, client.get_account())
        return str(account.id), str(account.account_number or "unknown")
    finally:
        client._session.close()


def require_configured_id(settings: Settings, credentials: Credentials) -> None:
    """Fail closed on an empty expected ID, but tell the owner which UUID to set."""
    if settings.expected_account_id:
        return
    account_id, number = discover_account(settings, credentials)
    raise ValueError(
        f"expected_account_id is empty. Observed paper account {number} has ID {account_id}. "
        f'Set expected_account_id = "{account_id}" in config/paper.toml and re-run.'
    )
