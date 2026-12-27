"""Minimal ``briefs`` + ``allocation`` for assemble without WU-07/08."""

from __future__ import annotations

from typing import Any

from jd_agent.graphs.resume_generate.models import Allocation, BriefTense, InstanceBrief
from jd_agent.graphs.resume_generate.nodes.allocate.work_instances import (
    experience_instances,
)
from jd_agent.graphs.resume_generate.nodes.build_briefs.static_sections import (
    build_awards,
    build_basics,
    build_certificates,
    build_education,
    build_languages,
    build_publications,
    build_volunteer,
)
from jd_agent.graphs.resume_generate.nodes.generate_summary_temp.constants import (
    FAKE_STATIC_SKILLS,
)


def build_temp_instance_briefs(
    dossier: dict[str, Any],
) -> dict[str, InstanceBrief]:
    """One header brief per experience; no selected atoms."""

    briefs: dict[str, InstanceBrief] = {}
    for inst in experience_instances(dossier):
        tense: BriefTense = "present" if inst.end is None else "past"
        briefs[inst.instance_id] = InstanceBrief(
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
            budget=0,
            tense=tense,
            atoms=[],
        )
    return briefs


def build_temp_briefs_and_allocation(
    dossier: dict[str, Any],
    jd_context: dict[str, Any],
) -> tuple[dict[str, Any], Allocation]:
    instance_briefs = build_temp_instance_briefs(dossier)
    instance_order = [inst.instance_id for inst in experience_instances(dossier)]

    static = {
        "basics": build_basics(dossier, jd_context).model_dump(exclude_none=True),
        "education": [
            e.model_dump(exclude_none=True) for e in build_education(dossier)
        ],
        "certificates": [
            c.model_dump(exclude_none=True) for c in build_certificates(dossier)
        ],
        "languages": [
            lang.model_dump(exclude_none=True) for lang in build_languages(dossier)
        ],
        "awards": [a.model_dump(exclude_none=True) for a in build_awards(dossier)],
        "publications": [
            p.model_dump(exclude_none=True) for p in build_publications(dossier)
        ],
        "volunteer": [
            v.model_dump(exclude_none=True) for v in build_volunteer(dossier)
        ],
        "skills": [dict(row) for row in FAKE_STATIC_SKILLS],
    }

    briefs = {
        "instances": {
            iid: brief.model_dump() for iid, brief in instance_briefs.items()
        },
        "static": static,
    }
    allocation = Allocation(instance_order=instance_order)
    return briefs, allocation