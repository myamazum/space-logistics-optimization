#!/usr/bin/env python3
"""Compatibility wrapper for Sarton Ch.4 visualization artifacts."""

from __future__ import annotations

from pathlib import Path
import sys

_SRC = Path(__file__).resolve().parents[1] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from space_logistics_optimization.visualization.sarton_ch4 import build_visual_artifacts, generate_artifacts, main

__all__ = ["build_visual_artifacts", "generate_artifacts", "main"]


if __name__ == "__main__":
    raise SystemExit(main())
