"""LLM contracts for choices-based highlight generation (temp)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from jd_agent.graphs.resume_generate.models import BriefTense

SKILL_ATOM_PREFIX = "skill:"


class JdSkillChoice(BaseModel):
    """One JD skill row attached to a community choice."""

    model_config = ConfigDict(extra="forbid")

    skill_id: str
    skill_type: str = ""
    surface_form: str = ""
    evidence_sentence: str = ""
    weight: float = 0.0
    relevance: float = 0.0


class CommunityChoice(BaseModel):
    """One evidence unit with its best JD theme and the JD terms it licenses."""

    model_config = ConfigDict(extra="forbid")

    choice_id: str
    jd_theme_id: str = ""
    jd_theme_label: str = ""
    user_theme_id: str = ""
    user_theme_label: str = ""
    skill_ids: list[str] = Field(default_factory=list)
    skill_names: list[str] = Field(default_factory=list)
    tools: list[str] = Field(default_factory=list)
    evidence_texts: list[str] = Field(default_factory=list)
    jd_skills: list[JdSkillChoice] = Field(default_factory=list)
    score: float = 0.0


class ChoicesInstanceBrief(BaseModel):
    """Per-experience brief for choices-based highlight generation."""

    model_config = ConfigDict(extra="forbid")

    instance_id: str
    instance: dict[str, Any] = Field(default_factory=dict)
    company: str = ""
    position: str = ""
    startDate: str | None = None
    endDate: str | None = None
    location: str = ""
    employmentType: str = ""
    teamSize: str = ""
    industry: str = ""
    company_description: str = ""
    budget: int = 0
    tense: BriefTense = "past"
    choices: list[CommunityChoice] = Field(default_factory=list)


class ChoicesGeneratedHighlight(BaseModel):
    """One bullet with skill provenance (temp LLM shape).

    The four parts are drafted before ``text`` so the model plans the structure.
    """

    model_config = ConfigDict(extra="forbid")

    action: str
    challenge_scope: str
    technical_approach: str
    result: str = Field(description="Outcome stated in the evidence, or empty.")
    text: str
    skill_ids: list[str] = Field(default_factory=list)
    jd_terms_used: list[str] = Field(default_factory=list)


class ChoicesHighlightGenerationResult(BaseModel):
    """Structured response for one instance's bullets and optional summary."""

    model_config = ConfigDict(extra="forbid")

    summary: str = ""
    highlights: list[ChoicesGeneratedHighlight] = Field(default_factory=list)