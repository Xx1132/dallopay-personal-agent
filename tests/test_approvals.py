"""Approval queue: nothing executes, decisions persist, rejected threads stay quiet."""

import json

import pytest

from guardian.agent import run_events
from guardian.tools import GuardrailRefusal, agent_tools, enqueue_approval, record_decision
from guardian.workspace import Workspace


def _events(project, name="events.json"):
    return json.loads((project / "data" / name).read_text(encoding="utf-8"))


@pytest.fixture
def ran(project):
    ws = Workspace(project, "state/t", "data/profile_a.json")
    run_events(ws, _events(project), "replay", "profile_a")
    return ws


def test_approve_and_reject_persist_across_reload(project, ran):
    record_decision(ran, "APR-001", "approve")
    record_decision(ran, "evt_harbor_overdue_1218", "reject", "talk to Sam myself")
    fresh = Workspace(project, "state/t", "data/profile_a.json")  # new process, same files
    items = {a["approval_id"]: a for a in fresh.approvals()["items"]}
    assert items["APR-001"]["status"] == "APPROVED" and items["APR-001"]["executed"] is False
    assert items["APR-002"]["status"] == "REJECTED" and items["APR-002"]["executed"] is False
    assert items["APR-003"]["status"] == "PENDING_APPROVAL"
    assert "invoice:INV-2026-041:reminder" in {e["thread_key"] for e in fresh.history()["entries"] if e["status"] == "rejected"}


def test_rejected_thread_is_not_raised_again(project, ran):
    record_decision(ran, "APR-002", "reject")
    before = len(ran.approvals()["items"])
    fresh = Workspace(project, "state/t", "data/profile_a.json")
    rec = run_events(fresh, _events(project, "events_followup.json"), "replay", "profile_a")[0]
    assert (rec["decision"]["outcome"], rec["decision"]["code"]) == ("SILENT", "PREVIOUSLY_REJECTED")
    assert len(fresh.approvals()["items"]) == before


def test_approved_item_is_not_sent_or_requeued(project, ran):
    record_decision(ran, "APR-001", "approve")
    again = run_events(ran, _events(project), "replay", "profile_a")
    assert all(r["decision"]["outcome"] == "SILENT" for r in again)
    assert {r["decision"]["code"] for r in again} == {"DUPLICATE_EVENT_ID"}
    assert len(ran.approvals()["items"]) == 3
    assert all(a["executed"] is False for a in ran.approvals()["items"])


def test_decision_cannot_be_made_twice(ran):
    record_decision(ran, "APR-001", "reject")
    with pytest.raises(ValueError):
        record_decision(ran, "APR-001", "approve")
    with pytest.raises(KeyError):
        record_decision(ran, "APR-999", "approve")


def test_enqueue_guardrails_in_code(ran):
    record_decision(ran, "APR-002", "reject")
    draft = ran.approvals()["items"][1]["draft_id"]
    with pytest.raises(GuardrailRefusal, match="rejected"):
        enqueue_approval(ran, "evt_new", "invoice:INV-2026-041:reminder", "DRAFT_REMINDER", draft, "s", ["e"])
    with pytest.raises(GuardrailRefusal, match="already handled"):
        enqueue_approval(ran, "evt_quill_payment_1218", "x:y", "DRAFT_CLARIFICATION", draft, "s", ["e"])
    with pytest.raises(GuardrailRefusal, match="already waits"):
        enqueue_approval(ran, "evt_new2", "invoice:INV-2026-043:payment", "DRAFT_CLARIFICATION", draft, "s", ["e"])
    # Through the LangChain tool wrapper the agent gets a refusal, not an exception.
    tool = next(t for t in agent_tools(ran) if t.name == "enqueue_approval")
    out = json.loads(tool.invoke({"event_id": "evt_new", "thread_key": "invoice:INV-2026-041:reminder",
                                  "action": "DRAFT_REMINDER", "draft_id": draft, "summary": "s", "evidence": ["e"]}))
    assert out["ok"] is False and "rejected" in out["refused"]
