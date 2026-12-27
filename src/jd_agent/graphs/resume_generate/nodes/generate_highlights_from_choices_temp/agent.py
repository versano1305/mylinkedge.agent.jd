"""LLM agent for one instance's choices-based highlights."""

from __future__ import annotations

from langchain_core.runnables import RunnableConfig

from jd_agent.graphs.resume_generate.constants import (
    HIGHLIGHT_IN_NODE_RETRIES,
    HIGHLIGHT_LLM_TEMPERATURE,
)
from jd_agent.graphs.resume_generate.nodes.generate_highlights_from_choices_temp.models import (
    ChoicesHighlightGenerationResult,
    ChoicesInstanceBrief,
)
from jd_agent.graphs.resume_generate.nodes.generate_highlights_from_choices_temp.prompts import (
    DEFAULT_SYSTEM_PROMPT,
    build_user_message,
)
from jd_agent.graphs.resume_generate.nodes.generate_highlights_from_choices_temp.validate import (
    resolve_highlight_skill_ids,
    validate_generation,
)
from jd_agent.shared.structured_llm import (
    build_structured_agent,
    invoke_structured_agent,
)

_AGENT: object | None = None


def _get_agent() -> object:
    global _AGENT
    if _AGENT is None:
        _AGENT = build_structured_agent(
            system_prompt=DEFAULT_SYSTEM_PROMPT,
            response_format=ChoicesHighlightGenerationResult,
            name="resume-highlight-from-choices-generator",
            temperature=HIGHLIGHT_LLM_TEMPERATURE,
        )
    return _AGENT


def generate_for_choices_brief(
    brief: ChoicesInstanceBrief,
    *,
    config: RunnableConfig | None = None,
) -> ChoicesHighlightGenerationResult:
    """Call the LLM with validation-driven in-node retries."""
    agent = _get_agent()
    validation_errors: list[str] | None = None
    last_result: ChoicesHighlightGenerationResult | None = None
    attempts = 1 + HIGHLIGHT_IN_NODE_RETRIES

    for _ in range(attempts):
        user_message = build_user_message(
            brief,
            validation_errors=validation_errors,
        )
        last_result = resolve_highlight_skill_ids(
            brief,
            invoke_structured_agent(
                agent,
                user_message,
                ChoicesHighlightGenerationResult,
                config,
            ),
        )
        validation_errors = validate_generation(brief, last_result)
        if not validation_errors:
            return last_result

    assert last_result is not None
    joined = "; ".join(validation_errors or [])
    error = (
        f"choices highlight generation failed validation for instance "
        f"{brief.instance_id}: {joined}"
    )
    print(error)
    return last_result
    # raise ValueError(
    #     f"choices highlight generation failed validation for instance "
    #     f"{brief.instance_id}: {joined}"
    # )