"""Skill-type ranking and display names for tailored resumes.

Concrete types come first. ``Domain`` is industry context, so it is listed only
when the role strictly requires it.
"""

from __future__ import annotations

import re

SKILL_TYPE_PRIORITY = ("Tool", "Knowledge", "Method", "Capability", "Domain")

_QUALIFIER_RE = re.compile(r"\s*\(([^)]*)\)$")
_ACRONYM_RE = re.compile(r"\S*[A-Z]\S*[A-Z]\S*")
_WORD_RE = re.compile(r"[A-Za-z]{3,}")


def skill_type_rank(skill_type: str) -> int:
    """Lower is more concrete; unknown types rank last."""

    if skill_type in SKILL_TYPE_PRIORITY:
        return SKILL_TYPE_PRIORITY.index(skill_type)
    return len(SKILL_TYPE_PRIORITY)


def display_name(name: str) -> str:
    """Drop catalog qualifiers ("Java (Programming Language)") but keep acronyms."""

    match = _QUALIFIER_RE.search(name)
    if match is None or _ACRONYM_RE.fullmatch(match.group(1)):
        return name
    return name[: match.start()]


def mentions(text: str, term: str) -> bool:
    """Whole-term, case-insensitive match that also accepts a plural "s"."""

    pattern = rf"(?<![A-Za-z0-9]){re.escape(term)}s?(?![A-Za-z0-9])"
    return re.search(pattern, text, re.I) is not None


def mentions_skill(text: str, name: str) -> bool:
    """True when ``text`` names the skill, its acronym, or a respaced spelling."""

    base = _QUALIFIER_RE.sub("", name)
    qualifier = _QUALIFIER_RE.search(name)
    if mentions(text, base) or (qualifier and mentions(text, qualifier.group(1))):
        return True
    return " " in base and base.replace(" ", "").lower() in text.lower().split()


def is_generic_tool(name: str, texts: list[str]) -> bool:
    """True when evidence uses the tool's words only as common nouns ("web applications")."""

    joined = " ".join(texts)
    qualifier = _QUALIFIER_RE.search(name)
    if qualifier and mentions(joined, qualifier.group(1)):
        return False
    words = set(_WORD_RE.findall(joined))
    return any(
        word.lower() in words and word not in joined
        for word in _WORD_RE.findall(_QUALIFIER_RE.sub("", name))
    )
