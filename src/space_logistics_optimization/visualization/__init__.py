"""Visualization helpers for space-logistics producer artifacts."""

from __future__ import annotations

from typing import Any

__all__ = ["build_visual_artifacts", "generate_artifacts"]


def __getattr__(name: str) -> Any:
    if name in __all__:
        from space_logistics_optimization.visualization import sarton_ch4

        return getattr(sarton_ch4, name)
    raise AttributeError(name)
