"""CLI for exporting a viewer-facing MILP artifact."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from space_logistics_optimization.artifacts.viewer import build_milp_viewer_artifact, export_milp_viewer_artifact


def _load_optional_json(path: str | None) -> dict | None:
    if not path:
        return None
    return json.loads(Path(path).read_text(encoding="utf-8"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Export a Sarton Ch.4 MILP viewer artifact.")
    parser.add_argument("--milp-bundle", required=True, help="Path to space_logistics.milp_result_bundle.v1 JSON.")
    parser.add_argument("--output", required=True, help="Output JSON path.")
    parser.add_argument("--cpnz3-check", default=None, help="Optional CPN-Z3 fixed-candidate check JSON.")
    parser.add_argument("--enumeration-summary", default=None, help="Optional CPN-Z3 enumeration summary JSON.")
    args = parser.parse_args(argv)

    bundle = json.loads(Path(args.milp_bundle).read_text(encoding="utf-8"))
    artifact = build_milp_viewer_artifact(
        bundle,
        cpnz3_check=_load_optional_json(args.cpnz3_check),
        enumeration_summary=_load_optional_json(args.enumeration_summary),
    )
    export_milp_viewer_artifact(artifact, args.output)
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
