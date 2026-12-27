"""JD and user skill communities for resume evidence selection."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol

from jd_agent.shared.gap_zones import build_skill_communities
from jd_agent.shared.skill_closures import Edge


@dataclass(frozen=True, slots=True)
class SkillTheme:
    """Louvain community with a display label."""

    id: str
    label: str
    skill_ids: tuple[str, ...]


class EvidenceOccurrence(Protocol):
    skill_id: str
    skill_name: str
    instance_id: str
    parent_instance_id: str | None
    evidence_text: str
    confidence: float


def _theme_from_row(row: dict[str, object]) -> SkillTheme:
    members = row.get("skill_ids")
    ids = tuple(sorted(str(s) for s in members)) if isinstance(members, list) else ()
    label = str(row.get("label") or "")
    if not label and ids:
        label = ids[0]
    return SkillTheme(
        id=str(row.get("id") or ""),
        label=label,
        skill_ids=ids,
    )


def build_jd_themes(
    jd_targets: list[dict[str, Any]],
    edges: list[Edge],
    skill_meta: dict[str, dict[str, str]],
    *,
    d_star: dict[str, float] | None = None,
) -> list[SkillTheme]:
    """Louvain communities over JD target skills listed in the dossier session."""
    member_ids = {
        str(row.get("skill_id") or "").strip()
        for row in jd_targets
        if str(row.get("skill_id") or "").strip() in skill_meta
    }
    member_ids.discard("")
    weights: dict[str, float] = {}
    for row in jd_targets:
        sid = str(row.get("skill_id") or "").strip()
        if sid:
            weights[sid] = float(row.get("weight") or 0.0)
    d_star_use = d_star if d_star is not None else weights
    rows = build_skill_communities(
        member_ids,
        edges,
        skill_meta,
        id_prefix="jd-theme",
        d_star=d_star_use,
    )
    return [_theme_from_row(row) for row in rows]


def build_user_themes_for_subtree(
    skill_ids_in_subtree: set[str],
    edges: list[Edge],
    skill_meta: dict[str, dict[str, str]],
) -> list[SkillTheme]:
    """Louvain on user skills that have evidence under one experience."""
    known = {sid for sid in skill_ids_in_subtree if sid in skill_meta}
    if not known:
        return []
    rows = build_skill_communities(
        known,
        edges,
        skill_meta,
        id_prefix="user-theme",
    )
    return [_theme_from_row(row) for row in rows]


def score_theme_pair(
    user_theme: SkillTheme,
    jd_theme: SkillTheme,
    jd_weights: dict[str, float],
    relevance_fn: Callable[[str, str], float],
) -> float:
    """Sum of relevance(user, jd) * weight(jd) over the Cartesian product."""
    total = 0.0
    for uid in user_theme.skill_ids:
        for jid in jd_theme.skill_ids:
            w = float(jd_weights.get(jid, 0.0))
            if w <= 0.0:
                continue
            total += relevance_fn(uid, jid) * w
    return total


def attach_jd_skills_for_pair(
    user_skill_ids: set[str],
    jd_theme: SkillTheme,
    jd_row_by_id: dict[str, dict[str, Any]],
    relevance_fn: Callable[[str, str], float],
) -> list[dict[str, Any]]:
    """One JD row per theme member; relevance = max over user seeds in the pair."""

    rows: list[dict[str, Any]] = []
    for jid in jd_theme.skill_ids:
        base = jd_row_by_id.get(jid)
        if not base:
            continue
        if not user_skill_ids:
            rel = 0.0
        else:
            rel = max(relevance_fn(uid, jid) for uid in user_skill_ids)
        sentence = base.get("evidence_sentence")
        rows.append(
            {
                "skill_id": jid,
                "weight": round(float(base.get("weight") or 0.0), 4),
                "surface_form": str(
                    base.get("surface_form") or base.get("name") or jid
                ),
                "evidence_sentence": (
                    sentence.strip() if isinstance(sentence, str) else ""
                ),
                "relevance": round(rel, 4),
            }
        )
    rows.sort(
        key=lambda m: (
            -float(m.get("weight") or 0.0),
            -float(m.get("relevance") or 0.0),
        )
    )
    return rows


def occurrence_in_experience(occ: EvidenceOccurrence, experience_id: str) -> bool:
    exp = experience_id.strip()
    cid = str(occ.instance_id or "").strip()
    parent = str(occ.parent_instance_id or "").strip()
    return cid == exp or parent == exp


def skill_ids_with_evidence_in_subtree(
    occurrences: list[EvidenceOccurrence],
    experience_id: str,
) -> set[str]:
    out: set[str] = set()
    for occ in occurrences:
        if not occurrence_in_experience(occ, experience_id):
            continue
        if str(occ.evidence_text or "").strip():
            out.add(occ.skill_id)
    return out


def aggregate_evidence(
    occurrences: list[EvidenceOccurrence],
    skill_ids: set[str],
    experience_id: str,
) -> list[str]:
    """Deduped evidence spans for skills in the subtree, highest confidence first."""
    best_conf: dict[str, tuple[float, str]] = {}
    for occ in occurrences:
        if occ.skill_id not in skill_ids:
            continue
        if not occurrence_in_experience(occ, experience_id):
            continue
        text = str(occ.evidence_text or "").strip()
        if not text:
            continue
        key = text.casefold()
        prev = best_conf.get(key)
        conf = float(occ.confidence)
        if prev is None or conf > prev[0]:
            best_conf[key] = (conf, text)
    return [text for _conf, text in sorted(best_conf.values(), key=lambda p: -p[0])]


def skill_names_for_ids(
    skill_ids: set[str],
    occurrences: list[EvidenceOccurrence],
    skill_meta: dict[str, dict[str, str]],
) -> list[str]:
    """Stable display names aligned with ``skill_ids`` order."""
    name_by_id: dict[str, str] = {}
    for occ in occurrences:
        if occ.skill_id in skill_ids and occ.skill_name.strip():
            name_by_id.setdefault(occ.skill_id, occ.skill_name.strip())
    names: list[str] = []
    for sid in sorted(skill_ids):
        names.append(
            name_by_id.get(sid)
            or str(skill_meta.get(sid, {}).get("name") or sid)
        )
    return names