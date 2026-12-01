"""Pydantic models for JD section parsing (config-driven section types)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from jd_agent.integrations.supabase.prompt_config_repository import (
    JD_SECTION_EXTRACTION,
)

__all__ = [
    "CANONICAL_JOB_SECTIONS_SCHEMA",
    "JD_SECTION_EXTRACTION",
    "JDSectionParseResult",
    "ParsedJDSection",
    "SectionConfig",
    "SectionSentence",
    "section_config_from_row",
    "section_entry_text",
]

CANONICAL_SECTION_TYPE = Literal["role_overview", "responsibilities", "requirements"]

CANONICAL_JOB_SECTIONS_SCHEMA: dict = {
    "title": "canonical_job_sections",
    "type": "object",
    "required": ["sections"],
    "properties": {
        "sections": {
            "type": "array",
            "description": "The canonical sections, in the defined order.",
            "items": {
                "type": "object",
                "required": ["section_type", "heading", "sentences"],
                "properties": {
                    "section_type": {
                        "type": "string",
                        "enum": [
                            "role_overview",
                            "responsibilities",
                            "requirements",
                        ],
                        "description": "The canonical section identifier.",
                    },
                    "heading": {
                        "type": "string",
                        "description": "The canonical heading for the section.",
                    },
                    "sentences": {
                        "type": "array",
                        "description": (
                            "The source text assigned to this section, split into "
                            "sentences. Empty when nothing matches."
                        ),
                        "items": {
                            "type": "object",
                            "required": ["text", "importance"],
                            "properties": {
                                "text": {
                                    "type": "string",
                                    "description": (
                                        "One sentence or bullet of source text, verbatim."
                                    ),
                                },
                                "importance": {
                                    "type": "number",
                                    "minimum": 0,
                                    "maximum": 1,
                                    "description": (
                                        "How important this sentence is to a candidate, "
                                        "from 0 to 1."
                                    ),
                                },
                            },
                        },
                    },
                },
            },
        },
    },
    "additionalProperties": False,
}


class SectionSentence(BaseModel):
    """One sentence or bullet assigned to a canonical section."""

    text: str = Field(
        description="One sentence or bullet of source text, verbatim.",
    )
    importance: float = Field(
        ge=0,
        le=1,
        description="How important this sentence is to a candidate, from 0 to 1.",
    )


class ParsedJDSection(BaseModel):
    """One canonical JD section produced by the section-parsing agent."""

    section_type: CANONICAL_SECTION_TYPE = Field(
        description="The canonical section identifier.",
    )
    heading: str = Field(
        description="The canonical heading for the section.",
    )
    sentences: list[SectionSentence] = Field(
        default_factory=list,
        description=(
            "The source text assigned to this section, split into sentences. "
            "Empty when nothing matches."
        ),
    )


class JDSectionParseResult(BaseModel):
    """Structured response from the JD section parser agent."""

    sections: list[ParsedJDSection] = Field(
        default_factory=list,
        description="JD sections in the defined order.",
    )


class SectionConfig(BaseModel):
    """View model for a section partition row from agent_prompt_config."""

    key: str
    heading: str = ""
    section_description: str = ""
    typical_content: str = ""
    legacy_target: str | None = None
    sort_order: int = 0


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


def section_config_from_row(
    *,
    key: str,
    data: dict,
    sort_order: int = 0,
) -> SectionConfig:
    """Build ``SectionConfig`` from a config table ``data`` jsonb payload."""
    legacy = data.get("legacy_target")
    return SectionConfig(
        key=key,
        heading=str(data.get("heading") or ""),
        section_description=str(data.get("section_description") or ""),
        typical_content=str(data.get("typical_content") or ""),
        legacy_target=str(legacy) if legacy else None,
        sort_order=sort_order,
    )