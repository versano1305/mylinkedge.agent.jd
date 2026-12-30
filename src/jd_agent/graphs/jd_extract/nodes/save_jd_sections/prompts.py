"""Prompt builders for JD section partitioning, from ``agent_prompt_config`` templates."""

from __future__ import annotations

from jd_agent.integrations.supabase.prompt_config_repository import (
    PromptConfigRow,
    get_row_by_key,
)


def _template(config_rows: list[PromptConfigRow], key: str) -> str:
    row = get_row_by_key(config_rows, key)
    if row is None or not row.data.get("template"):
        raise ValueError(f"agent_prompt_config has no {key} template")
    return row.data["template"].strip()


def build_system_prompt(config_rows: list[PromptConfigRow]) -> str:
    return _template(config_rows, "system_prompt")


def build_user_message(jd_text: str, config_rows: list[PromptConfigRow]) -> str:
    """Interpolate ``{jd_text}`` into the user_prompt template."""
    return _template(config_rows, "user_prompt").format(jd_text=jd_text)
