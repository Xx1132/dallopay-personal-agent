# ACT — new client invoice request → draft + approval queue

- **arrival / event:** `arr_01` / `evt_nw_m2_invoice_req`
- **profile:** `profile_a` · **mode:** `replay` (Deep Agents graph, LangGraph)
- **scenario:** 1. New request from a real client -> ACT (invoice draft + approval queue)
- **decision:** **ACT** `DRAFT_INVOICE`
- **reason:** Real client asked for an un-invoiced, agreed milestone ($2,400).
- **policy check:** expected ACT `DRAFT_INVOICE` → agrees

## Input
```json
{
  "arrival_id": "arr_01",
  "event_id": "evt_nw_m2_invoice_req",
  "received_at": "2026-12-18T09:02:00+09:00",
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
| 1 | `read_event_history` | {"path": "state/demo/profile_a/event_history.json"} | handled=['evt_harbor_inv_1201', 'evt_pixelboost_1205']; rejected=['proposal:pixelboost:ad-package']; pending=[] |
| 2 | `read_user_profile` | {"path": "data/profile_a.json"} | monthly_revenue_target=8000, grace_days=3, marketing_budget_usd=0, preferred_chain=base, tone=friendly |
| 3 | `read_invoices_ledger` | {"path": "data/ledger.json"} | as_of 2026-12-18; INV-2026-036 paid; INV-2026-038 paid; INV-2026-041 overdue (3d past due); INV-2026-043 pending (due in 4d); MTD collected $2400 |
| 4 | `create_draft_artifact` | {"type": "invoice", "evidence": ["ledger: Northwind Labs is an active client; sender ap@northwind.example matches billing contact", "ledger: SOW-2026-11 milestone M2 'High-fidelity UI & handoff' = $2,400 and has no invoi… (+223 chars) | {"draft_id": "DRAFT-ede0f4c2", "type": "invoice", "path": "state/demo/profile_a/drafts/DRAFT-ede0f4c2.md", "status": "DRAFT", "sent": false} |
| 5 | `enqueue_approval` | {"event_id": "evt_nw_m2_invoice_req", "thread_key": "invoice-request:cl_northwind:SOW-2026-11/M2", "action": "DRAFT_INVOICE", "draft_id": "DRAFT-ede0f4c2", "summary": "Invoice draft for Northwind Labs — SOW-2026-11/M2 $2… (+371 chars) | {"approval_id": "APR-001", "status": "PENDING_APPROVAL", "executed": false} |

## Final state
- approval `APR-001` · status **PENDING_APPROVAL** · executed=False
- Invoice draft for Northwind Labs — SOW-2026-11/M2 $2,400 (USDC on Base)
- history: `evt_nw_m2_invoice_req` → notified (DRAFT_INVOICE)

## Draft `DRAFT-ede0f4c2` (status DRAFT, not sent)

<!-- DRAFT-ede0f4c2 · type=invoice · event=evt_nw_m2_invoice_req · status=DRAFT (not sent) -->
# Invoice draft — Northwind Labs · SOW-2026-11/M2

**Bill to:** Northwind Labs (ap@northwind.example)
**Item:** High-fidelity UI & handoff (SOW-2026-11/M2)
**Amount:** $2,400.00 USD, payable in USDC on Base
**Terms:** Net 14 from the send date
**Payment:** [DalloPay payment link — created only after you approve this draft]

## English
Hi Jordan,

Thanks for approving milestone M2 of SOW-2026-11. Here is the invoice for
"High-fidelity UI & handoff" — $2,400.00, payable in USDC on Base via the link below.

[DalloPay payment link — created only after you approve this draft]

Thanks so much!
Mina

## 한국어
안녕하세요 Jordan Lee님 :)

SOW-2026-11 M2 단계("High-fidelity UI & handoff") 승인 감사합니다.
청구 금액은 $2,400.00이고, 아래 링크로 베이스(Base) 네트워크의 USDC로 결제하실 수 있어요.

[달로페이 결제 링크 — 이 초안을 승인한 뒤에만 만들어요]

늘 감사해요!
Mina

---
Evidence:
- ledger: Northwind Labs is an active client; sender ap@northwind.example matches billing contact
- ledger: SOW-2026-11 milestone M2 'High-fidelity UI & handoff' = $2,400 and has no invoice yet
- ledger: month-to-date collected $2,400 of $8,000 target (this invoice = 30% of target)
- profile: settle in USDC on Base, tone=friendly
