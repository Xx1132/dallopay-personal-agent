"""Local workspace: read-only inputs (ledger, profile, events) and mutable state
(event history, approval queue, drafts).

Everything is plain JSON on disk so a run can be inspected, diffed and replayed.
Nothing in this module talks to the network.
"""

from __future__ import annotations

import json
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any

SEED_HISTORY = "data/event_history.seed.json"


def load_json(path: Path) -> Any:
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def save_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(value, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    tmp.replace(path)


class Workspace:
    """Paths are confined to the project root; tools cannot read outside it."""

    def __init__(self, root: str | Path, state_dir: str = "state/default",
                 profile_path: str = "data/profile_a.json",
                 ledger_path: str = "data/ledger.json") -> None:
        self.root = Path(root).resolve()
        self.state_rel = state_dir.replace("\\", "/")
        self.state = self.resolve(self.state_rel)
        self.profile_path = profile_path
        self.ledger_path = ledger_path
        self.history_path = f"{self.state_rel}/event_history.json"
        self.approvals_path = f"{self.state_rel}/approvals.json"
        self.drafts_dir = f"{self.state_rel}/drafts"
        self.now: datetime | None = None  # set per event: the event's received_at
        self._ensure_state()

    # ---- paths -------------------------------------------------------------
    def resolve(self, path: str | Path) -> Path:
        p = Path(path)
        full = (p if p.is_absolute() else self.root / p).resolve()
        if full != self.root and self.root not in full.parents:
            raise PermissionError(f"path outside workspace: {path}")
        return full

    def rel(self, full: Path) -> str:
        return full.resolve().relative_to(self.root).as_posix()

    # ---- state -------------------------------------------------------------
    def _ensure_state(self) -> None:
        self.state.mkdir(parents=True, exist_ok=True)
        history = self.resolve(self.history_path)
        if not history.exists():
            seed = self.resolve(SEED_HISTORY)
            if seed.exists():
                shutil.copyfile(seed, history)
            else:
                save_json(history, {"entries": []})
        approvals = self.resolve(self.approvals_path)
        if not approvals.exists():
            save_json(approvals, {"items": []})

    def history(self) -> dict:
        return load_json(self.resolve(self.history_path))

    def save_history(self, value: dict) -> None:
        save_json(self.resolve(self.history_path), value)

    def approvals(self) -> dict:
        return load_json(self.resolve(self.approvals_path))

    def save_approvals(self, value: dict) -> None:
        save_json(self.resolve(self.approvals_path), value)

    def stamp(self) -> str:
        return (self.now or datetime.now().astimezone()).isoformat()
