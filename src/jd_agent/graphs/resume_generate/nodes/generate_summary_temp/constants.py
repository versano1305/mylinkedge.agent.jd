"""Temp-only defaults for assembly without the full WU-08 skills pipeline."""

from __future__ import annotations

# JSON Resume ``skills[]`` shape; written to ``briefs.static.skills``.
FAKE_STATIC_SKILLS: list[dict[str, object]] = [
    {
        "name": "Skills",
        "keywords": [
            "Python",
            "Java",
            "SQL",
            "REST APIs",
            "Cloud",
            "Agile",
        ],
    },
]