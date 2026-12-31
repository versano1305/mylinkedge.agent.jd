"""In-node validation before returning choices-based highlights."""

from __future__ import annotations

import re
from itertools import combinations

from jd_agent.graphs.resume_generate.constants import (
    HIGHLIGHT_MAX_WORDS,
    SUMMARY_MAX_WORDS,
)
from jd_agent.graphs.resume_generate.nodes.generate_highlights_from_choices_temp.models import (
    ChoicesGeneratedHighlight,
    ChoicesHighlightGenerationResult,
    ChoicesInstanceBrief,
    CommunityChoice,
)
from jd_agent.graphs.resume_generate.nodes.generate_highlights_from_choices_temp.prompts import (
    required_jd_terms,
    select_target_jd_skills,
)
from jd_agent.graphs.resume_generate.skill_priority import mentions, mentions_skill
from jd_agent.shared.resume_text import word_count
from jd_agent.shared.text_similarity import shared_figures, shared_phrases

_NUMBER_RE = re.compile(r"\d+(?:\.\d+)?")


def _skill_id_lookup(brief: ChoicesInstanceBrief) -> dict[str, str]:
    lookup: dict[str, str] = {}
    for choice in brief.choices:
        for sid, name in zip(choice.skill_ids, choice.skill_names, strict=False):
            if sid:
                lookup[sid] = sid
            clean = name.strip()
            if clean:
                lookup[clean] = sid
                lookup[clean.lower()] = sid
        if len(choice.skill_ids) > len(choice.skill_names):
            for sid in choice.skill_ids[len(choice.skill_names) :]:
                if sid:
                    lookup[sid] = sid
    return lookup


def resolve_highlight_skill_ids(
    brief: ChoicesInstanceBrief,
    result: ChoicesHighlightGenerationResult,
) -> ChoicesHighlightGenerationResult:
    """Map LLM skill_ids (names or ids) onto canonical user skill ids."""
    lookup = _skill_id_lookup(brief)
    highlights = []
    for highlight in result.highlights:
        resolved = []
        for raw in highlight.skill_ids:
            key = raw.strip()
            resolved.append(lookup.get(key) or lookup.get(key.lower(), key))
        highlights.append(highlight.model_copy(update={"skill_ids": resolved}))
    return result.model_copy(update={"highlights": highlights})


def _jd_terms_for_choice(choice: CommunityChoice) -> set[str]:
    terms: set[str] = set()
    for jd in select_target_jd_skills(choice):
        form = jd.surface_form.strip()
        if form:
            terms.add(form)
    return terms


def validate_generation(
    brief: ChoicesInstanceBrief,
    result: ChoicesHighlightGenerationResult,
) -> list[str]:
    """Return human-readable violations; empty list means the payload is acceptable."""
    errors: list[str] = []

    if brief.budget <= 0:
        if result.highlights or result.summary.strip():
            errors.append("expected no highlights or summary when budget is zero")
        return errors

    if len(result.highlights) != brief.budget:
        errors.append(
            f"expected exactly {brief.budget} highlights, got {len(result.highlights)}"
        )

    if result.summary.strip() and word_count(result.summary) > SUMMARY_MAX_WORDS:
        errors.append(
            f"summary exceeds {SUMMARY_MAX_WORDS} words ({word_count(result.summary)})"
        )

    seen_verbs: set[str] = set()
    for index, highlight in enumerate(result.highlights):
        errors.extend(_validate_highlight(brief, highlight, index, seen_verbs))
    errors.extend(_repeated_facts(brief, result.highlights))

    return errors


def _repeated_facts(
    brief: ChoicesInstanceBrief, highlights: list[ChoicesGeneratedHighlight]
) -> list[str]:
    """Bullets of one role that share a figure or phrase. Skill names and JD terms may recur."""
    vocabulary = [
        term
        for choice in brief.choices
        for term in (*choice.skill_names, *_jd_terms_for_choice(choice))
    ]
    errors: list[str] = []
    for (i, a), (j, b) in combinations(enumerate(highlights), 2):
        repeated = shared_figures(a.text, b.text) | shared_phrases(
            a.text, b.text, ignore=vocabulary
        )
        if repeated:
            errors.append(
                f"highlight[{i}] and highlight[{j}] repeat the same fact {sorted(repeated)}: "
                "keep it in one and use other evidence in the other"
            )
    return errors


def _validate_highlight(
    brief: ChoicesInstanceBrief,
    highlight: ChoicesGeneratedHighlight,
    index: int,
    seen_verbs: set[str],
) -> list[str]:
    errors: list[str] = []
    prefix = f"highlight[{index}]"

    if not highlight.text.strip():
        errors.append(f"{prefix}: empty text")
        return errors

    if word_count(highlight.text) > HIGHLIGHT_MAX_WORDS:
        errors.append(
            f"{prefix}: exceeds {HIGHLIGHT_MAX_WORDS} words ({word_count(highlight.text)})"
        )

    if index >= len(brief.choices):
        errors.append(f"{prefix}: no matching choice at index {index}")
        return errors

    choice = brief.choices[index]
    allowed_skills = set(choice.skill_ids)
    skill_ids = list(highlight.skill_ids)
    if not skill_ids:
        errors.append(f"{prefix}: skill_ids must be non-empty")
    else:
        for sid in skill_ids:
            if sid not in allowed_skills:
                errors.append(
                    f"{prefix}: skill_id {sid!r} not in choice[{index}] bundle"
                )

    allowed_terms = _jd_terms_for_choice(choice)
    for term in highlight.jd_terms_used:
        if term not in allowed_terms:
            errors.append(f"{prefix}: jd term {term!r} not licensed for this choice")
        elif not mentions(highlight.text, term):
            errors.append(f"{prefix}: jd term {term!r} is listed but not in the text")

    required = required_jd_terms(choice)
    if required and not any(mentions(highlight.text, term) for term in required):
        errors.append(f"{prefix}: use at least one of the job's terms {required}")

    evidence = " ".join(choice.evidence_texts)
    known_numbers = set(_NUMBER_RE.findall(evidence))
    for number in _NUMBER_RE.findall(highlight.text):
        if number not in known_numbers:
            errors.append(f"{prefix}: number {number!r} is not in the evidence")

    named_tools = [t for t in choice.tools if mentions_skill(evidence, t)]
    if named_tools and not any(mentions_skill(highlight.text, t) for t in named_tools):
        errors.append(f"{prefix}: name at least one of the tools {named_tools}")

    first = highlight.text.strip().split()[0].lower() if highlight.text.strip() else ""
    if first:
        if first in seen_verbs:
            errors.append(f"{prefix}: duplicate leading verb {first!r}")
        seen_verbs.add(first)

    return errors