"""Repository for public.user_resume_builder (Supabase / PostgREST).

Lifecycle ``status`` is ``draft`` | ``complete`` | ``failed``. Gap payloads live
on ``user_gap_analysis``; graphs publish gaps via the event hub for consumers
to persist there.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, Field
from supabase import Client

from jd_agent.integrations.supabase.jd_repository import (
    JobDescription,
    normalize_job_description,
)

USER_RESUME_BUILDER_TABLE = "user_resume_builder"

_SESSION_WITH_JD_SELECT = """
id,
user_id,
status,
job_description_id,
user_interview_ids,
resume,
resume_metadata,
resume_trace,
resume_date,
created_at,
job_description:job_description_id (
  id,
  company_name,
  title_name,
  origin_jd,
  origin_type,
  origin_id,
  last_updated,
  skills,
  skill_demands,
  extraction_status,
  company_id,
  sections
)
"""


class UserResumeBuilder(BaseModel):
    """Row shape for ``user_resume_builder`` (mirrors fullstack types)."""

    id: str
    user_id: str
    status: str = "draft"
    job_description_id: str = ""
    user_interview_ids: list[str] = Field(default_factory=list)
    resume: Any | None = None
    resume_metadata: Any | None = None
    resume_trace: Any | None = None
    resume_date: str | None = None
    created_at: str = ""


class ResumeBuilderSessionWithJd(BaseModel):
    """A resume-builder session joined with its job description."""

    session: UserResumeBuilder
    job_description: JobDescription = Field(...)


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


def _raise_on_error(error: Any, *, fallback: str) -> None:
    if error is None:
        return
    message = getattr(error, "message", None) or str(error) or fallback
    raise RuntimeError(message)


def _normalize_interview_ids(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item).strip() for item in value if isinstance(item, str) and item.strip()]


def _normalize_lifecycle_status(value: Any) -> str:
    if value in ("draft", "complete", "failed"):
        return str(value)
    return "draft"


def normalize_user_resume_builder(row: dict[str, Any]) -> UserResumeBuilder:
    return UserResumeBuilder(
        id=str(row["id"]),
        user_id=str(row.get("user_id") or ""),
        status=_normalize_lifecycle_status(row.get("status")),
        job_description_id=str(row.get("job_description_id") or ""),
        user_interview_ids=_normalize_interview_ids(row.get("user_interview_ids")),
        resume=row.get("resume"),
        resume_metadata=row.get("resume_metadata"),
        resume_trace=row.get("resume_trace"),
        resume_date=(
            str(row["resume_date"]) if row.get("resume_date") is not None else None
        ),
        created_at=str(row.get("created_at") or _now_iso()),
    )


def _resolve_joined_jd(joined: Any) -> dict[str, Any]:
    if isinstance(joined, list):
        return joined[0] if joined else {}
    if isinstance(joined, dict):
        return joined
    return {}


def get_by_id(client: Client, session_id: str) -> UserResumeBuilder | None:
    """Load a resume-builder session by primary key (no join)."""
    response = (
        client.table(USER_RESUME_BUILDER_TABLE)
        .select("*")
        .eq("id", session_id)
        .maybe_single()
        .execute()
    )
    _raise_on_error(
        getattr(response, "error", None), fallback="Failed to load resume session"
    )
    data = response.data
    if not data:
        return None
    if isinstance(data, list):
        if not data:
            return None
        data = data[0]
    return normalize_user_resume_builder(data)


def get_session_with_jd(
    client: Client, session_id: str
) -> ResumeBuilderSessionWithJd | None:
    """Load a session and its joined job description in one query."""
    response = (
        client.table(USER_RESUME_BUILDER_TABLE)
        .select(_SESSION_WITH_JD_SELECT)
        .eq("id", session_id)
        .maybe_single()
        .execute()
    )
    _raise_on_error(
        getattr(response, "error", None),
        fallback="Failed to load resume session with job description",
    )
    data = response.data
    if not data:
        return None
    if isinstance(data, list):
        if not data:
            return None
        data = data[0]

    jd_raw = _resolve_joined_jd(data.get("job_description"))
    if not jd_raw.get("id"):
        raise RuntimeError(
            f"Resume session id={session_id} is missing its job description"
        )

    return ResumeBuilderSessionWithJd(
        session=normalize_user_resume_builder(data),
        job_description=normalize_job_description(jd_raw),
    )