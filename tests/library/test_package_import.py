from __future__ import annotations

import sys


def test_package_import() -> None:
    import space_logistics_optimization as slo

    assert slo.__version__ == "0.2.2"


def test_package_import_is_lightweight() -> None:
    heavy_modules = {"pyomo", "matplotlib", "gurobipy", "pygmo"}
    already_loaded = {name for name in heavy_modules if name in sys.modules}

    import space_logistics_optimization  # noqa: F401

    assert {name for name in heavy_modules if name in sys.modules} == already_loaded
