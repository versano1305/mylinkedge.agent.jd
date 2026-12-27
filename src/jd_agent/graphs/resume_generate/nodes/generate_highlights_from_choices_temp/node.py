"""Temp LLM highlight generation from skill evidence choices."""

from __future__ import annotations

from typing import Any

from langchain_core.runnables import RunnableConfig
from langgraph.graph import END
from langgraph.types import Send

from jd_agent.graphs.resume_generate.models import GeneratedHighlight, GeneratedInstance
from jd_agent.graphs.resume_generate.nodes.generate_highlights_from_choices_temp.agent import (
    generate_for_choices_brief,
)
from jd_agent.graphs.resume_generate.nodes.generate_highlights_from_choices_temp.dispatch import (
    build_choices_highlight_sends,
)
from jd_agent.graphs.resume_generate.nodes.generate_highlights_from_choices_temp.models import (
    SKILL_ATOM_PREFIX,
    ChoicesInstanceBrief,
)
from jd_agent.graphs.resume_generate.state import ResumeGenerateState


def dispatch_after_skill_evidence(
    state: ResumeGenerateState,
) -> list[Send] | str:
    """Fan out one branch per experience with choices, or end the graph."""
    sends = build_choices_highlight_sends(state)
    if not sends:
        return END
    return sends


def generate_highlights_from_choices_temp(
    state: ResumeGenerateState, config: RunnableConfig
) -> dict[str, Any]:
    """Rewrite skill choices into bullets; merges into ``generated_from_choices``.

    Sync (not async): LangGraph Studio and ``Send`` workers call nodes via sync
    ``invoke``; async-only nodes raise ``TypeError`` there.
    """
    raw_brief = state.get("choices_brief")
    if not isinstance(raw_brief, dict):
        raise ValueError(
            "choices_brief is required for generate_highlights_from_choices_temp"
        )

    brief = ChoicesInstanceBrief.model_validate(raw_brief)

    if brief.budget <= 0 or not brief.choices:
        payload = GeneratedInstance(summary="", highlights=[]).model_dump()
        return {"generated_from_choices": {brief.instance_id: payload}}

    result = generate_for_choices_brief(brief, config=config)
    highlights = [
        GeneratedHighlight(
            text=h.text,
            atom_ids=[f"{SKILL_ATOM_PREFIX}{sid}" for sid in h.skill_ids],
            jd_terms_used=h.jd_terms_used,
        )
        for h in result.highlights
    ]
    payload = GeneratedInstance(
        summary=result.summary.strip(),
        highlights=highlights,
    ).model_dump()
    return {"generated_from_choices": {brief.instance_id: payload}}