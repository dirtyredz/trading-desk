from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest

from tests.unit.fakes import NOW, FakeBroker, Rig
from trading_desk.execution.service import Executor
from trading_desk.runtime import cli


def test_read_connectivity_never_submits_recovery(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    intent = rig.executor.enter(rig.proposal(), NOW)
    rig.broker.fill(intent, intent.qty)  # missing legs would cause tick() to flatten

    @contextmanager
    def assembled(root: Path) -> Iterator[tuple[Executor, FakeBroker]]:
        yield rig.executor, rig.broker

    monkeypatch.setattr(cli, "assemble", assembled)
    monkeypatch.setattr(cli, "credentials", lambda: None)
    monkeypatch.setattr(cli, "load_settings", lambda root: rig.settings)
    monkeypatch.setattr("sys.argv", ["desk", "paper-check", "--root", str(rig.root)])
    assert cli.main() == 1
    assert len(rig.broker.submitted) == 1
    assert not rig.broker.canceled


def test_offline_kill_request_survives_missing_credentials(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("ALPACA_API_KEY", raising=False)
    monkeypatch.delenv("ALPACA_SECRET_KEY", raising=False)
    monkeypatch.setattr("sys.argv", ["desk", "kill", "--root", str(rig.root)])
    assert cli.main() == 1
    assert (rig.root / "state/kill.request").exists()


def test_kill_latches_even_when_cancel_transport_fails(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    rig.executor.enter(rig.proposal(), NOW)

    def fail(order_id: str) -> None:
        raise TimeoutError("cancel timeout")

    monkeypatch.setattr(rig.broker, "cancel", fail)
    with pytest.raises(TimeoutError):
        rig.executor.kill("owner", NOW)
    rig.restart()
    assert rig.store.get("kill") == "owner"


def test_empty_id_discovery_prints_uuid_and_fails(
    rig: Rig, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from pydantic import SecretStr

    from trading_desk.broker import discovery
    from trading_desk.config.secrets import Credentials
    from trading_desk.config.settings import Settings

    keys = Credentials(key=SecretStr("sekrit-key"), secret=SecretStr("sekrit-secret"))
    monkeypatch.setattr(cli, "credentials", lambda: keys)
    monkeypatch.setattr(cli, "load_settings", lambda root: Settings())
    monkeypatch.setattr(discovery, "discover_account", lambda s, c: ("uuid-123", "PA3W0001"))

    def forbidden(root: Path) -> None:
        raise AssertionError("must not assemble with an empty ID")

    monkeypatch.setattr(cli, "assemble", forbidden)
    monkeypatch.setattr("sys.argv", ["desk", "paper-check", "--root", str(rig.root)])
    assert cli.main() == 1
    out = capsys.readouterr().out
    assert 'expected_account_id = "uuid-123"' in out
    assert "PA3W0001" in out
    assert "sekrit" not in out


def test_record_day_needs_a_session_and_plan(
    rig: Rig, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def refuse(root: Path) -> None:
        raise AssertionError("must not open the desk")

    monkeypatch.setattr(cli, "credentials", lambda: None)
    monkeypatch.setattr(cli, "open_desk", refuse)
    monkeypatch.setattr("sys.argv", ["desk", "record-day", "--root", str(rig.root)])
    assert cli.main() == 1
    assert "record-day needs --session and --plan" in capsys.readouterr().out
