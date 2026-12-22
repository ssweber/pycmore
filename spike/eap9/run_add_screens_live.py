"""Run the live test of `pycmore add-screens` in C-more 9.03.

uv run python spike/eap9/run_add_screens_live.py

It takes about four minutes and holds the C-more lock. Start it through a runner that ends the whole
process group at a time limit. The exit code is that of pytest.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TEST = "tests/test_cli_add_screens_live.py"

if __name__ == "__main__":
    command = [sys.executable, "-m", "pytest", "-q", TEST]
    env = os.environ | {"PYCMORE_LIVE": "1"}
    sys.exit(subprocess.run(command, cwd=ROOT, env=env, check=False).returncode)
