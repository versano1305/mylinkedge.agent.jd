"""A failed ``jd_extract`` run publishes one ``jd_extraction_error`` on every host."""

import importlib
import logging
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver
from langgraph_streaming.v1 import turn_stream_pb2 as pb2
from mylinkedge_agent_tools.event_hub import (
    EventMessageContext,
    HandlerRetryError,
    HubPublisher,
    JdExtractionQueued,
)
from mylinkedge_agent_tools.langgraph_streaming.grpc.servicer import GraphTurnServicer
from mylinkedge_agent_tools.langgraph_streaming.http import HttpSettings, create_app
from mylinkedge_agent_tools.langgraph_streaming.http.auth import mint_session_token
from mylinkedge_agent_tools.langgraph_streaming.proto_utils import dict_to_struct

from jd_agent.container import graph_registry
from jd_agent.container.graph_invoke import GraphInvoker
from jd_agent.container.runners.sqs.handlers import AgentJdQueuedHandlers
from jd_agent.graphs.jd_extract.jd_extract_graph import graph as jd_extract

save_jd_sections = importlib.import_module(
    "jd_agent.graphs.jd_extract.nodes.save_jd_sections.node"
)

JD_ID = "11111111-1111-1111-1111-111111111111"
CONTEXT = {
    "jd_id": JD_ID,
    "jd": {"id": JD_ID, "origin_type": "copy_paste", "origin_jd": "Senior engineer"},
}
SETTINGS = HttpSettings(service_secret="service", session_jwt_secret="jwt" * 16)


@pytest.fixture
def published(monkeypatch):
    """Events published while ``save_jd_sections`` always fails."""

    def fail():
        raise ConnectionError("LiteLLM is down")

    events = []
    monkeypatch.setenv("JD_LIFECYCLE_EVENTS_ENABLED", "1")
    monkeypatch.setattr(HubPublisher, "publish", lambda self, event: events.append(event))
    monkeypatch.setattr(save_jd_sections, "client_from_env", fail)
    monkeypatch.setattr(graph_registry, "get_mongo_checkpointer", InMemorySaver)
    return events


def assert_one_error(published, run_id):
    assert [event.type.value for event in published] == [
        "jd_extraction_start",
        "jd_extraction_error",
    ]
    error = published[-1]
    assert error.user_id is None
    assert error.payload.job_description_id == JD_ID
    assert error.payload.run_id == run_id
    assert error.payload.reason == "ConnectionError: LiteLLM is down"


@pytest.mark.parametrize("route", ["stream", "async"])
def test_http(published, caplog, route):
    app = create_app(graph_registry.build_graph_registry(), SETTINGS)
    with TestClient(app) as client:
        thread_id = client.post(
            "/threads",
            headers={"X-Service-Secret": SETTINGS.service_secret},
            json={"graph_id": "jd_extract", "sub": "user:1", "context": CONTEXT},
        ).json()["thread_id"]
        token = mint_session_token(
            SETTINGS, sub="user:1", thread_id=thread_id, graph_id="jd_extract"
        )
        headers = {"Authorization": f"Bearer {token}"}
        assert client.post(f"/threads/{thread_id}/{route}", headers=headers).is_success
        while "Graph turn failed" not in caplog.text:
            client.get("/health")

    assert_one_error(published, thread_id)
    assert "LiteLLM is down" in caplog.text
    assert "Error in JdExtractFailurePublisher" not in caplog.text


async def test_grpc(published, caplog):
    servicer = GraphTurnServicer(graph_registry.build_graph_registry())
    request = pb2.StreamTurnRequest(
        graph_id="jd_extract", thread_id="t1", bootstrap=dict_to_struct(CONTEXT)
    )
    context = SimpleNamespace(cancelled=lambda: False)
    events = [event async for event in servicer.StreamTurn(request, context)]

    assert any(event.error.message == "LiteLLM is down" for event in events)
    assert_one_error(published, "t1")
    assert "LiteLLM is down" in caplog.text


async def test_failed_publish_keeps_the_original_error(published, monkeypatch, caplog):
    def fail(**_):
        raise RuntimeError("SNS is down")

    monkeypatch.setattr("jd_agent.container.jd_extract_failure.publish_jd_extraction_error", fail)
    graph = graph_registry.build_graph_registry().get("jd_extract").resolve_graph()
    with pytest.raises(ConnectionError, match="LiteLLM is down"):
        await graph.ainvoke(CONTEXT, {"configurable": {"thread_id": "t1"}})
    assert "SNS is down" in caplog.text


async def test_sqs_reports_only_the_last_attempt(published, monkeypatch, caplog):
    class GraphWithJd:
        """The queued event carries only the id, so add the row ``initialize`` needs."""

        async def ainvoke(self, graph_input, config):
            return await jd_extract.ainvoke({**CONTEXT, **graph_input}, config)

    monkeypatch.setenv("SQS_MAX_RECEIVE_COUNT", "3")
    handlers = AgentJdQueuedHandlers()
    handlers._invoker = GraphInvoker({"jd_extract": GraphWithJd()})
    event = JdExtractionQueued(
        initiator="jd_extract",
        payload={"job_id": "job", "job_description_id": JD_ID, "run_id": "r1"},
    )
    for attempt in ("1", "2", "3"):
        ctx = EventMessageContext("m", "r", "", {"ApproximateReceiveCount": attempt})
        with caplog.at_level(logging.ERROR), pytest.raises(HandlerRetryError):
            await handlers.handle_jd_extraction(event, ctx)
        if attempt != "3":
            assert all(e.type.value == "jd_extraction_start" for e in published)

    assert_one_error(published[-2:], "r1")
    assert published[-1].payload.job_id == "job"
    assert "LiteLLM is down" in caplog.text
