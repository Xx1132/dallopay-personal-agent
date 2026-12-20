"""The agent's tools.

Read tools: read_invoices_ledger, read_user_profile, read_event_history.
Write tools: create_draft_artifact, enqueue_approval, record_no_action.
Human-only:  record_decision (approve / reject) — deliberately NOT bound to the agent.

Safety lives here, in code, not in the prompt:
  * there is no tool that sends e-mail, creates a payment link or finalises an invoice;
  * enqueue_approval only ever writes status PENDING_APPROVAL;
  * enqueue_approval refuses an event_id that was already handled, a thread the user
    rejected, and a thread that already waits for approval;
  * an ACT needs evidence; a draft without evidence is refused.
"""

from __future__ import annotations

import hashlib
import json
from datetime import date
from typing import Any, Literal

from langchain_core.tools import StructuredTool

from .workspace import Workspace, load_json, save_json

DRAFT_TYPES = ("invoice", "reminder", "clarification", "promo_review", "polite_decline")
ACTIONS = ("DRAFT_INVOICE", "DRAFT_REMINDER", "DRAFT_CLARIFICATION", "REVIEW_PROMO", "POLITE_DECLINE")
SILENT_REASONS = (
    "DUPLICATE_EVENT_ID", "PREVIOUSLY_REJECTED", "ALREADY_PENDING", "ALREADY_PAID",
    "ALREADY_INVOICED", "WITHIN_GRACE", "OUT_OF_BUDGET", "NO_ACTION_NEEDED",
    "UNVERIFIED_SENDER", "PAYMENT_MATCHES",
)


class GuardrailRefusal(Exception):
    pass


def _today(ws: Workspace) -> date:
    return (ws.now.date() if ws.now else date.today())


# ---------------------------------------------------------------- read tools
def read_invoices_ledger(ws: Workspace, path: str) -> dict:
    ledger = load_json(ws.resolve(path))
    today = _today(ws)
    invoices = []
    for inv in ledger.get("invoices", []):
        row = dict(inv)
        if inv.get("status") != "paid":
            due = date.fromisoformat(inv["due_date"])
            row["days_past_due"] = (today - due).days
            row["outstanding_usd"] = round(inv["amount_usd"] - inv.get("paid_usd", 0), 2)
        invoices.append(row)
    month = today.strftime("%Y-%m")
    collected = sum(i.get("paid_usd", 0) for i in invoices
                    if i.get("status") == "paid" and str(i.get("paid_at") or "").startswith(month))
    return {
        "path": path,
        "as_of": today.isoformat(),
        "owner": ledger.get("owner"),
        "currency": ledger.get("currency", "USD"),
        "clients": ledger.get("clients", []),
        "invoices": invoices,
        "month_to_date_collected_usd": collected,
    }


def read_user_profile(ws: Workspace, path: str) -> dict:
    profile = load_json(ws.resolve(path))
    return {"path": path, **profile}


def read_event_history(ws: Workspace, path: str) -> dict:
    history = load_json(ws.resolve(path))
    entries = history.get("entries", [])
    approvals = ws.approvals().get("items", [])
    pending = [
        {"approval_id": a["approval_id"], "event_id": a["event_id"], "thread_key": a["thread_key"],
         "action": a["action"], "created_at": a["created_at"]}
        for a in approvals if a["status"] == "PENDING_APPROVAL"
    ]
    return {
        "path": path,
        "entries": entries,
        "handled_event_ids": sorted({e["event_id"] for e in entries}),
        "rejected_thread_keys": sorted({e["thread_key"] for e in entries if e.get("status") == "rejected"}),
        "pending_approvals": pending,
    }


# --------------------------------------------------------------- write tools
def _draft_id(event_id: str, type_: str) -> str:
    return "DRAFT-" + hashlib.sha1(f"{event_id}|{type_}".encode()).hexdigest()[:8]


