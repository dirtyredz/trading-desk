"""Do not print SDK exception bodies, requests, authentication or account payloads."""

import logging


def configure() -> None:
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")
    for name in ("alpaca", "urllib3", "requests"):
        logging.getLogger(name).setLevel(logging.CRITICAL)
