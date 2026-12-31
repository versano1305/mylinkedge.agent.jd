"""Register JD agent LangGraphs with ``GraphTurnService``."""

from __future__ import annotations

from typing import Any

from mylinkedge_agent_tools.langgraph_streaming.config import TurnCompletionConfig
from mylinkedge_agent_tools.langgraph_streaming.grpc.registry import (
    GraphRegistry,
    GraphSpec,
)

from jd_agent.container.jd_extract_failure import JdExtractFailurePublisher
from jd_agent.container.queued_inputs import (
    GAP_COLLECT_GRAPH,
    JD_EXTRACT_GRAPH,
    RESUME_GENERATE_GRAPH,
)
from jd_agent.graphs.gap_collect.gap_collect_graph import builder as gap_collect_builder
from jd_agent.graphs.jd_extract.jd_extract_graph import builder as jd_extract_builder
from jd_agent.graphs.resume_generate.resume_generate_graph import (
    builder as resume_generate_builder,
)
from jd_agent.integrations.supabase.jd_repository import JobDescription
from jd_agent.shared.mongo import get_mongo_checkpointer


def _jd_extract_bootstrap(body: dict[str, Any]) -> dict[str, Any]:
    raw = body.get("jd")
    if not isinstance(raw, dict):
        raise ValueError("jd is required")
    jd = JobDescription.model_validate(raw)
    jd_id = str(jd.id or "").strip()
    if not jd_id:
        raise ValueError("jd.id is required")
    incoming_id = str(body.get("jd_id") or "").strip()
    if incoming_id and incoming_id != jd_id:
        raise ValueError(f"jd_id={incoming_id!r} does not match jd.id={jd_id!r}")
    return {"jd_id": jd_id, "jd": jd}


def _gap_collect_bootstrap(body: dict[str, Any]) -> dict[str, Any]:
    session_id = str(body.get("session_id") or "").strip()
    if not session_id:
        raise ValueError("session_id is required")
    return {"session_id": session_id}


def _resume_generate_bootstrap(body: dict[str, Any]) -> dict[str, Any]:
    session_id = str(body.get("session_id") or "").strip()
    if not session_id:
        raise ValueError("session_id is required")
    return {"session_id": session_id}


def build_graph_registry() -> GraphRegistry:
    """Build a registry for gRPC/HTTP turn APIs (all hosted graphs).

    Graphs are recompiled with a MongoDB checkpointer so ``get_state`` /
    thread continuity work in ``GraphTurnServicer`` (module-level graphs used
    by SQS remain checkpointer-free).
    """
    checkpointer = get_mongo_checkpointer()
    graphs = {
        JD_EXTRACT_GRAPH: jd_extract_builder.compile(
            checkpointer=checkpointer,
            name="jd-extract",
        ).with_config(callbacks=[JdExtractFailurePublisher()]),
        GAP_COLLECT_GRAPH: gap_collect_builder.compile(
            checkpointer=checkpointer,
            name="gap-collect",
        ),
        RESUME_GENERATE_GRAPH: resume_generate_builder.compile(
            checkpointer=checkpointer,
            name="resume-generate",
        ),
    }
    registry = GraphRegistry()

    registry.register(
        JD_EXTRACT_GRAPH,
        GraphSpec(
            graph=graphs[JD_EXTRACT_GRAPH],
            bootstrap_input=_jd_extract_bootstrap,
            completion=TurnCompletionConfig(
                phase_state_key="extraction_status",
                complete_when=lambda phase: phase == "done",
            ),
            state_keys=("extraction_status", "jd_id", "company_id"),
            continue_on_disconnect=True,
        ),
    )
    registry.register(
        GAP_COLLECT_GRAPH,
        GraphSpec(
            graph=graphs[GAP_COLLECT_GRAPH],
            bootstrap_input=_gap_collect_bootstrap,
            completion=TurnCompletionConfig(
                phase_state_key="gap_status",
                complete_when=lambda phase: phase == "done",
            ),
            state_keys=("gap_status", "session_id", "job_description_id"),
            continue_on_disconnect=True,
        ),
    )
    registry.register(
        RESUME_GENERATE_GRAPH,
        GraphSpec(
            graph=graphs[RESUME_GENERATE_GRAPH],
            bootstrap_input=_resume_generate_bootstrap,
            completion=TurnCompletionConfig(
                phase_state_key="generate_status",
                complete_when=lambda phase: phase == "done",
            ),
            state_keys=("generate_status", "session_id"),
            continue_on_disconnect=True,
        ),
    )
    return registry