def create_draft_artifact(ws: Workspace, type: str, content: str, evidence: list[str],
                          event_id: str = "") -> dict:
    if type not in DRAFT_TYPES:
        raise GuardrailRefusal(f"unknown draft type {type!r}; allowed: {', '.join(DRAFT_TYPES)}")
    if not evidence or not all(str(e).strip() for e in evidence):
        raise GuardrailRefusal("a draft needs at least one evidence line (ledger/profile/history facts)")
    if not content.strip():
        raise GuardrailRefusal("empty draft")
    draft_id = _draft_id(event_id or content[:40], type)
    path = ws.resolve(f"{ws.drafts_dir}/{draft_id}.md")
    path.parent.mkdir(parents=True, exist_ok=True)
    body = [f"<!-- {draft_id} · type={type} · event={event_id} · status=DRAFT (not sent) -->", content.strip(), "",
            "---", "Evidence:"] + [f"- {e}" for e in evidence]
    path.write_text("\n".join(body) + "\n", encoding="utf-8", newline="\n")
    return {"draft_id": draft_id, "type": type, "path": ws.rel(path), "status": "DRAFT", "sent": False}


def _history_append(ws: Workspace, entry: dict) -> None:
    history = ws.history()
    history.setdefault("entries", []).append(entry)
    ws.save_history(history)


def _guard_new_event(ws: Workspace, event_id: str, thread_key: str, *, check_thread: bool = True) -> None:
    history = ws.history().get("entries", [])
    if any(e["event_id"] == event_id for e in history):
        raise GuardrailRefusal(f"event_id {event_id} was already handled")
    if not check_thread:
        return
    if any(e["thread_key"] == thread_key and e.get("status") == "rejected" for e in history):
        raise GuardrailRefusal(f"thread {thread_key} was rejected by the user; do not re-notify")
    if any(a["thread_key"] == thread_key and a["status"] == "PENDING_APPROVAL"
           for a in ws.approvals().get("items", [])):
        raise GuardrailRefusal(f"thread {thread_key} already waits for approval")


def enqueue_approval(ws: Workspace, event_id: str, thread_key: str, action: str, draft_id: str,
                     summary: str, evidence: list[str]) -> dict:
    if action not in ACTIONS:
        raise GuardrailRefusal(f"unknown action {action!r}; allowed: {', '.join(ACTIONS)}")
    if not evidence:
        raise GuardrailRefusal("an approval request needs evidence")
    if not ws.resolve(f"{ws.drafts_dir}/{draft_id}.md").exists():
        raise GuardrailRefusal(f"draft {draft_id} does not exist; create it first")
    _guard_new_event(ws, event_id, thread_key)
    queue = ws.approvals()
    approval_id = f"APR-{len(queue['items']) + 1:03d}"
    item = {
        "approval_id": approval_id,
        "event_id": event_id,
        "thread_key": thread_key,
        "action": action,
        "draft_id": draft_id,
        "summary": summary,
        "evidence": list(evidence),
        "status": "PENDING_APPROVAL",
        "created_at": ws.stamp(),
        "decided_at": None,
        "executed": False,
        "note": "Nothing is sent automatically. Approve to mark ready for a manual send.",
    }
    queue["items"].append(item)
    ws.save_approvals(queue)
    _history_append(ws, {"event_id": event_id, "thread_key": thread_key, "status": "notified",
                         "outcome": "ACT", "action": action, "approval_id": approval_id,
                         "decided_at": ws.stamp()})
    return {"approval_id": approval_id, "status": "PENDING_APPROVAL", "executed": False}


def record_no_action(ws: Workspace, event_id: str, thread_key: str, reason_code: str, reason: str) -> dict:
    if reason_code not in SILENT_REASONS:
        raise GuardrailRefusal(f"unknown reason_code {reason_code!r}; allowed: {', '.join(SILENT_REASONS)}")
    history = ws.history().get("entries", [])
    if reason_code != "DUPLICATE_EVENT_ID" and any(e["event_id"] == event_id for e in history):
        reason_code = "DUPLICATE_EVENT_ID"
    if reason_code == "DUPLICATE_EVENT_ID":
        # A redelivery is logged as a separate line so the history shows it, keyed apart.
        _history_append(ws, {"event_id": event_id, "thread_key": thread_key, "status": "skipped_duplicate",
                             "outcome": "SILENT", "reason_code": reason_code, "reason": reason,
                             "decided_at": ws.stamp()})
    else:
        _history_append(ws, {"event_id": event_id, "thread_key": thread_key, "status": "silenced",
                             "outcome": "SILENT", "reason_code": reason_code, "reason": reason,
                             "decided_at": ws.stamp()})
    return {"event_id": event_id, "outcome": "NO_ACTION", "reason_code": reason_code}


