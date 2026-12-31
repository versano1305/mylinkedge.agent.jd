from jd_agent.graphs.resume_generate.nodes.generate_highlights_from_choices_temp.models import (
    ChoicesGeneratedHighlight,
    ChoicesHighlightGenerationResult,
    ChoicesInstanceBrief,
    CommunityChoice,
    JdSkillChoice,
)
from jd_agent.graphs.resume_generate.nodes.generate_highlights_from_choices_temp.validate import (
    validate_generation,
)

BRIEF = ChoicesInstanceBrief(
    instance_id="exp",
    budget=1,
    choices=[
        CommunityChoice(
            choice_id="c",
            skill_ids=["redis"],
            skill_names=["Redis"],
            tools=["Redis"],
            evidence_texts=["Designed a 3-tier cache with Redis"],
        )
    ],
)


def errors(text: str) -> list[str]:
    highlight = ChoicesGeneratedHighlight(
        action="", challenge_scope="", technical_approach="", result="",
        text=text, skill_ids=["redis"],
    )
    return validate_generation(BRIEF, ChoicesHighlightGenerationResult(highlights=[highlight]))


def test_grounded_bullet_passes() -> None:
    assert errors("Designed a 3-tier cache with Redis.") == []


def test_invented_number_and_dropped_tool_fail() -> None:
    found = errors("Designed a cache that cut load by 40%.")
    assert any("'40'" in e for e in found)
    assert any("Redis" in e for e in found)


def bullet(text: str, skill: str, terms: list[str]) -> ChoicesGeneratedHighlight:
    return ChoicesGeneratedHighlight(
        action="", challenge_scope="", technical_approach="", result="",
        text=text, skill_ids=[skill], jd_terms_used=terms,
    )


def test_bullets_of_one_role_may_not_repeat_a_fact() -> None:
    brief = ChoicesInstanceBrief(
        instance_id="exp",
        budget=2,
        choices=[
            CommunityChoice(
                choice_id=skill, skill_ids=[skill], skill_names=[skill],
                evidence_texts=["Designed a 3-tier cache"],
            )
            for skill in ("a", "b")
        ],
    )
    result = ChoicesHighlightGenerationResult(
        highlights=[
            bullet("Analyzed caching and designed a 3-tier architecture.", "a", []),
            bullet("Built a 3-tier cache.", "b", []),
        ]
    )
    [error] = validate_generation(brief, result)
    assert "3 tier" in error


def test_required_jd_term_must_be_in_the_text() -> None:
    def term(surface: str, weight: float) -> JdSkillChoice:
        return JdSkillChoice(skill_id=surface, surface_form=surface, weight=weight)

    brief = ChoicesInstanceBrief(
        instance_id="exp",
        budget=1,
        choices=[
            CommunityChoice(
                choice_id="c", skill_ids=["a"], skill_names=["a"],
                evidence_texts=["Designed the distributed architecture"],
                jd_skills=[term("distributed systems", 1.0), term("robust", 0.3)],
            )
        ],
    )

    def check(text: str, terms: list[str]) -> list[str]:
        return validate_generation(
            brief, ChoicesHighlightGenerationResult(highlights=[bullet(text, "a", terms)])
        )

    assert check("Designed distributed systems.", ["distributed systems"]) == []
    missing = check("Designed the distributed architecture.", ["distributed systems"])
    assert any("not in the text" in e for e in missing)
    assert any("use at least one" in e for e in missing)
