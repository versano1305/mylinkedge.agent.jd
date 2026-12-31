"""Links in the deterministic resume sections."""

import pytest

from jd_agent.graphs.resume_generate.nodes.build_briefs.static_sections import build_basics


@pytest.mark.parametrize(
    "linkedin",
    ["www.linkedin.com/in/jane", "https://www.linkedin.com/in/jane"],
)
def test_linkedin_profile_has_a_full_url(linkedin: str) -> None:
    basics = build_basics({"linkedin": linkedin}, {})

    assert [profile.url for profile in basics.profiles] == ["https://www.linkedin.com/in/jane"]
