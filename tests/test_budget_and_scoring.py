from decimal import Decimal

import pytest

from app.parsers.budget import parse_budget
from app.parsers.registry import parse_job_email
from app.schemas.email import DecodedEmail
from app.schemas.job import Budget
from app.schemas.matching import MatchResult
from app.services.matching import score_keywords


@pytest.mark.parametrize(
    ("text", "minimum", "maximum", "currency", "kind"),
    [
        ("Budget: $1,250.50", "1250.50", "1250.50", "USD", "fixed"),
        ("Fixed-price budget: €1.250,50", "1250.50", "1250.50", "EUR", "fixed"),
        ("Hourly rate: $20.00/hr – $45/hr", "20", "45", "USD", "hourly"),
        ("Желаемый бюджет: до 5\u202f000 ₽", None, "5000", "RUB", "fixed"),
        ("Бюджет от 3 500 руб.", "3500", None, "RUB", "fixed"),
        ("Бюджет: 1 500 – 3 000 рублей", "1500", "3000", "RUB", "fixed"),
        ("Ставка: 1 500 ₽ / ч", "1500", "1500", "RUB", "hourly"),
    ],
)
def test_budget_formats(text, minimum, maximum, currency, kind):
    assert parse_budget(text) == Budget(
        Decimal(minimum) if minimum else None,
        Decimal(maximum) if maximum else None,
        currency,
        kind,
    )


@pytest.mark.parametrize(
    "text",
    [
        "Need 5 years of experience",
        "Budget: negotiable",
        "Budget: 5 tasks",
        "Budget: $10 – €20",
    ],
)
def test_missing_budget_is_unknown(text):
    assert parse_budget(text) is None


def test_budget_stays_with_its_own_digest_item():
    email = DecodedEmail(
        "alerts@upwork.com",
        "Job digest",
        "",
        '<article><h2>First</h2><p>Budget: $900</p><a href="https://upwork.com/jobs/~111">Apply</a></article>'
        '<article><h2>Second</h2><p>Budget: $300</p><a href="https://upwork.com/jobs/~222">Apply</a></article>',
    )
    first, second = parse_job_email(email)
    assert first.budget == Budget(Decimal(900), Decimal(900), "USD", "fixed")
    assert second.budget == Budget(Decimal(300), Decimal(300), "USD", "fixed")


def test_score_counts_each_positive_keyword_once_at_its_highest_weight():
    assert score_keywords(
        "Postgres, PostgreSQL and Python. Python again.",
        [
            ("postgresql", False, 5),
            ("postgres", False, 2),
            ("python", False, 3),
            ("redis", False, 1),
        ],
    ) == MatchResult(8, ["postgresql", "python"])


def test_negative_keyword_vetoes_a_high_score():
    assert score_keywords(
        "Build a Python API in PHP", [("python", False, 9), ("php", True, 1)]
    ) == MatchResult(0, [])
