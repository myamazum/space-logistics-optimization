"""Public Sarton Ch.4 dataset builders."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from space_logistics_optimization.datasets import _sarton_ch4_shortterm_visible as sarton_ch4_backend


def build_visible_labeled_8geo_dataset(
    *,
    architecture: str = "distributed",
    payload_capacity_kg: float = 100.0,
    refill_policy: str = "initial_empty_depot_departure_refill",
    route_table: str | Path | None = None,
    horizon_steps: int = 62,
    **kwargs: Any,
) -> dict[str, Any]:
    route_table_path = resolve_route_table(route_table)
    options = {
        "architecture": architecture,
        "horizon_steps": horizon_steps,
        "enable_service_payload_constraints": True,
        "service_payload_kg": payload_capacity_kg,
        "service_payload_capacity_kg": max(payload_capacity_kg, kwargs.pop("service_payload_capacity_kg", payload_capacity_kg)),
        "service_payload_policy": refill_policy,
        **kwargs,
        "canonical_route_table": route_table_path,
    }
    data = sarton_ch4_backend.dataset(**options)
    data["route_opportunities"] = _route_opportunities_from_params(data)
    return data


def resolve_route_table(route_table: str | Path | None = None) -> Path:
    candidate = route_table or os.environ.get("SARTON_CH4_ROUTE_TABLE")
    if candidate is None:
        raise FileNotFoundError(
            "Sarton Ch.4 route table is required. Pass route_table=... or set SARTON_CH4_ROUTE_TABLE. "
            "This package does not infer sibling checkout paths."
        )
    path = Path(candidate).expanduser()
    if not path.is_file():
        raise FileNotFoundError(
            f"Sarton Ch.4 route table not found: {path}. Pass route_table=... or set SARTON_CH4_ROUTE_TABLE. "
            "This package does not infer sibling checkout paths."
        )
    return path


def _route_opportunities_from_params(data: dict[str, Any]) -> list[dict[str, Any]]:
    params = data.get("params", {})
    q_route_id = params.get("q_route_id", {}) or {}
    rows: list[dict[str, Any]] = []
    for key, route_id in q_route_id.items():
        try:
            arc, start_step, option_id = key
            src, dst = arc
        except (TypeError, ValueError):
            continue
        rows.append(
            {
                "route_id": str(route_id),
                "src": str(src),
                "dst": str(dst),
                "start_step": int(start_step),
                "option_id": str(option_id),
                "duration_steps": params.get("q_duration", {}).get(key),
                "arrival_step": params.get("q_arrival_step", {}).get(key),
                "route_cost_usd": params.get("q_cost_time", {}).get(key),
                "propellant_kg": params.get("q_propellant_kg", {}).get(key),
            }
        )
    return sorted(rows, key=lambda row: (row["start_step"], row["src"], row["dst"], row["route_id"]))
