"""Conservative numeric fact parsing for explicit headline/summary templates. Pure.

Only three templates are understood: earnings actual vs estimate, guidance old -> new, and an
analyst price-target change from -> to. Anything ambiguous abstains: a missing comparator or
period, differing units, more than one symbol, conflicting values, rating-only analyst text.
There is no inferred number, fuzzy matching or model fallback.
"""

import re
from collections.abc import Iterator
from decimal import Decimal, InvalidOperation
from typing import Literal

from trading_desk.contracts.ingestion import EventEnvelope
from trading_desk.contracts.opportunities import FactKind, NewsFacts, NumericFact

Field = Literal["headline", "summary"]

_NUM = r"\$?(-?\d+(?:\.\d+)?)\s?(B|M|K|billion|million)?\b"
_RANGE = _NUM + r"(?:\s?-\s?" + _NUM + r")?"
_PERIOD = r"(Q[1-4](?:\s?FY\s?\d{2,4}|\s\d{4})?|FY\s?\d{2,4})"
_METRIC = r"(adj(?:usted|\.)?\s+EPS|EPS|sales|revenue)"

EARNINGS = re.compile(
    _METRIC
    + r"\s+(?:of\s+)?"
    + _NUM
    + r"\s+(?:beats?|misses?|tops?|lags?|vs\.?|versus|in-line with|inline with)\s+"
    + _NUM
    + r"\s+(?:estimate|est\.?|consensus)",
    re.IGNORECASE,
)
GUIDANCE = re.compile(
    r"\b(raises|lowers|cuts|boosts|reaffirms|maintains)\s+"
    + _PERIOD
    + r"\s+"
    + _METRIC
    + r"\s+guidance\s+from\s+"
    + _RANGE
    + r"\s+to\s+"
    + _RANGE,
    re.IGNORECASE,
)
ANALYST = re.compile(
    r"\b((?:maintains|upgrades|downgrades|reiterates|initiates|assumes)\b[^,;]*?)"
    r",?\s+(?:raises|lowers|cuts|boosts|adjusts)\s+price\s+target\s+from\s+"
    + _NUM
    + r"\s+to\s+"
    + _NUM,
    re.IGNORECASE,
)
PERIOD = re.compile(r"\b" + _PERIOD + r"\b", re.IGNORECASE)
RATING = re.compile(r"\b(maintains|upgrades|downgrades|reiterates|initiates|assumes)\b", re.I)
TARGET = re.compile(r"price\s+target|\bPT\b", re.IGNORECASE)
_UNITS: dict[str | None, str] = {
    None: "USD",
    "k": "USD_K",
    "m": "USD_M",
    "million": "USD_M",
    "b": "USD_B",
    "billion": "USD_B",
}


class _Abstain(ValueError):
    pass


def _unit(suffix: str | None) -> str:
    return _UNITS[suffix.lower() if suffix else None]


def _number(text: str) -> Decimal:
    try:
        return Decimal(text)
    except InvalidOperation as exc:  # the pattern admits only plain decimals
        raise _Abstain(f"unreadable number {text!r}") from exc


def _metric(text: str) -> str:
    lowered = text.lower()
    if "eps" in lowered:
        return "ADJ_EPS" if lowered.startswith("adj") else "EPS"
    return "REVENUE"


def _period(text: str) -> str:
    return re.sub(r"\s+", "", text.upper())


def _same_unit(*suffixes: str | None) -> str:
    units = {_unit(s) for s in suffixes}
    if len(units) != 1:
        raise _Abstain("incompatible units")
    return units.pop()


def _earnings(text: str, field: Field) -> Iterator[NumericFact]:
    for match in EARNINGS.finditer(text):
        periods = {_period(p) for p in PERIOD.findall(text)}
        if not periods:
            raise _Abstain("earnings without a period")
        if len(periods) > 1:
            raise _Abstain("ambiguous earnings period")
        metric, value, value_unit, expected, expected_unit = match.groups()
        yield NumericFact(
            correlation_id=field,
            kind="earnings",
            metric=_metric(metric),
            period=periods.pop(),
            unit=_same_unit(value_unit, expected_unit),
            value=_number(value),
            comparator=_number(expected),
            field=field,
            start=match.start(),
            end=match.end(),
        )


