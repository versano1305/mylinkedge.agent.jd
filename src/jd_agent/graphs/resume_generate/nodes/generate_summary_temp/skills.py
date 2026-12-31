"""``skills[]`` for the choices path, concrete types first."""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any

from jd_agent.graphs.resume_generate.constants import (
    MAX_CONCEPT_KEYWORDS,
    MAX_TOOL_KEYWORDS,
)
from jd_agent.graphs.resume_generate.skill_priority import (
    display_name,
    is_generic_tool,
    mentions,
)

TOOLS_GROUP = "Tools & Technologies"
CONCEPTS_GROUP = "Architecture & Methods"
CAPABILITIES_GROUP = "Core Competencies"
DOMAINS_GROUP = "Domain Knowledge"

_GROUP_BY_TYPE = {
    "Tool": TOOLS_GROUP,
    "Knowledge": CONCEPTS_GROUP,
    "Method": CONCEPTS_GROUP,
    "Capability": CAPABILITIES_GROUP,
    "Domain": DOMAINS_GROUP,
}
# Output order, with the keyword cap of each group.
_GROUP_CAPS = {
    TOOLS_GROUP: MAX_TOOL_KEYWORDS,
    CONCEPTS_GROUP: MAX_CONCEPT_KEYWORDS,
    CAPABILITIES_GROUP: MAX_CONCEPT_KEYWORDS,
    DOMAINS_GROUP: MAX_CONCEPT_KEYWORDS,
}
REQUIRED_IMPORTANCE = 1.0


def _held_skills(dossier: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """All held skills with their evidence spans, if any, in dossier (recency) order."""

    held: dict[str, dict[str, Any]] = {}
    for source in [*dossier["instances"], dossier]:
        for skill in source["skills"]:
            row = held.setdefault(
                skill["id"],
                {"name": skill["name"], "type": skill["skillType"], "texts": []},
            )
            texts = [e["evidenceText"] for e in skill["evidence"] if e["evidenceText"]]
            row["texts"].extend(t for t in texts if t not in row["texts"])
    return held


def _verbatim_jd_skills(
    held: dict[str, dict[str, Any]], jd_rows: list[dict[str, Any]]
) -> dict[str, dict[str, Any]]:
    """JD tools and same-named skills the evidence spells out but the graph did not link."""

    texts = list(dict.fromkeys(t for row in held.values() for t in row["texts"]))
    out: dict[str, dict[str, Any]] = {}
    for jd in jd_rows:
        surface = jd["surface_form"]
        if jd["skill_id"] in held:
            continue
        if jd["skill_type"] != "Tool" and surface.lower() != jd["name"].lower():
            continue
        found = [t for t in texts if mentions(t, surface)]
        if found:
            out[jd["skill_id"]] = {
                "name": jd["name"],
                "type": jd["skill_type"],
                "texts": found,
            }
    return out


def evidenced_groups(
    groups: list[dict[str, Any]], sources: dict[str, list[str]]
) -> list[dict[str, Any]]:
    """The groups with only the keywords that evidence backs, for prose claims."""

    rows = [{**g, "keywords": [k for k in g["keywords"] if sources[k]]} for g in groups]
    return [row for row in rows if row["keywords"]]


def build_typed_skills(
    dossier: dict[str, Any],
    jd_targets: list[dict[str, Any]],
    jd_domains: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], dict[str, list[str]]]:
    """Return skill groups and each keyword's evidence spans, empty when it has none.

    Every held tool, concept and method is eligible, evidenced ones first. Broad capabilities are
    listed only when the JD names them, and domains only when it requires them.
    """

    jd_by_id = {row["skill_id"]: row for row in [*jd_targets, *jd_domains]}
    # "JavaScript/TypeScript" names two skills, so holding one does not support it.
    term_uses = Counter(row["surface_form"] for row in jd_by_id.values())
    held = _held_skills(dossier)
    held |= _verbatim_jd_skills(held, jd_targets)

    ranked: dict[str, list[tuple[tuple[bool, float, bool, bool], str, list[str]]]]
    ranked = defaultdict(list)
    for sid, skill in held.items():
        group = _GROUP_BY_TYPE.get(skill["type"])
        jd = jd_by_id.get(sid)
        weight = float(jd["weight"]) if jd else 0.0
        if group is None or (group == CAPABILITIES_GROUP and jd is None):
            continue
        if group == DOMAINS_GROUP and weight < REQUIRED_IMPORTANCE:
            continue
        is_tool = group == TOOLS_GROUP
        use_jd_term = jd and is_tool and term_uses[jd["surface_form"]] == 1
        keyword = jd["surface_form"] if use_jd_term else display_name(skill["name"])
        generic = is_tool and jd is None and is_generic_tool(skill["name"], skill["texts"])
        rank = (jd is None, -weight, not skill["texts"], generic)
        ranked[group].append((rank, keyword, skill["texts"]))

    groups: list[dict[str, Any]] = []
    sources: dict[str, list[str]] = {}
    for name, cap in _GROUP_CAPS.items():
        rows = sorted(ranked[name], key=lambda row: row[0])[:cap]
        if rows:
            groups.append({"name": name, "keywords": [keyword for _, keyword, _ in rows]})
            sources.update({keyword: texts for _, keyword, texts in rows})
    return groups, sources
