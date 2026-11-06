"""Virtual UTC time for replay: the recorded supervision cycles, in order, never backwards.

`next` is the supervisor's clock (one read per cycle). A recorded kill request becomes the
same request file just before its cycle. `done` ends a segment once its cycles are used.
"""

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from trading_desk.contracts.recording import CYCLE, KILL_REQUEST, BrokerCall


@dataclass(frozen=True)
class Cycle:
    at: datetime
    kill_request: bool


def segments(calls: list[BrokerCall]) -> list[list[Cycle]]:
    """Cycles grouped by process lifetime: a `restart` marker begins a new segment."""
    result: list[list[Cycle]] = [[]]
    kill = False
    for call in calls:
        if call.outcome != "marker":
            continue
        if call.operation == "restart":
            result.append([])
        elif call.operation == KILL_REQUEST:
            kill = True
        elif call.operation == CYCLE:
            result[-1].append(Cycle(call.invoked_at, kill))
            kill = False
    return [s for s in result if s]


class VirtualClock:
    def __init__(self, cycles: list[Cycle], state: Path, until: datetime | None = None):
        self.cycles = [c for c in cycles if until is None or c.at < until]
        self.state = state
        self.index = -1

    @property
    def current(self) -> datetime:
        if self.index < 0:
            raise RuntimeError("virtual time has not started")
        return self.cycles[self.index].at

    def next(self) -> datetime:
        self.index += 1
        if self.index >= len(self.cycles):
            raise RuntimeError("replay asked for a cycle beyond the recording")
        cycle = self.cycles[self.index]
        if self.index > 0 and cycle.at < self.cycles[self.index - 1].at:
            raise RuntimeError("recorded cycles go backwards")
        if cycle.kill_request:
            (self.state / "kill.request").touch()
        return cycle.at

    def now(self) -> datetime:
        return self.current

    def following(self) -> datetime | None:
        """Start of the next cycle in this segment; inputs written before it belong here."""
        nxt = self.index + 1
        return self.cycles[nxt].at if nxt < len(self.cycles) else None

    def done(self) -> bool:
        return self.index >= len(self.cycles) - 1
