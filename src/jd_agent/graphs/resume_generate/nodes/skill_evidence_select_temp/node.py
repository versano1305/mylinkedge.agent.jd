"""Temporary node — evidence selection for resume bullets.

Splits each job, volunteer role and own project into evidence units, ranks them by supply-closure
relevance to the JD, and emits one choice per unit. A span backs only one
bullet, so bullets never restate each other.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from langchain_core.runnables import RunnableConfig

from jd_agent.graphs.resume_generate.constants import CHOICES_HIGHLIGHT_BUDGET
from jd_agent.graphs.resume_generate.nodes.allocate.work_instances import (
    bullet_instances,
)
from jd_agent.graphs.resume_generate.nodes.skill_evidence_select_temp.communities import (
    EvidenceUnit,
    SkillTheme,
    build_evidence_units,
    build_jd_themes,
    licensed_jd_skills,
    score_theme_pair,
)
from jd_agent.graphs.resume_generate.skill_priority import display_name, is_generic_tool
from jd_agent.graphs.resume_generate.state import ResumeGenerateState
from jd_agent.integrations.skills_graph import get_skills_graph
from jd_agent.shared.evidence import parse_evidence
from jd_agent.shared.gap_zones import central_member_label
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
    source_kind: str = ""
    source_id: str = ""


def skill_evidence_select_temp(
    state: ResumeGenerateState, config: RunnableConfig
) -> dict[str, Any]:
    """Rank evidence units per experience; write ``choices_by_instance``."""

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

    for inst in bullet_instances(dossier):
        exp_id = inst.instance_id
        units = build_evidence_units(occurrences, exp_id, ranked_jd, relevance)

        ranked: list[tuple[float, EvidenceUnit, SkillTheme]] = []
        for unit in units:
            scores = [
                (score_theme_pair(unit.skill_names, theme, jd_weights, relevance), theme)
                for theme in jd_themes
            ]
            best_theme = max(scores, key=lambda row: row[0])[1]
            total = sum(score for score, _ in scores) + sum(
                row["weight"]
                for row in licensed_jd_skills(unit, ranked_jd, relevance)
                if row["skill_type"] == "Tool" and row["skill_id"] not in unit.skill_names
            )
            ranked.append((total, unit, best_theme))
        ranked.sort(key=lambda row: row[0], reverse=True)

        choices: list[dict[str, Any]] = []
        for index, (score, unit, jd_theme) in enumerate(ranked):
            unit_id = f"evidence-{index}"
            choices.append(
                {
                    "choice_id": f"{jd_theme.id}:{unit_id}",
                    "jd_theme_id": jd_theme.id,
                    "jd_theme_label": jd_theme.label,
                    "user_theme_id": unit_id,
                    "user_theme_label": central_member_label(
                        list(unit.skill_names), edges, skill_meta
                    ),
                    "skill_ids": list(unit.skill_names),
                    "skill_names": list(unit.skill_names.values()),
                    "tools": [
                        display_name(name)
                        for sid, name in unit.skill_names.items()
                        if skill_meta.get(sid, {}).get("skillType") == "Tool"
                        and not is_generic_tool(name, unit.evidence_texts)
                    ],
                    "evidence_texts": unit.evidence_texts,
                    "jd_skills": licensed_jd_skills(unit, ranked_jd, relevance),
                    "score": round(score, 4),
                }
            )

        if choices:
            choices_by_instance[exp_id] = choices[:CHOICES_HIGHLIGHT_BUDGET]
            trace_by_experience[exp_id] = {
                "evidence_units": [
                    {
                        "id": choice["user_theme_id"],
                        "label": choice["user_theme_label"],
                        "skill_ids": choice["skill_ids"],
                        "jd_theme_id": choice["jd_theme_id"],
                        "score": choice["score"],
                        "selected": index < CHOICES_HIGHLIGHT_BUDGET,
                    }
                    for index, choice in enumerate(choices)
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

    parents = {inst["instance_id"]: inst["parent_instance_id"] for inst in raw_instances}
    occurrences: list[_Occurrence] = []
    for inst in raw_instances:
        if not isinstance(inst, dict):
            continue
        instance_id = str(inst.get("instance_id") or "").strip()
        if not instance_id:
            continue
        node_label = str(inst.get("node_label") or "")
        # Achievements of a project belong to the entry that owns the project.
        parent_id = parents[instance_id]
        while parents.get(parent_id):
            parent_id = parents[parent_id]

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
                        source_kind=str(entry.get("sourceKind") or ""),
                        source_id=str(entry.get("sourceDocumentId") or ""),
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