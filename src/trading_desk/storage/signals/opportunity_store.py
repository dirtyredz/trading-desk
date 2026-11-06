"""Facts, opportunities and append-only dispositions. Immutable rows; nests in a transaction.

Re-storing identical content is a no-op (a restarted consumer re-evaluates safely); the same
identity with different content is an integrity error, never an overwrite.
"""

import hashlib
from datetime import datetime

from trading_desk.contracts.opportunities import NewsFacts, Opportunity, OpportunityDisposition
from trading_desk.storage.database import Database
from trading_desk.storage.ingestion.ingestion_store import IntegrityError


def _hash(payload: str) -> str:
    return hashlib.sha256(payload.encode()).hexdigest()


class OpportunityStore:
    def __init__(self, db: Database):
        self.db = db

    def put_facts(self, facts: NewsFacts) -> bool:
        """True when stored now; False when this revision/parser version already was."""
        payload = facts.model_dump_json()
        with self.db.atomic():
            row = self.db.connection.execute(
                "SELECT payload_hash FROM news_facts WHERE event_id=? AND parser_version=?",
                (facts.event_id, facts.parser_version),
            ).fetchone()
            if row:
                if row[0] != _hash(payload):
                    raise IntegrityError(f"facts for {facts.event_id} changed")
                return False
            self.db.connection.execute(
                "INSERT INTO news_facts VALUES (?,?,?,?,?,?)",
                (
                    facts.event_id,
                    facts.parser_version,
                    facts.observation_seq,
                    facts.category,
                    _hash(payload),
                    payload,
                ),
            )
            return True

    def facts(self, event_id: str, parser_version: str) -> NewsFacts | None:
        row = self.db.connection.execute(
            "SELECT payload FROM news_facts WHERE event_id=? AND parser_version=?",
            (event_id, parser_version),
        ).fetchone()
        return NewsFacts.model_validate_json(row[0]) if row else None

    def put(self, opportunity: Opportunity, at: datetime) -> bool:
        """Store once with its `created`/`excluded` disposition; identical repeats are no-ops."""
        payload = opportunity.model_dump_json()
        with self.db.atomic():
            row = self.db.connection.execute(
                "SELECT payload_hash FROM opportunities WHERE opportunity_id=?",
                (opportunity.opportunity_id,),
            ).fetchone()
            if row:
                if row[0] != _hash(payload):
                    raise IntegrityError(f"opportunity {opportunity.opportunity_id} changed")
                return False
            o = opportunity
            self.db.connection.execute(
                "INSERT INTO opportunities VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    o.opportunity_id,
                    o.event_id,
                    o.symbol,
                    o.policy_version,
                    o.story_key,
                    o.cohort_id,
                    o.observation_seq,
                    int(o.eligible),
                    o.eligible_at.isoformat() if o.eligible_at else None,
                    o.expires_at.isoformat() if o.expires_at else None,
                    o.observation_cutoff.isoformat(),
                    o.config_hash,
                    _hash(payload),
                    payload,
                ),
            )
            self.dispose(
                OpportunityDisposition(
                    correlation_id=o.correlation_id,
                    opportunity_id=o.opportunity_id,
                    at=at,
                    disposition="created" if o.eligible else "excluded",
                    reason="; ".join(o.reasons),
                )
            )
            return True

    def get(self, opportunity_id: str) -> Opportunity | None:
        row = self.db.connection.execute(
            "SELECT payload FROM opportunities WHERE opportunity_id=?", (opportunity_id,)
        ).fetchone()
        return Opportunity.model_validate_json(row[0]) if row else None

    def all(self) -> list[Opportunity]:
        return [
            Opportunity.model_validate_json(r[0])
            for r in self.db.connection.execute("SELECT payload FROM opportunities ORDER BY rowid")
        ]

    def active(self, now: datetime) -> list[Opportunity]:
        """Eligible opportunities not yet expired at `now` (subscription candidates)."""
        rows = self.db.connection.execute(
            "SELECT payload FROM opportunities WHERE eligible=1 ORDER BY rowid"
        )
        result = [Opportunity.model_validate_json(r[0]) for r in rows]
        return [o for o in result if o.expires_at is not None and now < o.expires_at]

    def dispose(self, disposition: OpportunityDisposition) -> None:
        self.db.connection.execute(
            "INSERT INTO opportunity_dispositions(opportunity_id,at,disposition,reason) "
            "VALUES (?,?,?,?)",
            (
                disposition.opportunity_id,
                disposition.at.isoformat(),
                disposition.disposition,
                disposition.reason,
            ),
        )

    def dispositions(self, opportunity_id: str | None = None) -> list[OpportunityDisposition]:
        rows = self.db.connection.execute(
            "SELECT opportunity_id,at,disposition,reason FROM opportunity_dispositions "
            "WHERE (? IS NULL OR opportunity_id=?) ORDER BY seq",
            (opportunity_id, opportunity_id),
        )
        return [
            OpportunityDisposition(
                correlation_id=r[0],
                opportunity_id=r[0],
                at=datetime.fromisoformat(r[1]),
                disposition=r[2],
                reason=r[3],
            )
            for r in rows
        ]
