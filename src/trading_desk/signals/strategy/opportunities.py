"""Journal consumer: each journaled news revision becomes facts and per-symbol opportunities.

Runs on the writer. One revision's facts, opportunities and the consumer checkpoint commit
together, so a crash re-evaluates at most that revision (identical results are no-ops).
Evaluation sees only what was durable when the revision was written (its observation cutoff).
"""

import hashlib
from collections.abc import Callable
from datetime import date, datetime, timedelta

from trading_desk.broker.feeds.news import FEED as NEWS_FEED
from trading_desk.config.settings import Settings
from trading_desk.config.strategy import StrategyPolicy
from trading_desk.contracts.events import session_day
from trading_desk.contracts.execution import Session
from trading_desk.contracts.opportunities import Opportunity
from trading_desk.signals.strategy.eligibility import authority_reasons, multi_day_allowed, timing
from trading_desk.signals.strategy.news_facts import parse
from trading_desk.storage.database import Database
from trading_desk.storage.ingestion.feed_store import FeedStore
from trading_desk.storage.ingestion.ingestion_store import IngestionStore, Observation
from trading_desk.storage.signals.opportunity_store import OpportunityStore

CONSUMER = "strategy"
BATCH = 100

SessionSource = Callable[[date, date], list[Session]]


def opportunity_id(event_id: str, symbol: str, policy_version: str) -> str:
    return (
        "opp-" + hashlib.sha256(f"{event_id}|{symbol}|{policy_version}".encode()).hexdigest()[:32]
    )


class OpportunityBuilder:
    def __init__(
        self,
        db: Database,
        journal: IngestionStore,
        feeds: FeedStore,
        store: OpportunityStore,
        settings: Settings,
        policy: StrategyPolicy,
        sessions: SessionSource,
        on_created: Callable[[Opportunity], None] | None = None,
    ):
        self.db, self.journal, self.feeds, self.store = db, journal, feeds, store
        self.settings, self.policy, self.sessions = settings, policy, sessions
        # Runs inside the opportunity's transaction (the gate handoff commits with it).
        self.on_created = on_created
        self._calendar: dict[date, list[Session]] = {}
        self.created = 0
        self.excluded = 0

    def _sessions_around(self, published: datetime) -> list[Session]:
        day = session_day(published)
        if day not in self._calendar:
            self._calendar[day] = self.sessions(day - timedelta(days=1), day + timedelta(days=7))
        return self._calendar[day]

    def step(self, until_seq: int | None = None) -> int:
        """Evaluate journaled news after this consumer's offset; returns revisions handled."""
        handled = 0
        after = self.journal.offset(CONSUMER)
        for observation in self.journal.read(after, BATCH, kind="news"):
            if until_seq is not None and observation.seq > until_seq:
                break
            with self.db.transaction():
                self._evaluate(observation)
                self.journal.advance(CONSUMER, observation.seq, observation.written_at)
            handled += 1
        return handled

    def _evaluate(self, observation: Observation) -> None:
        envelope = self.journal.news(observation.seq)
        facts = parse(envelope, observation.seq, self.policy.parser_version)
        self.store.put_facts(facts)
        # The story's timing: earliest publication and first receipt among revisions that
        # were durable no later than this one. A later revision never rejuvenates it.
        earlier = [
            self.journal.news(seq)
            for _, _, seq in self.journal.revisions(envelope.provider, envelope.article_id)
            if seq <= observation.seq
        ]
        published = min(e.published_at for e in earlier)
        first_received = min(e.received_at for e in earlier)
        cutoff = observation.written_at
        sessions = self._sessions_around(published)
        timed = timing(
            self.policy, published, first_received, cutoff, sessions, self.settings.fomc_days
        )
        # Only news coverage gaps deny news eligibility; market gaps surface in readiness.
        gaps = [g.feed for g in self.feeds.gaps(NEWS_FEED, open_only=True)]
        calendar_known = self.settings.calendar_verified_through is not None and (
            self.settings.calendar_verified_through >= session_day(cutoff) + timedelta(days=5)
        )
        story = f"{envelope.provider}:{envelope.article_id}"
        for symbol in envelope.symbols:
            reasons = authority_reasons(
                self.policy,
                envelope.provider,
                envelope.feed,
                NEWS_FEED,
                symbol,
                self.settings.universe,
                facts.category,
                facts.abstentions,
                gaps,
            ) + list(timed.reasons)
            eligible = not reasons
            window_day = session_day(timed.eligible_at or published)
            opportunity = Opportunity(
                correlation_id=story,
                run_id=envelope.run_id,
                opportunity_id=opportunity_id(
                    envelope.event_id, symbol, self.policy.policy_version
                ),
                event_id=envelope.event_id,
                observation_seq=observation.seq,
                story_key=story,
                cohort_id=f"{story}:{window_day.isoformat()}",
                symbol=symbol,
                provider=envelope.provider,
                category=facts.category,
                policy_version=self.policy.policy_version,
                config_hash=self.policy.config_hash(),
                published_at=published,
                first_received_at=first_received,
                observation_cutoff=cutoff,
                eligible=eligible,
                research_only=timed.research_only,
                multi_day_allowed=eligible
                and multi_day_allowed(
                    facts.category, symbol, self.settings.earnings_known, calendar_known
                ),
                eligible_at=timed.eligible_at if eligible else None,
                expires_at=timed.expires_at if eligible else None,
                reasons=tuple(reasons),
            )
            if self.store.put(opportunity, cutoff):
                if self.on_created is not None:
                    self.on_created(opportunity)
                if eligible:
                    self.created += 1
                else:
                    self.excluded += 1
