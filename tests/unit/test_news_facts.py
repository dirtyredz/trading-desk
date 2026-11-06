"""Numeric fact parsing: explicit templates only; every ambiguity abstains."""

from decimal import Decimal

import pytest

from tests.unit.ingestion_fakes import article
from trading_desk.contracts.ingestion import EventEnvelope
from trading_desk.signals.strategy.news_facts import parse


def _envelope(
    headline: str, summary: str = "", symbols: tuple[str, ...] = ("AAA",)
) -> EventEnvelope:
    envelope, _ = article(headline=headline)
    return envelope.model_copy(update={"summary": summary, "symbols": symbols})


def test_earnings_actual_versus_estimate() -> None:
    facts = parse(
        _envelope("AAA Q3 EPS $1.10 Beats $1.00 Estimate, Sales $2.02B Beat $2.00B Est"), 1, "v"
    )
    assert facts.category == "earnings" and not facts.abstentions
    by_metric = {f.metric: f for f in facts.facts}
    assert by_metric["EPS"].value == Decimal("1.10")
    assert by_metric["EPS"].comparator == Decimal("1.00")
    assert by_metric["EPS"].period == "Q3" and by_metric["EPS"].unit == "USD"
    assert by_metric["REVENUE"].unit == "USD_B"
    eps = by_metric["EPS"]
    assert "EPS $1.10 Beats $1.00 Estimate" in facts_text(eps.start, eps.end)


def facts_text(start: int, end: int) -> str:
    return "AAA Q3 EPS $1.10 Beats $1.00 Estimate, Sales $2.02B Beat $2.00B Est"[start:end]


def test_guidance_ranges_keep_both_ends() -> None:
    facts = parse(_envelope("AAA Raises FY26 EPS Guidance From $5.00-$5.10 To $5.20-$5.30"), 1, "v")
    (fact,) = facts.facts
    assert (fact.kind, fact.period, fact.context) == ("guidance", "FY26", "raises")
    assert (fact.comparator, fact.comparator_high) == (Decimal("5.00"), Decimal("5.10"))
    assert (fact.value, fact.value_high) == (Decimal("5.20"), Decimal("5.30"))


def test_analyst_target_change_keeps_rating_as_context() -> None:
    facts = parse(
        _envelope("Firm Maintains Overweight on AAA, Raises Price Target From $230 To $250"),
        1,
        "v",
    )
    (fact,) = facts.facts
    assert (fact.metric, fact.comparator, fact.value) == (
        "PRICE_TARGET",
        Decimal(230),
        Decimal(250),
    )
    assert fact.context == "Maintains Overweight on AAA"


@pytest.mark.parametrize(
    "headline,reason",
    [
        ("Firm Upgrades AAA to Buy", "rating-only analyst action"),
        ("Firm Maintains Buy on AAA, Raises Price Target to $250", "without an explicit old"),
        ("AAA EPS $1.10 Beats $1.00 Estimate", "earnings without a period"),
        ("AAA Q3 EPS $1.10 Beats $1.00 Estimate; Q4 outlook strong", "ambiguous earnings period"),
        ("AAA Q3 Sales $2.02B Beat $2000M Estimate", "incompatible units"),
        ("AAA Raises FY26 EPS Guidance From $5.00 To $5.20-$5.30", "range with a point"),
        ("AAA beats: EPS 1.10 vs 1.00", "no supported numeric template"),
        ("AAA shares jump after strong quarter", "no supported numeric template"),
    ],
)
def test_ambiguity_abstains(headline: str, reason: str) -> None:
    facts = parse(_envelope(headline), 1, "v")
    assert facts.facts == () and facts.category is None
    assert any(reason in a for a in facts.abstentions), facts.abstentions


def test_conflicting_summary_abstains() -> None:
    facts = parse(
        _envelope(
            "AAA Q3 EPS $1.10 Beats $1.00 Estimate", summary="Q3 EPS $1.20 vs $1.00 estimate"
        ),
        1,
        "v",
    )
    assert facts.abstentions == ("conflicting values for EPS Q3",)


def test_matching_summary_is_one_fact() -> None:
    facts = parse(
        _envelope(
            "AAA Q3 EPS $1.10 Beats $1.00 Estimate", summary="Q3 EPS $1.10 vs $1.00 estimate"
        ),
        1,
        "v",
    )
    assert len(facts.facts) == 1 and facts.facts[0].field == "headline"


def test_multiple_symbols_abstain() -> None:
    facts = parse(
        _envelope("AAA Q3 EPS $1.10 Beats $1.00 Estimate", symbols=("AAA", "BBB")), 1, "v"
    )
    assert facts.abstentions == ("ambiguous symbol association (2 symbols)",)


def test_mixed_templates_abstain() -> None:
    facts = parse(
        _envelope(
            "AAA Q3 EPS $1.10 Beats $1.00 Estimate",
            summary="Raises FY26 EPS Guidance From $5.00 To $5.20",
        ),
        1,
        "v",
    )
    assert facts.abstentions == ("mixed templates in one article",)
