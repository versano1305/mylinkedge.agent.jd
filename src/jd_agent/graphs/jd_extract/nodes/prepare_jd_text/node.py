"""LangGraph node: normalize input into plain-text ``jd_text``."""

from __future__ import annotations

import logging
from typing import Any

from mylinkedge_agent_tools.langgraph_streaming.annotations import thinking

from jd_agent.graphs.jd_extract.nodes.prepare_jd_text.text import resolve_plain_text
from jd_agent.graphs.jd_extract.state import JdExtractState

logger = logging.getLogger(__name__)


@thinking("Normalizing job description text…")
def prepare_jd_text(state: JdExtractState) -> dict[str, Any]:
    """Normalize the input into plain-text ``jd_text``.

    Runs for every path (copy_paste or fetched URL content). When
    ``jd_text`` is already set (URL path after ``fetch_jd``), returns an
    empty patch. Otherwise copies ``jd.origin_jd`` (pasted text).
    """
    existing = str(state.get("jd_text") or "").strip()
    if existing:
        logger.info(
            "prepare_jd_text: jd_text already set chars=%s jd_id=%s",
            len(existing),
            str(state.get("jd_id") or "").strip() or None,
        )
        return {}

    plain = resolve_plain_text(dict(state)).strip()
    if not plain:
        raise ValueError("jd_text is empty after prepare_jd_text")
    logger.info(
        "prepare_jd_text: normalized origin_jd chars=%s jd_id=%s",
        len(plain),
        str(state.get("jd_id") or "").strip() or None,
    )
    return {"jd_text": plain}