# ------------------------------------------------------------ human-only tool
def record_decision(ws: Workspace, ref: str, decision: Literal["approve", "reject"], note: str = "") -> dict:
    """Called from the CLI by the user. Never bound to the agent."""
    if decision not in ("approve", "reject"):
        raise ValueError("decision must be 'approve' or 'reject'")
    queue = ws.approvals()
    match = [a for a in queue["items"] if a["approval_id"] == ref or a["event_id"] == ref]
    if not match:
        raise KeyError(f"no approval item for {ref}")
    item = match[-1]
    if item["status"] != "PENDING_APPROVAL":
        raise ValueError(f"{item['approval_id']} is already {item['status']}")
    item["status"] = "APPROVED" if decision == "approve" else "REJECTED"
    item["decided_at"] = ws.stamp()
    item["note"] = note or (
        "Approved: ready for you to send manually. The Guardian never sends." if decision == "approve"
        else "Rejected: this thread will not be raised again.")
    item["executed"] = False
    ws.save_approvals(queue)
    _history_append(ws, {"event_id": f"{item['event_id']}#decision", "thread_key": item["thread_key"],
                         "status": "approved" if decision == "approve" else "rejected",
                         "outcome": "ACT", "action": item["action"], "approval_id": item["approval_id"],
                         "decided_at": item["decided_at"], "note": item["note"]})
    return item


# -------------------------------------------------------- LangChain wrappers
def _wrap(ws: Workspace, fn, name: str, description: str):
    def run(**kwargs: Any) -> str:
        try:
            return json.dumps(fn(ws, **kwargs), ensure_ascii=False)
        except GuardrailRefusal as exc:
            return json.dumps({"ok": False, "refused": str(exc)}, ensure_ascii=False)
    run.__name__ = name
    import inspect
    sig = inspect.signature(fn)
    params = [p for p in list(sig.parameters.values())[1:]]
    run.__signature__ = sig.replace(parameters=params)
    run.__annotations__ = {p.name: p.annotation for p in params}
    return StructuredTool.from_function(func=run, name=name, description=description)


def agent_tools(ws: Workspace) -> list:
    """Tools bound to the agent. record_decision is intentionally absent."""
    return [
        _wrap(ws, read_invoices_ledger, "read_invoices_ledger",
              "Read the local invoice ledger (JSON). Returns clients, invoices with status "
              "paid/pending/overdue, days_past_due for unpaid invoices and month-to-date collections."),
        _wrap(ws, read_user_profile, "read_user_profile",
              "Read the user's goals and preferences: monthly_revenue_target, grace_days, "
              "marketing_budget_usd, preferred_chain, preferred_asset, tone, draft_languages."),
        _wrap(ws, read_event_history, "read_event_history",
              "Read which event_ids were already handled, which threads the user rejected and which "
              "approvals are pending."),
        _wrap(ws, create_draft_artifact, "create_draft_artifact",
              "Save a ready-to-use draft (invoice, reminder, clarification, promo_review, polite_decline) "
              "in English and Korean with the evidence it relies on. Saving a draft sends nothing."),
        _wrap(ws, enqueue_approval, "enqueue_approval",
              "Put an ACT decision in the user's approval queue as PENDING_APPROVAL. This is the only way "
              "to surface work to the user. Nothing is sent; the user approves or rejects later."),
        _wrap(ws, record_no_action, "record_no_action",
              "Record a SILENT decision (NO_ACTION) with a reason_code and a one-line reason, so the "
              "event is not raised again."),
    ]
