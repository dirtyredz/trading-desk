"""Execution revalidation: entries are judged from stored evidence, never the proposal."""

from datetime import datetime, timedelta

import pytest
from pydantic import ValidationError

from tests.unit.fakes import NOW, FakeBroker, Rig
from tests.unit.ingestion_fakes import article, quote
from trading_desk.config.strategy import StrategyPolicy
from trading_desk.contracts.decisions import Proposal, Quote
from trading_desk.contracts.market_data import executable_quote
from trading_desk.contracts.opportunities import Opportunity
from trading_desk.execution.admission import admit
from trading_desk.signals.strategy.opportunities import OpportunityBuilder
from trading_desk.storage.ingestion.blob_store import BlobStore
from trading_desk.storage.ingestion.feed_store import FeedStore
from trading_desk.storage.ingestion.ingestion_store import IngestionStore

HEADLINE = "AAA Q3 EPS $1.10 Beats $1.00 Estimate"


def journal_story(
    rig: Rig, published: datetime, received: datetime, article_id: str = "1"
) -> Opportunity:
    journal = IngestionStore(rig.db, BlobStore(rig.root / "blobs"))
    envelope, raw = article(
        article_id, headline=HEADLINE, updated=published, published=published, received=received
    )
    seq = journal.append_news(envelope, raw, received).seq
    OpportunityBuilder(
        rig.db,
        journal,
        FeedStore(rig.db),
        rig.opportunities,
        rig.settings,
        StrategyPolicy(),
        rig.broker.sessions,
    ).step()
    return next(o for o in rig.opportunities.all() if o.observation_seq == seq)


def proposal(opportunity: Opportunity, symbol: str = "AAA", name: str = "p1") -> Proposal:
    return Proposal(
        correlation_id=name,
        proposal_id=name,
        event_id=opportunity.opportunity_id,
        symbol=symbol,
        expires_at=NOW + timedelta(days=1),  # a generous proposal expiry approves nothing
    )


def at(rig: Rig, now: datetime) -> datetime:
    rig.broker.now = rig.broker.quote_at = now
    return now


def test_eligible_opportunity_enters_with_bounded_lease(rig: Rig) -> None:
    opportunity = journal_story(rig, NOW - timedelta(minutes=15), NOW - timedelta(minutes=15))
    assert opportunity.eligible and opportunity.expires_at == NOW + timedelta(minutes=15)
    now = at(rig, opportunity.expires_at - timedelta(seconds=1))
    intent = rig.executor.enter(proposal(opportunity), now)
    assert intent.state == "new"
    assert intent.submit_before == opportunity.expires_at  # earlier than quote + 3 s


@pytest.mark.parametrize(
    "offset,reason",
    [
        (timedelta(minutes=15), "opportunity expired"),  # expiry is exclusive
        (timedelta(minutes=-1), "before the opportunity's eligible time"),
    ],
)
def test_window_is_rechecked_at_entry(rig: Rig, offset: timedelta, reason: str) -> None:
    opportunity = journal_story(rig, NOW - timedelta(minutes=15), NOW - timedelta(minutes=15))
    now = at(rig, NOW + offset)
    with pytest.raises(ValueError, match=reason):
        rig.executor.enter(proposal(opportunity), now)
    assert not rig.broker.submitted


def test_symbol_mismatch_is_denied(rig: Rig) -> None:
    opportunity = journal_story(rig, NOW - timedelta(minutes=15), NOW - timedelta(minutes=15))
    with pytest.raises(ValueError, match="does not match the opportunity"):
        rig.executor.enter(proposal(opportunity, "BBB"), NOW)


def test_late_story_cannot_enter(rig: Rig) -> None:
    published = NOW - timedelta(minutes=20)
    opportunity = journal_story(rig, published, published + timedelta(minutes=6))
    with pytest.raises(ValueError, match="ineligible opportunity: first receipt 360s"):
        rig.executor.enter(proposal(opportunity), NOW)


def test_unknown_evidence_is_denied(rig: Rig) -> None:
    forged = rig.proposal().model_copy(update={"event_id": "opp-forged"})
    with pytest.raises(ValueError, match="eligible primary numeric news required"):
        rig.executor.enter(forged, NOW)


class SlowBroker(FakeBroker):
    """Calendar and quote reads take 11 s between the account snapshot and the POST."""

    def quote(self, symbol: str) -> Quote:
        self.now += timedelta(seconds=11)
        self.quote_at = self.now
        return super().quote(symbol)


def test_stale_account_after_slow_reads(rig: Rig) -> None:
    slow = SlowBroker()
    rig.broker = slow
    rig.restart()
    with pytest.raises(ValueError, match="stale account snapshot: age 11.00s exceeds 10s"):
        rig.executor.enter(rig.proposal(), NOW)
    assert not slow.submitted


def test_diagnostic_event_rules_are_unchanged(rig: Rig) -> None:
    event = rig.events.get("e")
    assert event is not None
    p = rig.proposal()
    early = NOW - timedelta(microseconds=1)
    assert admit(p, None, event, early).reasons == ("ineligible event",)
    assert admit(p, None, event, NOW).provenance == "diagnostic"
    assert admit(p, None, None, NOW).reasons == ("eligible primary numeric news required",)


def test_sip_never_becomes_an_executable_quote() -> None:
    with pytest.raises(ValidationError):
        Quote.model_validate(
            {"correlation_id": "q", "symbol": "AAA", "at": NOW, "bid": 1, "ask": 1, "feed": "sip"}
        )
    delayed = quote("AAA", NOW - timedelta(minutes=20), feed="sip", acquired=NOW)
    with pytest.raises(ValueError, match="only live IEX quotes"):
        executable_quote(delayed)