def _guidance(text: str, field: Field) -> Iterator[NumericFact]:
    for match in GUIDANCE.finditer(text):
        verb, period, metric = match.group(1, 2, 3)
        old_low, old_low_unit, old_high, old_high_unit = match.group(4, 5, 6, 7)
        new_low, new_low_unit, new_high, new_high_unit = match.group(8, 9, 10, 11)
        if (old_high is None) != (new_high is None):
            raise _Abstain("guidance compares a range with a point")
        suffixes = [old_low_unit, new_low_unit]
        if old_high is not None:
            suffixes += [old_high_unit, new_high_unit]
        yield NumericFact(
            correlation_id=field,
            kind="guidance",
            metric=_metric(metric),
            period=_period(period),
            unit=_same_unit(*suffixes),
            value=_number(new_low),
            value_high=_number(new_high) if new_high else None,
            comparator=_number(old_low),
            comparator_high=_number(old_high) if old_high else None,
            field=field,
            start=match.start(),
            end=match.end(),
            context=verb.lower(),
        )


def _analyst(text: str, field: Field) -> Iterator[NumericFact]:
    found = False
    for match in ANALYST.finditer(text):
        found = True
        rating, old, old_unit, new, new_unit = match.groups()
        yield NumericFact(
            correlation_id=field,
            kind="analyst",
            metric="PRICE_TARGET",
            period="target",
            unit=_same_unit(old_unit, new_unit),
            value=_number(new),
            comparator=_number(old),
            field=field,
            start=match.start(),
            end=match.end(),
            context=rating.strip(),
        )
    if not found and TARGET.search(text):
        raise _Abstain("price target without an explicit old and new value")
    if not found and RATING.search(text):
        raise _Abstain("rating-only analyst action")


def _facts(envelope: EventEnvelope) -> tuple[NumericFact, ...]:
    if len(envelope.symbols) != 1:
        raise _Abstain(f"ambiguous symbol association ({len(envelope.symbols)} symbols)")
    collected: dict[tuple[str, str, str], NumericFact] = {}
    fields: tuple[tuple[Field, str], ...] = (
        ("headline", envelope.headline),
        ("summary", envelope.summary),
    )
    for field, text in fields:
        for parser in (_earnings, _guidance, _analyst):
            for fact in parser(text, field):
                key = (fact.kind, fact.metric, fact.period)
                previous = collected.get(key)
                if previous is None:
                    collected[key] = fact
                elif (previous.value, previous.comparator, previous.unit) != (
                    fact.value,
                    fact.comparator,
                    fact.unit,
                ):
                    raise _Abstain(f"conflicting values for {fact.metric} {fact.period}")
    if not collected:
        raise _Abstain("no supported numeric template")
    if len({fact.kind for fact in collected.values()}) > 1:
        raise _Abstain("mixed templates in one article")
    return tuple(collected.values())


def parse(envelope: EventEnvelope, observation_seq: int, parser_version: str) -> NewsFacts:
    """Facts for one journaled revision, or a record of why the parser abstained."""
    facts: tuple[NumericFact, ...] = ()
    abstentions: tuple[str, ...] = ()
    try:
        facts = _facts(envelope)
    except _Abstain as exc:
        abstentions = (str(exc),)
    category: FactKind | None = facts[0].kind if facts else None
    return NewsFacts(
        correlation_id=envelope.correlation_id,
        run_id=envelope.run_id,
        event_id=envelope.event_id,
        observation_seq=observation_seq,
        parser_version=parser_version,
        category=category,
        facts=facts,
        abstentions=abstentions,
    )
