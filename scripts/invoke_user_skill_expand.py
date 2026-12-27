#!/usr/bin/env python3
"""Publish one ``skill_expand`` event per skill held by a candidate.

Loads every unique Skill linked to the user's Neo4j subgraph, then publishes
the same ``HubPublisher`` + ``SkillExpand`` / ``SkillExpandPayload`` shape as
``scripts/invoke_skill_expand.py``. Instance evidence is the expand ``text``;
sibling skills on that instance are ``context_skills``.

Usage:
  .venv/bin/python scripts/invoke_user_skill_expand.py
  .venv/bin/python scripts/invoke_user_skill_expand.py d19a6966-e926-4395-ac81-041df43c42e0
  .venv/bin/python scripts/invoke_user_skill_expand.py --dry-run
"""

from __future__ import annotations

import argparse
import logging
import sys
from typing import Any

from mylinkedge_agent_tools.event_hub import (
    GraphId,
    HubPublisher,
    SkillExpand,
    SkillExpandPayload,
)

from jd_agent.graphs.resume_generate.models import Dossier, Instance, SkillRef
from jd_agent.graphs.resume_generate.taxonomy_types import node_type
from jd_agent.integrations.skills_graph import (
    count_owner_nodes,
    fetch_candidate_dossier,
    fetch_skills_by_ids,
    fetch_user_skill_ids,
)
from jd_agent.shared.env import load_repo_env

logger = logging.getLogger("invoke_user_skill_expand")

DEFAULT_USER_ID = "d19a6966-e926-4395-ac81-041df43c42e0"


def _resolved_skill_key(skill: dict[str, Any]) -> str | None:
    """Dedupe key: skill id when present, otherwise the casefolded name."""
    skill_id = str(skill.get("id") or "").strip()
    if skill_id:
        return f"id:{skill_id}"
    name = str(skill.get("name") or "").strip().casefold()
    if name:
        return f"name:{name}"
    return None


def _anchor(skill: dict[str, Any]) -> dict[str, Any]:
    """Skill dump for ``skill_expand``. Keep graph ids even when they are not UUIDs."""
    return dict(skill)


def _evidence_text(skill: SkillRef) -> str:
    for entry in skill.evidence:
        text = (entry.evidenceText or "").strip()
        if text:
            return text
    return ""


def _instance_text(instance: Instance) -> str:
    for value in (instance.summary, instance.name, instance.position, instance.company):
        text = (value or "").strip()
        if text:
            return text
    return ""


def _skill_dump(skill: SkillRef, *, evidence_sentence: str = "") -> dict[str, Any]:
    dumped: dict[str, Any] = {
        "id": skill.id,
        "name": skill.name,
        "skillType": skill.skillType,
    }
    if evidence_sentence:
        dumped["evidence_sentence"] = evidence_sentence
    return dumped


def _certificate_skills(dossier: Dossier) -> list[tuple[str, str, list[dict[str, Any]]]]:
    """Certificate skill groups as ``(section_key, text, skills)``."""
    groups: list[tuple[str, str, list[dict[str, Any]]]] = []
    for index, cert in enumerate(dossier.certificates):
        if not isinstance(cert, dict):
            continue
        name = str(cert.get("name") or "").strip()
        issuer = str(cert.get("issuer") or "").strip()
        text = " — ".join(part for part in (name, issuer) if part)
        skills: list[dict[str, Any]] = []
        for raw in cert.get("skills") or []:
            if not isinstance(raw, dict):
                continue
            skill_id = str(raw.get("id") or "").strip()
            if not skill_id:
                continue
            dumped = {
                "id": skill_id,
                "name": str(raw.get("name") or "").strip(),
                "skillType": str(raw.get("skillType") or "").strip(),
            }
            if text:
                dumped["evidence_sentence"] = text
            skills.append(dumped)
        if skills:
            key = f"certificate:{name or index}"
            groups.append((key, text, skills))
    return groups


