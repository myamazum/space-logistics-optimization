"""Model construction entry points for OOS MILP datasets."""

from __future__ import annotations

from typing import Any


def build_oos_model(dataset: dict[str, Any]):
    try:
        from space_logistics_optimization._backend.gmcnf_oos_rev2 import build_model
    except ImportError as exc:
        raise RuntimeError("MILP model construction requires solver optional dependencies. Install with: pip install -e '.[solver]'") from exc
    return build_model(dataset)
