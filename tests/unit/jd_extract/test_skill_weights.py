from jd_agent.graphs.jd_extract.nodes.extract_jd_info import node, skill_weights
from jd_agent.graphs.jd_extract.nodes.extract_jd_info.skill_weights import SkillLabel, SkillLabels
from jd_agent.integrations.supabase.jd_repository import JobDescription

CLOUD = "Strong hands-on experience with a major public cloud (AWS is a plus) and Kubernetes."
INTRO = "You will work with Kubernetes."


def mention(name: str, sentence: str) -> dict:
    return {"id": name, "name": name, "surface_form": name, "evidence_sentence": sentence}


def run(monkeypatch, labels: list[SkillLabel]) -> dict[str, dict]:
    """Weigh and merge the mentions; return the saved skills by name."""
    monkeypatch.setattr(skill_weights, "label_skills", lambda *_: SkillLabels(labels=labels))
    monkeypatch.setattr(node, "publish_skill_linked_from_state", lambda *_, **__: None)
    state = {
        "jd_id": "jd",
        "jd": JobDescription(id="jd"),
        "jd_text": f"{INTRO}\n{CLOUD}",
        "section_skill_results": [
            {"section_key": "role_overview", "skills": [mention("Kubernetes", INTRO)]},
            {
                "section_key": "requirements",
                "skills": [mention(n, CLOUD) for n in ("Public Cloud", "AWS", "Kubernetes")],
            },
        ],
    }
    weighed = skill_weights.weigh_skills(state, {})
    state["section_skill_results"] = weighed["section_skill_results"].value
    skills = node.save_jd_skills(state, {})["jd"].skills
    assert len(skills) == 3
    return {skill.name: skill.model_dump() for skill in skills}


def label(index: int, level: str, substitutable: bool = False) -> SkillLabel:
    return SkillLabel(index=index, level=level, substitutable=substitutable)


def test_skills_in_one_sentence_get_their_own_weight(monkeypatch) -> None:
    saved = run(
        monkeypatch,
        [
            label(0, "supporting"),
            label(1, "required"),
            label(2, "preferred", True),
            label(3, "required"),
        ],
    )
    assert (saved["Public Cloud"]["weight"], saved["Public Cloud"]["substitutable"]) == (1.0, False)
    assert (saved["AWS"]["weight"], saved["AWS"]["substitutable"]) == (0.5, True)


def test_strongest_mention_wins(monkeypatch) -> None:
    saved = run(monkeypatch, [label(0, "supporting"), label(3, "required")])
    assert saved["Kubernetes"]["importance"] == 1.0
    assert saved["Kubernetes"]["evidence_sentence"] == CLOUD


def test_tie_keeps_the_requirement_as_evidence(monkeypatch) -> None:
    saved = run(monkeypatch, [label(0, "required"), label(3, "required")])
    assert saved["Kubernetes"]["evidence_sentence"] == CLOUD


def test_unlabelled_skill_gets_the_default_weight(monkeypatch) -> None:
    saved = run(monkeypatch, [])["Public Cloud"]
    assert (saved["weight"], saved["substitutable"]) == (skill_weights.DEFAULT_WEIGHT, False)


def test_required_but_replaceable_skill_weighs_less() -> None:
    assert skill_weights.label_weight(label(0, "required", True)) < skill_weights.label_weight(
        label(0, "required")
    )
