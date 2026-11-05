"""Owner command dispatch: parse, assemble, dispatch, exit codes. Flows live in runtime/."""

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path

from trading_desk.broker.discovery import require_configured_id
from trading_desk.broker.errors import describe_error
from trading_desk.config.secrets import credentials
from trading_desk.config.settings import load_settings
from trading_desk.runtime.assembly import assemble
from trading_desk.runtime.health import status
from trading_desk.runtime.logging import configure
from trading_desk.runtime.paper_check import close_all, paper_check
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
        ],
    )
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--submit", action="store_true")
    parser.add_argument("--symbol", default="SPY")
    parser.add_argument("--news-id")
    parser.add_argument("--category", choices=["earnings", "guidance", "analyst"])
    parser.add_argument("--confirm-numeric", action="store_true")
    args = parser.parse_args()
    configure()
    root = args.root.resolve()
    try:
        if args.command == "validate":
            load_settings(root)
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


if __name__ == "__main__":
    raise SystemExit(main())
