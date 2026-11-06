"""Owner command dispatch: parse, assemble, dispatch, exit codes. Flows live in runtime/."""

import argparse
import json
from datetime import UTC, date, datetime
from pathlib import Path

from trading_desk.broker.discovery import require_configured_id
from trading_desk.broker.errors import describe_error
from trading_desk.config.gates import load_gates
from trading_desk.config.secrets import credentials
from trading_desk.config.settings import load_settings
from trading_desk.config.strategy import load_strategy
from trading_desk.evaluation.replay.fixture import load_fixture
from trading_desk.evaluation.replay.runner import differences, replay
from trading_desk.runtime.assembly import assemble, open_desk
from trading_desk.runtime.health import status
from trading_desk.runtime.logging import configure
from trading_desk.runtime.paper_check import close_all, paper_check
from trading_desk.runtime.record_day import finalize, record_day
from trading_desk.runtime.supervisor import run


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "command",
        choices=[
            "validate",
            "status",
            "start",
            "stop",
            "kill",
            "reset-kill",
            "close",
            "paper-check",
            "record-day",
            "replay",
        ],
    )
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--submit", action="store_true")
    parser.add_argument("--symbol", default="SPY")
    parser.add_argument("--news-id")
    parser.add_argument("--category", choices=["earnings", "guidance", "analyst"])
    parser.add_argument("--confirm-numeric", action="store_true")
    parser.add_argument("--session", type=date.fromisoformat)
    parser.add_argument("--plan", type=Path)
    parser.add_argument("--finalize", type=Path, metavar="CAPTURE_DIR")
    parser.add_argument("--fixture", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    configure()
    root = args.root.resolve()
    try:
        if args.command == "validate":
            load_settings(root)
        elif args.command == "replay":
            # Offline: branches before any credential or live assembly.
            _replay(root, args.fixture, args.output)
        elif args.command == "status":
            print(json.dumps(status(root / "state/desk.sqlite3"), indent=2))
        elif args.command in {"stop", "kill"}:
            (root / "state").mkdir(exist_ok=True)
            (root / "state" / f"{args.command}.request").touch()
            if args.command == "kill":
                # If service is offline, persist through the normal mutex/store path too.
                try:
                    with assemble(root) as (executor, _):
                        executor.kill("owner kill", datetime.now(UTC))
                except RuntimeError:
                    print("Kill queued for active writer")
        else:
            keys = credentials()  # clear missing-key message before configuration/account checks
            if args.command == "paper-check":
                require_configured_id(load_settings(root), keys)
            if args.command == "record-day":
                _record(root, args.session, args.plan, args.finalize, args.once)
                return 0
            with assemble(root) as (executor, broker):
                now = datetime.now(UTC)
                if args.command == "start":
                    broker.updates.start()
                    run(executor, root / "state", args.once, broker.updates.drain)
                elif args.command == "reset-kill":
                    executor.reset_kill(now)
                elif args.command == "close":
                    close_all(executor, broker)
                elif args.command == "paper-check":
                    paper_check(
                        executor,
                        broker,
                        root / "state",
                        args.symbol,
                        args.submit,
                        args.news_id,
                        args.category,
                        args.confirm_numeric,
                    )
        return 0
    except (ValueError, RuntimeError) as exc:
        # Domain errors have controlled messages. SDK/network exceptions use type only.
        print(f"FAILED: {exc}")
        return 1
    except Exception as exc:
        print(f"FAILED: broker/storage operation ({describe_error(exc)}); entries remain blocked")
        return 2


def _replay(root: Path, fixture_dir: Path | None, output: Path | None) -> None:
    if fixture_dir is None:
        raise ValueError("replay needs --fixture DIR")
    fixture = load_fixture(fixture_dir.resolve())
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    scratch = (
        output or root / "state/replays" / f"{fixture.manifest.capture_id}-{stamp}"
    ).resolve()
    if (root / "state/desk.sqlite3").resolve().parent == scratch:
        raise ValueError("replay output must not be the live state directory")
    metadata = dict(fixture.initial_state["metadata"]["rows"])
    settings = load_settings(root).model_copy(
        update={"expected_account_id": metadata.get("account_id", "replay")}
    )
    result = replay(fixture, scratch, settings, load_strategy(root), load_gates(root))
    (scratch / "replay-output.json").write_text(
        json.dumps(result, indent=1, sort_keys=True) + "\n", encoding="utf-8"
    )
    if result["broker"]["unconsumed"]:
        raise ValueError(
            "replay diverged: recorded broker calls were never made: "
            + "; ".join(result["broker"]["unconsumed"][:5])
        )
    if fixture.expected is not None:
        found = differences(fixture.expected, result)
        if found:
            raise ValueError("replay differs from expected.json: " + ", ".join(found))
    print(f"Replayed {fixture.manifest.capture_id} into {scratch}")


def _record(
    root: Path, session: date | None, plan: Path | None, capture: Path | None, once: bool
) -> None:
    if capture is None and (session is None or plan is None):
        raise ValueError("record-day needs --session and --plan, or --finalize CAPTURE_DIR")
    with open_desk(root) as desk:
        if capture is not None:
            manifest = finalize(desk, capture.resolve())
            print(f"Capture {manifest.capture_id}: {manifest.status}; coverage {manifest.coverage}")
        else:
            assert session is not None and plan is not None
            recorded = record_day(desk, session, plan.resolve(), once)
            print(f"Capture {recorded.capture_id} recording to {recorded.directory}")


if __name__ == "__main__":
    raise SystemExit(main())
