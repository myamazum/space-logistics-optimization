"""Compatibility wrapper for the namespaced GMCNF-OOS backend."""

from __future__ import annotations

from typing import Any


def _load_gmcnf():
    try:
        from space_logistics_optimization._backend import gmcnf_oos_rev2 as _backend_gmcnf
    except ImportError as exc:
        raise RuntimeError(
            "GMCNF-OOS backend construction requires solver optional dependencies. "
            "Install with: pip install -e '.[solver]'"
        ) from exc
    return _backend_gmcnf


def build_model(data: dict[str, Any]):
    return _load_gmcnf().build_model(data)


def __getattr__(name: str) -> Any:
    return getattr(_load_gmcnf(), name)
