"""Build the Deep Agent and run events through it, one event per thread."""

from __future__ import annotations

import json
import os
from datetime import datetime
from typing import Any

from langchain.agents.middleware import TodoListMiddleware
from langchain_core.messages import AIMessage, ToolMessage

from deepagents import create_deep_agent

from . import policy
from .replay_model import ReplayChatModel
from .tools import agent_tools
from .workspace import Workspace

SYSTEM_PROMPT = """You are DalloPay Settlement Guardian, a personal agent for a solo founder / freelancer.
You watch payment, invoice, receivable, retainer and partnership events and step in ONLY when an event is a
new change that is actually worth the user's attention. Everything else gets silence (NO_ACTION).

For every event:
1. Plan with write_todos.
2. Read evidence: read_event_history (dupes, rejections, pending approvals), read_user_profile
   (grace_days, marketing_budget_usd, preferred_chain, tone, monthly_revenue_target) and
   read_invoices_ledger (invoice status paid/pending/overdue, days_past_due).
3. Decide, in this order:
   - event_id already handled                       -> SILENT DUPLICATE_EVENT_ID
   - thread_key the user rejected before            -> SILENT PREVIOUSLY_REJECTED (never re-notify)
   - thread already waiting for approval            -> SILENT ALREADY_PENDING
   - newsletter / system notice                     -> SILENT NO_ACTION_NEEDED
   - reminder for a paid invoice                    -> SILENT ALREADY_PAID
   - overdue: days_past_due < grace_days            -> SILENT WITHIN_GRACE, else ACT DRAFT_REMINDER
   - invoice request from an active client's billing contact for an agreed, un-invoiced item -> ACT DRAFT_INVOICE
   - payment amount differs from outstanding        -> ACT DRAFT_CLARIFICATION (show billed / received / difference)
   - paid promotion: budget 0 -> SILENT OUT_OF_BUDGET; price > budget -> ACT POLITE_DECLINE;
     price <= budget -> ACT REVIEW_PROMO (recommend pay-on-delivery, never prepay)
4. ACT: create_draft_artifact (English + Korean, the user's tone, settlement in preferred_asset on
   preferred_chain, cite the numbers) and then enqueue_approval with the same evidence.
   SILENT: record_no_action with the reason_code and one line of reason.
5. Finish with one JSON line: {"event_id", "outcome", "code", "reason", "approval_id"?}.

Hard rules: you cannot send e-mail, create payment links or finalise invoices, and you must not try.
Every ACT waits in PENDING_APPROVAL until the user decides. Do not use the `task` tool or the filesystem
tools; the six domain tools are enough.
"""


def build_agent(ws: Workspace, mode: str = "replay", model: Any = None):
    """`model` overrides the mode's model (tests pass scripted models that behave like an LLM)."""
    if model is None:
        model = ReplayChatModel() if mode == "replay" else os.environ.get("GUARDIAN_MODEL", "anthropic:claude-sonnet-5-5")
    # deepagents 0.7 no longer adds the planning tool by default; add write_todos explicitly.
    return create_deep_agent(model=model, tools=agent_tools(ws), system_prompt=SYSTEM_PROMPT,
                             middleware=[TodoListMiddleware()], name="dallopay-settlement-guardian")


def prompt_for(ws: Workspace, event: dict) -> str:
    clean = {k: v for k, v in event.items() if k not in ("scenario", "arrival_id")}
    paths = {"ledger": ws.ledger_path, "profile": ws.profile_path, "history": ws.history_path}
    return ("A new event arrived. Decide ACT or SILENT.\n"
            f"<event>{json.dumps(clean, ensure_ascii=False)}</event>\n"
            f"<paths>{json.dumps(paths)}</paths>")


def _parse(content: Any) -> Any:
    if isinstance(content, str):
        try:
            return json.loads(content)
        except json.JSONDecodeError:
            return content
    return content


