"""Parse gap-collect jsonb stored on ``user_gap_analysis.gaps``."""

from __future__ import annotations

from typing import Any


def unwrap_gap_collect_document(value: Any) -> dict[str, Any] | None:
    """Return the inner gap document when valid (``schema_version == 1``)."""

    if not isinstance(value, dict):
        return None
    inner = value.get("gaps") if "gaps" in value else value
    if not isinstance(inner, dict):
        return None
    if inner.get("schema_version") != 1:
        return None
    return inner