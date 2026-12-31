from jd_agent.graphs.resume_generate.nodes.generate_summary_temp.skills import (
    build_typed_skills,
    evidenced_groups,
)
from jd_agent.graphs.resume_generate.skill_priority import display_name, is_generic_tool


def skill(name: str, skill_type: str, text: str = "") -> dict:
    evidence = [{"evidenceText": text}] if text else []
    return {"id": name, "name": name, "skillType": skill_type, "evidence": evidence}


def jd(name: str, skill_type: str, weight: float = 1.0, surface: str = "") -> dict:
    return {
        "skill_id": name,
        "name": name,
        "skill_type": skill_type,
        "surface_form": surface or name,
        "weight": weight,
    }


DOSSIER = {
    "instances": [
        {
            "skills": [
                skill("Fintech", "Domain", "Built Redis caching for fintech"),
                skill("Backend", "Capability", "Built Redis caching for fintech"),
                skill("Leadership", "Capability", "Led five engineers on AWS"),
                skill("Redis", "Tool", "Built Redis caching for fintech"),
                skill("Java (Programming Language)", "Tool", "Wrote Java"),
                skill("RabbitMQ", "Tool"),
            ]
        }
    ],
    "skills": [
        skill("Kafka", "Tool"),
        skill("Escalation", "Capability"),
        skill("Mentoring", "Capability"),
    ],
}


def groups(domains: list[dict]) -> dict[str, list[str]]:
    targets = [
        jd("Leadership", "Capability"),
        jd("Escalation", "Capability"),
        jd("Java (Programming Language)", "Tool", surface="Java"),
        jd("Amazon Web Services", "Tool", surface="AWS"),
        jd("Python", "Tool"),
    ]
    rows, _ = build_typed_skills(DOSSIER, targets, domains)
    return {row["name"]: row["keywords"] for row in rows}


def test_tools_lead_and_broad_skills_the_job_does_not_name_are_left_out() -> None:
    result = groups([])
    assert list(result) == ["Tools & Technologies", "Core Competencies"]
    assert result["Tools & Technologies"] == ["Java", "AWS", "Redis", "RabbitMQ", "Kafka"]
    assert result["Core Competencies"] == ["Leadership", "Escalation"]


def test_domain_is_listed_only_when_required() -> None:
    assert "Domain Knowledge" not in groups([jd("Fintech", "Domain", 0.3)])
    assert groups([jd("Fintech", "Domain", 1.0)])["Domain Knowledge"] == ["Fintech"]


def test_summary_gets_only_evidenced_skills() -> None:
    rows, sources = build_typed_skills(DOSSIER, [], [])
    assert sources["Kafka"] == []
    assert evidenced_groups(rows, sources) == [
        {"name": "Tools & Technologies", "keywords": ["Redis", "Java"]}
    ]


def test_job_term_covering_two_skills_is_not_claimed_for_one() -> None:
    targets = [
        jd("Redis", "Tool", surface="Redis/Memcached"),
        jd("Memcached", "Tool", surface="Redis/Memcached"),
    ]
    rows, _ = build_typed_skills(DOSSIER, targets, [])
    assert rows[0]["keywords"][0] == "Redis"
    assert not any("Memcached" in keyword for keyword in rows[0]["keywords"])


def test_names() -> None:
    assert display_name("Java (Programming Language)") == "Java"
    assert display_name("Single Sign-On (SSO)") == "Single Sign-On (SSO)"
    assert is_generic_tool("Web Applications", ["Built internal web applications"])
    assert not is_generic_tool("JSON Web Token (JWT)", ["mapped into JWTs, token expiration"])
