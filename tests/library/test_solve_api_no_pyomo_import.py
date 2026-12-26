from __future__ import annotations

import sys


def test_importing_solve_api_does_not_import_pyomo() -> None:
    had_pyomo = "pyomo" in sys.modules
    import space_logistics_optimization.milp.solve  # noqa: F401

    if not had_pyomo:
        assert "pyomo" not in sys.modules
