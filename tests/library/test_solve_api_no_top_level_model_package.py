from __future__ import annotations

import sys


def test_importing_package_does_not_import_top_level_model_package() -> None:
    sys.modules.pop("model", None)

    import space_logistics_optimization  # noqa: F401

    assert "model" not in sys.modules
