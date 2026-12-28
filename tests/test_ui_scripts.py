"""Tests der Oberflächen-Skripte (tests/js) laufen mit, wenn Node installiert ist."""

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.skipif(shutil.which("node") is None, reason="Node ist nicht installiert")
def test_oberflaeche_js():
    run = subprocess.run(["node", "--test", "tests/js/oberflaeche.test.cjs", "tests/js/startguide.test.cjs"],
                         cwd=ROOT, capture_output=True, text=True, timeout=60)
    assert run.returncode == 0, run.stdout + run.stderr
