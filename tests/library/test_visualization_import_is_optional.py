from __future__ import annotations

import sys


def test_package_import_does_not_import_matplotlib() -> None:
    had_matplotlib = "matplotlib" in sys.modules
    import space_logistics_optimization  # noqa: F401

    if not had_matplotlib:
        assert "matplotlib" not in sys.modules
