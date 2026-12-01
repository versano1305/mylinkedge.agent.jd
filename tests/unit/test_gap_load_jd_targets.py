"""Unit tests for gap-collect JD target loading."""

from __future__ import annotations

import pytest

from jd_agent.graphs.gap_collect.nodes.load_jd_targets import node as load_jd_targets_node
from jd_agent.graphs.gap_collect.nodes.load_jd_targets.node import load_jd_targets
from jd_agent.integrations.supabase.jd_repository import (
    JobDescription,
    JobDescriptionSkill,
    normalize_job_description,
)


def test_normalize_job_description_keeps_id_only_skills() -> None:
    row = normalize_job_description(
        {
            "id": "jd-1",
            "skills": [
                {"id": "skill-1", "weight": 0.25},
                {"weight": 0.5},
                {"name": "Python"},
            ],
        }
    )

    assert [(skill.id, skill.name, skill.weight) for skill in row.skills] == [
        ("skill-1", "", 0.25),
        (None, "Python", 1.0),
    ]


def test_normalize_job_description_weight_comes_from_importance() -> None:
    row = normalize_job_description(
        {
            "id": "jd-1",
            "skills": [
                {"id": "skill-1", "importance": 0.25},
                {
                    "id": "skill-2",
                    "name": "SQL",
                    "importance": 0.4,
                    "weight": 0.9,
                },
                {
                    "id": "skill-3",
                    "name": "Go",
                    "importance": "high",
                    "weight": 0.2,
                },
            ],
        }
    )

    assert [(skill.id, skill.weight) for skill in row.skills] == [
        ("skill-1", 0.25),
        ("skill-2", 0.4),
        ("skill-3", 0.2),
    ]


def test_load_jd_targets_uses_graph_fields_and_clamps_weight(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, object] = {}

    def fake_fetch(skill_ids: list[str], fields: tuple[str, ...]) -> dict[str, dict[str, str]]:
        captured["ids"] = list(skill_ids)
        captured["fields"] = fields
        return {
            "skill-a": {"id": "skill-a", "name": "Alpha", "skillType": "Tool"},
        }

    monkeypatch.setattr(load_jd_targets_node, "fetch_skills_by_ids", fake_fetch)
    jd = JobDescription(
        id="jd-1",
        skills=[
            JobDescriptionSkill(
                id="skill-a",
                name="Ignored Name",
                weight=0.2,
            ),
            JobDescriptionSkill(id="skill-a", weight=0.8),
            JobDescriptionSkill(id="missing", name="Stored", weight=1.5),
            JobDescriptionSkill(name="no-id", weight=0.1),
            JobDescriptionSkill(id="skill-b", weight=-1),
        ],
    )

    result = load_jd_targets({"jd": jd}, {})

    assert captured["fields"] == ("id", "name", "skillType")
    assert captured["ids"] == ["skill-a", "missing", "skill-b"]
    assert result["jd_raw_skills"] == [
        {
            "id": "skill-a",
            "name": "Alpha",
            "skillType": "Tool",
            "weight": 0.8,
        },
        {
            "id": "missing",
            "name": "",
            "skillType": "",
            "weight": 1.0,
        },
        {
            "id": "skill-b",
            "name": "",
            "skillType": "",
            "weight": 0.0,
        },
    ]


def test_load_jd_targets_weight_comes_from_importance(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        load_jd_targets_node,
        "fetch_skills_by_ids",
        lambda skill_ids, fields: {
            "skill-a": {"id": "skill-a", "name": "Alpha", "skillType": "Tool"},
        },
    )
    jd = JobDescription(
        id="jd-1",
        skills=[
            JobDescriptionSkill.model_validate(
                {
                    "id": "skill-a",
                    "importance": 0.7,
                    "weight": 0.1,
                }
            )
        ],
    )

    result = load_jd_targets({"jd": jd}, {})

    assert result["jd_raw_skills"] == [
        {
            "id": "skill-a",
            "name": "Alpha",
            "skillType": "Tool",
            "weight": 0.7,
        }
    ]


def test_load_jd_targets_requires_a_skill_id() -> None:
    jd = JobDescription(id="jd-1", skills=[JobDescriptionSkill(name="Python")])
    with pytest.raises(ValueError, match="no ids"):
        load_jd_targets({"jd": jd}, {})
