#!/usr/bin/env python3
"""Publish one ``skill_expand`` event per skill named on a job description.

Mirrors ``jd_extract`` ``publish_resolved_skill_expands``: ``HubPublisher`` +
``SkillExpand`` / ``SkillExpandPayload``, fire-and-forget, ``dry_run=False``.
Unlike the graph, this script publishes every unique skill (no sample cap).

Usage:
  .venv/bin/python scripts/invoke_skill_expand.py
  .venv/bin/python scripts/invoke_skill_expand.py 81e2e044-7d10-44c7-8065-72b4cda17d24
  .venv/bin/python scripts/invoke_skill_expand.py --dry-run
"""

from __future__ import annotations

import argparse
import logging
import re
import sys
from typing import Any

from mylinkedge_agent_tools.event_hub import (
    GraphId,
    HubPublisher,
    SkillExpand,
    SkillExpandPayload,
)
from mylinkedge_agent_tools.postgres import get_postgres_db

from jd_agent.graphs.jd_extract.nodes.save_jd_sections.models import section_entry_text
from jd_agent.shared.env import load_repo_env

logger = logging.getLogger("invoke_skill_expand")

DEFAULT_JD_ID = "81e2e044-7d10-44c7-8065-72b4cda17d24"
_UUID_RE = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)
_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")


def _skill_dict(skill: Any) -> dict[str, Any]:
    if hasattr(skill, "model_dump"):
        dumped = skill.model_dump(mode="json")
        if isinstance(dumped, dict):
            return dumped
    if isinstance(skill, dict):
        return dict(skill)
    raise TypeError(f"skill must be a mapping or model, got {type(skill).__name__}")


def _resolved_skill_key(skill: dict[str, Any]) -> str | None:
    """Dedupe key: skill id when present, otherwise the casefolded name."""
    skill_id = str(skill.get("id") or "").strip()
    if skill_id:
        return f"id:{skill_id}"
    name = str(skill.get("name") or "").strip().casefold()
    if name:
        return f"name:{name}"
    return None


def _canonical_sections(sections: dict[str, Any]) -> list[dict[str, Any]]:
    nested = sections.get("sections") if isinstance(sections.get("sections"), dict) else sections
    canonical = nested.get("canonical") if isinstance(nested, dict) else None
    if not isinstance(canonical, dict):
        canonical = sections.get("canonical") if isinstance(sections, dict) else None
    if not isinstance(canonical, dict):
        return []
    entries = canonical.get("sections")
    if not isinstance(entries, list):
        return []
    return [entry for entry in entries if isinstance(entry, dict)]


def _normalize_match_text(value: str) -> str:
    return _NON_ALNUM_RE.sub(" ", value.casefold()).strip()


def _section_for_skill(
    skill: dict[str, Any],
    sections: list[dict[str, Any]],
) -> tuple[str, str]:
    """Return ``(section_key, section_text)`` for the skill's evidence sentence."""
    evidence = str(skill.get("evidence_sentence") or "").strip()
    needle = _normalize_match_text(evidence)
    if needle:
        for entry in sections:
            text = section_entry_text(entry).strip()
            haystack = _normalize_match_text(text)
            if needle in haystack:
                key = str(entry.get("section_type") or entry.get("heading") or "").strip()
                return key, text
    return "", evidence


def _anchor(skill: dict[str, Any]) -> dict[str, Any]:
    """Skill dump for ``skill_expand``. Drop unresolved placeholder ids."""
    anchor = dict(skill)
    skill_id = str(anchor.get("id") or "").strip()
    if skill_id and not _UUID_RE.match(skill_id):
        anchor.pop("id", None)
    return anchor


def _build_events(
    skills: list[dict[str, Any]],
    *,
    jd_id: str,
    sections: list[dict[str, Any]],
) -> list[SkillExpand]:
    unique: list[dict[str, Any]] = []
    seen: set[str] = set()
    for skill in skills:
        name = str(skill.get("name") or "").strip()
        if not name:
            continue
        key = _resolved_skill_key(skill)
        if key is None or key in seen:
            continue
        seen.add(key)
        unique.append(skill)

    grouped: dict[str, list[dict[str, Any]]] = {}
    section_text: dict[str, str] = {}
    for skill in unique:
        section_key, text = _section_for_skill(skill, sections)
        grouped.setdefault(section_key, []).append(skill)
        if text:
            section_text[section_key] = text

    events: list[SkillExpand] = []
    for section_key, section_skills in grouped.items():
        for index, skill in enumerate(section_skills):
            text = (
                section_text.get(section_key)
                or str(skill.get("evidence_sentence") or "").strip()
            )
            context: dict[str, Any] = {"job_description_id": jd_id}
            if section_key:
                context["section_key"] = section_key
            events.append(
                SkillExpand(
                    initiator=GraphId.JD_EXTRACT,
                    payload=SkillExpandPayload(
                        anchor=_anchor(skill),
                        text=text,
                        context_skills=[
                            _anchor(other)
                            for other_index, other in enumerate(section_skills)
                            if other_index != index
                        ],
                        context=context,
                        dry_run=False,
                    ),
                )
            )
    return events


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Publish skill_expand for each skill named on a job description.",
    )
    parser.add_argument(
        "jd_id",
        nargs="?",
        default=DEFAULT_JD_ID,
        help=f"job_description id (default: {DEFAULT_JD_ID})",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Load skills and print the events without publishing.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    args = _parse_args(argv)
    load_repo_env()

    jd_id = str(args.jd_id or "").strip()
    if not jd_id:
        logger.error("jd_id is required")
        return 2

    jd = get_postgres_db().job_descriptions.get_by_id(jd_id)
    if jd is None:
        logger.error("No job_description row for id=%s", jd_id)
        return 1

    skills = [_skill_dict(skill) for skill in jd.skills]
    events = _build_events(
        skills,
        jd_id=jd.id,
        sections=_canonical_sections(jd.sections or {}),
    )
    logger.info(
        "jd_id=%s title=%r company=%r skills=%s expand_events=%s",
        jd.id,
        jd.title_name,
        jd.company_name,
        len(skills),
        len(events),
    )
    if not events:
        logger.info("No named skills to expand")
        return 0

    if args.dry_run:
        for event in events:
            anchor = event.payload.anchor
            logger.info(
                "dry-run skill_expand skill_id=%s name=%r section_key=%s",
                anchor.get("id"),
                anchor.get("name"),
                event.payload.context.get("section_key"),
            )
        return 0

    publisher = HubPublisher()
    published = 0
    failed = 0
    for event in events:
        anchor = event.payload.anchor
        try:
            publisher.publish(event)
        except Exception:
            failed += 1
            logger.exception(
                "skill_expand publish failed for skill_id=%s name=%r",
                anchor.get("id"),
                anchor.get("name"),
            )
            continue
        published += 1
        logger.info(
            "skill_expand published event_id=%s skill_id=%s name=%r section_key=%s",
            event.id,
            anchor.get("id"),
            anchor.get("name"),
            event.payload.context.get("section_key"),
        )

    logger.info("published=%s failed=%s", published, failed)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
