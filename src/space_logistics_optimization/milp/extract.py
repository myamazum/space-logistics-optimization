"""Extraction helpers for MILP solve payloads."""

from __future__ import annotations

from typing import Any

from space_logistics_optimization.core.schemas import ObjectiveBreakdown, SelectedRoute, SelectedService


def selected_routes_from_candidate(candidate: dict[str, Any], *, dt_days: float = 2.0) -> list[SelectedRoute]:
    rows = []
    for row in candidate.get("selected_routes", []) or candidate.get("route_starts", []) or []:
        start = _optional_int(row.get("start_step"))
        duration = _optional_int(row.get("duration_steps"))
        arrival = _optional_int(row.get("arrival_step"))
        if arrival is None and start is not None and duration is not None:
            arrival = start + duration
        rows.append(
            SelectedRoute(
                route_id=str(row.get("route_id") or row.get("route")),
                vehicle_id=str(row.get("vehicle_id") or row.get("vehicle")),
                src=str(row.get("src")),
                dst=str(row.get("dst")),
                start_step=int(start or 0),
                arrival_step=arrival,
                duration_steps=duration,
                start_day=None if start is None else start * dt_days,
                arrival_day=None if arrival is None else arrival * dt_days,
                route_cost_usd=_optional_float(row.get("route_cost_usd")),
                propellant_kg=_optional_float(row.get("propellant_kg") or row.get("propellant_kg_at_2100kg")),
            )
        )
    return rows


def selected_services_from_candidate(
    candidate: dict[str, Any],
    *,
    objective: dict[str, Any],
    dt_days: float = 2.0,
) -> list[SelectedService]:
    delay = objective.get("service_delay_cost_usd") if isinstance(objective.get("service_delay_cost_usd"), dict) else {}
    rows = []
    for row in candidate.get("selected_services", []) or candidate.get("service_starts", []) or []:
        start = _optional_int(row.get("start_step"))
        duration = _optional_int(row.get("duration_steps"))
        finish = _optional_int(row.get("finish_step"))
        if finish is None and start is not None and duration is not None:
            finish = start + duration
        service_id = str(row.get("service_id") or row.get("service"))
        rows.append(
            SelectedService(
                service_id=service_id,
                vehicle_id=str(row.get("vehicle_id") or row.get("vehicle")),
                node_id=str(row.get("node_id") or row.get("node")),
                service_kind=row.get("service_kind") or row.get("kind"),
                start_step=int(start or 0),
                finish_step=finish,
                duration_steps=duration,
                start_day=None if start is None else start * dt_days,
                finish_day=None if finish is None else finish * dt_days,
                revenue_usd=_optional_float(row.get("revenue_usd")),
                delay_cost_usd=_optional_float(delay.get(service_id, row.get("delay_cost_usd"))),
                delivered_propellant_kg=_optional_float(row.get("delivered_propellant_kg")),
            )
        )
    return rows


def objective_breakdown_from_payload(payload: dict[str, Any]) -> ObjectiveBreakdown:
    return ObjectiveBreakdown(
        objective_usd=_objective_usd(payload),
        components_usd={str(key): float(value) for key, value in (payload.get("components_usd") or {}).items()},
        route_cost_usd_by_vehicle={str(key): float(value) for key, value in (payload.get("route_cost_usd_by_vehicle") or {}).items()},
        service_delay_cost_usd={str(key): float(value) for key, value in (payload.get("service_delay_cost_usd") or {}).items()},
    )


def _objective_usd(payload: dict[str, Any]) -> float | None:
    explicit = _optional_float(payload.get("objective_usd") or payload.get("objective_value"))
    if explicit is not None:
        return explicit
    components = payload.get("components_usd") if isinstance(payload.get("components_usd"), dict) else {}
    for key in ("objective", "profit", "primary_profit"):
        value = _optional_float(components.get(key))
        if value is not None:
            return value
    return None


def _optional_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _optional_int(value: Any) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None
