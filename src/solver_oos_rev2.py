"""Compatibility wrapper for the Sarton OOS solver CLI."""

from __future__ import annotations

from typing import Any


def _load_runner():
    try:
        from space_logistics_optimization.milp import sarton_runner
    except ImportError as exc:
        raise RuntimeError(
            "OOS MILP solving requires solver optional dependencies. "
            "Install with: pip install -e '.[solver]'"
        ) from exc
    return sarton_runner


def main(argv: list[str] | None = None) -> int:
    return _load_runner().main(argv)


def __getattr__(name: str) -> Any:
    return getattr(_load_runner(), name)


if __name__ == "__main__":
    raise SystemExit(main())
