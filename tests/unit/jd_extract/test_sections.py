from jd_agent.graphs.jd_extract.nodes.extract_jd_info.prepare import build_section_work_items
from jd_agent.graphs.jd_extract.nodes.save_jd_sections.mapping import to_supabase_sections
from jd_agent.graphs.jd_extract.nodes.save_jd_sections.models import JDSectionParseResult
from jd_agent.integrations.supabase.prompt_config_repository import PromptConfigRow


def test_parsed_sentences_are_stored_and_become_work_items() -> None:
    parsed = JDSectionParseResult.model_validate(
        {
            "sections": [
                {"section_type": "role_overview", "heading": "Role Overview", "sentences": []},
                {
                    "section_type": "requirements",
                    "heading": "Requirements",
                    "sentences": ["Python.", "AWS is a plus."],
                },
            ]
        }
    )
    sections = to_supabase_sections(parsed, {})
    # The candidate app reads ``sentences[].text``.
    assert sections["canonical"]["sections"][1]["sentences"] == [
        {"text": "Python."},
        {"text": "AWS is a plus."},
    ]

    rows = [
        PromptConfigRow(type="jd_section_extraction", key=key)
        for key in ("role_overview", "requirements", "system_prompt")
    ]
    items = build_section_work_items(sections, rows)
    assert [(item.section_key, item.section_content) for item in items] == [
        ("requirements", "Python.\nAWS is a plus.")
    ]
