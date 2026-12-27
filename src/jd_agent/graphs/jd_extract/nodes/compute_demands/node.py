"""LangGraph node: demand closure over extracted JD skills."""

from __future__ import annotations

import logging
from typing import Any

from langchain_core.runnables import RunnableConfig
from mylinkedge_agent_tools.langgraph_streaming.annotations import thinking

from jd_agent.graphs.jd_extract.state import JdExtractState
from jd_agent.integrations.skills_graph._bootstrap import ensure_shared_on_path
from jd_agent.integrations.supabase.jd_repository import JobDescription
from jd_agent.shared.demand_seeds import demand_seeds
from jd_agent.shared.jd_event_hub import publish_jd_extraction_data_from_state

logger = logging.getLogger(__name__)

ensure_shared_on_path()

from mylinkedge_agent_tools.graph_algorithms import (  # noqa: E402
    DemandPropagationRequest,
    DemandPropagationResult,
    GraphAlgorithmsClient,
)


def _demands_payload(
    seeds: dict[str, float],
    result: DemandPropagationResult,
) -> dict[str, Any]:
    return {
        "d_star": {sid: round(result.d_star[sid], 4) for sid in sorted(result.d_star)},
        "seeds": {sid: round(seeds[sid], 4) for sid in sorted(seeds)},
        "meta": result.meta,
    }


@thinking("Computing skill demands…")
def compute_demands(
    state: JdExtractState,
    config: RunnableConfig,
) -> dict[str, Any]:
    """Run demand closure on saved JD skills and publish ``JD_EXTRACTION_DATA``.

    Seeds are the skill ids written by ``save_jd_skills``. ``compute_demand``
    walks ``REQUIRES`` / ``USES`` and the payload is published for an
    event-hub consumer, the same way sections are.
    """
    raw_jd = state.get("jd")
    if raw_jd is None:
        raise ValueError("jd is required before compute_demands")
    jd = raw_jd if isinstance(raw_jd, JobDescription) else JobDescription.model_validate(raw_jd)

    seeds = demand_seeds(list(jd.skills))
    logger.info(
        "compute_demands: jd_id=%s skills=%s seeds=%s",
        str(state.get("jd_id") or jd.id or "").strip() or None,
        len(jd.skills),
        len(seeds),
    )
    result = GraphAlgorithmsClient().compute_demand(DemandPropagationRequest(seeds=seeds))
    demands = _demands_payload(seeds, result)
    logger.info(
        "compute_demands: d_star=%s publishing JD_EXTRACTION_DATA kind=demands",
        len(result.d_star),
    )
    publish_jd_extraction_data_from_state(
        state,
        kind="demands",
        data={
            "demands": demands,
            "title_name": jd.title_name,
            "company_name": jd.company_name,
        },
        config=config,
    )
    return {"jd_demands": demands}
