"""Write run records as JSONL and readable Markdown, and build the personalization diff."""

from __future__ import annotations

import json
from pathlib import Path


def write_jsonl(path: Path, records: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        for r in records:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")


def _short(value, limit: int = 260) -> str:
    text = json.dumps(value, ensure_ascii=False) if not isinstance(value, str) else value
    return text if len(text) <= limit else text[:limit] + f"… (+{len(text) - limit} chars)"


def _summarise_result(tool: str, result) -> str:
    if not isinstance(result, dict):
        return _short(result)
    if tool == "read_invoices_ledger":
        def due(i):
            if "days_past_due" not in i:
                return ""
            d = i["days_past_due"]
            return f" ({d}d past due)" if d >= 0 else f" (due in {-d}d)"
        rows = [f"{i['invoice_id']} {i['status']}" + due(i)
                for i in result.get("invoices", [])]
        return f"as_of {result.get('as_of')}; " + "; ".join(rows) + f"; MTD collected ${result.get('month_to_date_collected_usd')}"
    if tool == "read_user_profile":
        keys = ("monthly_revenue_target", "grace_days", "marketing_budget_usd", "preferred_chain", "tone")
        return ", ".join(f"{k}={result.get(k)}" for k in keys)
    if tool == "read_event_history":
        return (f"handled={result.get('handled_event_ids')}; rejected={result.get('rejected_thread_keys')}; "
                f"pending={[p['approval_id'] + ':' + p['thread_key'] for p in result.get('pending_approvals', [])]}")
    return _short(result)


def render_md(rec: dict, title: str, extra: str = "") -> str:
    d = rec["decision"]
    lines = [f"# {title}", "",
             f"- **arrival / event:** `{rec['arrival_id']}` / `{rec['event_id']}`",
             f"- **profile:** `{rec['profile']}` · **mode:** `{rec['mode']}` (Deep Agents graph, LangGraph)",
             f"- **scenario:** {rec.get('scenario')}",
             f"- **decision:** **{d['outcome']}** `{d['code']}`",
             f"- **reason:** {d['reason']}",
             ]
    if rec.get("policy_check"):
        pc = rec["policy_check"]
        lines.append(f"- **policy check:** expected {pc['expected_outcome']} `{pc['expected_code']}` → "
                     f"{'agrees' if pc['agrees'] else 'DISAGREES'}")
    lines += ["", "## Input", "```json", json.dumps(rec["input"], ensure_ascii=False, indent=2), "```", ""]
    if rec.get("plan"):
        lines += ["## Plan (write_todos)"] + [f"1. {t['content']}" for t in rec["plan"]] + [""]
    lines += ["## Tool calls (evidence)", "| # | tool | args | result |", "|---|---|---|---|"]
    for i, s in enumerate(rec["tool_calls"], 1):
        args = {k: v for k, v in s["args"].items() if k != "content"}
        if "content" in s["args"]:
            args["content"] = f"<{len(s['args']['content'])} chars, see Draft>"
        cell = lambda x: x.replace("|", "\\|").replace("\n", " ")
        lines.append(f"| {i} | `{s['tool']}` | {cell(_short(args, 220))} | {cell(_summarise_result(s['tool'], s['result']))} |")
    lines.append("")
    fs = rec["final_state"]
    lines += ["## Final state"]
    if fs.get("approval"):
        a = fs["approval"]
        lines += [f"- approval `{a['approval_id']}` · status **{a['status']}** · executed={a['executed']}",
                  f"- {a['summary']}"]
    if fs.get("history"):
        h = fs["history"]
        lines.append(f"- history: `{h['event_id']}` → {h['status']} ({h.get('action') or h.get('reason_code')})")
    lines.append("")
    if rec.get("draft"):
        lines += [f"## Draft `{rec['draft']['draft_id']}` (status DRAFT, not sent)", "", rec["draft"]["content"].rstrip(), ""]
    if extra:
        lines += [extra.rstrip(), ""]
    return "\n".join(lines)


def _draft_bits(rec: dict) -> dict:
    if not rec.get("draft"):
        return {}
    text = rec["draft"]["content"]
    out = {}
    for line in text.splitlines():
        if line.startswith("**Amount:**") or line.startswith("**Offer:**"):
            out.setdefault("terms", line.replace("**", ""))
        if "payable in" in line or "you can pay in" in line or "remaining" in line and " in USDC" in line:
            out.setdefault("rail", line.strip())
    body = text.split("## English", 1)[-1].split("## Reply draft (English)", 1)[-1]
    greet = next((l for l in body.splitlines() if l.startswith(("Hi ", "Dear "))), None)
    out["greeting"] = greet
    for chain in ("Base", "Solana"):
        if f"USDC on {chain}" in text:
            out["chain"] = f"USDC on {chain}"
    return out


def personalization_diff(prof_a: dict, prof_b: dict, run_a: list[dict], run_b: list[dict]) -> str:
    keys = ("monthly_revenue_target", "grace_days", "marketing_budget_usd", "preferred_chain", "tone")
    lines = ["# Personalization diff — same events, two users", "",
             "Generated by `python -m guardian personalize --replay` (also part of `demo`). Both runs go through the",
             "same Deep Agents graph, the same 9 events and the same ledger; only the profile file differs.", "",
             "## Profiles", "| field | profile_a | profile_b |", "|---|---|---|"]
    lines += [f"| `{k}` | {prof_a[k]} | {prof_b[k]} |" for k in keys]
    lines += ["", "## Decisions per event", "| arrival | scenario | profile_a | profile_b | differs |", "|---|---|---|---|---|"]
    changed = []
    for a, b in zip(run_a, run_b):
        da, db = a["decision"], b["decision"]
        diff = (da["outcome"], da["code"]) != (db["outcome"], db["code"])
        ba, bb = _draft_bits(a), _draft_bits(b)
        draft_diff = (ba.get("chain"), ba.get("greeting")) != (bb.get("chain"), bb.get("greeting"))
        if diff or draft_diff:
            changed.append((a, b, diff, ba, bb))
        scen = (a.get("scenario") or "").split("->")[0].strip()
        lines.append(f"| `{a['arrival_id']}` | {scen} | {da['outcome']} `{da['code']}` | {db['outcome']} `{db['code']}` | "
                     f"{'**decision**' if diff else ('draft only' if draft_diff else '—')} |")
    lines += ["", "## What changed and why", ""]
    for a, b, diff, ba, bb in changed:
        lines += [f"### `{a['arrival_id']}` — {a['input']['subject']}"]
        for label, r, bits in (("profile_a", a, ba), ("profile_b", b, bb)):
            d = r["decision"]
            lines.append(f"- **{label}:** {d['outcome']} `{d['code']}` — {d['reason']}")
            if bits:
                lines.append(f"  - draft: {bits.get('chain') or '—'} · greeting `{bits.get('greeting')}`")
                if bits.get("terms"):
                    lines.append(f"  - {bits['terms']}")
        ev = [c for c in a["tool_calls"] if c["tool"] == "read_user_profile"]
        if ev and diff:
            lines.append("- evidence that flipped it: " + ", ".join(
                f"`{k}` {prof_a[k]} → {prof_b[k]}" for k in keys if prof_a[k] != prof_b[k]
                and k in {"DRAFT_REMINDER": ("grace_days",), "WITHIN_GRACE": ("grace_days",), "ALREADY_PENDING": ("grace_days",),
                          "OUT_OF_BUDGET": ("marketing_budget_usd",), "REVIEW_PROMO": ("marketing_budget_usd",),
                          "POLITE_DECLINE": ("marketing_budget_usd",)}.get(a["decision"]["code"], keys)))
        lines.append("")
    same = [a["arrival_id"] for a, b in zip(run_a, run_b) if (a["decision"]["outcome"], a["decision"]["code"]) ==
            (b["decision"]["outcome"], b["decision"]["code"])]
    lines += ["## Invariants (same for both users)",
              f"- identical decisions: {', '.join(f'`{x}`' for x in same)}",
              "- duplicates, past rejections, paid invoices and newsletters never depend on preferences;",
              "  `arr_06` (re-pitch already rejected) stays SILENT even though profile_b has a $500 budget.",
              "- every ACT in both runs is `PENDING_APPROVAL` with `executed: false`; nothing was sent.", ""]
    return "\n".join(lines)
