"""Offline replay: synthetic-day golden, determinism, restart equivalence, no look-ahead."""

import json
import shutil
from pathlib import Path
from typing import Any

import pytest

from tests.unit.synthetic_day import CAPTURE, ny, record, settings
from trading_desk.config.gates import GatePolicy
from trading_desk.config.strategy import StrategyPolicy
from trading_desk.contracts.recording import BrokerCall
from trading_desk.evaluation.replay.fixture import FixtureError, load_fixture
from trading_desk.evaluation.replay.recorded_broker import RecordedBroker, ReplayMismatch
from trading_desk.evaluation.replay.runner import ReplayError, differences, replay
from trading_desk.runtime import cli

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures/scenarios" / CAPTURE


def run_replay(fixture_dir: Path, scratch: Path, **options: Any) -> dict[str, Any]:
    overlays = options.pop("overlays", True)
    return replay(
        load_fixture(fixture_dir, overlays),
        scratch,
        settings(),
        StrategyPolicy(),
        GatePolicy(),
        **options,
    )


def rows(result: dict[str, Any], table: str) -> list[dict[str, Any]]:
    part = result["state"][table]
    return [dict(zip(part["columns"], row, strict=True)) for row in part["rows"]]


def test_synthetic_day_matches_its_golden(tmp_path: Path) -> None:
    fixture = load_fixture(FIXTURE)
    assert fixture.manifest.designation == "synthetic" and fixture.overlays == ("stale-quote",)
    result = run_replay(FIXTURE, tmp_path / "a")
    assert fixture.expected is not None
    assert differences(fixture.expected, json.loads(json.dumps(result))) == []
    assert result["broker"]["unconsumed"] == []
    # The day covers what the plan asks for: duplicate/revised news, a reconnect gap, a late
    # story at the five-minute boundary, partial-fill protection and the session close.
    opportunities = rows(result, "opportunities")
    assert [o["symbol"] for o in opportunities] == ["MSFT", "MSFT", "NVDA", "MSFT", "GOOGL"]
    assert [o["eligible"] for o in opportunities] == [1, 1, 1, 0, 1]
    intents = [json.loads(i["payload"]) for i in rows(result, "intents")]
    assert [(i["kind"], i["state"]) for i in intents] == [
        ("entry", "canceled"),
        ("protect", "canceled"),
        ("exit", "filled"),
    ]
    assert rows(result, "feed_gaps")[0]["recovery"].startswith("generation 3")
    assert result["latency"]["quote_age_by_feed"]["iex"]["max"] == 15.2  # the labelled overlay


def test_repeated_replay_is_deterministic(tmp_path: Path) -> None:
    first = run_replay(FIXTURE, tmp_path / "a")
    second = run_replay(FIXTURE, tmp_path / "b")
    assert json.dumps(first, sort_keys=True) == json.dumps(second, sort_keys=True)


def test_replay_reproduces_the_live_run_across_a_restart(tmp_path: Path) -> None:
    captured, live = record(tmp_path / "live")
    calls = load_fixture(captured).calls
    assert [c.operation for c in calls].count("restart") == 1
    result = run_replay(captured, tmp_path / "replay", overlays=False)
    assert json.loads(json.dumps(result["state"])) == json.loads(json.dumps(live))


def test_no_observation_is_visible_before_it_was_written(tmp_path: Path) -> None:
    result = run_replay(FIXTURE, tmp_path / "cut", until=ny(10, 6))
    opportunities = rows(result, "opportunities")
    assert {o["symbol"] for o in opportunities} == {"MSFT"}  # NVDA arrived at 10:07
    assert all(o["observation_cutoff"] < ny(10, 6).isoformat() for o in opportunities)
    assert rows(result, "feed_gaps") == []  # the 10:06:05.5 gap is in the future


def copy(tmp_path: Path) -> Path:
    target = tmp_path / "fixture"
    shutil.copytree(FIXTURE, target)
    return target


def test_corrupt_or_missing_artifacts_fail_clearly(tmp_path: Path) -> None:
    broken = copy(tmp_path)
    payload = next((broken / "payloads").iterdir())
    payload.unlink()
    with pytest.raises(FixtureError, match=f"payloads/{payload.name} missing"):
        load_fixture(broken)
    shutil.rmtree(broken)
    broken = copy(tmp_path)
    with (broken / "events.jsonl").open("a", encoding="utf-8") as stream:
        stream.write("{}\n")
    with pytest.raises(FixtureError, match="events.jsonl does not match its hash"):
        load_fixture(broken)
    shutil.rmtree(broken)
    broken = copy(tmp_path)
    manifest = json.loads((broken / "manifest.json").read_text())
    manifest["schema_versions"].append(999)
    (broken / "manifest.json").write_text(json.dumps(manifest))
    with pytest.raises(FixtureError, match="newer than this code"):
        load_fixture(broken)


def test_overlay_cannot_leak_into_an_earlier_cycle(tmp_path: Path) -> None:
    leaky = copy(tmp_path)
    path = leaky / "overlays" / "stale-quote.jsonl"
    row = json.loads(path.read_text())
    row["written_at"] = ny(10, 40).isoformat()  # no cycle until 10:55: seen at 10:16 otherwise
    path.write_text(json.dumps(row) + "\n")
    with pytest.raises(ReplayError, match="would be visible at"):
        run_replay(leaky, tmp_path / "scratch")


def test_unrecorded_broker_call_fails() -> None:
    broker = RecordedBroker(
        [
            BrokerCall(
                seq=1,
                operation="quote",
                arguments='{"symbol":"AAPL"}',
                invoked_at=ny(10),
                completed_at=ny(10),
                outcome="error",
                result='{"detail":"APIError: HTTP 429","status":429,"type":"APIError"}',
            )
        ]
    )
    with pytest.raises(ReplayMismatch, match="no recorded response for quote"):
        broker.quote("MSFT")
    with pytest.raises(Exception) as raised:
        broker.quote("AAPL")
    assert getattr(raised.value, "status_code", None) == 429
    assert broker.remaining() == []


def test_cli_replays_without_credentials_into_isolated_outputs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def forbidden() -> None:
        raise AssertionError("replay must not load credentials")

    monkeypatch.setattr(cli, "credentials", forbidden)
    monkeypatch.delenv("ALPACA_API_KEY", raising=False)
    root = Path(__file__).resolve().parents[2]
    outputs = []
    for name in ("a", "b"):
        out = tmp_path / name
        argv = [
            "desk",
            "replay",
            "--root",
            str(root),
            "--fixture",
            str(FIXTURE),
            "--output",
            str(out),
        ]
        monkeypatch.setattr("sys.argv", argv)
        assert cli.main() == 0, capsys.readouterr().out
        outputs.append((out / "replay-output.json").read_text(encoding="utf-8"))
    assert outputs[0] == outputs[1]
    monkeypatch.setattr("sys.argv", argv)  # the same, now non-empty, output directory
    assert cli.main() == 1
    assert "must be new or empty" in capsys.readouterr().out
