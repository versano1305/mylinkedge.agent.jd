"""JD skill communities and candidate evidence units for resume selection."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any, Protocol

from jd_agent.graphs.resume_generate.constants import (
    JD_TERM_MAX_WORDS,
    LICENSE_TAU,
    STANDALONE_EVIDENCE_MIN_WORDS,
)
from jd_agent.graphs.resume_generate.skill_priority import mentions, skill_type_rank
from jd_agent.shared.gap_zones import build_skill_communities
from jd_agent.shared.skill_closures import Edge
from jd_agent.shared.text_similarity import shared_phrases


@dataclass(frozen=True, slots=True)
class SkillTheme:
    """Louvain community with a display label."""

    id: str
    label: str
    skill_ids: tuple[str, ...]


@dataclass(slots=True)
class EvidenceUnit:
    """Evidence spans that back a single bullet, with the skills they prove."""

    skill_names: dict[str, str]
    evidence_texts: list[str]
    source_kind: str


class EvidenceOccurrence(Protocol):
    skill_id: str
    skill_name: str
    instance_id: str
    parent_instance_id: str | None
    evidence_text: str
    confidence: float
    source_kind: str
    source_id: str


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


def _unit_key(occ: EvidenceOccurrence) -> str:
    """Interview spans from one answer tell one story; full resume lines stand alone."""
    if occ.source_kind == "interview" and occ.source_id:
        return f"interview:{occ.source_id}"
    if occ.source_kind == "interview" and occ.evidence_text[:1].islower():
        return "interview:fragments"  # pieces of a split answer, stored without its id
    if (
        occ.source_kind == "resume"
        and len(occ.evidence_text.split()) < STANDALONE_EVIDENCE_MIN_WORDS
    ):
        return "resume:short-lines"
    return f"text:{occ.evidence_text.casefold()}"


def _join_restatements(
    key_by_text: dict[str, str],
    spans: list[EvidenceOccurrence],
    jd_rows: list[dict[str, Any]],
) -> None:
    """Move spans that restate a full resume line into that line's unit."""
    vocabulary = {occ.skill_name for occ in spans} | {row["surface_form"] for row in jd_rows}
    lines = dict.fromkeys(
        occ.evidence_text.casefold()
        for occ in spans
        if occ.source_kind == "resume"
        and key_by_text[occ.evidence_text.casefold()].startswith("text:")
    )
    for text in key_by_text:
        for line in lines:
            if line == text:
                break  # only earlier lines can absorb a resume line
            if shared_phrases(text, line, ignore=vocabulary):
                key_by_text[text] = key_by_text[line]
                break


def build_evidence_units(
    occurrences: list[EvidenceOccurrence],
    experience_id: str,
    jd_rows: list[dict[str, Any]],
    relevance_fn: Callable[[str, str], float],
) -> list[EvidenceUnit]:
    """Split one experience's evidence into units, each span in exactly one unit."""
    spans = [
        occ
        for occ in occurrences
        if occ.evidence_text and occurrence_in_experience(occ, experience_id)
    ]
    key_by_text: dict[str, str] = {}
    for occ in sorted(spans, key=lambda o: not o.source_id):
        key_by_text.setdefault(occ.evidence_text.casefold(), _unit_key(occ))
    _join_restatements(key_by_text, spans, jd_rows)

    texts: dict[str, dict[str, str]] = defaultdict(dict)
    skills: dict[str, dict[str, str]] = defaultdict(dict)
    source_kinds: dict[str, str] = {}
    for occ in spans:
        folded = occ.evidence_text.casefold()
        key = key_by_text[folded]
        texts[key].setdefault(folded, occ.evidence_text)
        skills[key].setdefault(occ.skill_id, occ.skill_name)
        if key not in source_kinds or occ.source_kind == "resume":
            source_kinds[key] = occ.source_kind

    units = {
        key: EvidenceUnit(
            skill_names=skills[key],
            evidence_texts=list(texts[key].values()),
            source_kind=source_kinds[key],
        )
        for key in texts
    }
    return _attach_context(list(units.values()), jd_rows, relevance_fn)


def _attach_context(
    units: list[EvidenceUnit],
    jd_rows: list[dict[str, Any]],
    relevance_fn: Callable[[str, str], float],
) -> list[EvidenceUnit]:
    """Fold interview context into the most related interview unit.

    Context is a mid-sentence fragment, or an answer that supports no JD term,
    such as a stated requirement. Neither describes an accomplishment alone.
    """

    def is_context(unit: EvidenceUnit) -> bool:
        return unit.source_kind == "interview" and (
            all(text[:1].islower() for text in unit.evidence_texts)
            or not licensed_jd_skills(unit, jd_rows, relevance_fn)
        )

    context = [u for u in units if is_context(u)]
    whole = [u for u in units if u not in context]
    leftover: list[EvidenceUnit] = []
    for unit in context:
        scored = [
            (max(relevance_fn(c, w) for c in unit.skill_names for w in target.skill_names), target)
            for target in whole
            if target.source_kind == "interview"
        ]
        score, target = max(scored, key=lambda row: row[0], default=(0.0, None))
        if target is None or score <= 0.0:
            leftover.append(unit)
            continue
        target.skill_names.update(unit.skill_names)
        target.evidence_texts.extend(unit.evidence_texts)
    return whole + leftover


def score_theme_pair(
    user_skill_ids: Iterable[str],
    jd_theme: SkillTheme,
    jd_weights: dict[str, float],
    relevance_fn: Callable[[str, str], float],
) -> float:
    """Sum of relevance(user, jd) * weight(jd) over the Cartesian product."""
    total = 0.0
    for uid in user_skill_ids:
        for jid in jd_theme.skill_ids:
            w = float(jd_weights.get(jid, 0.0))
            if w <= 0.0:
                continue
            total += relevance_fn(uid, jid) * w
    return total


def licensed_jd_skills(
    unit: EvidenceUnit,
    jd_rows: list[dict[str, Any]],
    relevance_fn: Callable[[str, str], float],
) -> list[dict[str, Any]]:
    """JD terms this evidence supports: held, implied at ``LICENSE_TAU``, or verbatim.

    Ordered by skill type, so concrete tools come before broad capabilities.
    """
    evidence = " ".join(unit.evidence_texts)
    rows: list[dict[str, Any]] = []
    for base in jd_rows:
        surface = str(base["surface_form"])
        if len(surface.split()) > JD_TERM_MAX_WORDS:
            continue
        rel = max(relevance_fn(uid, base["skill_id"]) for uid in unit.skill_names)
        if mentions(evidence, surface):
            rel = 1.0
        if rel < LICENSE_TAU:
            continue
        rows.append(
            {
                "skill_id": base["skill_id"],
                "skill_type": base["skill_type"],
                "weight": round(float(base["weight"]), 4),
                "surface_form": surface,
                "evidence_sentence": str(base.get("evidence_sentence") or "").strip(),
                "relevance": round(rel, 4),
            }
        )
    rows.sort(
        key=lambda m: (skill_type_rank(m["skill_type"]), -m["weight"], -m["relevance"])
    )
    return rows


def occurrence_in_experience(occ: EvidenceOccurrence, experience_id: str) -> bool:
    exp = experience_id.strip()
    cid = str(occ.instance_id or "").strip()
    parent = str(occ.parent_instance_id or "").strip()
    return cid == exp or parent == exp
