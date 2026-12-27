"""Fire-and-forget ``skill_expand`` publishes for resolved JD skills."""

from __future__ import annotations

import logging
import random
from collections.abc import Sequence
from typing import Any

from langchain_core.runnables import RunnableConfig
from mylinkedge_agent_tools.event_hub import (
    GraphId,
    HubPublisher,
    SkillExpand,
    SkillExpandPayload,
)

from jd_agent.graphs.jd_extract.nodes.extract_jd_info.models import (
    SectionSkillResult,
    SectionWorkItem,
)
from jd_agent.graphs.jd_extract.state import JdExtractState
from jd_agent.shared.jd_event_hub import _non_empty_str, _run_id_from_config

logger = logging.getLogger(__name__)

# TEMPORARY: remove when JD extract publishes every skill_expand again.
_TEMPORARY_SKILL_EXPAND_PUBLISH_LIMIT = 5


def _temporary_sample_skill_expands_to_publish(
    pending: Sequence[SkillExpand],
    *,
    limit: int = _TEMPORARY_SKILL_EXPAND_PUBLISH_LIMIT,
) -> list[SkillExpand]:
    """TEMPORARY: randomly cap how many skill_expand events we publish per lookup."""
    if not pending:
        return []
    return random.sample(list(pending), k=min(limit, len(pending)))


def _section_text_by_key(state: JdExtractState) -> dict[str, str]:
    """Section body text keyed by ``section_key`` from ``section_tasks``."""
    texts: dict[str, str] = {}
    for raw in state.get("section_tasks") or []:
        if isinstance(raw, SectionWorkItem):
            key, content = raw.section_key, raw.section_content
        elif isinstance(raw, dict):
            key = str(raw.get("section_key") or "")
            content = str(raw.get("section_content") or "")
        else:
            continue
        text = content.strip()
        if key and text:
            texts[key] = text
    return texts


def _resolved_skill_key(skill: dict[str, Any]) -> str | None:
    """Dedupe key: skill id when present, otherwise the casefolded name."""
    skill_id = str(skill.get("id") or "").strip()
    if skill_id:
        return f"id:{skill_id}"
    name = str(skill.get("name") or "").strip().casefold()
    if name:
        return f"name:{name}"
    return None


def publish_resolved_skill_expands(
    results: list[dict[str, Any]],
    *,
    state: JdExtractState,
    config: RunnableConfig,
) -> None:
    """Publish one ``skill_expand`` per unique resolved skill and do not wait."""
    section_text = _section_text_by_key(state)
    jd_id = _non_empty_str(state.get("jd_id"))
    user_id = _non_empty_str(state.get("user_id"))
    run_id = _run_id_from_config(config)
    seen: set[str] = set()
    pending: list[SkillExpand] = []

    for raw in results:
        result = (
            raw if isinstance(raw, SectionSkillResult) else SectionSkillResult.model_validate(raw)
        )
        skills = [skill for skill in result.skills if isinstance(skill, dict)]
        for index, skill in enumerate(skills):
            key = _resolved_skill_key(skill)
            if key is None or key in seen:
                continue
            seen.add(key)
            text = (
                section_text.get(result.section_key)
                or str(skill.get("evidence_sentence") or "").strip()
            )
            context: dict[str, Any] = {"section_key": result.section_key}
            if jd_id:
                context["job_description_id"] = jd_id
            if run_id:
                context["run_id"] = run_id
            pending.append(
                SkillExpand(
                    initiator=GraphId.JD_EXTRACT,
                    user_id=user_id,
                    payload=SkillExpandPayload(
                        anchor=dict(skill),
                        text=text,
                        context_skills=[
                            dict(other)
                            for other_index, other in enumerate(skills)
                            if other_index != index
                        ],
                        context=context,
                        dry_run=False,
                    ),
                )
            )

    if not pending:
        logger.info("publish_skill_expands: no unique resolved skills to expand")
        return

    try:
        publisher = HubPublisher()
    except Exception:
        logger.exception("skill_expand publisher unavailable; skipping background expand")
        return

    to_publish = _temporary_sample_skill_expands_to_publish(pending)
    logger.info(
        "publish_skill_expands: publishing %s of %s unique skills",
        len(to_publish),
        len(pending),
    )
    for event in to_publish:
        anchor = event.payload.anchor
        try:
            logger.info("publishing skill_expand: %s", event)
            publisher.publish(event)
        except Exception:
            logger.exception(
                "skill_expand publish failed for skill_id=%s name=%r section_key=%s",
                anchor.get("id"),
                anchor.get("name"),
                event.payload.context.get("section_key"),
            )
            continue
        logger.info(
            "skill_expand published event_id=%s skill_id=%s section_key=%s",
            event.id,
            anchor.get("id"),
            event.payload.context.get("section_key"),
        )
