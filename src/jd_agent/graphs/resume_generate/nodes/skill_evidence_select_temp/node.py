"""Temporary node — JD/user community evidence selection.

Builds Louvain communities over JD targets and per-experience user skills,
ranks theme pairs by supply-closure relevance, and emits experience-scoped
community choices with aggregated evidence spans.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from langchain_core.runnables import RunnableConfig

from jd_agent.graphs.resume_generate.constants import CHOICES_HIGHLIGHT_BUDGET
from jd_agent.graphs.resume_generate.nodes.allocate.work_instances import (
    experience_instances,
)
from jd_agent.graphs.resume_generate.nodes.skill_evidence_select_temp.communities import (
    SkillTheme,
    aggregate_evidence,
    attach_jd_skills_for_pair,
    build_jd_themes,
    build_user_themes_for_subtree,
    score_theme_pair,
    skill_ids_with_evidence_in_subtree,
    skill_names_for_ids,
)
from jd_agent.graphs.resume_generate.state import ResumeGenerateState
from jd_agent.integrations.skills_graph import get_skills_graph
from jd_agent.shared.evidence import parse_evidence
from jd_agent.shared.skill_closures import (
    make_is_domain,
    supply_closure_noisy_or,
    supply_fanout,
)


@dataclass(frozen=True, slots=True)
class _Occurrence:
    skill_id: str
    skill_name: str
    instance_id: str
    node_label: str
    parent_instance_id: str | None
    evidence_text: str
    confidence: float


def skill_evidence_select_temp(
    state: ResumeGenerateState, config: RunnableConfig
) -> dict[str, Any]:
    """Match JD and user communities per experience; write ``choices_by_instance``."""

    _ = config
    dossier = state.get("dossier")
    if not isinstance(dossier, dict):
        raise ValueError("dossier is required before skill_evidence_select_temp")

    jd_targets = list(state.get("jd_targets") or [])
    if not jd_targets:
        raise ValueError("jd_targets is required before skill_evidence_select_temp")

    graph = get_skills_graph()
    skill_meta: dict[str, dict[str, str]] = {
        nid: {"name": node.name, "skillType": node.skill_type}
        for nid, node in graph.nodes.items()
    }
    edges = [(e.source, e.target, e.type) for e in graph.edges]
    is_domain = make_is_domain(skill_meta)
    fanout = supply_fanout(edges, is_domain)

    occurrences = _index_occurrences(dossier, skill_meta)
    ranked_jd = sorted(jd_targets, key=lambda row: -float(row.get("weight") or 0.0))
    jd_row_by_id = {
        str(row["skill_id"]): row for row in ranked_jd if str(row.get("skill_id") or "")
    }
    jd_weights = {
        sid: float(row.get("weight") or 0.0) for sid, row in jd_row_by_id.items()
    }
    d_star_jd = dict(jd_weights)
    jd_themes = build_jd_themes(jd_targets, edges, skill_meta, d_star=d_star_jd)

    supply_cache: dict[str, dict[str, float]] = {}

    def relevance(user_skill: str, jd_skill: str) -> float:
        if user_skill == jd_skill:
            return 1.0
        if user_skill not in supply_cache:
            if user_skill not in skill_meta:
                supply_cache[user_skill] = {}
            else:
                supply_cache[user_skill] = supply_closure_noisy_or(
                    {user_skill: 1.0}, edges, is_domain, fanout=fanout
                )
        return float(supply_cache[user_skill].get(jd_skill, 0.0))

    choices_by_instance: dict[str, list[dict[str, Any]]] = {}
    trace_by_experience: dict[str, Any] = {}

    for inst in experience_instances(dossier):
        exp_id = inst.instance_id
        evidenced_ids = skill_ids_with_evidence_in_subtree(occurrences, exp_id)
        if not evidenced_ids:
            continue
        user_themes = build_user_themes_for_subtree(evidenced_ids, edges, skill_meta)
        if not jd_themes or not user_themes:
            continue

        ranked_pairs: list[tuple[float, SkillTheme, SkillTheme]] = []
        for user_theme in user_themes:
            for jd_theme in jd_themes:
                score = score_theme_pair(
                    user_theme, jd_theme, jd_weights, relevance
                )
                if score > 0.0:
                    ranked_pairs.append((score, user_theme, jd_theme))
        ranked_pairs.sort(key=lambda row: -row[0])

        instance_choices: list[dict[str, Any]] = []
        for score, user_theme, jd_theme in ranked_pairs:
            if len(instance_choices) >= CHOICES_HIGHLIGHT_BUDGET:
                break
            members = {sid for sid in user_theme.skill_ids if sid in evidenced_ids}
            if not members:
                continue
            evidence_texts = aggregate_evidence(occurrences, members, exp_id)
            if not evidence_texts:
                continue
            jd_skills = attach_jd_skills_for_pair(
                members, jd_theme, jd_row_by_id, relevance
            )
            choice_id = f"{jd_theme.id}:{user_theme.id}"
            instance_choices.append(
                {
                    "choice_id": choice_id,
                    "jd_theme_id": jd_theme.id,
                    "jd_theme_label": jd_theme.label,
                    "user_theme_id": user_theme.id,
                    "user_theme_label": user_theme.label,
                    "skill_ids": sorted(members),
                    "skill_names": skill_names_for_ids(
                        members, occurrences, skill_meta
                    ),
                    "evidence_texts": evidence_texts,
                    "jd_skills": jd_skills,
                    "score": round(score, 4),
                }
            )

        if instance_choices:
            choices_by_instance[exp_id] = instance_choices
            trace_by_experience[exp_id] = {
                "user_themes": [
                    {"id": t.id, "label": t.label, "skill_ids": list(t.skill_ids)}
                    for t in user_themes
                ],
                "ranked_pairs": [
                    {
                        "score": round(s, 4),
                        "user_theme_id": ut.id,
                        "jd_theme_id": jt.id,
                    }
                    for s, ut, jt in ranked_pairs[:20]
                ],
            }

    return {
        "choices_by_instance": choices_by_instance,
        "skill_evidence_selection": {
            "jd_themes": [
                {"id": t.id, "label": t.label, "skill_ids": list(t.skill_ids)}
                for t in jd_themes
            ],
            "per_experience": trace_by_experience,
        },
    }


def _index_occurrences(
    dossier: dict[str, Any],
    skill_meta: dict[str, dict[str, str]],
) -> list[_Occurrence]:
    """Walk instance skills and emit one row per evidence span."""

    raw_instances = dossier.get("instances") or []
    if not isinstance(raw_instances, list):
        return []

    occurrences: list[_Occurrence] = []
    for inst in raw_instances:
        if not isinstance(inst, dict):
            continue
        instance_id = str(inst.get("instance_id") or "").strip()
        if not instance_id:
            continue
        node_label = str(inst.get("node_label") or "")
        parent = inst.get("parent_instance_id")
        parent_id = str(parent).strip() if parent else None

        skills = inst.get("skills") or []
        if not isinstance(skills, list):
            continue
        for skill in skills:
            if not isinstance(skill, dict):
                continue
            skill_id = str(skill.get("id") or "").strip()
            if not skill_id:
                continue
            skill_name = str(
                skill.get("name") or skill_meta.get(skill_id, {}).get("name") or ""
            )

            parsed = _evidence_entries(skill)

            if not parsed:
                occurrences.append(
                    _Occurrence(
                        skill_id=skill_id,
                        skill_name=skill_name,
                        instance_id=instance_id,
                        node_label=node_label,
                        parent_instance_id=parent_id,
                        evidence_text="",
                        confidence=0.0,
                    )
                )
                continue

            seen_text: set[str] = set()
            for entry in parsed:
                if not isinstance(entry, dict):
                    continue
                text = str(entry.get("evidenceText") or "").strip()
                dedupe_key = text.casefold()
                if dedupe_key in seen_text:
                    continue
                seen_text.add(dedupe_key)
                conf = entry.get("confidence", 0.0)
                if not isinstance(conf, (int, float)):
                    conf = 0.0
                occurrences.append(
                    _Occurrence(
                        skill_id=skill_id,
                        skill_name=skill_name,
                        instance_id=instance_id,
                        node_label=node_label,
                        parent_instance_id=parent_id,
                        evidence_text=text,
                        confidence=float(conf),
                    )
                )

    return occurrences


def _evidence_entries(skill: dict[str, Any]) -> list[dict[str, Any]]:
    """Normalize dossier skill evidence into plain dict rows."""

    raw = skill.get("evidence")
    if not raw:
        return []
    if isinstance(raw, list):
        rows: list[dict[str, Any]] = []
        for item in raw:
            if isinstance(item, dict):
                rows.append(item)
            elif hasattr(item, "model_dump"):
                rows.append(item.model_dump())
        if rows:
            return rows
    parsed = parse_evidence(raw)  # type: ignore[arg-type]
    return [entry.model_dump() for entry in parsed]