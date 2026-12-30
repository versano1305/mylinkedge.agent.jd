"""LangGraph node: partition ``jd_text`` into sections and publish them."""

from __future__ import annotations

import logging
import os
from typing import Any

from langchain.agents import create_agent
from langchain_core.messages import HumanMessage
from langchain_core.runnables import RunnableConfig
from langchain_openai import ChatOpenAI
from mylinkedge_agent_tools.langgraph_streaming.annotations import emit_progress, thinking

from jd_agent.graphs.jd_extract.nodes.save_jd_sections.mapping import (
    to_supabase_sections,
)
from jd_agent.graphs.jd_extract.nodes.save_jd_sections.models import JDSectionParseResult
from jd_agent.graphs.jd_extract.nodes.save_jd_sections.prompts import (
    build_system_prompt,
    build_user_message,
)
from jd_agent.graphs.jd_extract.state import JdExtractState
from jd_agent.integrations.supabase.client import client_from_env
from jd_agent.integrations.supabase.prompt_config_repository import (
    JD_SECTION_EXTRACTION,
    list_by_type,
)
from jd_agent.shared.jd_event_hub import publish_jd_extraction_data_from_state

logger = logging.getLogger(__name__)


def _parse_section_result(result: Any) -> JDSectionParseResult:
    structured = result.get("structured_response") if isinstance(result, dict) else None
    if structured is None:
        raise ValueError("section parser did not return structured_response")
    if isinstance(structured, JDSectionParseResult):
        return structured
    return JDSectionParseResult.model_validate(structured)


@thinking("Structuring job description into sections...")
def save_jd_sections(
    state: JdExtractState,
    config: RunnableConfig,
) -> dict[str, Any]:
    """Structure ``jd_text`` into JD sections and publish ``JD_EXTRACTION_DATA``.

    Loads the prompt templates from ``agent_prompt_config``, runs the section
    parser agent, maps to Supabase sections jsonb, and publishes the payload
    for an event-hub consumer to persist.
    """
    jd_text = str(state.get("jd_text") or "").strip()
    if not jd_text:
        raise ValueError("jd_text is required before save_jd_sections")

    jd_id = str(state.get("jd_id") or "").strip() or None
    client = client_from_env()
    config_rows = list_by_type(client, JD_SECTION_EXTRACTION)
    if not config_rows:
        raise ValueError(
            f"No agent_prompt_config rows for type={JD_SECTION_EXTRACTION!r}"
        )

    system_prompt = build_system_prompt(config_rows)
    user_message = build_user_message(jd_text, config_rows)

    model_name = os.getenv("JD_LLM_MODEL", "gpt-5.4-mini").strip()
    if model_name.startswith("openai:"):
        model_name = model_name.split(":", 1)[1]
    llm_timeout = float(os.getenv("JD_LLM_TIMEOUT_SECONDS", "120"))
    base_url = os.getenv("LITELLM_API_BASE", "http://localhost:4000/v1")
    logger.info(
        "save_jd_sections: jd_id=%s jd_text_chars=%s config_rows=%s model=%s base_url=%s",
        jd_id,
        len(jd_text),
        len(config_rows),
        model_name,
        base_url,
    )

    model = ChatOpenAI(
        model=model_name,
        base_url=base_url,
        api_key=os.getenv("LITELLM_MASTER_KEY", "sk-local-litellm"),
        temperature=0,
        timeout=llm_timeout,
    )
    agent = create_agent(
        model=model,
        tools=[],
        system_prompt=system_prompt,
        response_format=JDSectionParseResult,
        name="jd-section-parser",
    )

    emit_progress(
        "thinking",
        "Running section parser LLM (this may take up to a minute for long JDs)…",
    )
    parsed = _parse_section_result(
        agent.invoke(
            {"messages": [HumanMessage(content=user_message)]},
            config,
        )
    )
    section_types = [section.section_type for section in parsed.sections]
    logger.info(
        "save_jd_sections: parsed sections=%s types=%s jd_id=%s",
        len(parsed.sections),
        section_types,
        jd_id,
    )

    sections = to_supabase_sections(parsed, state)
    jd = state.get("jd")
    updates: dict[str, Any] = {}
    if jd is not None:
        updates["jd"] = jd.model_copy(update={"sections": sections})
    logger.info("save_jd_sections: publishing JD_EXTRACTION_DATA kind=sections jd_id=%s", jd_id)
    publish_jd_extraction_data_from_state(
        state,
        kind="sections",
        data={
            "sections": sections,
            "title_name": (jd.title_name if jd is not None else None),
            "company_name": (jd.company_name if jd is not None else None),
        },
        config=config,
    )
    return updates