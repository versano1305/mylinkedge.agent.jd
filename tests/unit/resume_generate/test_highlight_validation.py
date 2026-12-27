from jd_agent.graphs.resume_generate.nodes.generate_highlights_from_choices_temp.models import (
    ChoicesGeneratedHighlight,
    ChoicesHighlightGenerationResult,
    ChoicesInstanceBrief,
    CommunityChoice,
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
