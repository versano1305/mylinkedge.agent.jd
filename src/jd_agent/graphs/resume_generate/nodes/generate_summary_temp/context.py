"""Context for ``basics.summary`` on the temp choices path."""

from __future__ import annotations

from typing import Any

from jd_agent.graphs.resume_generate.nodes.generate_summary_temp.constants import (
    FAKE_STATIC_SKILLS,
)
from jd_agent.shared.resume_metrics import extract_metrics
from jd_agent.shared.summary_grounding import allowed_summary_terms


def build_temp_summary_context(
    *,
    generated: dict[str, Any],
    basics_label: str,
    jd_context: dict[str, Any],
    static_skills: list[dict[str, Any]],
) -> dict[str, Any]:
    """Facts and allow-lists without atoms, allocation, or years_facts."""

    highlights: list[str] = []
    for payload in generated.values():
        if not isinstance(payload, dict):
            continue
        for row in payload.get("highlights") or []:
            if isinstance(row, dict):
                text = str(row.get("text") or "").strip()
                if text:
                    highlights.append(text)

    allowed_terms = allowed_summary_terms(generated, static_skills)
    allowed_numbers: set[str] = set()
    for text in highlights:
        allowed_numbers.update(extract_metrics(text))

    skills_keywords = [
        str(kw).strip()
        for group in static_skills
        if isinstance(group, dict)
        for kw in (group.get("keywords") or [])
        if str(kw).strip()
    ]

    return {
        "label": basics_label,
        "jd_title": str(jd_context.get("title") or ""),
        "jd_company": str(jd_context.get("company_name") or ""),
        "skill_group_labels": [],
        "domain_terms": [],
        "years": {
            "total_years": 0.0,
            "total_years_display": "",
            "per_skill_qualified": [],
            "per_skill_omit": [],
        },
        "flagship_metric": None,
        "highlights": highlights,
        "skills_keywords": skills_keywords,
        "allowed_terms": sorted(allowed_terms),
        "allowed_numbers": sorted(allowed_numbers),
    }


def has_temp_summary_content(context: dict[str, Any]) -> bool:
    return bool(context.get("highlights") or context.get("skills_keywords"))


def default_static_skills() -> list[dict[str, Any]]:
    return [dict(row) for row in FAKE_STATIC_SKILLS]