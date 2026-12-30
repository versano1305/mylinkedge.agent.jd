"""Publish ``jd_extraction_error`` when a ``jd_extract`` run fails over HTTP or gRPC."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from langchain_core.callbacks import BaseCallbackHandler

from jd_agent.shared.jd_event_hub import publish_jd_extraction_error


class JdExtractFailurePublisher(BaseCallbackHandler):
    """Publish one error event per failed root run, however many nodes failed.

    LangChain logs an exception raised here and still raises the graph's own error.
    """

    def __init__(self) -> None:
        # Root runs in progress: the thread id, and the JD id once a node has started.
        self._runs: dict[UUID, dict[str, str]] = {}

    def on_chain_start(
        self,
        serialized: dict[str, Any] | None,
        inputs: Any,
        *,
        run_id: UUID,
        parent_run_id: UUID | None = None,
        metadata: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> None:
        if parent_run_id is None:
            self._runs[run_id] = {"thread_id": (metadata or {})["thread_id"]}
        elif parent_run_id in self._runs:
            # HTTP runs start from the checkpoint with no input, so read the id from
            # the state each node receives.
            self._runs[parent_run_id]["jd_id"] = inputs["jd_id"]

    def on_chain_end(self, outputs: Any, *, run_id: UUID, **kwargs: Any) -> None:
        self._runs.pop(run_id, None)

    def on_chain_error(self, error: BaseException, *, run_id: UUID, **kwargs: Any) -> None:
        run = self._runs.pop(run_id, {})
        # A cancelled run (client disconnect, shutdown) is not a failure: it can resume.
        if "jd_id" in run and isinstance(error, Exception):
            publish_jd_extraction_error(
                job_description_id=run["jd_id"], error=error, run_id=run["thread_id"]
            )
