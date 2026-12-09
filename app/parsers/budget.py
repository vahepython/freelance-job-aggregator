import re
from decimal import Decimal

from app.schemas.job import Budget

CURRENCIES = {
    "$": "USD",
    "us$": "USD",
    "usd": "USD",
    "€": "EUR",
    "eur": "EUR",
    "£": "GBP",
    "gbp": "GBP",
    "₽": "RUB",
    "rub": "RUB",
    "руб": "RUB",
    "рубля": "RUB",
    "рублей": "RUB",
    "₸": "KZT",
    "kzt": "KZT",
    "₴": "UAH",
    "uah": "UAH",
    "֏": "AMD",
    "amd": "AMD",
}
_CURRENCY = (
    r"(?:US\$|USD\b|EUR\b|GBP\b|RUB\b|KZT\b|UAH\b|AMD\b|руб(?:лей|ля)?\b\.?|[$€£₽₸₴֏])"
)
_AMOUNT = r"\d+(?:(?:[ ,.']\d{3})+(?:[.,]\d{1,2})?|[.,]\d{1,2})?(?!\d)"
_HOURLY = r"(?:/\s*(?:hr|hour|ч)\b|per\s+hour\b|an\s+hour\b|в\s+час\b)"
_LABEL = r"hourly(?:\s+rate)?|fixed(?:[- ]price)?(?:\s+budget)?|budget|бюджет|стоимость|ставка"


def _price(index: int) -> str:
    return (
        rf"(?P<prefix{index}>{_CURRENCY})?\s*(?P<amount{index}>{_AMOUNT})"
        rf"\s*(?P<suffix{index}>{_CURRENCY})?\s*(?P<hourly{index}>{_HOURLY})?"
    )


_BUDGET = re.compile(
    rf"\b(?P<label>{_LABEL})\b\s*[:：–—-]?\s*"
    rf"(?:(?P<bound>up\s+to|from|до|от)\s+)?{_price(1)}"
    rf"(?:\s*(?:[-–—]|\bto\b|\bдо\b)\s*{_price(2)})?",
    re.IGNORECASE,
)


def _decimal(value: str) -> Decimal:
    value = value.replace(" ", "").replace("'", "")
    decimal = re.search(r"[.,](\d{1,2})$", value)
    whole = value[: decimal.start()] if decimal else value
    whole = whole.replace(",", "").replace(".", "")
    return Decimal(f"{whole}.{decimal[1]}" if decimal else whole)


def parse_budget(text: str) -> Budget | None:
    for match in _BUDGET.finditer(" ".join(text.split())):
        currencies = {
            CURRENCIES[match[key].casefold().rstrip(".")]
            for key in ("prefix1", "suffix1", "prefix2", "suffix2")
            if match[key]
        }
        if len(currencies) != 1:
            continue

        first = _decimal(match["amount1"])
        second = _decimal(match["amount2"]) if match["amount2"] else None
        if first >= 10**12 or (second is not None and second >= 10**12):
            continue

        bound = " ".join((match["bound"] or "").casefold().split())
        if second is not None:
            minimum, maximum = sorted((first, second))
        elif bound in {"up to", "до"}:
            minimum, maximum = None, first
        elif bound in {"from", "от"}:
            minimum, maximum = first, None
        else:
            minimum = maximum = first

        hourly = (
            match["label"].casefold().startswith("hourly")
            or match["hourly1"]
            or match["hourly2"]
        )
        return Budget(
            minimum, maximum, currencies.pop(), "hourly" if hourly else "fixed"
        )
    return None
