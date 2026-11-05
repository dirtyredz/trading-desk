"""Bounded SDK HTTP transport: timeouts, a request permit per attempt, GET-only 429 retry.

alpaca-py 0.44 has no public option for timeouts or zero retries, so `bounded` replaces the
client's private `_session` and `_retry`. Ambient proxy settings and credentials are ignored.
"""

import time
from collections.abc import Callable
from typing import Any

import requests
from alpaca.common.rest import RESTClient

from trading_desk.broker.throttle import GET_RETRIES, Permit, RequestBudget, retry_delay


class BoundedSession(requests.Session):
    """Bounded timeouts, a permit per attempt, and 429 backoff. Only GETs are ever retried."""

    def __init__(
        self,
        permit: Permit | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ):
        super().__init__()
        self.permit, self.sleep = permit or RequestBudget(), sleep
        self.trust_env = False

    def request(self, method: str, url: str, **kwargs: Any) -> requests.Response:  # type: ignore[override]
        kwargs["timeout"] = (5, 15)
        kwargs["allow_redirects"] = False
        retries = GET_RETRIES if method.upper() == "GET" else 0  # POST/DELETE: no repeats
        for attempt in range(retries + 1):
            self.permit.acquire()  # every attempt, retries included, spends budget
            response = super().request(method, url, **kwargs)
            if response.status_code != 429 or attempt == retries:
                return response
            self.sleep(retry_delay(response.headers, attempt))
        raise AssertionError("unreachable")  # pragma: no cover


def bounded(client: RESTClient, permit: Permit | None = None) -> None:
    """Route one SDK REST client through a BoundedSession using `permit` for admission."""
    client._retry = 0
    client._session.close()
    client._session = BoundedSession(permit)
