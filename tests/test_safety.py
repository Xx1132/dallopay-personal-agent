"""No outbound action is reachable from the agent."""

import json

import pytest

from guardian.agent import build_agent
from guardian.tools import GuardrailRefusal, agent_tools, create_draft_artifact, read_user_profile
from guardian.workspace import Workspace


def test_agent_tool_surface(project):
    ws = Workspace(project, "state/t")
    names = {t.name for t in agent_tools(ws)}
    assert names == {"read_invoices_ledger", "read_user_profile", "read_event_history",
                     "create_draft_artifact", "enqueue_approval", "record_no_action"}
    assert "record_decision" not in names
    assert not any(word in n for n in names for word in ("send", "email", "pay", "transfer", "finalize"))


def test_deep_agent_graph_builds_with_planning(project):
    graph = build_agent(Workspace(project, "state/t"), "replay")
    tools_node = graph.nodes["tools"].bound
    bound = set(tools_node.tools_by_name)
    assert "write_todos" in bound and "enqueue_approval" in bound and "record_decision" not in bound


def test_draft_needs_evidence(project):
    ws = Workspace(project, "state/t")
    with pytest.raises(GuardrailRefusal):
        create_draft_artifact(ws, "invoice", "hello", [], "e1")
    with pytest.raises(GuardrailRefusal):
        create_draft_artifact(ws, "wire_transfer", "hello", ["x"], "e1")
    out = create_draft_artifact(ws, "invoice", "hello", ["ledger: fact"], "e1")
    assert out["sent"] is False and (project / out["path"]).exists()


def test_paths_are_confined(project):
    ws = Workspace(project, "state/t")
    with pytest.raises(PermissionError):
        read_user_profile(ws, "../../etc/passwd")
    tool = next(t for t in agent_tools(ws) if t.name == "read_user_profile")
    with pytest.raises(PermissionError):
        tool.invoke({"path": "../outside.json"})
    assert json.loads(tool.invoke({"path": "data/profile_a.json"}))["grace_days"] == 3
