# Trace summary

Mode: `replay`. Regenerate with `python -m guardian demo --replay`.

| arrival | profile_a | profile_b | scenario |
|---|---|---|---|
| `arr_01` | ACT `DRAFT_INVOICE` | ACT `DRAFT_INVOICE` | 1. New request from a real client -> ACT (invoice draft + approval queue) |
| `arr_02` | ACT `DRAFT_REMINDER` | SILENT `WITHIN_GRACE` | 2. Retainer 3 days overdue -> ACT (evidence-backed polite reminder + approval queue); profile B (7 grace days) stays SILENT |
| `arr_03` | SILENT `ALREADY_PAID` | SILENT `ALREADY_PAID` | 3. Reminder for an invoice that is already paid -> SILENT (NO_ACTION, ALREADY_PAID) |
| `arr_04` | SILENT `DUPLICATE_EVENT_ID` | SILENT `DUPLICATE_EVENT_ID` | 4. Same event_id redelivered 10 minutes later -> SILENT (DUPLICATE_EVENT_ID) |
| `arr_05` | SILENT `OUT_OF_BUDGET` | ACT `REVIEW_PROMO` | 5. Paid promo / airdrop prepay DM -> SILENT with budget $0; REVIEW mode with budget $500 |
| `arr_06` | SILENT `PREVIOUSLY_REJECTED` | SILENT `PREVIOUSLY_REJECTED` | 6. Re-pitch the user already rejected -> SILENT (PREVIOUSLY_REJECTED), regardless of budget |
| `arr_07` | ACT `DRAFT_CLARIFICATION` | ACT `DRAFT_CLARIFICATION` | 7. Partial payment ($500 billed vs $490 received) -> ACT (clarification draft with the numbers) |
| `arr_08` | SILENT `NO_ACTION_NEEDED` | SILENT `NO_ACTION_NEEDED` | 8. Newsletter / system notice -> SILENT (NO_ACTION_NEEDED) |
| `arr_09` | SILENT `ALREADY_PENDING` | SILENT `WITHIN_GRACE` | 9 (extra). Same overdue invoice, new event_id, while a reminder already waits for approval -> SILENT (ALREADY_PENDING) |
| `arr_10` (after reject) | SILENT `PREVIOUSLY_REJECTED` | — | Follow-up after the user REJECTED yesterday's reminder -> SILENT (PREVIOUSLY_REJECTED), no new notification |

Policy check (decision re-derived from the tool results): all agree.
Nothing was sent: every ACT is PENDING_APPROVAL (or APPROVED/REJECTED by the user) with executed=false.

Files: `01_act_new_invoice.md`, `02_act_overdue_reminder.md`, `03_silent_already_paid.md`, `04_duplicate_skip.md`, `05_rejection_respected.md`, `06_act_partial_payment.md`, `07_silent_newsletter_and_pending.md`, `personalization_diff.md`, `rejection_flow.jsonl`, `run_profile_a.jsonl`, `run_profile_b.jsonl`
