# SILENT — user rejected the reminder; next-day scan stays silent

- **arrival / event:** `arr_10` / `evt_harbor_overdue_1219`
- **profile:** `profile_a` · **mode:** `replay` (Deep Agents graph, LangGraph)
- **scenario:** Follow-up after the user REJECTED yesterday's reminder -> SILENT (PREVIOUSLY_REJECTED), no new notification
- **decision:** **SILENT** `PREVIOUSLY_REJECTED`
- **reason:** The user rejected thread invoice:INV-2026-041:reminder on 2026-12-18T18:00:00+09:00; not raising it again.
- **policy check:** expected SILENT `PREVIOUSLY_REJECTED` → agrees

## Input
```json
{
  "arrival_id": "arr_10",
  "event_id": "evt_harbor_overdue_1219",
  "received_at": "2026-12-19T09:05:00+09:00",
  "source": "ledger_scanner",
  "kind": "overdue_check",
  "thread_key": "invoice:INV-2026-041:reminder",
  "from": "system@guardian.local",
  "client_id": "cl_harbor",
  "subject": "Retainer INV-2026-041 is past due",
  "body": "Next-day scan: INV-2026-041 still has no matching payment.",
  "data": {
    "invoice_id": "INV-2026-041"
  }
}
```

## Plan (write_todos)
1. Check history for evt_harbor_overdue_1219 / invoice:INV-2026-041:reminder (dupes, rejections, pending)
1. Read user profile (grace, budget, chain, tone, target)
1. Read invoice ledger for the facts this event refers to
1. Decide ACT or SILENT; if ACT draft with evidence and enqueue for approval

## Tool calls (evidence)
| # | tool | args | result |
|---|---|---|---|
| 1 | `read_event_history` | {"path": "state/demo/profile_a/event_history.json"} | handled=['evt_growthcrew_dm_1218', 'evt_harbor_inv_1201', 'evt_harbor_overdue_1218', 'evt_harbor_overdue_1218#decision', 'evt_harbor_overdue_1218_pm', 'evt_lumen_reminder_1218', 'evt_newsletter_1218', 'evt_nw_m2_invoice_req', 'evt_nw_m2_invoice_req#decision', 'evt_pixelboost_1205', 'evt_pixelboost_1218', 'evt_quill_payment_1218']; rejected=['invoice:INV-2026-041:reminder', 'proposal:pixelboost:ad-package']; pending=['APR-003:invoice:INV-2026-043:payment'] |
| 2 | `read_user_profile` | {"path": "data/profile_a.json"} | monthly_revenue_target=8000, grace_days=3, marketing_budget_usd=0, preferred_chain=base, tone=friendly |
| 3 | `read_invoices_ledger` | {"path": "data/ledger.json"} | as_of 2026-12-19; INV-2026-036 paid; INV-2026-038 paid; INV-2026-041 overdue (4d past due); INV-2026-043 pending (due in 3d); MTD collected $2400 |
| 4 | `record_no_action` | {"event_id": "evt_harbor_overdue_1219", "thread_key": "invoice:INV-2026-041:reminder", "reason_code": "PREVIOUSLY_REJECTED", "reason": "The user rejected thread invoice:INV-2026-041:reminder on 2026-12-18T18:00:00+09:00;… (+24 chars) | {"event_id": "evt_harbor_overdue_1219", "outcome": "NO_ACTION", "reason_code": "PREVIOUSLY_REJECTED"} |

## Final state
- history: `evt_harbor_overdue_1219` → silenced (PREVIOUSLY_REJECTED)

## Decisions recorded by the user (CLI `approve` / `reject`) before this event
- `APR-001` DRAFT_INVOICE → **APPROVED**, executed=False: Approved: ready for you to send manually. The Guardian never sends.
- `APR-002` DRAFT_REMINDER → **REJECTED**, executed=False: Harbor pays at month end; I'll talk to Sam myself.

## Approval queue after the follow-up
| id | action | status | executed |
|---|---|---|---|
| APR-001 | DRAFT_INVOICE | APPROVED | False |
| APR-002 | DRAFT_REMINDER | REJECTED | False |
| APR-003 | DRAFT_CLARIFICATION | PENDING_APPROVAL | False |

## Also in the main run: seeded rejection
`arr_06` (Following up: Pixelboost ad package) → SILENT `PREVIOUSLY_REJECTED` — The user rejected thread proposal:pixelboost:ad-package on 2026-12-05T10:12:00+09:00; not raising it again.
