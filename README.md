# DalloPay Settlement Guardian

[![tests](https://github.com/Xx1132/dallopay-personal-agent/actions/workflows/test.yml/badge.svg)](https://github.com/Xx1132/dallopay-personal-agent/actions/workflows/test.yml)

A personal agent for solo founders and freelancers, built on **LangChain Deep Agents** (`deepagents` 0.7 on LangGraph)
for the 2026 LangChain Personal Agent Hackathon.

It watches payment, invoice, receivable, retainer and partnership events and **steps in only when an event is a new
change that is worth the user's time**. Duplicates, already-paid reminders, past rejections, newsletters and
out-of-budget pitches get silence (`NO_ACTION`) with a recorded reason. When it does act, it writes a ready-to-use
English + Korean draft with the evidence it relied on and puts it in an approval queue. **It never sends anything.**

```
9 events in  →  3 drafts waiting for approval, 6 silences with reasons, 0 messages sent
```

## The problem

A one-person studio gets a stream of money-adjacent noise: scheduler reminders that fire after the client already
paid, the same webhook delivered twice, "airdrop promo, prepay $300 tonight" DMs, newsletters. Buried in it are the few
events that actually cost money if ignored: a client asking for an invoice, a retainer that slipped past its due date,
a payment that arrived $10 short. A useful personal agent is mostly about **when to stay quiet**, and about acting in a
way that matches *this* user: their grace period, their marketing budget, the chain they settle on, their tone.

## What it does with the sample events (`data/events.json`)

| # | event | profile_a | profile_b |
|---|---|---|---|
| 1 | Northwind asks for the SOW-2026-11 milestone 2 invoice | **ACT** invoice draft → approval | **ACT** (Solana, formal) |
| 2 | Harbor retainer INV-2026-041, 3 days overdue | **ACT** reminder draft → approval | SILENT `WITHIN_GRACE` (7-day grace) |
| 3 | Auto-reminder for INV-2026-038, already paid | SILENT `ALREADY_PAID` | SILENT `ALREADY_PAID` |
| 4 | Event 1 redelivered 10 minutes later (same `event_id`) | SILENT `DUPLICATE_EVENT_ID` | same |
| 5 | "$300 airdrop promo, prepay to 0x…" DM | SILENT `OUT_OF_BUDGET` ($0 budget) | **ACT** `REVIEW_PROMO` (asks for pay-on-delivery) |
| 6 | Pixelboost re-pitch the user rejected on 12-05 | SILENT `PREVIOUSLY_REJECTED` | same (budget does not reopen it) |
| 7 | Quill paid $490 on a $500 invoice | **ACT** clarification draft with the numbers | **ACT** (Solana, formal) |
| 8 | Builders Weekly newsletter | SILENT `NO_ACTION_NEEDED` | same |
| 9 | Evening scan of the same overdue invoice | SILENT `ALREADY_PENDING` | SILENT `WITHIN_GRACE` |
| 10 | Next-day scan *after the user rejected* the reminder (`events_followup.json`) | SILENT `PREVIOUSLY_REJECTED` | — |

Profiles: `profile_a` = $0 marketing, 3 grace days, USDC on Base, friendly. `profile_b` = $500 marketing, 7 grace days,
USDC on Solana, formal. Full comparison: [`traces/personalization_diff.md`](traces/personalization_diff.md).

## Architecture

```
events.json ──► one Deep Agent thread per event
                │
                ├─ write_todos                         (Deep Agents planning, TodoListMiddleware)
                ├─ read_event_history  ┐
                ├─ read_user_profile   ├─ evidence      (parallel tool calls)
                ├─ read_invoices_ledger┘
                ├─ decide: dedupe → past rejection → pending → business rule
                ├─ ACT:    create_draft_artifact ─► enqueue_approval  (status PENDING_APPROVAL, executed=false)
                │  SILENT: record_no_action(reason_code, reason)
                └─ write_todos (completed) + one-line JSON verdict

user ──► python -m guardian approve|reject APR-00x ─► record_decision (human-only, not an agent tool)
```

| file | role |
|---|---|
| `guardian/agent.py` | `create_deep_agent(...)` with the six domain tools, `TodoListMiddleware`, system prompt; runs each event on its own thread and turns the message list into a trace record |
| `guardian/tools.py` | the tools and **all guardrails, in code** (see below) |
| `guardian/policy.py` | deterministic triage rules; used by replay mode and as a cross-check of live decisions |
| `guardian/replay_model.py` | `ReplayChatModel`: a `BaseChatModel` that stands in for the LLM inside the real Deep Agents graph |
| `guardian/drafts.py` | bilingual draft templates (replay mode); tone and rail come from the profile |
| `guardian/traces.py` | JSONL + Markdown traces, personalization diff |
| `guardian/cli.py` | `run`, `queue`, `approve`, `reject`, `personalize`, `demo` |

### Guardrails are code, not prompt

* The agent has exactly six tools: three reads, `create_draft_artifact`, `enqueue_approval`, `record_no_action`.
  There is no send-email, create-payment-link or finalise-invoice tool to misuse.
* `enqueue_approval` only ever writes `PENDING_APPROVAL` and refuses (a) an `event_id` already handled, (b) a
  `thread_key` the user rejected, (c) a thread that already waits for approval. The agent gets a refusal message,
  not an exception.
* A draft or approval with no evidence lines is refused. Tool paths are confined to the project folder.
* `record_decision(event_id|approval_id, approve|reject)` is called by the user through the CLI and is **not bound
  to the agent**, so the agent cannot approve its own work. Approving marks an item ready for a manual send
  (`executed: false`); a rejection is written to the event history and blocks the thread for good.

### What Deep Agents does here

Each event runs through the graph built by `deepagents.create_deep_agent` (LangGraph `model ⇄ tools` loop with
Deep Agents' middleware stack). Per event the trace shows: a `write_todos` plan, three evidence reads issued as one
parallel tool turn, the decision tool(s), a closing `write_todos` and the final verdict. Deep Agents' filesystem and
`task` sub-agent tools are present in the graph but the prompt tells the agent not to use them; the domain tools are
enough for one event at a time.

### Replay mode and live mode

* `--replay` (default, no API key): `ReplayChatModel` replaces the LLM. It reads the conversation so far and emits
  the next tool call; the decision is computed by `policy.triage()` **from the tool results it received**, so every
  replayed decision traces back to a tool call. The rest — Deep Agents graph, middleware, tool node, guardrails,
  state files — is the real thing. Same input, same output: the committed `traces/` are regenerated byte-for-byte by
  a test.
* `--live`: the model is `GUARDIAN_MODEL` (default `anthropic:claude-sonnet-5-5`) and writes its own drafts. Each
  trace record carries `policy_check`, the replay policy's verdict on the same tool results, so a live run shows where
  the LLM agreed or disagreed.
* **LangSmith**: set `LANGSMITH_TRACING=true` and `LANGSMITH_API_KEY` (optionally `LANGSMITH_PROJECT`). Every event is
  invoked with `run_name=guardian:<event_id>`, tags (`dallopay-settlement-guardian`, mode, profile) and metadata
  (`arrival_id`, `event_id`, `profile`), in replay and live mode alike.

## Existing DalloPay assets vs. what is new here

| | |
|---|---|
| **Existing (not touched, not imported)** | The DalloPay production web app and API (payment links `/pay/<id>`, non-custodial Base/Solana/Ethereum USDC & USDT settlement, payment-integrity invoice hashes and audit chain), the `dallopay-mcp` MCP server and the `dallopay-pay-agent` uAgent. This repository does not import their code, call their APIs or change those repositories. |
| **New in this repository** | Everything in `guardian/`: the Deep Agent, the six tools and their guardrails, the triage policy, the approval queue and event history, bilingual drafts, replay model, traces, personalization diff, tests, sample data. |
| **Where they would meet** | Drafts end with a placeholder *"DalloPay payment link — created only after you approve this draft"*. Wiring an approved item to DalloPay's payment-link creation (for example through `dallopay-mcp`) is future work and would stay behind the same approval step. |

## Run it

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt

python -m guardian demo --replay        # regenerates everything in traces/
python -m pytest -q                     # 41 tests
```

Step by step:

```bash
python -m guardian run --replay --state state/mine --out traces/my_run.jsonl     # profile_a by default
python -m guardian run --replay --state state/b --profile data/profile_b.json
python -m guardian queue  --state state/mine
python -m guardian approve APR-001 --state state/mine
python -m guardian reject  APR-002 --state state/mine --note "I'll call Sam myself"
python -m guardian run --replay --state state/mine --events data/events_followup.json   # stays SILENT
python -m guardian personalize --replay                                           # traces/personalization_diff.md

# live (needs a key): copy .env.example to .env and fill ANTHROPIC_API_KEY (and LANGSMITH_API_KEY for traces)
python -m guardian run --live --state state/live --out traces/live_run.jsonl
# prints every decision and "policy check: N/9 decisions match the replay policy"
```

State lives in `state/<name>/` (`event_history.json`, `approvals.json`, `drafts/`), seeded from
`data/event_history.seed.json`. Delete the folder to start over.

## Traces (`traces/`)

| file | shows |
|---|---|
| `01_act_new_invoice.md` | ACT: real client, un-invoiced milestone → invoice draft + `APR-001` |
| `02_act_overdue_reminder.md` | ACT: 3 days overdue vs 3 grace days → reminder + `APR-002` |
| `03_silent_already_paid.md` | SILENT: the reminder's invoice is paid in the ledger |
| `04_duplicate_skip.md` | SILENT: same `event_id` 10 minutes later |
| `05_rejection_respected.md` | user approves `APR-001`, rejects `APR-002`; next-day scan stays SILENT; queue snapshot |
| `06_act_partial_payment.md` | ACT: billed $500 / received $490 / short $10 (2.0%) |
| `07_silent_newsletter_and_pending.md` | SILENT: newsletter, and the evening scan while a reminder is pending |
| `personalization_diff.md` | profile_a vs profile_b on the same events |
| `run_profile_a.jsonl`, `run_profile_b.jsonl`, `rejection_flow.jsonl` | full machine-readable records: input, plan, every tool call with args and result, decision, `policy_check`, final state, draft |
| `SUMMARY.md` | one table of everything |

## Known limitations

* **Live mode has not been run against a real model yet** (no model key on the build machine). What is tested
  without a key (`tests/test_live_path.py`): the live graph builds and resolves `GUARDIAN_MODEL` offline; a
  scripted "LLM" that tries to re-raise a rejected thread is stopped by the `enqueue_approval` guardrail and the
  queue stays empty; a scripted model that picks a different reason is flagged by `policy_check`. The decision
  quality of a real model is not measured.
* LangSmith upload was not exercised for the same reason; the run names, tags and metadata are set in code.
* Events come from a JSON file. Real inboxes, on-chain watchers and ledgers are not connected; the tools read local
  JSON only and the agent makes no network calls in replay mode.
* The ledger is read-only for the agent. Recording the $490 payment, marking invoices paid, or creating a real
  DalloPay payment link after approval are out of scope.
* `thread_key` is supplied by the event source. Fuzzy matching of "the same proposal from a new address" is not done.
* "Real client" means: an active ledger client whose billing contact matches the sender. Spoofed sender addresses
  are not detected.
* The policy covers the event kinds in the sample (`invoice_request`, `overdue_check`, `payment_reminder`,
  `payment_received`, `paid_promotion`, `newsletter`); anything else is SILENT `NO_ACTION_NEEDED`.
* Sample people and companies are fictional (`.example` domains); amounts are illustrative.

## License

MIT — see [`LICENSE`](LICENSE).

## 한국어 요약

1인 창업가·프리랜서의 결제·인보이스·미수금·리테이너·협업 문의 이벤트를 보고, **새롭고 처리할 가치가 있는 변화에만**
개입하는 Deep Agents 퍼스널 에이전트입니다. 중복·이미 결제됨·이전에 거절함·뉴스레터·예산 밖 홍보는 사유를 남기고
침묵(NO_ACTION)합니다. 개입할 때는 근거가 붙은 영문/국문 초안을 만들어 **승인 대기(PENDING_APPROVAL)** 큐에 넣을 뿐,
이메일 발송·인보이스 확정·결제 링크 생성은 하지 않습니다(그런 도구 자체가 없습니다). 승인·거절은 사용자가 CLI로 하고,
거절한 스레드는 같은 이벤트가 다시 와도 알리지 않습니다. `--replay`는 API 키 없이 실제 Deep Agents 그래프를 결정적
모델로 돌려 데모와 테스트를 그대로 재현합니다. 같은 이벤트도 프로필(유예일·마케팅 예산·체인·톤)에 따라 연체 개입,
유료 협업 판단, 초안의 체인과 톤이 달라집니다(`traces/personalization_diff.md`).
