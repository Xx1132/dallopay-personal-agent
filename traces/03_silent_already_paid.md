# SILENT — reminder for an invoice that is already paid

- **arrival / event:** `arr_03` / `evt_lumen_reminder_1218`
- **profile:** `profile_a` · **mode:** `replay` (Deep Agents graph, LangGraph)
- **scenario:** 3. Reminder for an invoice that is already paid -> SILENT (NO_ACTION, ALREADY_PAID)
- **decision:** **SILENT** `ALREADY_PAID`
- **reason:** INV-2026-038 was paid in full ($800) on 2026-12-10; a reminder would be wrong.
- **policy check:** expected SILENT `ALREADY_PAID` → agrees

## Input
```json
{
  "arrival_id": "arr_03",
  "event_id": "evt_lumen_reminder_1218",
  "received_at": "2026-12-18T09:10:00+09:00",
  "source": "reminder_scheduler",
  "kind": "payment_reminder",
  "thread_key": "invoice:INV-2026-038:reminder",
  "from": "scheduler@guardian.local",
  "client_id": "cl_lumen",
  "subject": "Send payment reminder for INV-2026-038",
  "body": "Auto-reminder rule fired 3 days after due date for INV-2026-038 (Lumen Studio).",
  "data": {
    "invoice_id": "INV-2026-038"
  }
}
```

## Plan (write_todos)
1. Check history for evt_lumen_reminder_1218 / invoice:INV-2026-038:reminder (dupes, rejections, pending)
1. Read user profile (grace, budget, chain, tone, target)
1. Read invoice ledger for the facts this event refers to
1. Decide ACT or SILENT; if ACT draft with evidence and enqueue for approval

## Tool calls (evidence)
| # | tool | args | result |
|---|---|---|---|
| 1 | `read_event_history` | {"path": "state/demo/profile_a/event_history.json"} | handled=['evt_harbor_inv_1201', 'evt_harbor_overdue_1218', 'evt_nw_m2_invoice_req', 'evt_pixelboost_1205']; rejected=['proposal:pixelboost:ad-package']; pending=['APR-001:invoice-request:cl_northwind:SOW-2026-11/M2', 'APR-002:invoice:INV-2026-041:reminder'] |
| 2 | `read_user_profile` | {"path": "data/profile_a.json"} | monthly_revenue_target=8000, grace_days=3, marketing_budget_usd=0, preferred_chain=base, tone=friendly |
| 3 | `read_invoices_ledger` | {"path": "data/ledger.json"} | as_of 2026-12-18; INV-2026-036 paid; INV-2026-038 paid; INV-2026-041 overdue (3d past due); INV-2026-043 pending (due in 4d); MTD collected $2400 |
| 4 | `record_no_action` | {"event_id": "evt_lumen_reminder_1218", "thread_key": "invoice:INV-2026-038:reminder", "reason_code": "ALREADY_PAID", "reason": "INV-2026-038 was paid in full ($800) on 2026-12-10; a reminder would be wrong."} | {"event_id": "evt_lumen_reminder_1218", "outcome": "NO_ACTION", "reason_code": "ALREADY_PAID"} |

## Final state
- history: `evt_lumen_reminder_1218` → silenced (ALREADY_PAID)
