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
    """Call the LLM, retrying on validation errors; keep the attempt with the fewest."""
    agent = _get_agent()
    attempts: list[tuple[list[str], ChoicesHighlightGenerationResult]] = []

    for _ in range(1 + HIGHLIGHT_IN_NODE_RETRIES):
        errors, previous = attempts[-1] if attempts else (None, None)
        result = resolve_highlight_skill_ids(
            brief,
            invoke_structured_agent(
                agent,
                build_user_message(brief, validation_errors=errors, previous=previous),
                ChoicesHighlightGenerationResult,
                config,
            ),
        )
        errors = validate_generation(brief, result)
        if not errors:
            return result
        attempts.append((errors, result))

    errors, best = min(attempts, key=lambda attempt: len(attempt[0]))
    print(
        f"choices highlight generation failed validation for instance "
        f"{brief.instance_id}: {'; '.join(errors)}"
    )
    return best
