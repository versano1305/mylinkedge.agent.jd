from jd_agent.graphs.resume_generate.nodes.generate_highlights_from_choices_temp import agent
from jd_agent.graphs.resume_generate.nodes.generate_highlights_from_choices_temp.models import (
    ChoicesGeneratedHighlight,
    ChoicesHighlightGenerationResult,
    ChoicesInstanceBrief,
    CommunityChoice,
)

BRIEF = ChoicesInstanceBrief(
    instance_id="exp",
    budget=1,
    choices=[
        CommunityChoice(
            choice_id="c", skill_ids=["a"], skill_names=["a"], evidence_texts=["Built a cache"]
        )
    ],
)


def run(monkeypatch, texts: list[str]) -> tuple[str, list[str]]:
    messages: list[str] = []

    def invoke(_agent, message, *_args):
        text = texts[len(messages)]
        messages.append(message)
        highlight = ChoicesGeneratedHighlight(
            action="", challenge_scope="", technical_approach="", result="",
            text=text, skill_ids=["a"],
        )
        return ChoicesHighlightGenerationResult(highlights=[highlight])

    monkeypatch.setattr(agent, "_get_agent", lambda: None)
    monkeypatch.setattr(agent, "invoke_structured_agent", invoke)
    return agent.generate_for_choices_brief(BRIEF).highlights[0].text, messages


def test_retry_shows_the_previous_bullets(monkeypatch) -> None:
    text, messages = run(monkeypatch, ["Built 7 caches.", "Built a cache."])
    assert text == "Built a cache."
    assert "highlight[0]: Built 7 caches." in messages[1]


def test_least_flawed_attempt_wins_when_all_fail(monkeypatch) -> None:
    text, _ = run(monkeypatch, ["Built 7 and 8.", "Built 7.", "Built 7, 8 and 9."])
    assert text == "Built 7."
