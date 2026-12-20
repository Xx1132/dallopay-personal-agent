"""Same events, two profiles: the decisions and drafts must actually differ."""

import json

import pytest

from guardian import policy
from guardian.cli import cmd_personalize, run_pair


@pytest.fixture
def pair(project):
    run_a, run_b = run_pair(project, "replay")
    return {r["arrival_id"]: r for r in run_a}, {r["arrival_id"]: r for r in run_b}


def _d(rec):
    return rec["decision"]["outcome"], rec["decision"]["code"]


def test_overdue_intervention_depends_on_grace_days(pair):
    a, b = pair
    assert _d(a["arr_02"]) == ("ACT", "DRAFT_REMINDER")
    assert _d(b["arr_02"]) == ("SILENT", "WITHIN_GRACE")


def test_paid_promo_depends_on_budget(pair):
    a, b = pair
    assert _d(a["arr_05"]) == ("SILENT", "OUT_OF_BUDGET")
    assert _d(b["arr_05"]) == ("ACT", "REVIEW_PROMO")
    assert "never prepay" in b["arr_05"]["draft"]["content"]


def test_drafts_follow_chain_and_tone(pair):
    a, b = pair
    for arr in ("arr_01", "arr_07"):
        ta, tb = a[arr]["draft"]["content"], b[arr]["draft"]["content"]
        # the user-facing pay-in line follows preferred_chain (the received tx itself stays on Base)
        assert "in USDC on Base" in ta and "in USDC on Solana" not in ta
        assert "in USDC on Solana" in tb and "in USDC on Base" not in tb
        assert "\nHi " in ta and "\nDear " in tb


def test_rejection_and_dedupe_do_not_depend_on_profile(pair):
    a, b = pair
    for arr in ("arr_03", "arr_04", "arr_06", "arr_08"):
        assert _d(a[arr]) == _d(b[arr])
    assert _d(b["arr_06"]) == ("SILENT", "PREVIOUSLY_REJECTED")  # $500 budget does not reopen a rejected pitch


def test_diff_file_is_generated(project, replay_args):
    md = cmd_personalize(replay_args, project)
    out = (project / "traces/personalization_diff.md").read_text(encoding="utf-8")
    assert md == out
    assert out.count("**decision**") == 3
    assert "`grace_days` 3 → 7" in out and "`marketing_budget_usd` 0 → 500" in out
    assert "USDC on Base" in out and "USDC on Solana" in out


# ---- policy-level boundaries (no graph needed) ------------------------------
def _ledger_with_overdue(days):
    return {"as_of": "2026-12-18", "clients": [{"client_id": "c", "name": "C", "contact_name": "Al B"}],
            "invoices": [{"invoice_id": "I1", "client_id": "c", "reference": "r", "amount_usd": 100, "paid_usd": 0,
                          "due_date": "2026-12-01", "status": "overdue", "days_past_due": days, "outstanding_usd": 100}]}


EMPTY_HISTORY = {"entries": [], "handled_event_ids": [], "rejected_thread_keys": [], "pending_approvals": []}
EVENT = {"event_id": "e", "thread_key": "t", "kind": "overdue_check", "data": {"invoice_id": "I1"}}


@pytest.mark.parametrize("days,grace,outcome", [(3, 3, "ACT"), (2, 3, "SILENT"), (6, 7, "SILENT"), (7, 7, "ACT")])
def test_grace_boundary(days, grace, outcome):
    prof = {"grace_days": grace, "tone": "friendly", "preferred_chain": "base", "preferred_asset": "USDC"}
    assert policy.triage(EVENT, prof, _ledger_with_overdue(days), EMPTY_HISTORY).outcome == outcome


@pytest.mark.parametrize("budget,code", [(0, "OUT_OF_BUDGET"), (100, "POLITE_DECLINE"), (500, "REVIEW_PROMO")])
def test_budget_modes(project, budget, code):
    events = json.loads((project / "data/events.json").read_text(encoding="utf-8"))
    promo = next(e for e in events if e["arrival_id"] == "arr_05")
    prof = {"marketing_budget_usd": budget, "tone": "formal", "preferred_chain": "solana", "preferred_asset": "USDC",
            "display_name": "Mina"}
    assert policy.triage(promo, prof, {"clients": [], "invoices": []}, EMPTY_HISTORY).code == code
