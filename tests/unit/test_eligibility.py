"""Opportunity eligibility: authority, exact timing boundaries and revision non-rejuvenation."""

from datetime import date, datetime, time, timedelta
from pathlib import Path

import pytest

from tests.unit.ingestion_fakes import article
from trading_desk.config.settings import Settings
from trading_desk.config.strategy import StrategyPolicy
from trading_desk.contracts.events import NEW_YORK
from trading_desk.contracts.execution import Session
from trading_desk.contracts.opportunities import Opportunity
from trading_desk.signals.strategy.eligibility import timing
from trading_desk.signals.strategy.opportunities import OpportunityBuilder
from trading_desk.storage.database import Database
from trading_desk.storage.ingestion.blob_store import BlobStore
from trading_desk.storage.ingestion.feed_store import FeedStore
from trading_desk.storage.ingestion.ingestion_store import IngestionStore
from trading_desk.storage.signals.opportunity_store import OpportunityStore

POLICY = StrategyPolicy()
HEADLINE = "AAA Q3 EPS $1.10 Beats $1.00 Estimate"
HOLIDAY = date(2026, 11, 26)  # Thanksgiving: no session
HALF_DAY = date(2026, 11, 27)  # closes 13:00


def ny(day: date, hour: int, minute: int = 0, second: int = 0, micro: int = 0) -> datetime:
    return datetime.combine(day, time(hour, minute, second, micro), NEW_YORK)


def calendar(start: date = date(2026, 10, 26), days: int = 40) -> list[Session]:
    result = []
    for n in range(days):
        day = start + timedelta(days=n)
        if day.weekday() >= 5 or day == HOLIDAY:
            continue
        closes = ny(day, 13) if day == HALF_DAY else ny(day, 16)
        result.append(
            Session(correlation_id=str(day), day=day, opens=ny(day, 9, 30), closes=closes)
        )
    return result


MON = date(2026, 11, 2)  # first Monday after the DST change


Window = tuple[datetime | None, datetime | None, bool, tuple[str, ...]]


def window(published: datetime, received: datetime, fomc: tuple[date, ...] = ()) -> Window:
    result = timing(POLICY, published, received, received, calendar(), fomc)
    return result.eligible_at, result.expires_at, result.research_only, result.reasons


def test_regular_session_window() -> None:
    published = ny(MON, 10)
    assert window(published, published + timedelta(seconds=30)) == (
        ny(MON, 10, 15),
        ny(MON, 10, 30),
        False,
        (),
    )


@pytest.mark.parametrize(
    "late,research", [(timedelta(minutes=5), False), (timedelta(minutes=5, microseconds=1), True)]
)
def test_late_first_receipt_is_research_only(late: timedelta, research: bool) -> None:
    result = window(ny(MON, 10), ny(MON, 10) + late)
    assert result[2] is research and (result[0] is None) is research


@pytest.mark.parametrize(
    "received,eligible",
    [(ny(MON, 9, 35), True), (ny(MON, 9, 35, 0, 1), False)],
)
def test_premarket_receipt_cutoff(received: datetime, eligible: bool) -> None:
    result = window(ny(MON, 8), received)
    if eligible:
        assert result[:2] == (ny(MON, 9, 45), ny(MON, 10))
    else:
        assert result[2] and "pre-market story received after the receipt cutoff" in result[3]


@pytest.mark.parametrize(
    "published,eligible",
    [
        (ny(MON - timedelta(days=1), 15, 30), True),  # exactly 18 h before the open
        (ny(MON - timedelta(days=1), 15, 29, 59), False),
        (ny(MON - timedelta(days=3), 17), False),  # Friday evening: the weekend is too long
    ],
)
def test_overnight_window_across_weekend_and_dst(published: datetime, eligible: bool) -> None:
    result = window(published, published + timedelta(seconds=1))
    assert (result[0] == ny(MON, 9, 45)) is eligible


def test_previous_close_publication_is_overnight() -> None:
    tuesday = MON + timedelta(days=1)
    result = window(ny(MON, 16), ny(MON, 16, 0, 1))
    assert result[:2] == (ny(tuesday, 9, 45), ny(tuesday, 10))


def test_holiday_is_skipped() -> None:
    result = window(ny(date(2026, 11, 25), 20), ny(date(2026, 11, 25), 20, 0, 1))
    assert result[0] is None and "published more than 18 h before the open" in result[3]


@pytest.mark.parametrize("second,eligible", [(59, True), (60, False)])
def test_half_day_entry_cutoff(second: int, eligible: bool) -> None:
    published = ny(HALF_DAY, 11, 59) + timedelta(seconds=second)
    result = window(published, published)
    assert (result[0] is not None) is eligible


@pytest.mark.parametrize("minute,eligible", [(29, True), (30, False)])
def test_fomc_block(minute: int, eligible: bool) -> None:
    published = ny(MON, 13, minute)
    result = window(published, published, (MON,))
    assert (result[0] is not None) is eligible


