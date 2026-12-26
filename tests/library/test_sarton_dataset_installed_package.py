from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys


ROUTE_TABLE_HEADER = (
    "route_id,src,dst,option_id,start_step,duration_steps,arrival_step,"
    "route_cost_usd,propellant_kg_at_2100kg\n"
)


def test_installed_package_builds_sarton_dataset(tmp_path: Path) -> None:
    repo_root = Path(__file__).resolve().parents[2]
    target = tmp_path / "install"
    route_table = tmp_path / "sarton_ch4_route_opportunities.csv"
    route_table.write_text(ROUTE_TABLE_HEADER, encoding="utf-8")

    subprocess.run(
        [
            sys.executable,
            "-m",
            "pip",
            "install",
            "--no-deps",
            "--no-build-isolation",
            "--target",
            str(target),
            str(repo_root),
        ],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    code = (
        "from space_logistics_optimization.datasets.sarton_ch4 import build_visible_labeled_8geo_dataset\n"
        f"case = build_visible_labeled_8geo_dataset(horizon_steps=12, route_table={str(route_table)!r})\n"
        "print(case['meta']['scenario_id'])\n"
    )
    env = dict(os.environ)
    env["PYTHONPATH"] = str(target)
    result = subprocess.run(
        [sys.executable, "-c", code],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=env,
        cwd=str(tmp_path),
    )
    assert result.stdout.strip() == "sarton_ch4_shortterm_visible"
