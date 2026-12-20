"""Command line.

  python -m guardian run --replay [--profile data/profile_a.json] [--events data/events.json] [--state state/a]
  python -m guardian queue --state state/a
  python -m guardian approve APR-001 --state state/a
  python -m guardian reject  APR-002 --state state/a
  python -m guardian personalize --replay      # -> traces/personalization_diff.md
  python -m guardian demo --replay             # regenerates every file in traces/
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from datetime import datetime
from pathlib import Path

from . import traces
from .agent import run_events
from .tools import record_decision
from .workspace import Workspace, load_json

ROOT = Path(__file__).resolve().parent.parent
DEMO_DECISION_TIME = "2026-12-18T18:00:00+09:00"


def load_dotenv(path: Path) -> None:
    """Minimal .env reader (KEY=VALUE lines). Existing environment variables win; values are never printed."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip().removeprefix("export ").strip(), value.strip().strip('"').strip("'")
        if key and value and key not in os.environ:
            os.environ[key] = value


def _mode(args) -> str:
    if getattr(args, "live", False):
        if not any(os.environ.get(k) for k in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GOOGLE_API_KEY")):
            sys.exit("--live needs a model API key (e.g. ANTHROPIC_API_KEY). Use --replay to run offline.")
        return "live"
    return "replay"


def _events(root: Path, path: str) -> list[dict]:
    return load_json(root / path)


def _profile_name(path: str) -> str:
    return Path(path).stem


def cmd_run(args, root: Path = ROOT) -> list[dict]:
    mode = _mode(args)
    ws = Workspace(root, args.state, args.profile)
    records = run_events(ws, _events(root, args.events), mode, _profile_name(args.profile))
    for r in records:
        d = r["decision"]
        tag = f" -> {r['final_state']['approval']['approval_id']} PENDING_APPROVAL" if d["outcome"] == "ACT" else ""
        print(f"{r['arrival_id']}  {d['outcome']:<9} {str(d['code']):<22}{tag}")
    checked = [r for r in records if r["policy_check"]]
    agree = sum(r["policy_check"]["agrees"] for r in checked)
    print(f"policy check: {agree}/{len(records)} decisions match the replay policy"
          + ("" if agree == len(records) else " — see policy_check in the trace for the others"))
    if args.out:
        traces.write_jsonl(root / args.out, records)
        print(f"trace: {args.out}")
    return records


def cmd_queue(args, root: Path = ROOT) -> None:
    ws = Workspace(root, args.state, args.profile)
    for a in ws.approvals()["items"]:
        print(f"{a['approval_id']}  {a['status']:<17} {a['action']:<20} {a['summary']}")


def cmd_decide(args, root: Path = ROOT) -> dict:
    ws = Workspace(root, args.state, args.profile)
    ws.now = datetime.now().astimezone()
    item = record_decision(ws, args.ref, args.decision, args.note or "")
    print(f"{item['approval_id']} -> {item['status']} (executed={item['executed']}): {item['note']}")
    return item


def run_pair(root: Path, mode: str, state_base: str = "state/demo") -> tuple[list[dict], list[dict]]:
    for p in ("profile_a", "profile_b"):
        shutil.rmtree(root / state_base / p, ignore_errors=True)
    events = _events(root, "data/events.json")
    run_a = run_events(Workspace(root, f"{state_base}/profile_a", "data/profile_a.json"), events, mode, "profile_a")
    run_b = run_events(Workspace(root, f"{state_base}/profile_b", "data/profile_b.json"), events, mode, "profile_b")
    return run_a, run_b


def cmd_personalize(args, root: Path = ROOT) -> str:
    mode = _mode(args)
    run_a, run_b = run_pair(root, mode)
    md = traces.personalization_diff(load_json(root / "data/profile_a.json"), load_json(root / "data/profile_b.json"),
                                     run_a, run_b)
    out = root / "traces/personalization_diff.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(md, encoding="utf-8", newline="\n")
    print(f"wrote {out.relative_to(root).as_posix()}")
    return md


def cmd_demo(args, root: Path = ROOT) -> dict:
    mode = _mode(args)
    out = root / "traces"
    out.mkdir(exist_ok=True)
    run_a, run_b = run_pair(root, mode)
    traces.write_jsonl(out / "run_profile_a.jsonl", run_a)
    traces.write_jsonl(out / "run_profile_b.jsonl", run_b)
    by = {r["arrival_id"]: r for r in run_a}
    picks = [("01_act_new_invoice.md", "arr_01", "ACT — new client invoice request → draft + approval queue"),
             ("02_act_overdue_reminder.md", "arr_02", "ACT — retainer 3 days overdue → evidence-backed reminder"),
             ("03_silent_already_paid.md", "arr_03", "SILENT — reminder for an invoice that is already paid"),
             ("04_duplicate_skip.md", "arr_04", "SILENT — same event_id redelivered 10 minutes later"),
             ("06_act_partial_payment.md", "arr_07", "ACT — $500 billed vs $490 received → clarification"),
             ("07_silent_newsletter_and_pending.md", "arr_08", "SILENT — newsletter (no action needed)")]
    for name, arr, title in picks:
        extra = ""
        if arr == "arr_08":
            extra = "---\n\n" + traces.render_md(by["arr_09"], "SILENT — same overdue thread while a reminder already waits (ALREADY_PENDING)")
        (out / name).write_text(traces.render_md(by[arr], title, extra), encoding="utf-8", newline="\n")

    # 05: approve / reject, then the follow-up event, on the profile_a state.
    ws = Workspace(root, "state/demo/profile_a", "data/profile_a.json")
    ws.now = datetime.fromisoformat(DEMO_DECISION_TIME)
    approved = record_decision(ws, "APR-001", "approve")
    rejected = record_decision(ws, "APR-002", "reject", "Harbor pays at month end; I'll talk to Sam myself.")
    follow = run_events(ws, _events(root, "data/events_followup.json"), mode, "profile_a")[0]
    traces.write_jsonl(out / "rejection_flow.jsonl", [follow])
    queue = ws.approvals()["items"]
    extra = "\n".join([
        "## Decisions recorded by the user (CLI `approve` / `reject`) before this event",
        f"- `{approved['approval_id']}` {approved['action']} → **{approved['status']}**, executed={approved['executed']}: {approved['note']}",
        f"- `{rejected['approval_id']}` {rejected['action']} → **{rejected['status']}**, executed={rejected['executed']}: {rejected['note']}",
        "", "## Approval queue after the follow-up", "| id | action | status | executed |", "|---|---|---|---|",
        *[f"| {a['approval_id']} | {a['action']} | {a['status']} | {a['executed']} |" for a in queue],
        "", "## Also in the main run: seeded rejection",
        f"`arr_06` ({by['arr_06']['input']['subject']}) → {by['arr_06']['decision']['outcome']} "
        f"`{by['arr_06']['decision']['code']}` — {by['arr_06']['decision']['reason']}",
    ])
    (out / "05_rejection_respected.md").write_text(
        traces.render_md(follow, "SILENT — user rejected the reminder; next-day scan stays silent", extra),
        encoding="utf-8", newline="\n")

    md = traces.personalization_diff(load_json(root / "data/profile_a.json"), load_json(root / "data/profile_b.json"),
                                     run_a, run_b)
    (out / "personalization_diff.md").write_text(md, encoding="utf-8", newline="\n")

    rows = ["# Trace summary", "", f"Mode: `{mode}`. Regenerate with `python -m guardian demo --replay`.", "",
            "| arrival | profile_a | profile_b | scenario |", "|---|---|---|---|"]
    for a, b in zip(run_a, run_b):
        rows.append(f"| `{a['arrival_id']}` | {a['decision']['outcome']} `{a['decision']['code']}` | "
                    f"{b['decision']['outcome']} `{b['decision']['code']}` | {a['scenario']} |")
    rows.append(f"| `{follow['arrival_id']}` (after reject) | {follow['decision']['outcome']} `{follow['decision']['code']}` | — | {follow['scenario']} |")
    agree = all(r["policy_check"]["agrees"] for r in run_a + run_b + [follow])
    rows += ["", f"Policy check (decision re-derived from the tool results): {'all agree' if agree else 'MISMATCH'}.",
             "Nothing was sent: every ACT is PENDING_APPROVAL (or APPROVED/REJECTED by the user) with executed=false.", "",
             "Files: " + ", ".join(f"`{p.name}`" for p in sorted(out.iterdir()) if p.name != "SUMMARY.md"), ""]
    (out / "SUMMARY.md").write_text("\n".join(rows), encoding="utf-8", newline="\n")
    print("\n".join(rows))
    return {"run_a": run_a, "run_b": run_b, "follow": follow}


def main(argv: list[str] | None = None) -> None:
    load_dotenv(ROOT / ".env")
    ap = argparse.ArgumentParser(prog="guardian", description="DalloPay Settlement Guardian")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p, events=True):
        g = p.add_mutually_exclusive_group()
        g.add_argument("--replay", action="store_true", help="offline deterministic model (default)")
        g.add_argument("--live", action="store_true", help="real LLM via GUARDIAN_MODEL (needs an API key)")
        p.add_argument("--profile", default="data/profile_a.json")
        p.add_argument("--state", default="state/default")
        if events:
            p.add_argument("--events", default="data/events.json")

    p = sub.add_parser("run"); common(p); p.add_argument("--out", default=None)
    p = sub.add_parser("queue"); common(p, False)
    for name in ("approve", "reject"):
        p = sub.add_parser(name); common(p, False); p.add_argument("ref"); p.add_argument("--note", default="")
        p.set_defaults(decision=name)
    p = sub.add_parser("personalize"); common(p, False)
    p = sub.add_parser("demo"); common(p, False)

    args = ap.parse_args(argv)
    {"run": cmd_run, "queue": cmd_queue, "approve": cmd_decide, "reject": cmd_decide,
     "personalize": cmd_personalize, "demo": cmd_demo}[args.cmd](args)


if __name__ == "__main__":
    main()
