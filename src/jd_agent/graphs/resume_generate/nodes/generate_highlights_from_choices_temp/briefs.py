"""Build ExperienceEvent briefs from experience-keyed community choices."""

from __future__ import annotations

from typing import Any

from jd_agent.graphs.resume_generate.constants import (
    CHOICES_HIGHLIGHT_BUDGET,
    CHOICES_TARGET_JD_SKILLS,
)
from jd_agent.graphs.resume_generate.models import BriefTense
from jd_agent.graphs.resume_generate.nodes.allocate.work_instances import (
    experience_instances,
)
from jd_agent.graphs.resume_generate.nodes.generate_highlights_from_choices_temp.instance_summaries import (
    attach_experience_instance_summaries,
)
from jd_agent.graphs.resume_generate.nodes.generate_highlights_from_choices_temp.models import (
    ChoicesInstanceBrief,
    CommunityChoice,
    JdSkillChoice,
)


def _jd_rows(raw: list[Any]) -> list[JdSkillChoice]:
    out: list[JdSkillChoice] = []
    for row in raw:
        if not isinstance(row, dict):
            continue
        jid = str(row.get("skill_id") or "").strip()
        if not jid:
            continue
        sentence = row.get("evidence_sentence")
        out.append(
            JdSkillChoice(
                skill_id=jid,
                surface_form=str(row.get("surface_form") or ""),
                evidence_sentence=(
                    sentence.strip() if isinstance(sentence, str) else ""
                ),
                weight=float(row.get("weight") or 0.0),
                relevance=float(row.get("relevance") or 0.0),
            )
        )
    return out


def _community_choice(raw: dict[str, Any]) -> CommunityChoice | None:
    choice_id = str(raw.get("choice_id") or "").strip()
    if not choice_id:
        return None
    evidence_texts = [
        str(t).strip()
        for t in (raw.get("evidence_texts") or [])
        if isinstance(t, str) and str(t).strip()
    ]
    if not evidence_texts:
        return None
    skill_ids = [
        str(s).strip()
        for s in (raw.get("skill_ids") or [])
        if str(s).strip()
    ]
    skill_names = [str(n) for n in (raw.get("skill_names") or [])]
    return CommunityChoice(
        choice_id=choice_id,
        jd_theme_id=str(raw.get("jd_theme_id") or ""),
        jd_theme_label=str(raw.get("jd_theme_label") or ""),
        user_theme_id=str(raw.get("user_theme_id") or ""),
        user_theme_label=str(raw.get("user_theme_label") or ""),
        skill_ids=skill_ids,
        skill_names=skill_names,
        evidence_texts=evidence_texts,
        jd_skills=_jd_rows(list(raw.get("jd_skills") or [])),
        score=float(raw.get("score") or 0.0),
    )


def choices_for_experience(
    experience_id: str,
    choices_by_instance: dict[str, list[dict[str, Any]]],
) -> list[CommunityChoice]:
    rows = choices_by_instance.get(experience_id) or []
    if not isinstance(rows, list):
        return []
    out: list[CommunityChoice] = []
    for raw in rows:
        if not isinstance(raw, dict):
            continue
        choice = _community_choice(raw)
        if choice is not None:
            out.append(choice)
    return out


_TARGET_RELEVANCE_DECAY = 3


def _discounted_target_relevance(choice: CommunityChoice) -> float:
    """Relevance score r1 + r2/3 + r3/9 + … over JD rows with a surface form."""
    relevances = sorted(
        (jd.relevance for jd in choice.jd_skills if jd.surface_form.strip()),
        reverse=True,
    )[:CHOICES_TARGET_JD_SKILLS]
    total = 0.0
    weight = 1.0
    for relevance in relevances:
        total += relevance * weight
        weight /= _TARGET_RELEVANCE_DECAY
    return total


def limit_choices_to_budget(
    choices: list[CommunityChoice],
) -> list[CommunityChoice]:
    """Keep community choices with the strongest JD relevance, capped."""
    evidenced = [c for c in choices if c.evidence_texts]
    evidenced.sort(
        key=lambda choice: (_discounted_target_relevance(choice), choice.score),
        reverse=True,
    )
    return evidenced[:CHOICES_HIGHLIGHT_BUDGET]


def build_choices_instance_briefs(
    dossier: dict[str, Any],
    choices_by_instance: dict[str, list[dict[str, Any]]],
    *,
    user_id: str = "",
) -> dict[str, ChoicesInstanceBrief]:
    """One brief per experience from pre-ranked community choices."""

    briefs: dict[str, ChoicesInstanceBrief] = {}
    for inst in experience_instances(dossier):
        choices = limit_choices_to_budget(
            choices_for_experience(inst.instance_id, choices_by_instance)
        )
        tense: BriefTense = "present" if inst.end is None else "past"
        briefs[inst.instance_id] = ChoicesInstanceBrief(
            instance_id=inst.instance_id,
            company=inst.company,
            position=inst.position,
            startDate=inst.start,
            endDate=inst.end,
            location=inst.location,
            employmentType=inst.employment_type,
            teamSize=inst.team_size,
            industry=inst.industry,
            company_description=inst.company_description,
            budget=len(choices),
            tense=tense,
            choices=choices,
        )
    return attach_experience_instance_summaries(briefs, user_id)