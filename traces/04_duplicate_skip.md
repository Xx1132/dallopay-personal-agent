# SILENT — same event_id redelivered 10 minutes later

- **arrival / event:** `arr_04` / `evt_nw_m2_invoice_req`
- **profile:** `profile_a` · **mode:** `replay` (Deep Agents graph, LangGraph)
- **scenario:** 4. Same event_id redelivered 10 minutes later -> SILENT (DUPLICATE_EVENT_ID)
- **decision:** **SILENT** `DUPLICATE_EVENT_ID`
- **reason:** event_id evt_nw_m2_invoice_req was already handled at 2026-12-18T09:02:00+09:00 (ACT DRAFT_INVOICE).
- **policy check:** expected SILENT `DUPLICATE_EVENT_ID` → agrees

## Input
```json
{
  "arrival_id": "arr_04",
  "event_id": "evt_nw_m2_invoice_req",
  "received_at": "2026-12-18T09:12:00+09:00",
  "source": "email",
  "kind": "invoice_request",
  "thread_key": "invoice-request:cl_northwind:SOW-2026-11/M2",
  "from": "ap@northwind.example",
  "client_id": "cl_northwind",
  "subject": "Invoice for milestone 2 (checkout redesign)",
  "body": "Hi Mina, the hi-fi UI and handoff for SOW-2026-11 milestone 2 are approved on our side. Please send the invoice for M2 so we can pay before the holiday freeze.",
  "data": {
    "agreement_ref": "SOW-2026-11",
    "milestone": "M2"
  }
}
```

## Plan (write_todos)
1. Check history for evt_nw_m2_invoice_req / invoice-request:cl_northwind:SOW-2026-11/M2 (dupes, rejections, pending)
1. Read user profile (grace, budget, chain, tone, target)
1. Read invoice ledger for the facts this event refers to
1. Decide ACT or SILENT; if ACT draft with evidence and enqueue for approval

## Tool calls (evidence)
| # | tool | args | result |
|---|---|---|---|
| 1 | `read_event_history` | {"path": "state/demo/profile_a/event_history.json"} | handled=['evt_harbor_inv_1201', 'evt_harbor_overdue_1218', 'evt_lumen_reminder_1218', 'evt_nw_m2_invoice_req', 'evt_pixelboost_1205']; rejected=['proposal:pixelboost:ad-package']; pending=['APR-001:invoice-request:cl_northwind:SOW-2026-11/M2', 'APR-002:invoice:INV-2026-041:reminder'] |
| 2 | `read_user_profile` | {"path": "data/profile_a.json"} | monthly_revenue_target=8000, grace_days=3, marketing_budget_usd=0, preferred_chain=base, tone=friendly |
| 3 | `read_invoices_ledger` | {"path": "data/ledger.json"} | as_of 2026-12-18; INV-2026-036 paid; INV-2026-038 paid; INV-2026-041 overdue (3d past due); INV-2026-043 pending (due in 4d); MTD collected $2400 |
| 4 | `record_no_action` | {"event_id": "evt_nw_m2_invoice_req", "thread_key": "invoice-request:cl_northwind:SOW-2026-11/M2", "reason_code": "DUPLICATE_EVENT_ID", "reason": "event_id evt_nw_m2_invoice_req was already handled at 2026-12-18T09:02:00… (+29 chars) | {"event_id": "evt_nw_m2_invoice_req", "outcome": "NO_ACTION", "reason_code": "DUPLICATE_EVENT_ID"} |

## Final state
- history: `evt_nw_m2_invoice_req` → skipped_duplicate (DUPLICATE_EVENT_ID)
