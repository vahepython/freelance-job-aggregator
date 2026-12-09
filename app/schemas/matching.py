from dataclasses import dataclass


@dataclass(frozen=True)
class MatchResult:
    score: int
    keywords: list[str]
