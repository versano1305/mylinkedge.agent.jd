from langgraph.checkpoint.memory import InMemorySaver

from jd_agent.container import graph_registry


def test_runs_survive_a_closed_browser(monkeypatch):
    monkeypatch.setattr(graph_registry, "get_mongo_checkpointer", InMemorySaver)
    registry = graph_registry.build_graph_registry()
    assert registry.graph_ids() == ["gap_collect", "jd_extract", "resume_generate"]
    assert all(registry.get(graph_id).continue_on_disconnect for graph_id in registry.graph_ids())
