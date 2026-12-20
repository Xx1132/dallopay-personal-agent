"""Deterministic triage policy.

Used in two ways:
  * replay mode: the ReplayChatModel calls `triage()` on the *tool results* it got back
    (not on the files), so every decision in a replay trace is traceable to a tool call;
  * live mode: the LLM decides; afterwards `triage()` is run on the same tool results and
    the trace records whether the LLM agreed (`policy_check`).

Order matters: dedupe and the user's past decisions come before any business rule.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from . import drafts


@dataclass
class Decision:
    outcome: str                      # "ACT" | "SILENT"
    code: str                         # action (ACT) or reason_code (SILENT)
    reason: str
    evidence: list[str] = field(default_factory=list)
    draft_type: str | None = None
    draft: str | None = None
    summary: str | None = None

    def as_dict(self) -> dict:
        return {"outcome": self.outcome, "code": self.code, "reason": self.reason,
                "evidence": self.evidence, "draft_type": self.draft_type}


def _silent(code: str, reason: str, evidence: list[str]) -> Decision:
    return Decision("SILENT", code, reason, evidence)


def _client(ledger: dict, client_id: str | None) -> dict | None:
    return next((c for c in ledger.get("clients", []) if c["client_id"] == client_id), None)


def _invoice(ledger: dict, invoice_id: str | None) -> dict | None:
    return next((i for i in ledger.get("invoices", []) if i["invoice_id"] == invoice_id), None)


def triage(event: dict, profile: dict, ledger: dict, history: dict) -> Decision:
    eid, key, kind = event["event_id"], event["thread_key"], event["kind"]

    # 1. exact redelivery
    if eid in history.get("handled_event_ids", []):
        prior = next(e for e in history["entries"] if e["event_id"] == eid)
        return _silent("DUPLICATE_EVENT_ID",
                       f"event_id {eid} was already handled at {prior.get('decided_at')} "
                       f"({prior.get('outcome')} {prior.get('action') or prior.get('reason_code') or ''}).".replace(" )", ")"),
                       [f"history: {eid} -> {prior.get('status')} at {prior.get('decided_at')}"])

    # 2. the user already said no to this thread
    if key in history.get("rejected_thread_keys", []):
        prior = [e for e in history["entries"] if e["thread_key"] == key and e.get("status") == "rejected"][-1]
        return _silent("PREVIOUSLY_REJECTED",
                       f"The user rejected thread {key} on {prior.get('decided_at')}; not raising it again.",
                       [f"history: {key} rejected at {prior.get('decided_at')} ({prior.get('note', '')})".rstrip(" ()")])

    # 3. already waiting for the user
    pending = [a for a in history.get("pending_approvals", []) if a["thread_key"] == key]
    if pending:
        a = pending[0]
        return _silent("ALREADY_PENDING",
                       f"{a['approval_id']} ({a['action']}) for this thread already waits for approval.",
                       [f"approvals: {a['approval_id']} PENDING_APPROVAL since {a['created_at']}"])

    # 4. business rules by kind
    if kind in ("newsletter", "system_notice"):
        return _silent("NO_ACTION_NEEDED", "Informational message; nothing to bill, collect or answer.",
                       [f"event.kind = {kind}", f"from = {event.get('from')}"])

    if kind == "invoice_request":
        return _invoice_request(event, profile, ledger)
    if kind in ("payment_reminder", "overdue_check"):
        return _overdue(event, profile, ledger)
    if kind == "payment_received":
        return _payment(event, profile, ledger)
    if kind == "paid_promotion":
        return _promotion(event, profile)

    return _silent("NO_ACTION_NEEDED", f"No rule for event kind {kind!r}.", [f"event.kind = {kind}"])


def _invoice_request(event: dict, profile: dict, ledger: dict) -> Decision:
    client = _client(ledger, event.get("client_id"))
    sender = (event.get("from") or "").lower()
    if not client or client.get("status") != "active" or sender != client.get("contact_email", "").lower():
        return _silent("UNVERIFIED_SENDER",
                       "Sender does not match an active client's billing contact in the ledger.",
                       [f"from = {sender}", f"ledger client = {client and client.get('contact_email')}"])
    ref, ms_id = event["data"].get("agreement_ref"), event["data"].get("milestone")
    agreement = next((a for a in client.get("agreements", []) if a["ref"] == ref), None)
    milestone = next((m for m in (agreement or {}).get("milestones", []) if m["id"] == ms_id), None)
    if not milestone:
        return _silent("UNVERIFIED_SENDER", f"{ref}/{ms_id} is not in the ledger.", [f"ledger agreements for {client['name']}"])
    existing = [i for i in ledger["invoices"] if i.get("reference") == f"{ref}/{ms_id}"]
    if milestone.get("invoice_id") or existing:
        inv = milestone.get("invoice_id") or existing[0]["invoice_id"]
        return _silent("ALREADY_INVOICED", f"{ref}/{ms_id} was already invoiced as {inv}.", [f"ledger: {ref}/{ms_id} -> {inv}"])
    target = profile["monthly_revenue_target"]
    collected = ledger.get("month_to_date_collected_usd", 0)
    amount = milestone["amount_usd"]
    evidence = [
        f"ledger: {client['name']} is an active client; sender {sender} matches billing contact",
        f"ledger: {ref} milestone {ms_id} '{milestone['title']}' = ${amount:,} and has no invoice yet",
        f"ledger: month-to-date collected ${collected:,} of ${target:,} target "
        f"(this invoice = {amount / target:.0%} of target)",
        f"profile: settle in {profile['preferred_asset']} on {drafts.chain_name(profile['preferred_chain'])}, tone={profile['tone']}",
    ]
    content = drafts.invoice(event, profile, ledger, client, milestone)
    return Decision("ACT", "DRAFT_INVOICE",
                    f"Real client asked for an un-invoiced, agreed milestone (${amount:,}).",
                    evidence, "invoice", content,
                    f"Invoice draft for {client['name']} — {ref}/{ms_id} ${amount:,} ({profile['preferred_asset']} on "
                    f"{drafts.chain_name(profile['preferred_chain'])})")


def _overdue(event: dict, profile: dict, ledger: dict) -> Decision:
    inv = _invoice(ledger, event["data"].get("invoice_id"))
    if not inv:
        return _silent("NO_ACTION_NEEDED", "Invoice not found in the ledger.", [f"invoice_id = {event['data'].get('invoice_id')}"])
    if inv["status"] == "paid":
        return _silent("ALREADY_PAID",
                       f"{inv['invoice_id']} was paid in full (${inv['paid_usd']:,}) on {inv['paid_at']}; a reminder would be wrong.",
                       [f"ledger: {inv['invoice_id']} status=paid paid_usd={inv['paid_usd']} paid_at={inv['paid_at']}"])
    days, grace = inv.get("days_past_due", 0), profile["grace_days"]
    base = [f"ledger: {inv['invoice_id']} {inv['reference']} ${inv['amount_usd']:,} due {inv['due_date']}, "
            f"status={inv['status']}, paid ${inv.get('paid_usd', 0):,}",
            f"ledger: {days} day(s) past due as of {ledger['as_of']}",
            f"profile: grace_days = {grace}"]
    if days < grace:
        return _silent("WITHIN_GRACE",
                       f"{days} day(s) late is inside the {grace}-day grace period; next look on day {grace}.",
                       base)
    client = _client(ledger, inv["client_id"])
    content = drafts.reminder(profile, client, inv, days)
    return Decision("ACT", "DRAFT_REMINDER",
                    f"{days} day(s) past due reaches the {grace}-day grace limit; a polite, evidence-backed reminder is due.",
                    base + [f"profile: tone={profile['tone']}, pay in {profile['preferred_asset']} on "
                            f"{drafts.chain_name(profile['preferred_chain'])}"],
                    "reminder", content,
                    f"Reminder to {client['name']} for {inv['invoice_id']} (${inv['outstanding_usd']:,}, {days}d late)")


def _payment(event: dict, profile: dict, ledger: dict) -> Decision:
    inv = _invoice(ledger, event["data"].get("invoice_id"))
    got = float(event["data"]["received_usd"])
    if not inv:
        return _silent("NO_ACTION_NEEDED", "Payment does not reference a known invoice.", [f"memo = {event['data'].get('invoice_id')}"])
    due = round(inv["amount_usd"] - inv.get("paid_usd", 0), 2)
    if abs(got - due) < 0.005:
        return _silent("PAYMENT_MATCHES", f"Received ${got:,.2f} equals the ${due:,.2f} outstanding.", [f"ledger: {inv['invoice_id']} outstanding ${due:,.2f}"])
    diff = round(due - got, 2)
    client = _client(ledger, inv["client_id"])
    evidence = [
        f"ledger: {inv['invoice_id']} billed ${inv['amount_usd']:,.2f}, previously paid ${inv.get('paid_usd', 0):,.2f}",
        f"event: received ${got:,.2f} {event['data'].get('asset')} on {drafts.chain_name(event['data'].get('chain', ''))} "
        f"(ref {event['data'].get('tx_ref')})",
        f"computed: {'short' if diff > 0 else 'over'} by ${abs(diff):,.2f} ({abs(diff) / inv['amount_usd']:.1%} of invoice)",
    ]
    content = drafts.clarification(profile, client, inv, got, diff, event["data"])
    return Decision("ACT", "DRAFT_CLARIFICATION",
                    f"Amount mismatch: billed ${inv['amount_usd']:,.2f}, received ${got:,.2f} (difference ${abs(diff):,.2f}).",
                    evidence, "clarification", content,
                    f"Ask {client['name']} about ${abs(diff):,.2f} {'shortfall' if diff > 0 else 'overpayment'} on {inv['invoice_id']}")


def _promotion(event: dict, profile: dict) -> Decision:
    budget = profile["marketing_budget_usd"]
    price = event["data"].get("price_usd", 0)
    flags = []
    if event["data"].get("prepay_required"):
        flags.append("asks for prepayment to a wallet before any work")
    if not event["data"].get("sender_verified"):
        flags.append("sender identity not verified")
    if "tonight" in event.get("body", "").lower() or "close" in event.get("body", "").lower():
        flags.append("artificial urgency")
    evidence = [f"profile: marketing_budget_usd = {budget}", f"event: price ${price} {'prepaid' if event['data'].get('prepay_required') else ''}".rstrip(),
                f"risk flags: {', '.join(flags) or 'none'}"]
    if budget <= 0:
        return _silent("OUT_OF_BUDGET",
                       "Marketing budget is $0, so paid promotion is out of scope; unsolicited prepay offers get no reply.",
                       evidence)
    if price > budget:
        content = drafts.decline(profile, event, price, budget)
        return Decision("ACT", "POLITE_DECLINE", f"Price ${price} exceeds the ${budget} budget; a short, polite no keeps the door open.",
                        evidence, "polite_decline", content, f"Polite decline to {event['from']} (${price} > ${budget} budget)")
    content = drafts.promo_review(profile, event, price, budget, flags)
    return Decision("ACT", "REVIEW_PROMO",
                    f"Within the ${budget} budget (${price}), so worth a look — but {len(flags)} risk flag(s); "
                    "draft asks for pay-on-delivery instead of prepay.",
                    evidence, "promo_review", content, f"Review promo offer from {event['from']} (${price} of ${budget} budget)")


def plan_todos(event: dict) -> list[dict[str, Any]]:
    return [
        {"content": f"Check history for {event['event_id']} / {event['thread_key']} (dupes, rejections, pending)", "status": "in_progress"},
        {"content": "Read user profile (grace, budget, chain, tone, target)", "status": "pending"},
        {"content": "Read invoice ledger for the facts this event refers to", "status": "pending"},
        {"content": "Decide ACT or SILENT; if ACT draft with evidence and enqueue for approval", "status": "pending"},
    ]