def _skill_groups(dossier: Dossier) -> list[tuple[str, str, list[dict[str, Any]]]]:
    """Skill groups from instances, certificates, then person ``HAS_SKILL``."""
    groups: list[tuple[str, str, list[dict[str, Any]]]] = []
    for instance in dossier.instances:
        skills: list[dict[str, Any]] = []
        fallback = _instance_text(instance)
        for skill in instance.skills:
            evidence = _evidence_text(skill) or fallback
            skills.append(_skill_dump(skill, evidence_sentence=evidence))
        if skills:
            groups.append((instance.instance_id, fallback, skills))
    groups.extend(_certificate_skills(dossier))
    person_skills: list[dict[str, Any]] = []
    for skill in dossier.skills:
        evidence = _evidence_text(skill)
        person_skills.append(_skill_dump(skill, evidence_sentence=evidence))
    if person_skills:
        groups.append(("profile", "", person_skills))
    return groups


def _collect_skills(
    *,
    user_id: str,
    dossier: Dossier,
) -> tuple[list[dict[str, Any]], dict[str, tuple[str, str, list[dict[str, Any]]]]]:
    """Return unique skills and the first group that evidenced each skill."""
    held_ids = fetch_user_skill_ids(user_id)
    details = fetch_skills_by_ids(held_ids, ["id", "name", "skillType"])
    groups = _skill_groups(dossier)

    assigned: dict[str, tuple[str, str, list[dict[str, Any]]]] = {}
    unique: list[dict[str, Any]] = []
    seen: set[str] = set()

    for section_key, section_text, section_skills in groups:
        for skill in section_skills:
            key = _resolved_skill_key(skill)
            if key is None or key in seen:
                continue
            seen.add(key)
            unique.append(skill)
            assigned[key] = (section_key, section_text, section_skills)

    for skill_id in held_ids:
        key = f"id:{skill_id}"
        if key in seen:
            continue
        row = details.get(skill_id) or {}
        skill = {
            "id": skill_id,
            "name": str(row.get("name") or "").strip(),
            "skillType": str(row.get("skillType") or "").strip(),
        }
        if not skill["name"]:
            continue
        seen.add(key)
        unique.append(skill)
        assigned[key] = ("", "", [skill])

    return unique, assigned


def _build_events(
    skills: list[dict[str, Any]],
    assigned: dict[str, tuple[str, str, list[dict[str, Any]]]],
    *,
    user_id: str,
) -> list[SkillExpand]:
    events: list[SkillExpand] = []
    for skill in skills:
        key = _resolved_skill_key(skill)
        if key is None:
            continue
        section_key, section_text, section_skills = assigned.get(key, ("", "", [skill]))
        text = (
            str(skill.get("evidence_sentence") or "").strip()
            or section_text
            or str(skill.get("name") or "").strip()
        )
        context: dict[str, Any] = {"user_id": user_id}
        if section_key:
            context["section_key"] = section_key
        events.append(
            SkillExpand(
                initiator=GraphId.GAP_COLLECT,
                user_id=user_id,
                payload=SkillExpandPayload(
                    anchor=_anchor(skill),
                    text=text,
                    context_skills=[
                        _anchor(other)
                        for other in section_skills
                        if _resolved_skill_key(other) != key
                    ],
                    context=context,
                    dry_run=False,
                ),
            )
        )
    return events


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Publish skill_expand for each skill held by a candidate.",
    )
    parser.add_argument(
        "user_id",
        nargs="?",
        default=DEFAULT_USER_ID,
        help=f"candidate user id / Neo4j ownerId (default: {DEFAULT_USER_ID})",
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

    user_id = str(args.user_id or "").strip()
    if not user_id:
        logger.error("user_id is required")
        return 2

    person_count = count_owner_nodes(user_id, node_type("Person"))
    if person_count == 0:
        logger.error("No Person node for ownerId=%s", user_id)
        return 1

    dossier = fetch_candidate_dossier(user_id)
    skills, assigned = _collect_skills(user_id=user_id, dossier=dossier)
    events = _build_events(skills, assigned, user_id=user_id)
    logger.info(
        "user_id=%s name=%r skills=%s expand_events=%s",
        user_id,
        " ".join(part for part in (dossier.first_name, dossier.last_name) if part),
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
