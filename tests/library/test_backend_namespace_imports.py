from __future__ import annotations

import importlib.util


def test_backend_namespace_module_is_discoverable_without_solver_import() -> None:
    spec = importlib.util.find_spec("space_logistics_optimization._backend.gmcnf_oos_rev2")

    assert spec is not None
