"""Map parsed JD sections to Supabase ``job_description.sections`` jsonb."""

from __future__ import annotations

from typing import Any

from jd_agent.graphs.jd_extract.nodes.save_jd_sections.models import JDSectionParseResult
from jd_agent.graphs.jd_extract.state import JdExtractState


def to_supabase_sections(
    parsed: JDSectionParseResult,
    state: JdExtractState,
) -> dict[str, Any]:
    """Build the sections payload for ``upsert_sections``.

    Stores the parser output under ``canonical`` and copies ``title`` from the
    JD row so the upsert can sync ``title_name``.
    """
    jd = state.get("jd")
    title = ""
    if jd is not None:
        title = str(getattr(jd, "title_name", "") or "").strip()
    return {
        "title": title,
        "canonical": {
            "sections": [
                {
                    "section_type": section.section_type,
                    "heading": section.heading,
                    "sentences": [{"text": text} for text in section.sentences],
                }
                for section in parsed.sections
            ]
        },
    }
