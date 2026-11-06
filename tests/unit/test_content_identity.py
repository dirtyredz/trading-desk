"""The one canonical JSON / content hash implementation reproduces every stored form.

Stored hashes dedupe against data already written (news revisions, journal rows, outbox
triggers, facts, opportunities), so the helper must keep producing the exact bytes the
earlier per-site implementations wrote. The digests below were captured from the code before
the helper existed; the checked-in fixture was recorded by it too.
"""

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from trading_desk.broker.feeds.news import envelope_from_raw
from trading_desk.contracts.content import canonical_json, content_hash

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures/scenarios/synthetic-day"
RAW = {
    "id": 42,
    "headline": "ACME Q3 EPS $1.10 Beats $1.00 Estimate",
    "summary": "s",
    "content": "<p>c</p>",
    "url": "https://example.test/a",
    "author": "Bot",
    "source": "benzinga",
    "symbols": ["MSFT", "ACME"],
    "created_at": "2026-11-02T14:30:00Z",
    "updated_at": "2026-11-02T14:31:00Z",
    "images": [],
}


def test_news_envelope_hashes_match_previously_stored_values() -> None:
    received = datetime(2026, 11, 2, 14, 31, 5, tzinfo=UTC)
    envelope, raw = envelope_from_raw(RAW, received, "stream", "r1")
    assert envelope.content_hash == (
        "cf96fb8a69a866b0db90fb575195fdfc132fe4dfab8e28c911750e888490373d"
    )
    assert envelope.raw_hash == "67439187e1f7d438fd0df046a5724ed489a0ce5fdb8d033aa106a0d2c96eada3"
    assert content_hash(raw) == envelope.raw_hash
    # The journal's payload_hash of this envelope, as IngestionStore wrote it before.
    assert content_hash(envelope.model_dump_json()) == (
        "0f654bb11cd1b063297cfaaf8f1785b3f535183c581566360f80215b2854ba7e"
    )


def test_spaced_form_is_json_dumps_default_and_compact_is_canonical() -> None:
    value = {"b": [1, {"d": None}], "a": "x"}
    assert canonical_json(value, spaced=True) == json.dumps(value, sort_keys=True)
    assert canonical_json(value) == '{"a":"x","b":[1,{"d":null}]}'
    assert content_hash("abc") == content_hash(b"abc")


@pytest.mark.parametrize("name", ["events.jsonl", "broker.jsonl", "sip-enrichment.jsonl"])
def test_recorded_lines_are_canonical(name: str) -> None:
    for line in (FIXTURE / name).read_text(encoding="utf-8").splitlines():
        assert canonical_json(json.loads(line)) == line


def test_recorded_hashes_match_the_helper() -> None:
    initial = (FIXTURE / "initial-state.json").read_text(encoding="utf-8")
    assert canonical_json(json.loads(initial)) + "\n" == initial
    for line in (FIXTURE / "events.jsonl").read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        if row["type"] == "observation":
            assert content_hash(row["payload"]) == row["payload_hash"]
    for payload in (FIXTURE / "payloads").iterdir():
        assert content_hash(payload.read_bytes()) == payload.name
