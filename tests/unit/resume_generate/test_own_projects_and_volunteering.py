from jd_agent.graphs.resume_generate.nodes.allocate.work_instances import (
    bullet_instances,
    experience_instances,
    instance_tense,
)
from jd_agent.graphs.resume_generate.nodes.assemble_and_save.resume_document import (
    build_resume_document,
)
from jd_agent.graphs.resume_generate.nodes.assemble_and_save.trace_document import (
    build_trace_document,
)
from jd_agent.graphs.resume_generate.nodes.generate_summary_temp.briefs import (
    build_temp_briefs_and_allocation,
)
from jd_agent.graphs.resume_generate.nodes.skill_evidence_select_temp.node import (
    _index_occurrences,
)


def instance(iid: str, label: str, parent: str | None = None, **fields) -> dict:
    return {
        "instance_id": iid,
        "node_label": label,
        "parent_instance_id": parent,
        "skills": [],
        **fields,
    }


DOSSIER = {
    "skills": [],
    "instances": [
        instance("side", "Project", name="Campus apps", summary="Built apps."),
        instance("bare", "Project", name="Compiler", summary="Wrote a compiler."),
        instance("vol", "VolunteerExperience", company="Code Club"),
        instance("job", "ExperienceEvent", company="Acme", position="Developer"),
        instance("job-project", "Project", "job", name="Billing"),
        instance(
            "job-project-win",
            "Achievement",
            "job-project",
            skills=[
                {
                    "id": "java",
                    "name": "Java",
                    "skillType": "Tool",
                    "evidence": [{"evidenceText": "Cut billing time with Java"}],
                }
            ],
        ),
    ],
    "volunteer": [
        {
            "node_id": "vol",
            "company_name": "Code Club",
            "position_name": "Mentor",
            "organizationType": "Non-profit",
            "summary": "Taught children.",
        }
    ],
}


def generated(text: str) -> dict:
    return {"highlights": [{"text": text, "atom_ids": ["skill:java"]}]}


def state() -> dict:
    briefs, allocation = build_temp_briefs_and_allocation(DOSSIER, {}, [], [])
    return {
        "briefs": briefs,
        "allocation": allocation.model_dump(),
        "generated": {
            "job": generated("Shipped billing."),
            "vol": generated("Taught Java."),
            "side": generated("Built 3 apps."),
        },
    }


def test_volunteering_and_own_projects_get_bullets_after_jobs() -> None:
    assert [i.instance_id for i in bullet_instances(DOSSIER)] == ["job", "vol", "bare", "side"]
    assert [i.instance_id for i in experience_instances(DOSSIER)] == ["job"]


def test_undated_project_is_written_in_past_tense() -> None:
    tenses = {i.instance_id: instance_tense(i) for i in bullet_instances(DOSSIER)}
    assert tenses["side"] == "past"
    assert tenses["job"] == "present"


def test_achievement_of_a_job_project_counts_for_the_job() -> None:
    [occurrence] = _index_occurrences(DOSSIER, {})
    assert occurrence.parent_instance_id == "job"


def test_resume_has_projects_and_volunteering_with_bullets() -> None:
    resume = build_resume_document(state())
    bare, side = resume["projects"]
    assert side["name"] == "Campus apps"
    assert side["highlights"] == ["Built 3 apps."]
    assert "description" not in side
    assert bare["description"] == "Wrote a compiler."
    [volunteer] = resume["volunteer"]
    assert (volunteer["position"], volunteer["organization"]) == ("Mentor", "Code Club")
    assert volunteer["highlights"] == ["Taught Java."]


def test_trace_lines_match_resume_positions() -> None:
    assert set(build_trace_document(state()).lines) == {
        "work[0].highlights[0]",
        "volunteer[0].highlights[0]",
        "projects[1].highlights[0]",
    }
