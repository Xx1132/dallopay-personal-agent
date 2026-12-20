"""The committed traces/ are exactly what `python -m guardian demo --replay` produces."""

from pathlib import Path

from guardian.cli import cmd_demo

ROOT = Path(__file__).resolve().parent.parent


def test_demo_regenerates_committed_traces(project, replay_args):
    result = cmd_demo(replay_args, project)
    assert result["follow"]["decision"]["code"] == "PREVIOUSLY_REJECTED"
    committed = sorted(p.name for p in (ROOT / "traces").iterdir())
    produced = sorted(p.name for p in (project / "traces").iterdir())
    assert produced == committed
    assert len([n for n in produced if n.endswith((".md", ".jsonl"))]) >= 5
    for name in committed:
        want = (ROOT / "traces" / name).read_text(encoding="utf-8").replace("\r\n", "\n")
        got = (project / "traces" / name).read_text(encoding="utf-8").replace("\r\n", "\n")
        assert got == want, f"traces/{name} is stale: run `python -m guardian demo --replay`"
