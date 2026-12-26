from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys


REPO_ROOT = Path(__file__).resolve().parents[2]


def test_solver_oos_rev2_wrapper_does_not_import_pyomo() -> None:
    _assert_import_does_not_load_pyomo("import solver_oos_rev2")


def test_gmcnf_oos_rev2_wrapper_does_not_import_pyomo() -> None:
    _assert_import_does_not_load_pyomo("import gmcnf_oos_rev2")


def _assert_import_does_not_load_pyomo(statement: str) -> None:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(REPO_ROOT / "src")
    code = f"{statement}\nimport sys\nraise SystemExit(1 if 'pyomo' in sys.modules else 0)"
    subprocess.run([sys.executable, "-c", code], check=True, env=env)
