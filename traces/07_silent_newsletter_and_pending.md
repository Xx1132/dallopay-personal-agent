# SILENT — newsletter (no action needed)

- **arrival / event:** `arr_08` / `evt_newsletter_1218`
- **profile:** `profile_a` · **mode:** `replay` (Deep Agents graph, LangGraph)
- **scenario:** 8. Newsletter / system notice -> SILENT (NO_ACTION_NEEDED)
- **decision:** **SILENT** `NO_ACTION_NEEDED`
- **reason:** Informational message; nothing to bill, collect or answer.
- **policy check:** expected SILENT `NO_ACTION_NEEDED` → agrees

## Input
```json
{
  "arrival_id": "arr_08",
  "event_id": "evt_newsletter_1218",
  "received_at": "2026-12-18T14:00:00+09:00",
  "source": "email",
  "kind": "newsletter",
  "thread_key": "newsletter:builders-weekly:2026-51",
  "from": "news@builders-weekly.example",
  "client_id": null,
  "subject": "Builders Weekly #51: stablecoin roundup",
  "body": "This week: new L2 fee schedules, a USDC ecosystem recap and three hackathons to watch.",
  "data": {}
}
```

## Plan (write_todos)
1. Check history for evt_newsletter_1218 / newsletter:builders-weekly:2026-51 (dupes, rejections, pending)
1. Read user profile (grace, budget, chain, tone, target)
1. Read invoice ledger for the facts this event refers to
1. Decide ACT or SILENT; if ACT draft with evidence and enqueue for approval

## Tool calls (evidence)
| # | tool | args | result |
|---|---|---|---|
| 1 | `read_event_history` | {"path": "state/demo/profile_a/event_history.json"} | handled=['evt_growthcrew_dm_1218', 'evt_harbor_inv_1201', 'evt_harbor_overdue_1218', 'evt_lumen_reminder_1218', 'evt_nw_m2_invoice_req', 'evt_pixelboost_1205', 'evt_pixelboost_1218', 'evt_quill_payment_1218']; rejected=['proposal:pixelboost:ad-package']; pending=['APR-001:invoice-request:cl_northwind:SOW-2026-11/M2', 'APR-002:invoice:INV-2026-041:reminder', 'APR-003:invoice:INV-2026-043:payment'] |
| 2 | `read_user_profile` | {"path": "data/profile_a.json"} | monthly_revenue_target=8000, grace_days=3, marketing_budget_usd=0, preferred_chain=base, tone=friendly |
| 3 | `read_invoices_ledger` | {"path": "data/ledger.json"} | as_of 2026-12-18; INV-2026-036 paid; INV-2026-038 paid; INV-2026-041 overdue (3d past due); INV-2026-043 pending (due in 4d); MTD collected $2400 |
| 4 | `record_no_action` | {"event_id": "evt_newsletter_1218", "thread_key": "newsletter:builders-weekly:2026-51", "reason_code": "NO_ACTION_NEEDED", "reason": "Informational message; nothing to bill, collect or answer."} | {"event_id": "evt_newsletter_1218", "outcome": "NO_ACTION", "reason_code": "NO_ACTION_NEEDED"} |

## Final state
- history: `evt_newsletter_1218` → silenced (NO_ACTION_NEEDED)

---

# SILENT — same overdue thread while a reminder already waits (ALREADY_PENDING)

- **arrival / event:** `arr_09` / `evt_harbor_overdue_1218_pm`
- **profile:** `profile_a` · **mode:** `replay` (Deep Agents graph, LangGraph)
- **scenario:** 9 (extra). Same overdue invoice, new event_id, while a reminder already waits for approval -> SILENT (ALREADY_PENDING)
- **decision:** **SILENT** `ALREADY_PENDING`
- **reason:** APR-002 (DRAFT_REMINDER) for this thread already waits for approval.
- **policy check:** expected SILENT `ALREADY_PENDING` → agrees

## Input
```json
{
  "arrival_id": "arr_09",
  "event_id": "evt_harbor_overdue_1218_pm",
  "received_at": "2026-12-18T17:05:00+09:00",
  "source": "ledger_scanner",
  "kind": "overdue_check",
  "thread_key": "invoice:INV-2026-041:reminder",
  "from": "system@guardian.local",
  "client_id": "cl_harbor",
  "subject": "Retainer INV-2026-041 is past due",
  "body": "Evening scan: INV-2026-041 still has no matching payment.",
  "data": {
    "invoice_id": "INV-2026-041"
  }
}
```

## Plan (write_todos)
1. Check history for evt_harbor_overdue_1218_pm / invoice:INV-2026-041:reminder (dupes, rejections, pending)
1. Read user profile (grace, budget, chain, tone, target)
1. Read invoice ledger for the facts this event refers to
1. Decide ACT or SILENT; if ACT draft with evidence and enqueue for approval

## Tool calls (evidence)
| # | tool | args | result |
|---|---|---|---|
| 1 | `read_event_history` | {"path": "state/demo/profile_a/event_history.json"} | handled=['evt_growthcrew_dm_1218', 'evt_harbor_inv_1201', 'evt_harbor_overdue_1218', 'evt_lumen_reminder_1218', 'evt_newsletter_1218', 'evt_nw_m2_invoice_req', 'evt_pixelboost_1205', 'evt_pixelboost_1218', 'evt_quill_payment_1218']; rejected=['proposal:pixelboost:ad-package']; pending=['APR-001:invoice-request:cl_northwind:SOW-2026-11/M2', 'APR-002:invoice:INV-2026-041:reminder', 'APR-003:invoice:INV-2026-043:payment'] |
| 2 | `read_user_profile` | {"path": "data/profile_a.json"} | monthly_revenue_target=8000, grace_days=3, marketing_budget_usd=0, preferred_chain=base, tone=friendly |
| 3 | `read_invoices_ledger` | {"path": "data/ledger.json"} | as_of 2026-12-18; INV-2026-036 paid; INV-2026-038 paid; INV-2026-041 overdue (3d past due); INV-2026-043 pending (due in 4d); MTD collected $2400 |
| 4 | `record_no_action` | {"event_id": "evt_harbor_overdue_1218_pm", "thread_key": "invoice:INV-2026-041:reminder", "reason_code": "ALREADY_PENDING", "reason": "APR-002 (DRAFT_REMINDER) for this thread already waits for approval."} | {"event_id": "evt_harbor_overdue_1218_pm", "outcome": "NO_ACTION", "reason_code": "ALREADY_PENDING"} |

## Final state
- history: `evt_harbor_overdue_1218_pm` → silenced (ALREADY_PENDING)