def test_invalid_and_future_timestamps_deny() -> None:
    published = ny(MON, 10)
    assert window(published, published - timedelta(seconds=3))[3] == (
        "publication after first receipt",
    )
    late = timing(POLICY, published, published, published - timedelta(seconds=3), calendar())
    assert late.reasons == ("timestamp after the observation cutoff",)


def test_expiry_is_exclusive(tmp_path: Path) -> None:
    rig = Builder(tmp_path)
    published = ny(MON, 10)
    (opportunity,) = rig.add("1", published, published + timedelta(seconds=5))
    assert opportunity.eligible and opportunity.expires_at == ny(MON, 10, 30)
    assert opportunity.open_at(ny(MON, 10, 15))
    assert not opportunity.open_at(ny(MON, 10, 30))
    assert not opportunity.open_at(ny(MON, 10, 14, 59, 999999))


class Builder:
    def __init__(self, root: Path, provider: str = "benzinga"):
        self.db = Database(root / "t.sqlite3")
        self.journal = IngestionStore(self.db, BlobStore(root / "blobs"))
        self.feeds = FeedStore(self.db)
        self.store = OpportunityStore(self.db)
        self.provider = provider
        self.builder = OpportunityBuilder(
            self.db,
            self.journal,
            self.feeds,
            self.store,
            Settings(expected_account_id="paper-id", universe=("AAA", "BBB")),
            POLICY,
            lambda start, end: [s for s in calendar() if start <= s.day <= end],
        )

    def add(
        self,
        article_id: str,
        published: datetime,
        received: datetime,
        updated: datetime | None = None,
        headline: str = HEADLINE,
        symbol: str = "AAA",
    ) -> list[Opportunity]:
        envelope, raw = article(
            article_id,
            headline=headline,
            updated=updated or published,
            published=published,
            received=received,
        )
        envelope = envelope.model_copy(update={"provider": self.provider, "symbols": (symbol,)})
        seq = self.journal.append_news(envelope, raw, received).seq
        self.builder.step()
        return [o for o in self.store.all() if o.observation_seq == seq]


def test_revision_never_rejuvenates(tmp_path: Path) -> None:
    rig = Builder(tmp_path)
    published = ny(MON, 10)
    (first,) = rig.add("1", published, published + timedelta(seconds=5))
    (revised,) = rig.add(
        "1", published, ny(MON, 10, 20, 5), updated=ny(MON, 10, 20), headline=HEADLINE + " (upd)"
    )
    assert revised.opportunity_id != first.opportunity_id
    assert revised.eligible_at == first.eligible_at
    assert revised.expires_at == first.expires_at == ny(MON, 10, 30)
    assert revised.first_received_at == published + timedelta(seconds=5)


def test_late_story_cannot_be_refreshed_by_a_revision(tmp_path: Path) -> None:
    rig = Builder(tmp_path)
    published = ny(MON, 10)
    (late,) = rig.add("1", published, published + timedelta(minutes=6))
    (revised,) = rig.add(
        "1", published, ny(MON, 10, 30, 1), updated=ny(MON, 10, 30), headline=HEADLINE + "!"
    )
    assert not late.eligible and not revised.eligible
    assert revised.research_only


def test_unapproved_source_cannot_create_eligibility(tmp_path: Path) -> None:
    rig = Builder(tmp_path, provider="wire-x")
    (opportunity,) = rig.add("1", ny(MON, 10), ny(MON, 10, 0, 5))
    assert not opportunity.eligible
    assert "unapproved source wire-x" in opportunity.reasons


def test_outside_universe_and_abstention_are_retained(tmp_path: Path) -> None:
    rig = Builder(tmp_path)
    (outside,) = rig.add("1", ny(MON, 10), ny(MON, 10, 0, 5), symbol="ZZZ")
    (vague,) = rig.add("2", ny(MON, 10), ny(MON, 10, 0, 5), headline="AAA soars")
    assert "outside universe" in outside.reasons
    assert any("no numeric facts" in r for r in vague.reasons)
    kinds = [d.disposition for d in rig.store.dispositions()]
    assert kinds == ["excluded", "excluded"]


def test_open_news_gap_denies(tmp_path: Path) -> None:
    rig = Builder(tmp_path)
    rig.feeds.open_gap("alpaca-news", 1, "disconnect", ny(MON, 9))
    (opportunity,) = rig.add("1", ny(MON, 10), ny(MON, 10, 0, 5))
    assert "unresolved ingestion gap: alpaca-news" in opportunity.reasons


def test_restart_reevaluation_is_idempotent(tmp_path: Path) -> None:
    rig = Builder(tmp_path)
    rig.add("1", ny(MON, 10), ny(MON, 10, 0, 5))
    # Offsets are durable: a second builder resumes past the evaluated revision.
    again = OpportunityBuilder(
        rig.db,
        rig.journal,
        rig.feeds,
        rig.store,
        rig.builder.settings,
        POLICY,
        rig.builder.sessions,
    )
    assert again.step() == 0
    assert len(rig.store.all()) == 1
