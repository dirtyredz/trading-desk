from datetime import timedelta
from pathlib import Path

import pytest
from pydantic import ValidationError

from tests.unit.fakes import NOW, Rig
from tests.unit.ingestion_fakes import article, quote
from trading_desk.contracts.content import IntegrityError
from trading_desk.contracts.events import Event
from trading_desk.contracts.ingestion import EventEnvelope, FeedState
from trading_desk.storage.ingestion.blob_store import BlobError, BlobStore
from trading_desk.storage.ingestion.feed_store import FeedStore
from trading_desk.storage.ingestion.ingestion_store import IngestionStore


@pytest.fixture
def journal(rig: Rig) -> IngestionStore:
    return IngestionStore(rig.db, BlobStore(rig.root / "blobs"))


def test_revisions_append_once_and_keep_first_receipt(rig: Rig, journal: IngestionStore) -> None:
    first, raw = article(received=NOW + timedelta(seconds=2), transport="stream")
    assert journal.append_news(first, raw, NOW + timedelta(seconds=3)).new
    late = first.model_copy(update={"received_at": NOW + timedelta(minutes=4), "transport": "rest"})
    again = journal.append_news(late, raw, NOW + timedelta(minutes=4))
    assert not again.new
    revised, raw2 = article(
        headline="AAA beats: EPS 1.12 vs 1.00", updated=NOW + timedelta(hours=1)
    )
    assert journal.append_news(revised, raw2, NOW + timedelta(hours=1)).new
    rig.restart()
    journal = IngestionStore(rig.db, BlobStore(rig.root / "blobs"))
    history = journal.revisions("benzinga", "100")
    assert [(r[0], r[1]) for r in history] == [
        (first.revision, NOW + timedelta(seconds=2)),
        (revised.revision, revised.received_at),
    ]
    assert journal.news(history[0][2]) == first  # the original receipt, not the REST refetch
    assert [o.seq for o in journal.read()] == [history[0][2], history[1][2]]


def test_same_revision_with_different_content_is_an_integrity_error(
    journal: IngestionStore,
) -> None:
    first, raw = article()
    journal.append_news(first, raw, NOW)
    forged, forged_raw = article(headline="AAA misses badly")
    with pytest.raises(IntegrityError, match="different content"):
        journal.append_news(forged, forged_raw, NOW)
    assert len(journal.read()) == 1


def test_raw_payload_must_match_and_missing_blobs_are_rejected(
    rig: Rig, journal: IngestionStore
) -> None:
    envelope, raw = article()
    with pytest.raises(IntegrityError, match="raw_hash"):
        journal.append_news(envelope, raw + b" ", NOW)
    assert journal.read() == []
    seq = journal.append_news(envelope, raw, NOW).seq
    assert journal.raw(seq) == raw
    blob = rig.root / "blobs" / envelope.raw_hash[:2] / envelope.raw_hash
    blob.write_bytes(b"tampered")
    with pytest.raises(BlobError, match="does not match"):
        journal.raw(seq)
    blob.unlink()
    with pytest.raises(BlobError, match="missing"):
        journal.raw(seq)


def test_blob_put_is_idempotent_and_addresses_are_validated(tmp_path: Path) -> None:
    blobs = BlobStore(tmp_path)
    digest = blobs.put(b"payload")
    assert blobs.put(b"payload") == digest and blobs.get(digest) == b"payload"
    with pytest.raises(BlobError, match="sha256"):
        blobs.get("../../escape")
    assert not list(tmp_path.rglob("*.tmp"))


def test_consumers_resume_independently(rig: Rig, journal: IngestionStore) -> None:
    for n in range(3):
        envelope, raw = article(article_id=str(n))
        journal.append_news(envelope, raw, NOW)
    journal.append_market(quote(), NOW)
    journal.advance("watchers", 2, NOW)
    journal.advance("gates", 4, NOW)
    rig.restart()
    journal = IngestionStore(rig.db, BlobStore(rig.root / "blobs"))
    assert journal.offset("watchers") == 2 and journal.offset("gates") == 4
    assert journal.offset("new-consumer") == 0
    assert [o.seq for o in journal.read(after=journal.offset("watchers"))] == [3, 4]
    assert [o.kind for o in journal.read(kind="market")] == ["market"]
    with pytest.raises(ValueError, match="backwards"):
        journal.advance("gates", 3, NOW)
    with pytest.raises(ValueError, match="beyond"):
        journal.advance("watchers", 5, NOW)
    assert rig.events.pending()  # the legacy events queue keeps its own acknowledgment


def test_store_units_roll_back_with_the_callers_transaction(
    rig: Rig, journal: IngestionStore
) -> None:
    envelope, raw = article()
    with pytest.raises(RuntimeError):
        with rig.db.transaction():
            journal.append_news(envelope, raw, NOW)
            journal.advance("gates", 1, NOW)
            raise RuntimeError("crash before commit")
    assert journal.read() == [] and journal.offset("gates") == 0
    assert journal.revisions("benzinga", "100") == []
    assert BlobStore(rig.root / "blobs").has(envelope.raw_hash)  # an orphan blob is harmless


def test_market_observation_duplicates_are_idempotent_and_changes_rejected(
    journal: IngestionStore,
) -> None:
    observation = quote()
    assert journal.append_market(observation, NOW).new
    assert not journal.append_market(observation, NOW).new
    with pytest.raises(IntegrityError, match="changed"):
        journal.append_market(observation.model_copy(update={"bid": observation.ask}), NOW)


def test_feed_state_and_gaps_persist_and_never_regress(rig: Rig) -> None:
    feeds = FeedStore(rig.db)
    state = feeds.state("news", NOW)
    assert state.status == "unready" and state.cursor is None and state.generation == 0
    feeds.save(state.model_copy(update={"generation": 1, "cursor": NOW, "status": "caught_up"}))
    gap = feeds.open_gap("news", 2, "disconnect", NOW + timedelta(minutes=1))
    rig.restart()
    feeds = FeedStore(rig.db)
    assert feeds.state("news", NOW).cursor == NOW
    assert [g.gap_id for g in feeds.gaps("news", open_only=True)] == [gap]
    with pytest.raises(ValueError, match="coverage"):
        feeds.save(feeds.state("news", NOW).model_copy(update={"cursor": NOW - timedelta(1)}))
    with pytest.raises(ValueError, match="generation"):
        feeds.save(feeds.state("news", NOW).model_copy(update={"generation": 0}))
    assert feeds.close_gaps("news", NOW + timedelta(minutes=2), "backfilled 3 pages") == 1
    assert not feeds.gaps("news", open_only=True)
    assert feeds.gaps()[0].recovery == "backfilled 3 pages"
    assert isinstance(feeds.state("other", NOW), FeedState)


def test_new_records_need_an_explicit_run_and_valid_hashes() -> None:
    envelope, _ = article()
    payload = envelope.model_dump()
    for change in ({"run_id": "diagnostic"}, {"raw_hash": "abc"}, {"content_hash": "X" * 64}):
        with pytest.raises(ValidationError):
            EventEnvelope.model_validate(payload | change)
    legacy = Event.model_validate(
        {
            "correlation_id": "e",
            "event_id": "e",
            "provider": "benzinga",
            "revision": "1",
            "published_at": NOW,
            "received_at": NOW,
            "symbols": ("AAA",),
            "category": "other",
            "primary": True,
            "quantified": False,
            "raw": "",
        }
    )
    assert legacy.run_id == "diagnostic"
