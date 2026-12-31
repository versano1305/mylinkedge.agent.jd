"""Temp join node: seed briefs/allocation/generated and run ``basics.summary`` LLM."""

from __future__ import annotations

from typing import Any

from langchain_core.runnables import RunnableConfig

from jd_agent.graphs.resume_generate.models import SummaryResult
from jd_agent.graphs.resume_generate.nodes.generate_summary.agent import (
    generate_summary_llm,
)
from jd_agent.graphs.resume_generate.nodes.generate_summary_temp.briefs import (
    build_temp_briefs_and_allocation,
)
from jd_agent.graphs.resume_generate.nodes.generate_summary_temp.context import (
    build_temp_summary_context,
    has_temp_summary_content,
)
from jd_agent.graphs.resume_generate.nodes.generate_summary_temp.skills import (
    evidenced_groups,
)
from jd_agent.graphs.resume_generate.state import ResumeGenerateState


def generate_summary_temp(
    state: ResumeGenerateState, config: RunnableConfig
) -> dict[str, Any]:
    dossier = state.get("dossier")
    if not isinstance(dossier, dict):
        raise ValueError("dossier is required for generate_summary_temp")

    jd_context = (
        state.get("jd_context") if isinstance(state.get("jd_context"), dict) else {}
    )

    generated_from = state.get("generated_from_choices")
    generated: dict[str, Any] = {}
    if isinstance(generated_from, dict):
        generated = dict(generated_from)

    briefs, allocation = build_temp_briefs_and_allocation(
        dossier,
        jd_context,
        list(state.get("jd_targets") or []),
        list(state.get("jd_domains") or []),
    )
    static = briefs.get("static") if isinstance(briefs.get("static"), dict) else {}
    basics = static.get("basics") if isinstance(static.get("basics"), dict) else {}
    basics_label = str(basics.get("label") or "")

    context = build_temp_summary_context(
        generated=generated,
        basics_label=basics_label,
        jd_context=jd_context,
        static_skills=evidenced_groups(static["skills"], briefs["skills_sources"]),
    )

    if has_temp_summary_content(context):
        summary = generate_summary_llm(context, config=config)
    else:
        summary = SummaryResult()

    return {
        "briefs": briefs,
        "allocation": allocation.model_dump(),
        "generated": generated,
        "summary": summary.model_dump(),
    }