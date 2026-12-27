"""Fan-out helpers for parallel choices-based highlight generation."""

from __future__ import annotations

from typing import Any

from langgraph.types import Send

from jd_agent.graphs.resume_generate.nodes.allocate.work_instances import (
    experience_instances,
)
from jd_agent.graphs.resume_generate.nodes.generate_highlights_from_choices_temp.briefs import (
    build_choices_instance_briefs,
)
from jd_agent.graphs.resume_generate.nodes.generate_highlights_from_choices_temp.models import (
    ChoicesInstanceBrief,
)


def is_generatable_choices_brief(raw: dict[str, Any]) -> bool:
    """True when this experience should invoke the choices highlight LLM."""
    brief = ChoicesInstanceBrief.model_validate(raw)
    return brief.budget > 0 and bool(brief.choices)


def build_choices_highlight_sends(state: dict[str, Any]) -> list[Send]:
    """Build ``Send`` payloads; each branch writes one key into ``generated_from_choices``."""
    dossier = state.get("dossier")
    if not isinstance(dossier, dict):
        return []

    raw_choices = state.get("choices_by_instance")
    if not isinstance(raw_choices, dict):
        return []

    choices_by_instance: dict[str, list[dict[str, Any]]] = {
        str(iid): list(rows) if isinstance(rows, list) else []
        for iid, rows in raw_choices.items()
    }

    user_id = str(state.get("user_id") or "").strip()
    instance_briefs = build_choices_instance_briefs(
        dossier,
        choices_by_instance,
        user_id=user_id,
    )
    sends: list[Send] = []
    for inst in experience_instances(dossier):
        brief = instance_briefs.get(inst.instance_id)
        if brief is None:
            continue
        payload = brief.model_dump()
        if not is_generatable_choices_brief(payload):
            continue
        sends.append(
            Send(
                "generate_highlights_from_choices_temp",
                {"choices_brief": payload},
            )
        )
    return sends