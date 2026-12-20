# ACT — retainer 3 days overdue → evidence-backed reminder

- **arrival / event:** `arr_02` / `evt_harbor_overdue_1218`
- **profile:** `profile_a` · **mode:** `replay` (Deep Agents graph, LangGraph)
- **scenario:** 2. Retainer 3 days overdue -> ACT (evidence-backed polite reminder + approval queue); profile B (7 grace days) stays SILENT
- **decision:** **ACT** `DRAFT_REMINDER`
- **reason:** 3 day(s) past due reaches the 3-day grace limit; a polite, evidence-backed reminder is due.
- **policy check:** expected ACT `DRAFT_REMINDER` → agrees

## Input
```json
{
  "arrival_id": "arr_02",
  "event_id": "evt_harbor_overdue_1218",
  "received_at": "2026-12-18T09:05:00+09:00",
  "source": "ledger_scanner",
  "kind": "overdue_check",
  "thread_key": "invoice:INV-2026-041:reminder",
  "from": "system@guardian.local",
  "client_id": "cl_harbor",
  "subject": "Retainer INV-2026-041 is past due",
  "body": "Scheduled scan: INV-2026-041 (Harbor & Co, December retainer) has no matching payment.",
  "data": {
    "invoice_id": "INV-2026-041"
  }
}
```

## Plan (write_todos)
1. Check history for evt_harbor_overdue_1218 / invoice:INV-2026-041:reminder (dupes, rejections, pending)
1. Read user profile (grace, budget, chain, tone, target)
1. Read invoice ledger for the facts this event refers to
1. Decide ACT or SILENT; if ACT draft with evidence and enqueue for approval

## Tool calls (evidence)
| # | tool | args | result |
|---|---|---|---|
| 1 | `read_event_history` | {"path": "state/demo/profile_a/event_history.json"} | handled=['evt_harbor_inv_1201', 'evt_nw_m2_invoice_req', 'evt_pixelboost_1205']; rejected=['proposal:pixelboost:ad-package']; pending=['APR-001:invoice-request:cl_northwind:SOW-2026-11/M2'] |
| 2 | `read_user_profile` | {"path": "data/profile_a.json"} | monthly_revenue_target=8000, grace_days=3, marketing_budget_usd=0, preferred_chain=base, tone=friendly |
| 3 | `read_invoices_ledger` | {"path": "data/ledger.json"} | as_of 2026-12-18; INV-2026-036 paid; INV-2026-038 paid; INV-2026-041 overdue (3d past due); INV-2026-043 pending (due in 4d); MTD collected $2400 |
| 4 | `create_draft_artifact` | {"type": "reminder", "evidence": ["ledger: INV-2026-041 Retainer 2026-12 $1,500 due 2026-12-15, status=overdue, paid $0", "ledger: 3 day(s) past due as of 2026-12-18", "profile: grace_days = 3", "profile: tone=friendly, … (+98 chars) | {"draft_id": "DRAFT-0f51228d", "type": "reminder", "path": "state/demo/profile_a/drafts/DRAFT-0f51228d.md", "status": "DRAFT", "sent": false} |
| 5 | `enqueue_approval` | {"event_id": "evt_harbor_overdue_1218", "thread_key": "invoice:INV-2026-041:reminder", "action": "DRAFT_REMINDER", "draft_id": "DRAFT-0f51228d", "summary": "Reminder to Harbor & Co for INV-2026-041 ($1,500, 3d late)", "e… (+219 chars) | {"approval_id": "APR-002", "status": "PENDING_APPROVAL", "executed": false} |

## Final state
- approval `APR-002` · status **PENDING_APPROVAL** · executed=False
- Reminder to Harbor & Co for INV-2026-041 ($1,500, 3d late)
- history: `evt_harbor_overdue_1218` → notified (DRAFT_REMINDER)

## Draft `DRAFT-0f51228d` (status DRAFT, not sent)

<!-- DRAFT-0f51228d · type=reminder · event=evt_harbor_overdue_1218 · status=DRAFT (not sent) -->
# Payment reminder draft — Harbor & Co · INV-2026-041

## English
Hi Sam,

Just a gentle nudge that invoice INV-2026-041 (Retainer 2026-12, $1,500.00) was due on
2026-12-15 and is now 3 day(s) past due, with $1,500.00 outstanding.
If it is already on its way, please ignore this note. Otherwise you can pay in USDC on Base:

[DalloPay payment link — created only after you approve this draft]

Thanks so much!
Mina

## 한국어
안녕하세요 Sam Ortiz님 :)

INV-2026-041(Retainer 2026-12, $1,500.00)의 결제 기한이 2026-12-15였고,
오늘 기준 3일 지났어요. 남은 금액은 $1,500.00입니다.
이미 보내셨다면 이 메일은 넘겨 주세요. 아직이라면 베이스(Base) 네트워크의 USDC로 결제하실 수 있어요.

[달로페이 결제 링크 — 이 초안을 승인한 뒤에만 만들어요]

늘 감사해요!
Mina

---
Evidence:
- ledger: INV-2026-041 Retainer 2026-12 $1,500 due 2026-12-15, status=overdue, paid $0
- ledger: 3 day(s) past due as of 2026-12-18
- profile: grace_days = 3
- profile: tone=friendly, pay in USDC on Base
