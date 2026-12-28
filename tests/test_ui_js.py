"""Oberflächentests in tests/js laufen mit pytest und damit in der CI (den Pool-Dienst startet test_shared_pool.py)."""

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
FILES = sorted(p.name for p in (ROOT / "tests/js").glob("*.test.cjs") if p.name != "aufgabenpool-dienst.test.cjs")


@pytest.mark.parametrize("name", FILES)
def test_ui(name):
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js fehlt")
    run = subprocess.run([node, "--test", f"tests/js/{name}"], cwd=ROOT, capture_output=True, text=True)
    assert run.returncode == 0, run.stdout
