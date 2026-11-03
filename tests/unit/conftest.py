"""All unit tests are offline, including accidental SDK requests."""

import socket
from collections.abc import Iterator
from pathlib import Path

import pytest

from tests.unit.fakes import Rig


@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    # Windows asyncio uses a loopback socketpair as its internal wakeup pipe.
    # Pre-create only this IPC pair, then prohibit every test-initiated connection.
    pair = socket.socketpair()

    def denied(*args: object, **kwargs: object) -> None:
        raise AssertionError("network forbidden in unit tests")

    monkeypatch.setattr(socket.socket, "connect", denied)
    monkeypatch.setattr(socket, "create_connection", denied)
    monkeypatch.setattr(socket, "getaddrinfo", denied)
    monkeypatch.setattr(socket, "socketpair", lambda: pair)
    try:
        yield
    finally:
        for endpoint in pair:
            endpoint.close()


@pytest.fixture
def rig(tmp_path: Path) -> Iterator[Rig]:
    fixture = Rig(tmp_path)
    try:
        yield fixture
    finally:
        fixture.db.close()
