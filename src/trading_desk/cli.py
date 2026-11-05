"""Thin owner dispatch; errors never dump credential-bearing SDK response bodies."""

import argparse
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal, cast

from trading_desk.app import assemble
from trading_desk.broker.alpaca import translate
from trading_desk.broker.discovery import require_configured_id
from trading_desk.broker.errors import describe_error
from trading_desk.config.secrets import credentials
from trading_desk.config.settings import load_settings
from trading_desk.contracts.decisions import Proposal
from trading_desk.runtime.health import status
from trading_desk.runtime.logging import configure
from trading_desk.runtime.paper_check import PROTECTION_TIMEOUT_SECONDS, ProtectionWatch, await_flat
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
                    run(
                        executor,
                        root / "state",
                        args.once,
                        lambda: [translate(u.order) for u in broker.updates.drain()],
                    )
                elif args.command == "reset-kill":
                    executor.reset_kill(now)
                elif args.command == "close":
                    executor.kill("owner flatten", now)
                    for position in broker.positions():
                        executor.reduce(position.symbol, now)
                    if not await_flat(executor):
                        raise ValueError(
                            "flatten pending; run start to supervise until confirmed flat"
                        )
                elif args.command == "paper-check":
                    _, _, problems = executor.refresh(now)
                    if problems:
                        raise ValueError("paper check requires recovery: " + "; ".join(problems))
                    broker.clock()
                    if not broker.sessions(now.date(), now.date() + timedelta(days=7)):
                        raise ValueError("exchange calendar unavailable")
                    broker.quote(args.symbol)
                    broker.recent_news(args.symbol)
                    if args.submit:
                        if not args.news_id or not args.category or not args.confirm_numeric:
                            raise ValueError(
                                "submission requires news ID, category and numeric attestation"
                            )
                        event = broker.diagnostic_event(
                            args.symbol,
                            args.news_id,
                            cast(Literal["earnings", "guidance", "analyst"], args.category),
                        )
                        event = executor.events.admit(event)
                        now = datetime.now(UTC)
                        entry = executor.enter(
                            Proposal(
                                correlation_id=event.event_id,
                                proposal_id="diagnostic-" + event.event_id + "-" + args.symbol,
                                event_id=event.event_id,
                                symbol=args.symbol,
                                expires_at=now + timedelta(minutes=1),
                            ),
                            now,
                        )
                        broker.updates.start()
                        print(f"Submitted {args.symbol} entry; waiting for protection", flush=True)
                        watch = ProtectionWatch(
                            executor, entry.intent_id, lambda m: print(m, flush=True)
                        )
                        run(
                            executor,
                            root / "state",
                            updates=lambda: [translate(u.order) for u in broker.updates.drain()],
                            until=watch,
                            deadline=datetime.now(UTC)
                            + timedelta(seconds=PROTECTION_TIMEOUT_SECONDS),
                        )
                        print(watch.message, flush=True)
                    print("Paper identity, clock/calendar, IEX quote and news REST reads OK")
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
