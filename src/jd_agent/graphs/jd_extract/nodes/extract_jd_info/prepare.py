"""Build section work items from parsed sections + enabled prompt configs."""

from __future__ import annotations

from typing import Any

from jd_agent.graphs.jd_extract.nodes.extract_jd_info.models import SectionWorkItem
from jd_agent.graphs.jd_extract.nodes.save_jd_sections.models import section_entry_text
from jd_agent.integrations.supabase.prompt_config_repository import (
    PromptConfigRow,
    section_rows,
)


def build_section_work_items(
    sections: dict[str, Any],
    config_rows: list[PromptConfigRow],
) -> list[SectionWorkItem]:
    """Pair each enabled section config with its text, skipping empty sections."""
    text_by_type = {
        entry["section_type"]: section_entry_text(entry)
        for entry in sections["canonical"]["sections"]
    }
    return [
        SectionWorkItem(section_key=row.key, section_content=text_by_type[row.key])
        for row in section_rows(config_rows)
        if text_by_type.get(row.key)
    ]
