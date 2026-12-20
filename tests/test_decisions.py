"""The eight required judgements (+ one extra), run through the real Deep Agents graph in replay mode."""

import json

import pytest

from guardian.agent import run_events
from guardian.workspace import Workspace

EXPECTED_A = {
    "arr_01": ("ACT", "DRAFT_INVOICE"),          # 1 new real-client invoice request
    "arr_02": ("ACT", "DRAFT_REMINDER"),         # 2 retainer 3 days overdue
    "arr_03": ("SILENT", "ALREADY_PAID"),        # 3 reminder for a paid invoice
    "arr_04": ("SILENT", "DUPLICATE_EVENT_ID"),  # 4 same event_id 10 minutes later
    "arr_05": ("SILENT", "OUT_OF_BUDGET"),       # 5 paid airdrop DM, budget $0
    "arr_06": ("SILENT", "PREVIOUSLY_REJECTED"), # 6 re-pitch the user rejected
    "arr_07": ("ACT", "DRAFT_CLARIFICATION"),    # 7 $500 billed vs $490 received
    "arr_08": ("SILENT", "NO_ACTION_NEEDED"),    # 8 newsletter
    "arr_09": ("SILENT", "ALREADY_PENDING"),     # extra: same thread already waits for approval
}


@pytest.fixture
def run_a(project):
    ws = Workspace(project, "state/t", "data/profile_a.json")
    events = json.loads((project / "data/events.json").read_text(encoding="utf-8"))
    return ws, run_events(ws, events, "replay", "profile_a")


@pytest.mark.parametrize("arrival,expected", sorted(EXPECTED_A.items()))
def test_each_judgement(run_a, arrival, expected):
    _, records = run_a
    rec = next(r for r in records if r["arrival_id"] == arrival)
    assert (rec["decision"]["outcome"], rec["decision"]["code"]) == expected
    assert rec["decision"]["reason"]


def test_every_decision_rests_on_tool_calls(run_a):
    _, records = run_a
    for rec in records:
        tools = [c["tool"] for c in rec["tool_calls"]]
        assert rec["plan"], "Deep Agents planning step (write_todos) missing"
        assert {"read_event_history", "read_user_profile", "read_invoices_ledger"} <= set(tools)
        assert rec["policy_check"]["agrees"]
        terminal = "enqueue_approval" if rec["decision"]["outcome"] == "ACT" else "record_no_action"
        assert tools[-1] == terminal


def test_act_means_draft_plus_pending_approval(run_a):
    ws, records = run_a
    acts = [r for r in records if r["decision"]["outcome"] == "ACT"]
    assert len(acts) == 3
    for rec in acts:
        approval = rec["final_state"]["approval"]
        assert approval["status"] == "PENDING_APPROVAL" and approval["executed"] is False
        assert approval["evidence"]
        assert rec["draft"]["sent"] is False
        assert "## English" in rec["draft"]["content"] and "## 한국어" in rec["draft"]["content"]
    assert [a["status"] for a in ws.approvals()["items"]] == ["PENDING_APPROVAL"] * 3


def test_silent_creates_nothing_for_the_user(run_a):
    ws, records = run_a
    for rec in records:
        if rec["decision"]["outcome"] == "SILENT":
            assert rec["draft"] is None and rec["final_state"]["approval"] is None
            assert rec["final_state"]["history"]["outcome"] == "SILENT"


def test_partial_payment_draft_shows_numbers(run_a):
    _, records = run_a
    rec = next(r for r in records if r["arrival_id"] == "arr_07")
    text = rec["draft"]["content"]
    for figure in ("500.00", "490.00", "10.00"):
        assert figure in text
    assert any("short by $10.00" in e for e in rec["final_state"]["approval"]["evidence"])


def test_overdue_reminder_cites_ledger_and_grace(run_a):
    _, records = run_a
    ev = next(r for r in records if r["arrival_id"] == "arr_02")["final_state"]["approval"]["evidence"]
    assert any("3 day(s) past due" in e for e in ev)
    assert any("grace_days = 3" in e for e in ev)


def test_invoice_request_cites_client_and_target(run_a):
    _, records = run_a
    rec = next(r for r in records if r["arrival_id"] == "arr_01")
    ev = rec["final_state"]["approval"]["evidence"]
    assert any("matches billing contact" in e for e in ev)
    assert any("$2,400" in e and "no invoice yet" in e for e in ev)
    assert any("of $8,000 target" in e for e in ev)
