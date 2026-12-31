"""Token overlap helpers for resume label matching."""

from __future__ import annotations

import re
from collections.abc import Iterable

_TOKEN = re.compile(r"[a-z0-9]+", re.I)
_PHRASE_TOKEN = re.compile(r"\d+(?:\.\d+)?|[a-z0-9]+")
_STOPWORDS = frozenset(
    "a an and as at be by for from in into is it its of on or our that the their "
    "this to was were which with".split()
)


def tokenize(text: str) -> set[str]:
    return {m.group(0).casefold() for m in _TOKEN.finditer(str(text or ""))}


def jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    inter = len(a & b)
    union = len(a | b)
    return inter / union if union else 0.0


def _ngrams(text: str, size: int) -> set[tuple[str, ...]]:
    words = [w for w in _PHRASE_TOKEN.findall(text.lower()) if w not in _STOPWORDS]
    return set(zip(*(words[i:] for i in range(size)), strict=False))


def shared_phrases(a: str, b: str, *, ignore: Iterable[str] = ()) -> set[str]:
    """Three-word phrases found in both texts, except those inside an ``ignore`` term."""

    shared = _ngrams(a, 3) & _ngrams(b, 3)
    for term in ignore:
        shared -= _ngrams(term, 3)
    return {" ".join(gram) for gram in shared}


def shared_figures(a: str, b: str) -> set[str]:
    """Numbers found in both texts with the same next word ("3 tier", "25 tps")."""

    shared = _ngrams(a, 2) & _ngrams(b, 2)
    return {" ".join(gram) for gram in shared if gram[0][0].isdigit()}


def best_label_match(
    candidates: list[str],
    target: str,
    *,
    tie_rank: list[str] | None = None,
) -> str:
    """Pick the candidate string most similar to ``target`` (token Jaccard).

    ``tie_rank`` lists candidate strings in priority order (e.g. recency).
    """

    target_tokens = tokenize(target)
    if not candidates:
        return ""
    if not target_tokens:
        return candidates[0]

    ranked = tie_rank or candidates
    rank_index = {c: i for i, c in enumerate(ranked)}

    def score(label: str) -> tuple[float, int]:
        sim = jaccard(tokenize(label), target_tokens)
        return (sim, -rank_index.get(label, len(ranked)))

    return max(candidates, key=score)
