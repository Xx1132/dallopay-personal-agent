import argparse
import shutil
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def project(tmp_path: Path) -> Path:
    """A fresh copy of the project's data/ in a temp root, so tests never touch state/ or traces/."""
    shutil.copytree(ROOT / "data", tmp_path / "data")
    return tmp_path


@pytest.fixture
def replay_args():
    return argparse.Namespace(replay=True, live=False)
