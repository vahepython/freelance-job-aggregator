import re
from collections import defaultdict

from app.core.keyword_matching import KEYWORD_ALIASES
from app.schemas.matching import MatchResult

ALIASES_BY_KEYWORD: dict[str, set[str]] = defaultdict(set)
for alias, keyword in KEYWORD_ALIASES.items():
    ALIASES_BY_KEYWORD[keyword].add(alias)


def match_keywords(text: str, keywords: list[tuple[str, bool]]) -> list[str]:
    return score_keywords(
        text, [(word, negative, 1) for word, negative in keywords]
    ).keywords


def score_keywords(text: str, keywords: list[tuple[str, bool, int]]) -> MatchResult:
    normalized_text = " ".join(text.casefold().split())
    weights: dict[str, int] = {}
    for keyword, is_negative, weight in keywords:
        normalized = " ".join(keyword.casefold().split())
        if not normalized:
            continue

        canonical = KEYWORD_ALIASES.get(normalized, normalized)
        terms = ALIASES_BY_KEYWORD.get(canonical, set()) | {canonical}
        pattern = "|".join(re.escape(term) for term in terms)
        if re.search(rf"(?<!\w)(?:{pattern})(?!\w)", normalized_text):
            if is_negative:
                return MatchResult(0, [])
            if weight > 0:
                weights[canonical] = max(weight, weights.get(canonical, 0))

    return MatchResult(sum(weights.values()), list(weights))
