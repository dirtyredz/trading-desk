"""Only accept explicit runtime injection (normally 1Password op run)."""

import os

from pydantic import BaseModel, SecretStr


class Credentials(BaseModel):
    key: SecretStr
    secret: SecretStr


def credentials() -> Credentials:
    key = os.environ.get("ALPACA_API_KEY", "")
    secret = os.environ.get("ALPACA_SECRET_KEY", "")
    if not key or not secret or key.startswith("op://") or secret.startswith("op://"):
        raise ValueError("prerequisite missing (Alpaca paper keys); use 1Password op run")
    return Credentials(key=SecretStr(key), secret=SecretStr(secret))
