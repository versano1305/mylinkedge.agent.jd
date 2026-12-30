"""Pydantic models for JD section parsing."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

CANONICAL_SECTION_TYPE = Literal["role_overview", "responsibilities", "requirements"]


class ParsedJDSection(BaseModel):
    """One canonical JD section produced by the section-parsing agent."""

    section_type: CANONICAL_SECTION_TYPE = Field(
        description="The canonical section identifier.",
    )
    heading: str = Field(
        description="The canonical heading for the section.",
    )
    sentences: list[str] = Field(
        default_factory=list,
        description=(
            "The source text assigned to this section, verbatim, one sentence or bullet "
            "per item. Empty when nothing matches."
        ),
    )


class JDSectionParseResult(BaseModel):
    """Structured response from the JD section parser agent."""

    sections: list[ParsedJDSection] = Field(
        default_factory=list,
        description="JD sections in the defined order.",
    )


def section_entry_text(entry: dict) -> str:
    """Flat section body from legacy ``content`` or joined ``sentences``."""
    content = str(entry.get("content") or "").strip()
    if content:
        return content
    raw = entry.get("sentences")
    if not isinstance(raw, list):
        return ""
    parts: list[str] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        text = str(item.get("text") or "").strip()
        if text:
            parts.append(text)
    return "\n".join(parts)
