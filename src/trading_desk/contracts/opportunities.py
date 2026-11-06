"""Numeric news facts, opportunities and their dispositions. Immutable once stored.

Facts are keyed by provider revision and parser version; an opportunity by revision, symbol
and policy version. Eligibility is decided once, from what was observable at the cutoff;
current entry readiness (quotes, account, kill, ingestion) is rechecked by the executor.
"""

from datetime import datetime
from decimal import Decimal
from typing import Literal, Self

from pydantic import AwareDatetime, Field, model_validator

from trading_desk.contracts.events import Record, RunRecord

FactKind = Literal["earnings", "guidance", "analyst"]


class NumericFact(Record):
    """One comparable pair: an actual/new value against its expected/old comparator.

    Ranges keep both ends (`value_high`/`comparator_high`). `start`/`end` are character
    offsets of the matched text inside `field` of the envelope.
    """

    kind: FactKind
    metric: str = Field(min_length=1)
    period: str = Field(min_length=1)
    unit: str  # "USD", "USD_M", "USD_B" ...; both sides always share it
    value: Decimal
    value_high: Decimal | None = None
    comparator: Decimal
    comparator_high: Decimal | None = None
    field: Literal["headline", "summary"]
    start: int = Field(ge=0)
    end: int = Field(gt=0)
    context: str = ""  # e.g. the analyst rating text; never parsed for numbers


class NewsFacts(RunRecord):
    event_id: str = Field(min_length=1)  # the journaled revision
    observation_seq: int = Field(gt=0)
    parser_version: str = Field(min_length=1)
    category: FactKind | None
    facts: tuple[NumericFact, ...]
    abstentions: tuple[str, ...]  # why no (or no further) facts were taken

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if self.facts and self.abstentions:
            raise ValueError("facts are all-or-nothing: an abstention discards the revision")
        if bool(self.facts) != (self.category is not None):
            raise ValueError("a category exists exactly when facts do")
        return self


class Opportunity(RunRecord):
    """One revision x symbol under one policy version. Revisions never rejuvenate timing:
    `published_at` and `first_received_at` are the story's, not the revision's."""

    opportunity_id: str = Field(min_length=1)
    event_id: str = Field(min_length=1)
    observation_seq: int = Field(gt=0)
    story_key: str = Field(min_length=1)  # provider:article (all revisions of one story)
    cohort_id: str = Field(min_length=1)  # story x session: groups competing opportunities
    symbol: str = Field(min_length=1)
    provider: str
    category: FactKind | None
    policy_version: str = Field(min_length=1)
    config_hash: str = Field(min_length=1)
    published_at: AwareDatetime
    first_received_at: AwareDatetime
    observation_cutoff: AwareDatetime  # evaluation used nothing written after this
    eligible: bool
    research_only: bool = False
    multi_day_allowed: bool = False
    eligible_at: AwareDatetime | None = None
    expires_at: AwareDatetime | None = None  # exclusive
    reasons: tuple[str, ...] = ()

    @model_validator(mode="after")
    def _window(self) -> Self:
        if self.eligible:
            if self.reasons or self.eligible_at is None or self.expires_at is None:
                raise ValueError("an eligible opportunity has a window and no reasons")
            if self.expires_at <= self.eligible_at:
                raise ValueError("expiry must follow the eligible time")
        elif not self.reasons:
            raise ValueError("an ineligible opportunity names its reasons")
        return self

    def open_at(self, now: datetime) -> bool:
        if not self.eligible or self.eligible_at is None or self.expires_at is None:
            return False
        return self.eligible_at <= now < self.expires_at


Disposition = Literal["created", "excluded", "proposed", "entered", "expired", "denied"]


class OpportunityDisposition(Record):
    opportunity_id: str
    at: AwareDatetime
    disposition: Disposition
    reason: str = ""
