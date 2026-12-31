from dataclasses import dataclass

from jd_agent.graphs.resume_generate.nodes.skill_evidence_select_temp.communities import (
    build_evidence_units,
    licensed_jd_skills,
)


@dataclass
class Occ:
    skill_id: str
    evidence_text: str
    source_kind: str = "resume"
    source_id: str = "cv"
    instance_id: str = "exp"
    parent_instance_id: str | None = None
    confidence: float = 1.0

    @property
    def skill_name(self) -> str:
        return self.skill_id.title()


def same_skill(a: str, b: str) -> float:
    return float(a == b)


def jd(skill_id: str, skill_type: str, surface: str) -> dict:
    return {
        "skill_id": skill_id, "skill_type": skill_type, "surface_form": surface, "weight": 1.0
    }


CACHE = "Designed a cache with Redis in front of the database for hot paths"
JD = [jd("sso", "Tool", "SSO"), jd("jd-scaling", "Capability", "scalable")]
RELATED = {("scaling", "jd-scaling"), ("latency", "scaling"), ("capacity", "scaling")}


def test_each_span_backs_one_unit_and_interview_answers_group() -> None:
    units = build_evidence_units(
        [
            Occ("redis", CACHE),
            Occ("caching", CACHE),
            Occ("java", "Wrote Java"),
            Occ("agile", "Ran agile rituals"),
            Occ("sso", "Built SSO", "interview", "answer-1"),
            Occ("jwt", "Validated JWTs", "interview", "answer-1"),
        ],
        "exp",
        JD,
        same_skill,
    )
    assert [u.evidence_texts for u in units] == [
        [CACHE],
        ["Wrote Java", "Ran agile rituals"],
        ["Built SSO", "Validated JWTs"],
    ]
    assert list(units[0].skill_names) == ["redis", "caching"]


def test_context_joins_related_interview_unit_not_resume_line() -> None:
    units = build_evidence_units(
        [
            Occ("scaling", "Mentored on scaling"),
            Occ("scaling", "I split the platform", "interview", "answer-1"),
            Occ("capacity", "and how much CPU each pod needs", "interview", ""),
            Occ("forecasting", "to predict the load", "interview", ""),
            Occ("latency", "Customers need fast responses", "interview", "answer-2"),
        ],
        "exp",
        JD,
        lambda a, b: float(a == b or (a, b) in RELATED),
    )
    assert units[0].evidence_texts == ["Mentored on scaling"]
    assert units[1].evidence_texts == [
        "I split the platform",
        "and how much CPU each pod needs",
        "to predict the load",
        "Customers need fast responses",
    ]


def test_interview_span_restating_a_resume_line_joins_it() -> None:
    line = "Designed a 3-tier caching architecture with Redis to cut database load"
    answer = "after the analysis I designed the new 3 tier caching architecture"
    units = build_evidence_units(
        [
            Occ("caching", answer, "interview", ""),
            Occ("docker", "we used docker on developer stations", "interview", ""),
            Occ("redis", line),
        ],
        "exp",
        JD,
        same_skill,
    )
    assert sorted(sorted(u.evidence_texts) for u in units) == [
        sorted([line, answer]),
        ["we used docker on developer stations"],
    ]


def test_shared_skill_name_does_not_merge_resume_lines() -> None:
    first = "Added role based access control to the admin portal for all bank tenants"
    second = "Audited role based access control in the lending API and closed four gaps"
    name = "Role Based Access Control"
    units = build_evidence_units([Occ(name, first), Occ(name, second)], "exp", JD, same_skill)
    assert [u.evidence_texts for u in units] == [[first], [second]]


def test_licensing_is_concrete_first_and_drops_unsupported_terms() -> None:
    [unit] = build_evidence_units(
        [Occ("scaling", "Scaled services on AWS")], "exp", [], same_skill
    )
    rows = licensed_jd_skills(
        unit,
        [
            jd("scaling", "Capability", "scalable"),
            jd("docker", "Tool", "Docker"),
            jd("aws", "Tool", "AWS"),
            jd("services", "Capability", "scaled services on AWS for our customers"),
        ],
        same_skill,
    )
    assert [r["surface_form"] for r in rows] == ["AWS", "scalable"]
