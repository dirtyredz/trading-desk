"""Diagnosable but secret-free text for broker/SDK exceptions."""

import re

LIMIT = 200
_SECRETISH = re.compile(r"(?i)(key|secret|token|authorization)[\"'=: ]+[^\s\"',}]+")


def describe_error(exc: Exception) -> str:
    """Type, HTTP status and broker message for an SDK error; type only otherwise."""
    status = getattr(exc, "status_code", None)
    detail = f"HTTP {status}" if isinstance(status, int) else ""
    try:
        message = getattr(exc, "message", None)  # APIError parses its JSON body lazily
    except ValueError:
        message = None
    if not isinstance(message, str):
        message = str(exc) if status is not None else ""
    message = _SECRETISH.sub(r"\1=<redacted>", " ".join(message.split()))
    if message:
        detail = f"{detail} {message[:LIMIT]}".strip()
    name = type(exc).__name__
    return f"{name}: {detail}" if detail else name


def is_rate_limited(exc: BaseException) -> bool:
    """Alpaca HTTP 429: the request was refused unprocessed; state is unchanged by it."""
    return getattr(exc, "status_code", None) == 429
