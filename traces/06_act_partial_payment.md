# ACT — $500 billed vs $490 received → clarification

- **arrival / event:** `arr_07` / `evt_quill_payment_1218`
- **profile:** `profile_a` · **mode:** `replay` (Deep Agents graph, LangGraph)
- **scenario:** 7. Partial payment ($500 billed vs $490 received) -> ACT (clarification draft with the numbers)
- **decision:** **ACT** `DRAFT_CLARIFICATION`
- **reason:** Amount mismatch: billed $500.00, received $490.00 (difference $10.00).
- **policy check:** expected ACT `DRAFT_CLARIFICATION` → agrees

## Input
```json
{
  "arrival_id": "arr_07",
  "event_id": "evt_quill_payment_1218",
  "received_at": "2026-12-18T13:40:00+09:00",
  "source": "onchain_watcher",
  "kind": "payment_received",
  "thread_key": "invoice:INV-2026-043:payment",
  "from": "watcher@guardian.local",
  "client_id": "cl_quill",
  "subject": "Incoming USDC payment referencing INV-2026-043",
  "body": "Detected 490.00 USDC on Base with memo INV-2026-043 from Quill Media's known wallet.",
  "data": {
    "invoice_id": "INV-2026-043",
    "received_usd": 490,
    "chain": "base",
    "asset": "USDC",
    "tx_ref": "sample-tx-quill-0001"
  }
}
```

## Plan (write_todos)
1. Check history for evt_quill_payment_1218 / invoice:INV-2026-043:payment (dupes, rejections, pending)
1. Read user profile (grace, budget, chain, tone, target)
1. Read invoice ledger for the facts this event refers to
1. Decide ACT or SILENT; if ACT draft with evidence and enqueue for approval

## Tool calls (evidence)
| # | tool | args | result |
|---|---|---|---|
| 1 | `read_event_history` | {"path": "state/demo/profile_a/event_history.json"} | handled=['evt_growthcrew_dm_1218', 'evt_harbor_inv_1201', 'evt_harbor_overdue_1218', 'evt_lumen_reminder_1218', 'evt_nw_m2_invoice_req', 'evt_pixelboost_1205', 'evt_pixelboost_1218']; rejected=['proposal:pixelboost:ad-package']; pending=['APR-001:invoice-request:cl_northwind:SOW-2026-11/M2', 'APR-002:invoice:INV-2026-041:reminder'] |
| 2 | `read_user_profile` | {"path": "data/profile_a.json"} | monthly_revenue_target=8000, grace_days=3, marketing_budget_usd=0, preferred_chain=base, tone=friendly |
| 3 | `read_invoices_ledger` | {"path": "data/ledger.json"} | as_of 2026-12-18; INV-2026-036 paid; INV-2026-038 paid; INV-2026-041 overdue (3d past due); INV-2026-043 pending (due in 4d); MTD collected $2400 |
| 4 | `create_draft_artifact` | {"type": "clarification", "evidence": ["ledger: INV-2026-043 billed $500.00, previously paid $0.00", "event: received $490.00 USDC on Base (ref sample-tx-quill-0001)", "computed: short by $10.00 (2.0% of invoice)"], "eve… (+70 chars) | {"draft_id": "DRAFT-c0bc5640", "type": "clarification", "path": "state/demo/profile_a/drafts/DRAFT-c0bc5640.md", "status": "DRAFT", "sent": false} |
| 5 | `enqueue_approval` | {"event_id": "evt_quill_payment_1218", "thread_key": "invoice:INV-2026-043:payment", "action": "DRAFT_CLARIFICATION", "draft_id": "DRAFT-c0bc5640", "summary": "Ask Quill Media about $10.00 shortfall on INV-2026-043", "ev… (+186 chars) | {"approval_id": "APR-003", "status": "PENDING_APPROVAL", "executed": false} |

## Final state
- approval `APR-003` · status **PENDING_APPROVAL** · executed=False
- Ask Quill Media about $10.00 shortfall on INV-2026-043
- history: `evt_quill_payment_1218` → notified (DRAFT_CLARIFICATION)

## Draft `DRAFT-c0bc5640` (status DRAFT, not sent)

<!-- DRAFT-c0bc5640 · type=clarification · event=evt_quill_payment_1218 · status=DRAFT (not sent) -->
# Payment clarification draft — Quill Media · INV-2026-043

| | USD |
|---|---:|
| Billed (INV-2026-043) | 500.00 |
| Received (USDC on Base, ref sample-tx-quill-0001) | 490.00 |
| Difference (short) | 10.00 |

## English
Hi Dana,

Thank you for your payment on INV-2026-043. We received $490.00, while the invoice is
$500.00 — short by $10.00. Could this be a network or exchange fee deducted on
the way? If so, could you send the remaining $10.00 in USDC on Base? Happy to share the link:

[DalloPay payment link — created only after you approve this draft]

Thanks so much!
Mina

## 한국어
안녕하세요 Dana Cho님 :)

INV-2026-043 결제 감사합니다. 청구 금액은 $500.00인데 $490.00가 들어와서
$10.00가 부족해요. 보내시는 과정에서 네트워크·거래소 수수료가 빠진 걸까요?
그렇다면 남은 $10.00를 베이스(Base) 네트워크의 USDC로 보내 주실 수 있을까요?

[달로페이 결제 링크 — 이 초안을 승인한 뒤에만 만들어요]

늘 감사해요!
Mina

---
Evidence:
- ledger: INV-2026-043 billed $500.00, previously paid $0.00
- event: received $490.00 USDC on Base (ref sample-tx-quill-0001)
- computed: short by $10.00 (2.0% of invoice)
