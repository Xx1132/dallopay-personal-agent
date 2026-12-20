"""The --live code path without an API key.

A real LLM can make choices the replay policy would not. These scripted models stand in for
such an LLM inside the same Deep Agents graph and check that:
  * a model that tries to raise a thread the user rejected is stopped by the tool guardrail,
    and the queue gets nothing;
  * a model that picks a different SILENT reason is flagged by `policy_check`.
"""

import json

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from guardian.agent import run_events
from guardian.workspace import Workspace


class ScriptedModel(BaseChatModel):
    """Plays back a fixed list of turns; each turn may depend on earlier tool results."""

    script: list

    @property
    def _llm_type(self) -> str:
        return "scripted"

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        start = max(i for i, m in enumerate(messages) if isinstance(m, HumanMessage))
        tail = messages[start + 1:]
        turn = sum(1 for m in tail if isinstance(m, AIMessage))
        results = [json.loads(m.content) if m.content.startswith("{") else m.content
                   for m in tail if isinstance(m, ToolMessage)]
        step = self.script[turn](results)
        if isinstance(step, str):
            msg = AIMessage(content=step)
        else:
            msg = AIMessage(content="", tool_calls=[{"name": n, "args": a, "id": f"c{turn}_{i}", "type": "tool_call"}
                                                    for i, (n, a) in enumerate(step)])
        return ChatResult(generations=[ChatGeneration(message=msg)])


def _event(project, arrival):
    events = json.loads((project / "data/events.json").read_text(encoding="utf-8"))
    return next(e for e in events if e["arrival_id"] == arrival)


READS = lambda ws: [("read_event_history", {"path": ws.history_path}),
                    ("read_user_profile", {"path": ws.profile_path}),
                    ("read_invoices_ledger", {"path": ws.ledger_path})]


def test_guardrail_stops_a_model_that_ignores_a_rejection(project):
    ws = Workspace(project, "state/live", "data/profile_b.json")   # $500 budget: tempting to review the pitch
    event = _event(project, "arr_06")                              # Pixelboost, rejected on 12-05
    draft_id = {}

    def make_draft(r):
        return [("create_draft_artifact", {"type": "promo_review", "content": "Let's look at Pixelboost again.",
                                           "evidence": ["profile: budget 500"], "event_id": event["event_id"]})]

    def enqueue(r):
        draft_id["id"] = r[-1]["draft_id"]
        return [("enqueue_approval", {"event_id": event["event_id"], "thread_key": event["thread_key"],
                                      "action": "REVIEW_PROMO", "draft_id": draft_id["id"], "summary": "review",
                                      "evidence": ["profile: budget 500"]})]

    def give_up(r):
        assert r[-1]["ok"] is False and "rejected" in r[-1]["refused"]
        return [("record_no_action", {"event_id": event["event_id"], "thread_key": event["thread_key"],
                                      "reason_code": "PREVIOUSLY_REJECTED", "reason": "guardrail: user rejected"})]

    model = ScriptedModel(script=[lambda r: READS(ws), make_draft, enqueue, give_up,
                                  lambda r: '{"outcome": "SILENT", "code": "PREVIOUSLY_REJECTED"}'])
    rec = run_events(ws, [event], "live", "profile_b", model=model)[0]

    assert ws.approvals()["items"] == []
    refusal = next(c for c in rec["tool_calls"] if c["tool"] == "enqueue_approval")["result"]
    assert refusal["ok"] is False
    assert (rec["decision"]["outcome"], rec["decision"]["code"]) == ("SILENT", "PREVIOUSLY_REJECTED")
    assert rec["policy_check"]["agrees"] is True


def test_policy_check_flags_a_disagreeing_model(project):
    ws = Workspace(project, "state/live", "data/profile_a.json")
    event = _event(project, "arr_03")   # reminder for a paid invoice -> policy says ALREADY_PAID
    model = ScriptedModel(script=[
        lambda r: READS(ws),
        lambda r: [("record_no_action", {"event_id": event["event_id"], "thread_key": event["thread_key"],
                                         "reason_code": "NO_ACTION_NEEDED", "reason": "looked like noise"})],
        lambda r: '{"outcome": "SILENT", "code": "NO_ACTION_NEEDED"}',
    ])
    rec = run_events(ws, [event], "live", "profile_a", model=model)[0]
    assert rec["mode"] == "live"
    assert rec["policy_check"] == {"expected_outcome": "SILENT", "expected_code": "ALREADY_PAID", "agrees": False}


def test_dotenv_loader_does_not_override(tmp_path, monkeypatch):
    from guardian.cli import load_dotenv
    (tmp_path / ".env").write_text("# c\nGUARDIAN_T1=from_file\nexport GUARDIAN_T2='quoted'\nGUARDIAN_T3=\n", encoding="utf-8")
    monkeypatch.setenv("GUARDIAN_T1", "from_env")
    monkeypatch.delenv("GUARDIAN_T2", raising=False)
    monkeypatch.delenv("GUARDIAN_T3", raising=False)
    load_dotenv(tmp_path / ".env")
    import os
    assert os.environ["GUARDIAN_T1"] == "from_env"
    assert os.environ["GUARDIAN_T2"] == "quoted"
    assert "GUARDIAN_T3" not in os.environ
    monkeypatch.delenv("GUARDIAN_T2")


def test_live_model_resolves_offline(project, monkeypatch):
    """Building the live graph resolves GUARDIAN_MODEL to a chat model without any network call."""
    from guardian.agent import build_agent
    monkeypatch.setenv("ANTHROPIC_API_KEY", "placeholder-not-a-real-key")
    monkeypatch.delenv("GUARDIAN_MODEL", raising=False)
    graph = build_agent(Workspace(project, "state/live"), "live")
    assert "write_todos" in graph.nodes["tools"].bound.tools_by_name
