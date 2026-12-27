"""Attach Neo4j instance summaries to experience briefs (skill-experience library)."""

from __future__ import annotations

import json
import logging
from typing import Any

from mylinkedge_agent_tools.skill_experience import (
    SummarizeSingleInstanceOptions,
    summarize_user_single_instance,
)

from jd_agent.graphs.resume_generate.nodes.generate_highlights_from_choices_temp.models import (
    ChoicesInstanceBrief,
)

_logger = logging.getLogger(__name__)


def _cache_key(instance_id: str, skill_ids: list[str]) -> str:
    ordered = ",".join(sorted({sid for sid in skill_ids if sid}))
    return f"{instance_id}:{ordered}"


def fetch_instance_summary_json(
    *,
    user_id: str,
    instance_id: str,
    skill_ids: list[str],
    cache: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Return parsed ``SingleInstanceSummary`` JSON for one experience instance."""
    iid = instance_id.strip()
    if not iid or not user_id.strip():
        return {}

    key = _cache_key(iid, skill_ids)
    if key in cache:
        return cache[key]

    payload: dict[str, Any] = {}
    ids = [sid for sid in skill_ids if sid.strip()]
    try:
        raw = summarize_user_single_instance(
            iid,
            user_id.strip(),
            options=SummarizeSingleInstanceOptions(
                skill_id_list=ids or None,
                output_format="json",
                top_skills=0,
            ),
        )
        if raw and str(raw).strip():
            parsed = json.loads(str(raw))
            if isinstance(parsed, dict):
                payload = parsed
    except Exception as exc:
        _logger.error(
            "instance summary failed instance_id=%s skill_count=%s error=%s",
            iid,
            len(ids),
            exc,
        )

    cache[key] = payload
    return payload


def attach_experience_instance_summaries(
    briefs: dict[str, ChoicesInstanceBrief],
    user_id: str,
) -> dict[str, ChoicesInstanceBrief]:
    """Fill ``instance`` on each brief via ``summarize_user_single_instance`` (JSON)."""
    uid = user_id.strip()
    if not uid:
        return briefs

    cache: dict[str, dict[str, Any]] = {}
    out: dict[str, ChoicesInstanceBrief] = {}
    for exp_id, brief in briefs.items():
        seen: set[str] = set()
        skill_ids: list[str] = []
        for choice in brief.choices:
            for sid in choice.skill_ids:
                clean = sid.strip()
                if clean and clean not in seen:
                    seen.add(clean)
                    skill_ids.append(clean)
        summary = fetch_instance_summary_json(
            user_id=uid,
            instance_id=exp_id,
            skill_ids=skill_ids,
            cache=cache,
        )
        out[exp_id] = brief.model_copy(update={"instance": summary})
    return out