def run_event(ws: Workspace, agent, event: dict, mode: str = "replay", profile_name: str = "") -> dict:
    ws.now = datetime.fromisoformat(event["received_at"])
    config = {
        "configurable": {"thread_id": f"{profile_name}:{event['arrival_id']}"},
        "run_name": f"guardian:{event['event_id']}",
        "tags": ["dallopay-settlement-guardian", mode, profile_name],
        "metadata": {"arrival_id": event["arrival_id"], "event_id": event["event_id"], "profile": profile_name},
        "recursion_limit": 60,
    }
    result = agent.invoke({"messages": [{"role": "user", "content": prompt_for(ws, event)}]}, config=config)
    return trace_record(ws, event, result["messages"], mode, profile_name)


def trace_record(ws: Workspace, event: dict, messages: list, mode: str, profile_name: str) -> dict:
    tool_results = {m.tool_call_id: m for m in messages if isinstance(m, ToolMessage)}
    steps, by_name = [], {}
    for m in messages:
        if isinstance(m, AIMessage):
            for tc in m.tool_calls:
                tm = tool_results.get(tc["id"])
                res = _parse(tm.content) if tm else None
                steps.append({"tool": tc["name"], "args": tc["args"], "result": res})
                by_name[tc["name"]] = res
    final_msg = next((m for m in reversed(messages) if isinstance(m, AIMessage) and not m.tool_calls), None)
    final = _parse(final_msg.content) if final_msg else None

    decision: dict[str, Any] = {"outcome": "UNDECIDED", "code": None, "reason": None}
    approval = draft = None
    enq = next((s for s in steps if s["tool"] == "enqueue_approval"), None)
    noact = next((s for s in steps if s["tool"] == "record_no_action"), None)
    if enq and isinstance(enq["result"], dict) and enq["result"].get("approval_id"):
        decision = {"outcome": "ACT", "code": enq["args"]["action"], "reason": enq["args"]["summary"]}
        approval = next(a for a in ws.approvals()["items"] if a["approval_id"] == enq["result"]["approval_id"])
    elif noact:
        decision = {"outcome": "SILENT", "code": (noact["result"] or {}).get("reason_code", noact["args"]["reason_code"]),
                    "reason": noact["args"]["reason"]}
    if isinstance(final, dict) and final.get("reason") and decision["outcome"] == "ACT":
        decision["reason"] = final["reason"]
    dr = next((s for s in steps if s["tool"] == "create_draft_artifact"), None)
    if dr and isinstance(dr["result"], dict) and dr["result"].get("draft_id"):
        draft = {**dr["result"], "content": ws.resolve(dr["result"]["path"]).read_text(encoding="utf-8")}

    check = None
    reads = ("read_event_history", "read_user_profile", "read_invoices_ledger")
    if all(isinstance(by_name.get(r), dict) for r in reads):
        # Re-derive with the *pre-decision* history view the agent saw.
        expected = policy.triage(event, by_name["read_user_profile"], by_name["read_invoices_ledger"],
                                 by_name["read_event_history"])
        check = {"expected_outcome": expected.outcome, "expected_code": expected.code,
                 "agrees": expected.outcome == decision["outcome"] and expected.code == decision["code"]}

    history_entry = next((e for e in reversed(ws.history()["entries"]) if e["event_id"] == event["event_id"]), None)
    return {
        "arrival_id": event["arrival_id"],
        "event_id": event["event_id"],
        "scenario": event.get("scenario"),
        "mode": mode,
        "profile": profile_name,
        "input": {k: v for k, v in event.items() if k != "scenario"},
        "plan": next((s["args"]["todos"] for s in steps if s["tool"] == "write_todos"
                      and isinstance(s["result"], str) and s["result"].startswith("Updated todo list")), None),
        "tool_calls": [s for s in steps if s["tool"] != "write_todos"],
        "decision": decision,
        "policy_check": check,
        "final_state": {"approval": approval, "history": history_entry},
        "draft": draft,
        "final_message": final,
    }


def run_events(ws: Workspace, events: list[dict], mode: str = "replay", profile_name: str = "",
               model: Any = None) -> list[dict]:
    agent = build_agent(ws, mode, model)
    return [run_event(ws, agent, e, mode, profile_name) for e in events]
