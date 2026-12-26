"""Physical GMCNF MILP built from canonical route/IR coefficients.

The model uses the same optional Pyomo dependency as the existing SLO backend.
It adds the Rev8 state variables that the legacy action-only model did not own:
finite node inventories, separate vehicle loads, variable depot refill, route
fuel, and time-expanded vehicle position.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from copy import deepcopy
from dataclasses import dataclass, field
from pathlib import Path
import tempfile
from time import perf_counter
from typing import Any

from gmcnf_interface.candidates import validate_candidate_rows
from space_logistics_optimization import __version__
from space_logistics_optimization.adapters.gmcnf_v1 import (
    LOWERING_SCHEMA,
    lower_to_current_slo,
)


@dataclass(slots=True)
class GmcnfMilpResult:
    """Solver-independent values extracted from a physical Pyomo solve."""

    schema_version: str = "space_logistics.gmcnf_milp_result.v1"
    status: str = "unknown"
    termination_condition: str = "unknown"
    solver: str = "unknown"
    solver_version: str | None = None
    objective_value: float | None = None
    gap: float | None = None
    wall_time_s: float | None = None
    random_seed: int = 0
    optimality_claim: str = "unknown"
    actions: list[dict[str, Any]] = field(default_factory=list)
    states: list[dict[str, Any]] = field(default_factory=list)
    objective_breakdown: dict[str, float] = field(default_factory=dict)
    diagnostics: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "status": self.status,
            "termination_condition": self.termination_condition,
            "solver": self.solver,
            "solver_version": self.solver_version,
            "objective_value": self.objective_value,
            "gap": self.gap,
            "wall_time_s": self.wall_time_s,
            "random_seed": self.random_seed,
            "optimality_claim": self.optimality_claim,
            "actions": deepcopy(self.actions),
            "states": deepcopy(self.states),
            "objective_breakdown": deepcopy(self.objective_breakdown),
            "diagnostics": deepcopy(self.diagnostics),
        }


def build_gmcnf_physical_model(bundle_or_lowered: Mapping[str, Any] | Any):
    """Build the Rev8 physical MILP without invoking a solver.

    Route fuel equalities are activated with a standard big-M formulation.  M
    is derived from finite vehicle/resource bounds, never from an arbitrary
    global constant.
    """

    try:
        import pyomo.environ as pyo
    except ImportError as exc:  # pragma: no cover - optional dependency audit
        raise RuntimeError(
            "GMCNF MILP construction requires the solver extra: "
            "pip install 'space-logistics-optimization[solver]'"
        ) from exc

    lowered = _ensure_lowered(bundle_or_lowered)
    sets = lowered["sets"]
    params = lowered["params"]
    horizon = int(params["horizon_steps"])

    model = pyo.ConcreteModel(name=f"gmcnf-{lowered['problem_id']}")
    model.N = pyo.Set(initialize=sets["N"], ordered=True)
    model.V = pyo.Set(initialize=sets["V"], ordered=True)
    model.K = pyo.Set(initialize=sets["K"], ordered=True)
    model.Q = pyo.Set(initialize=sets["Q"], ordered=True)
    model.S = pyo.Set(initialize=sets["S"], ordered=True)
    model.T = pyo.RangeSet(0, horizon)
    model.T_action = pyo.RangeSet(0, horizon - 1)
    model.VQ = pyo.Set(dimen=2, initialize=sets["VQ"], ordered=True)
    model.VST = pyo.Set(dimen=3, initialize=sets["VST"], ordered=True)
    model.NVT_refill = pyo.Set(dimen=3, initialize=sets["NVT_refill"], ordered=True)

    transfer_specs = _service_transfer_specs(lowered)
    machine_bindings, machine_states, machine_initial = _machine_bindings(lowered)
    model.VSTX = pyo.Set(dimen=4, initialize=tuple(transfer_specs), ordered=True)
    model.MNS = pyo.Set(dimen=2, initialize=tuple(machine_states), ordered=True)

    model.route_use = pyo.Var(model.VQ, domain=pyo.Binary)
    model.service_use = pyo.Var(model.VST, domain=pyo.Binary)
    model.refill_active = pyo.Var(model.NVT_refill, domain=pyo.Binary)
    model.refill_amount = pyo.Var(model.NVT_refill, domain=pyo.NonNegativeReals)
    model.service_amount = pyo.Var(model.VSTX, domain=pyo.NonNegativeReals)
    model.route_fuel = pyo.Var(model.VQ, domain=pyo.NonNegativeReals)
    model.vehicle_load = pyo.Var(model.V, model.K, model.T, domain=pyo.NonNegativeReals)
    model.inventory = pyo.Var(model.N, model.K, model.T, domain=pyo.NonNegativeReals)
    model.position = pyo.Var(model.V, model.N, model.T, domain=pyo.Binary)
    model.state_active = pyo.Var(model.MNS, model.T, domain=pyo.Binary)

    routes = params["routes"]
    services = params["services"]
    vehicles = params["vehicles"]

    model.initial_load = pyo.Constraint(
        model.V,
        model.K,
        rule=lambda m, v, k: (
            m.vehicle_load[v, k, 0] == float(params["initial_load"][v, k])
        ),
    )
    model.initial_inventory = pyo.Constraint(
        model.N,
        model.K,
        rule=lambda m, n, k: (
            m.inventory[n, k, 0] == float(params["initial_inventory"][n, k])
        ),
    )
    model.initial_position = pyo.Constraint(
        model.V,
        model.N,
        rule=lambda m, v, n: (
            m.position[v, n, 0] == (1 if str(vehicles[v]["initial_node"]) == n else 0)
        ),
    )
    model.initial_machine_state = pyo.Constraint(
        model.MNS,
        rule=lambda m, n, state: (
            m.state_active[n, state, 0] == (1 if machine_initial[n] == state else 0)
        ),
    )

    def machine_state_balance(m, node_id: str, state: str, step: int):
        expression = m.state_active[node_id, state, step]
        for vehicle_id, service_id, start in m.VST:
            binding = machine_bindings.get(service_id)
            if binding is None or binding["node_id"] != node_id:
                continue
            service = services[service_id]
            if start + int(service["duration_steps"]) != step + 1:
                continue
            if binding["from_state"] == state:
                expression -= m.service_use[vehicle_id, service_id, start]
            if binding["to_state"] == state:
                expression += m.service_use[vehicle_id, service_id, start]
        return m.state_active[node_id, state, step + 1] == expression

    model.machine_state_balance = pyo.Constraint(
        model.MNS, model.T_action, rule=machine_state_balance
    )
    model.one_machine_state = pyo.Constraint(
        tuple(machine_initial),
        model.T,
        rule=lambda m, n, t: (
            sum(m.state_active[node, state, t] for node, state in m.MNS if node == n)
            == 1
        ),
    )

    bound_service_starts = tuple(
        key for key in sets["VST"] if key[1] in machine_bindings
    )
    model.VST_machine = pyo.Set(dimen=3, initialize=bound_service_starts, ordered=True)

    def service_machine_guard(m, vehicle_id: str, service_id: str, start: int):
        binding = machine_bindings[service_id]
        return (
            m.service_use[vehicle_id, service_id, start]
            <= m.state_active[binding["node_id"], binding["from_state"], start]
        )

    model.service_machine_guard = pyo.Constraint(
        model.VST_machine, rule=service_machine_guard
    )

    # In Grid CPN a bound service is a node-local transition; the
    # participating vehicles are alternative bindings of the same occurrence.
    machine_occurrences = defaultdict(list)
    machine_drivers = defaultdict(list)
    for v, service_id, start in bound_service_starts:
        binding = machine_bindings[service_id]
        term = model.service_use[v, service_id, start]
        machine_occurrences[service_id, start].append(term)
        if binding["from_state"] != binding["to_state"]:
            machine_drivers[binding["node_id"], start].append(term)
    model.machine_occurrence_exclusion = pyo.ConstraintList()
    for terms in (*machine_occurrences.values(), *machine_drivers.values()):
        if len(terms) > 1:
            model.machine_occurrence_exclusion.add(sum(terms) <= 1)

    def position_balance(m, vehicle_id: str, node_id: str, step: int):
        departures = sum(
            m.route_use[vehicle_id, route_id]
            for v, route_id in m.VQ
            if v == vehicle_id
            and str(routes[route_id]["src"]) == node_id
            and int(routes[route_id]["start_step"]) == step
        )
        arrivals = sum(
            m.route_use[vehicle_id, route_id]
            for v, route_id in m.VQ
            if v == vehicle_id
            and str(routes[route_id]["dst"]) == node_id
            and int(routes[route_id]["arrival_step"]) == step + 1
        )
        return (
            m.position[vehicle_id, node_id, step + 1]
            == m.position[vehicle_id, node_id, step] - departures + arrivals
        )

    model.position_balance = pyo.Constraint(
        model.V, model.N, model.T_action, rule=position_balance
    )

    def route_departure_presence(m, vehicle_id: str, route_id: str):
        route = routes[route_id]
        return (
            m.route_use[vehicle_id, route_id]
            <= m.position[vehicle_id, str(route["src"]), int(route["start_step"])]
        )

    model.route_departure_presence = pyo.Constraint(
        model.VQ, rule=route_departure_presence
    )

    def location_or_transit(m, vehicle_id: str, step: int):
        transit = sum(
            m.route_use[vehicle_id, route_id]
            for v, route_id in m.VQ
            if v == vehicle_id
            and int(routes[route_id]["start_step"])
            < step
            < int(routes[route_id]["arrival_step"])
        )
        return sum(m.position[vehicle_id, n, step] for n in m.N) + transit == 1

    model.location_or_transit = pyo.Constraint(
        model.V, model.T, rule=location_or_transit
    )

    def action_nonoverlap(m, vehicle_id: str, step: int):
        active_route_terms = [
            m.route_use[vehicle_id, route_id]
            for v, route_id in m.VQ
            if v == vehicle_id
            and int(routes[route_id]["start_step"])
            <= step
            < int(routes[route_id]["arrival_step"])
        ]
        active_service_terms = [
            m.service_use[v, service_id, start]
            for v, service_id, start in m.VST
            if v == vehicle_id
            and start <= step < start + int(services[service_id]["duration_steps"])
        ]
        active_refill_terms = [
            m.refill_active[node_id, v, refill_step]
            for node_id, v, refill_step in m.NVT_refill
            if v == vehicle_id and refill_step == step
        ]
        terms = active_route_terms + active_service_terms + active_refill_terms
        if not terms:
            return pyo.Constraint.Feasible
        return sum(terms) <= 1

    model.action_nonoverlap = pyo.Constraint(
        model.V, model.T_action, rule=action_nonoverlap
    )

    def service_presence(m, vehicle_id: str, service_id: str, start: int):
        service = services[service_id]
        node_id = str(service["node_id"])
        finish = start + int(service["duration_steps"])
        return (
            sum(m.position[vehicle_id, node_id, step] for step in range(start, finish))
            >= (finish - start) * m.service_use[vehicle_id, service_id, start]
        )

    model.service_presence = pyo.Constraint(model.VST, rule=service_presence)

    def service_once(m, service_id: str):
        if bool(services[service_id].get("repeatable", False)):
            return pyo.Constraint.Skip
        terms = [m.service_use[v, s, start] for v, s, start in m.VST if s == service_id]
        if not terms:
            return pyo.Constraint.Feasible
        return sum(terms) <= 1

    model.service_once = pyo.Constraint(model.S, rule=service_once)

    model.refill_presence = pyo.Constraint(
        model.NVT_refill,
        rule=lambda m, n, v, t: m.refill_active[n, v, t] <= m.position[v, n, t],
    )

    resource_upper = _resource_upper_bounds(lowered)

    def refill_amount_activation(m, node_id: str, vehicle_id: str, step: int):
        commodity = params["propellant_commodity"][vehicle_id]
        capacity = params["load_capacity"][vehicle_id, commodity]
        upper = float(capacity if capacity is not None else resource_upper[commodity])
        return (
            m.refill_amount[node_id, vehicle_id, step]
            <= upper * m.refill_active[node_id, vehicle_id, step]
        )

    model.refill_amount_activation = pyo.Constraint(
        model.NVT_refill, rule=refill_amount_activation
    )

    def service_amount_upper(
        m, vehicle_id: str, service_id: str, start: int, index: int
    ):
        spec = transfer_specs[vehicle_id, service_id, start, index]
        commodity = str(spec["commodity"])
        maximum = spec.get("maximum")
        if maximum is None:
            maximum = resource_upper[commodity]
        return (
            m.service_amount[vehicle_id, service_id, start, index]
            <= float(maximum) * m.service_use[vehicle_id, service_id, start]
        )

    def service_amount_lower(
        m, vehicle_id: str, service_id: str, start: int, index: int
    ):
        spec = transfer_specs[vehicle_id, service_id, start, index]
        minimum = spec.get("quantity")
        if minimum is None:
            minimum = spec.get("minimum", 0.0)
        return (
            m.service_amount[vehicle_id, service_id, start, index]
            >= float(minimum) * m.service_use[vehicle_id, service_id, start]
        )

    model.service_amount_upper = pyo.Constraint(model.VSTX, rule=service_amount_upper)
    model.service_amount_lower = pyo.Constraint(model.VSTX, rule=service_amount_lower)

    # Each input remains reserved until its completion boundary. Group
    # withdrawals by the actual resource and boundary, including simultaneous
    # fixed and variable effects, without crediting incoming transfers.
    node_inputs, vehicle_inputs = _reservation_terms(model, lowered, transfer_specs)
    model.NKT_source = pyo.Set(dimen=3, initialize=tuple(node_inputs), ordered=True)
    model.VKT_source = pyo.Set(dimen=3, initialize=tuple(vehicle_inputs), ordered=True)
    model.aggregate_node_source_available = pyo.Constraint(
        model.NKT_source,
        rule=lambda m, n, k, t: sum(node_inputs[n, k, t]) <= m.inventory[n, k, t],
    )
    model.aggregate_vehicle_source_available = pyo.Constraint(
        model.VKT_source,
        rule=lambda m, v, k, t: sum(vehicle_inputs[v, k, t]) <= m.vehicle_load[v, k, t],
    )

    def load_balance(m, vehicle_id: str, commodity: str, step: int):
        expression = m.vehicle_load[vehicle_id, commodity, step]
        expression += sum(
            m.refill_amount[node_id, v, refill_step]
            for node_id, v, refill_step in m.NVT_refill
            if v == vehicle_id
            and refill_step == step
            and params["propellant_commodity"][vehicle_id] == commodity
        )
        expression -= sum(
            m.route_fuel[v, route_id]
            for v, route_id in m.VQ
            if v == vehicle_id
            and int(routes[route_id]["start_step"]) == step
            and params["propellant_commodity"][vehicle_id] == commodity
        )
        expression += sum(
            _route_fixed_vehicle_delta(routes[route_id], commodity)
            * m.route_use[v, route_id]
            for v, route_id in m.VQ
            if v == vehicle_id and int(routes[route_id]["start_step"]) == step
        )
        for v, service_id, start in m.VST:
            if v != vehicle_id:
                continue
            service = services[service_id]
            finish = start + int(service["duration_steps"])
            if finish != step + 1:
                continue
            expression += (
                _service_fixed_vehicle_delta(service, commodity)
                * m.service_use[v, service_id, start]
            )
            for key, spec in transfer_specs.items():
                sv, ss, st, index = key
                if (sv, ss, st) != (v, service_id, start) or str(
                    spec["commodity"]
                ) != commodity:
                    continue
                direction = str(spec["direction"])
                if direction == "vehicle_to_node":
                    expression -= m.service_amount[sv, ss, st, index]
                elif direction == "node_to_vehicle":
                    expression += m.service_amount[sv, ss, st, index]
        return m.vehicle_load[vehicle_id, commodity, step + 1] == expression

    model.load_balance = pyo.Constraint(
        model.V, model.K, model.T_action, rule=load_balance
    )

    def inventory_balance(m, node_id: str, commodity: str, step: int):
        expression = m.inventory[node_id, commodity, step]
        expression += sum(
            _route_fixed_node_delta(routes[route_id], commodity)
            * m.route_use[vehicle_id, route_id]
            for vehicle_id, route_id in m.VQ
            if str(routes[route_id]["src"]) == node_id
            and int(routes[route_id]["start_step"]) == step
        )
        expression -= sum(
            m.refill_amount[n, vehicle_id, refill_step]
            for n, vehicle_id, refill_step in m.NVT_refill
            if n == node_id
            and refill_step == step
            and params["propellant_commodity"][vehicle_id] == commodity
        )
        for vehicle_id, service_id, start in m.VST:
            service = services[service_id]
            finish = start + int(service["duration_steps"])
            if str(service["node_id"]) != node_id or finish != step + 1:
                continue
            expression += (
                _service_fixed_node_delta(service, commodity)
                * m.service_use[vehicle_id, service_id, start]
            )
            for key, spec in transfer_specs.items():
                sv, ss, st, index = key
                if (sv, ss, st) != (vehicle_id, service_id, start) or str(
                    spec["commodity"]
                ) != commodity:
                    continue
                direction = str(spec["direction"])
                if direction == "vehicle_to_node":
                    expression += m.service_amount[sv, ss, st, index]
                elif direction == "node_to_vehicle":
                    expression -= m.service_amount[sv, ss, st, index]
        return m.inventory[node_id, commodity, step + 1] == expression

    model.inventory_balance = pyo.Constraint(
        model.N, model.K, model.T_action, rule=inventory_balance
    )

    def load_capacity(m, vehicle_id: str, commodity: str, step: int):
        capacity = params["load_capacity"][vehicle_id, commodity]
        if capacity is None:
            return pyo.Constraint.Skip
        return m.vehicle_load[vehicle_id, commodity, step] <= float(capacity)

    model.load_capacity = pyo.Constraint(model.V, model.K, model.T, rule=load_capacity)

    def propellant_reserve(m, vehicle_id: str, step: int):
        propellant = params["propellant_commodity"][vehicle_id]
        if propellant is None or float(params["reserve"][vehicle_id]) <= 0:
            return pyo.Constraint.Skip
        return m.vehicle_load[vehicle_id, propellant, step] >= float(
            params["reserve"][vehicle_id]
        )

    model.propellant_reserve = pyo.Constraint(model.V, model.T, rule=propellant_reserve)

    def inventory_capacity(m, node_id: str, commodity: str, step: int):
        capacity = params["inventory_capacity"][node_id, commodity]
        if capacity is None:
            return pyo.Constraint.Skip
        return m.inventory[node_id, commodity, step] <= float(capacity)

    model.inventory_capacity = pyo.Constraint(
        model.N, model.K, model.T, rule=inventory_capacity
    )

    fuel_big_m: dict[tuple[str, str], float] = {}

    def fuel_upper_activation(m, vehicle_id: str, route_id: str):
        relation = _relation_for(lowered, vehicle_id, route_id)
        upper = _fuel_expression_upper(relation, vehicle_id, params, resource_upper)
        fuel_big_m[vehicle_id, route_id] = upper
        return (
            m.route_fuel[vehicle_id, route_id]
            <= upper * m.route_use[vehicle_id, route_id]
        )

    model.fuel_upper_activation = pyo.Constraint(model.VQ, rule=fuel_upper_activation)

    def fuel_relation_lower(m, vehicle_id: str, route_id: str):
        route = routes[route_id]
        relation = _relation_for(lowered, vehicle_id, route_id)
        expected = _fuel_expression(m, vehicle_id, int(route["start_step"]), relation)
        big_m = fuel_big_m[vehicle_id, route_id]
        return m.route_fuel[vehicle_id, route_id] >= expected - big_m * (
            1 - m.route_use[vehicle_id, route_id]
        )

    def fuel_relation_upper(m, vehicle_id: str, route_id: str):
        route = routes[route_id]
        relation = _relation_for(lowered, vehicle_id, route_id)
        expected = _fuel_expression(m, vehicle_id, int(route["start_step"]), relation)
        big_m = fuel_big_m[vehicle_id, route_id]
        return m.route_fuel[vehicle_id, route_id] <= expected + big_m * (
            1 - m.route_use[vehicle_id, route_id]
        )

    model.fuel_relation_lower = pyo.Constraint(model.VQ, rule=fuel_relation_lower)
    model.fuel_relation_upper = pyo.Constraint(model.VQ, rule=fuel_relation_upper)

    _add_verification_constraints(model, lowered)

    objective_data = params.get("objective") or {}
    objective_terms = objective_data.get("terms") or {}
    objective_coverage = objective_data.get("coverage") or {}
    route_coefficient = float(
        objective_terms.get(
            "route_cost", -1.0 if objective_coverage.get("route_cost") else 0.0
        )
    )
    revenue_coefficient = float(
        objective_terms.get(
            "service_revenue",
            1.0 if objective_coverage.get("service_revenue") else 0.0,
        )
    )
    delay_coefficient = float(
        objective_terms.get(
            "delay_cost", -1.0 if objective_coverage.get("delay_cost") else 0.0
        )
    )
    route_profit = sum(
        route_coefficient
        * float(routes[route_id].get("cost", 0.0))
        * model.route_use[v, route_id]
        for v, route_id in model.VQ
    )
    service_profit = sum(
        (
            revenue_coefficient * float(services[service_id].get("revenue", 0.0))
            + delay_coefficient
            * float(services[service_id].get("delay_cost_per_step", 0.0))
            * (start - int(services[service_id]["window_start_step"]))
        )
        * model.service_use[v, service_id, start]
        for v, service_id, start in model.VST
    )
    sense = str(objective_data.get("sense", "maximize"))
    model.objective = pyo.Objective(
        expr=route_profit + service_profit,
        sense=pyo.minimize if sense == "minimize" else pyo.maximize,
    )

    object.__setattr__(model, "_gmcnf_lowered", lowered)
    object.__setattr__(model, "_gmcnf_transfer_specs", transfer_specs)
    object.__setattr__(model, "_gmcnf_machine_bindings", machine_bindings)
    object.__setattr__(model, "_gmcnf_fuel_big_m", fuel_big_m)
    return model


def _add_verification_constraints(model: Any, lowered: Mapping[str, Any]) -> None:
    """Lower every supported canonical goal instead of treating it as replay-only.

    Post-solve L4 replay remains an independent audit, but free-search MILP
    solutions must already satisfy the same mission contract as CPN-Z3.
    """

    import pyomo.environ as pyo

    params = lowered["params"]
    horizon = int(params["horizon_steps"])
    routes = params["routes"]
    services = params["services"]
    verification = params.get("verification") or {}
    model.verification_goals = pyo.ConstraintList()

    def require_member(value: str, collection: Any, context: str) -> None:
        if value not in collection:
            raise ValueError(f"{context} references unknown id {value!r}")

    for index, goal in enumerate(verification.get("goals") or []):
        kind = str(goal.get("kind") or goal.get("type") or "")
        step = goal.get("step", horizon)
        if type(step) is not int or not 0 <= step <= horizon:
            raise ValueError(f"verification goal {index} step must be an integer in [0, {horizon}]")
        if kind == "service_completed":
            service_id = str(goal.get("service_id") or "")
            require_member(service_id, services, f"verification goal {index}")
            terms = [
                model.service_use[vehicle_id, candidate_id, start]
                for vehicle_id, candidate_id, start in model.VST
                if candidate_id == service_id
                and start + int(services[candidate_id]["duration_steps"]) <= step
            ]
            model.verification_goals.add(
                sum(terms) >= 1 if terms else pyo.Constraint.Infeasible
            )
        elif kind == "route_used":
            route_id = str(
                goal.get("route_opportunity_id") or goal.get("route_id") or ""
            )
            require_member(route_id, routes, f"verification goal {index}")
            terms = [
                model.route_use[vehicle_id, candidate_id]
                for vehicle_id, candidate_id in model.VQ
                if candidate_id == route_id and int(routes[candidate_id]["arrival_step"]) <= step
            ]
            model.verification_goals.add(
                sum(terms) >= 1 if terms else pyo.Constraint.Infeasible
            )
        elif kind == "vehicle_at":
            vehicle_id = str(goal.get("vehicle_id") or "")
            node_id = str(goal.get("node_id") or "")
            require_member(vehicle_id, model.V, f"verification goal {index}")
            require_member(node_id, model.N, f"verification goal {index}")
            model.verification_goals.add(model.position[vehicle_id, node_id, step] == 1)
        elif kind == "node_state":
            node_id = str(goal.get("node_id") or "")
            state = str(goal.get("state") or "")
            require_member((node_id, state), model.MNS, f"verification goal {index}")
            model.verification_goals.add(model.state_active[node_id, state, step] == 1)
        elif kind in {"resource_at_least", "resource_at_most", "resource_equals"}:
            scope = str(goal.get("scope") or "")
            owner_id = str(goal.get("owner_id") or "")
            commodity = str(goal.get("commodity") or "")
            quantity = float(goal.get("quantity", 0.0))
            require_member(commodity, model.K, f"verification goal {index}")
            if scope == "node":
                require_member(owner_id, model.N, f"verification goal {index}")
                expression = model.inventory[owner_id, commodity, step]
            elif scope == "vehicle":
                require_member(owner_id, model.V, f"verification goal {index}")
                expression = model.vehicle_load[owner_id, commodity, step]
            else:
                raise ValueError(
                    f"verification goal {index} has unsupported scope {scope!r}"
                )
            if kind == "resource_at_least":
                model.verification_goals.add(expression >= quantity)
            elif kind == "resource_at_most":
                model.verification_goals.add(expression <= quantity)
            else:
                model.verification_goals.add(expression == quantity)
        else:
            raise ValueError(f"verification goal {index} has unsupported kind {kind!r}")

    # Normalization and identifier validation are owned by the interface.
    for row in params["inventory_invariants"]:
        for step in model.T:
            variables = model.inventory if row["scope"] == "node" else model.vehicle_load
            expression = variables[row["id"], row["commodity"], step]
            value = float(row["value"])
            op = row["op"]
            condition = expression == value if op == "eq" else (
                expression <= value if op == "le" else expression >= value
            )
            model.verification_goals.add(condition)


def fix_gmcnf_candidate(
    model: Any,
    actions: Iterable[Mapping[str, Any] | Any],
    *,
    exact: bool = True,
) -> None:
    """Fix route, service, refill and transfer quantities to a candidate."""

    rows = [_action_dict(action) for action in actions]
    params = model._gmcnf_lowered["params"]
    validate_candidate_rows(rows, params["routes"], params["services"], exact=exact)
    route_keys: set[tuple[str, str]] = set()
    service_keys: set[tuple[str, str, int]] = set()
    refill_values: dict[tuple[str, str, int], float] = {}
    service_values: dict[tuple[str, str, int, int], float] = {}
    legacy_service_values: dict[tuple[str, str, int, str], float] = {}

    for row in rows:
        kind = str(row.get("kind") or "")
        if kind == "route":
            route_id = row.get("route_opportunity_id") or row.get("route_id")
            if not route_id:
                raise ValueError("candidate route action requires route_opportunity_id")
            route_keys.add((str(row["vehicle_id"]), str(route_id)))
        elif kind in {"service", "holdover"}:
            key = (
                str(row["vehicle_id"]),
                str(row.get("service_id") or row.get("canonical_opportunity_id")),
                int(row["start_step"]),
            )
            service_keys.add(key)
            for commodity, value in (row.get("quantities") or {}).items():
                legacy_service_values[key + (str(commodity),)] = float(value)
        elif kind == "transfer":
            vehicle_id = str(row["vehicle_id"])
            node_id = str(row.get("node_id") or "")
            start = int(row["start_step"])
            quantities = row.get("quantities") or {}
            service_id = row.get("service_id") or (row.get("attrs") or {}).get(
                "service_id"
            )
            if service_id:
                attrs = row.get("attrs") or {}
                transfer_index = attrs.get("transfer_index")
                if transfer_index is not None:
                    service_values[
                        vehicle_id, str(service_id), start, int(transfer_index)
                    ] = sum(float(value) for value in quantities.values())
                else:
                    for commodity, value in quantities.items():
                        legacy_service_values[
                            vehicle_id, str(service_id), start, str(commodity)
                        ] = float(value)
            else:
                refill_values[node_id, vehicle_id, start] = sum(
                    float(value) for value in quantities.values()
                )

    available_routes = set(model.VQ.data())
    unknown_routes = route_keys - available_routes
    if unknown_routes:
        raise ValueError(
            f"candidate contains illegal route actions: {sorted(unknown_routes)}"
        )
    available_services = set(model.VST.data())
    unknown_services = service_keys - available_services
    if unknown_services:
        raise ValueError(
            f"candidate contains unavailable service actions: {sorted(unknown_services)}"
        )
    unknown_refills = set(refill_values) - set(model.NVT_refill.data())
    if unknown_refills:
        raise ValueError(
            f"candidate contains unavailable depot refills: {sorted(unknown_refills)}"
        )
    available_transfers = set(model.VSTX.data())
    unknown_transfers = set(service_values) - available_transfers
    if unknown_transfers:
        raise ValueError(
            f"candidate contains unavailable service transfers: {sorted(unknown_transfers)}"
        )
    for key in legacy_service_values:
        vehicle_id, service_id, start, commodity = key
        if not any(
            (v, s, t) == (vehicle_id, service_id, start)
            and str(model._gmcnf_transfer_specs[candidate]["commodity"]) == commodity
            for candidate in available_transfers
            for v, s, t, _index in (candidate,)
        ):
            raise ValueError(f"candidate contains unavailable service transfer {key}")

    for row in rows:
        if (row.get("kind") == "transfer" and not row.get("service_id")
                and not (row.get("attrs") or {}).get("service_id")
                and row.get("finish_step", row["start_step"] + 1) != row["start_step"] + 1):
            raise ValueError("candidate depot refill must have one-step duration")

    for key in model.VQ:
        if exact or key in route_keys:
            model.route_use[key].fix(1 if key in route_keys else 0)
    for key in model.VST:
        if exact or key in service_keys:
            model.service_use[key].fix(1 if key in service_keys else 0)
    for key in model.NVT_refill:
        if exact or key in refill_values:
            value = refill_values.get(key, 0.0)
            model.refill_active[key].fix(1 if value > 0 else 0)
            model.refill_amount[key].fix(value)

    specs = model._gmcnf_transfer_specs
    for key in model.VSTX:
        vehicle_id, service_id, start, _index = key
        commodity = str(specs[key]["commodity"])
        lookup = (vehicle_id, service_id, start, int(_index))
        legacy_lookup = (vehicle_id, service_id, start, commodity)
        value = service_values.get(lookup, legacy_service_values.get(legacy_lookup))
        if value is None and exact:
            if (vehicle_id, service_id, start) not in service_keys:
                value = 0.0
            else:
                # Equality bounds uniquely determine the omitted value. For
                # a decision variable even a zero must be supplied explicitly.
                lower, upper = specs[key].get("minimum"), specs[key].get("maximum")
                if lower is None or lower != upper:
                    raise ValueError(f"candidate lacks a fixed transfer amount for {key!r}")
                value = float(lower)
        if value is not None:
            model.service_amount[key].fix(value)


def solve_gmcnf_milp(
    bundle_or_lowered: Mapping[str, Any] | Any,
    *,
    candidate_actions: Iterable[Mapping[str, Any] | Any] | None = None,
    exact_candidate: bool = True,
    solver: str = "appsi_highs",
    time_limit_s: float | None = None,
    mip_gap: float | None = 0.0,
    random_seed: int = 0,
    tee: bool = False,
) -> GmcnfMilpResult:
    """Build, optionally fix, solve, and fully materialize a GMCNF MILP."""

    try:
        import pyomo.environ as pyo
    except ImportError as exc:  # pragma: no cover - optional dependency audit
        raise RuntimeError("GMCNF solving requires the SLO solver extra") from exc

    model = build_gmcnf_physical_model(bundle_or_lowered)
    if candidate_actions is not None:
        fix_gmcnf_candidate(model, candidate_actions, exact=exact_candidate)

    started = perf_counter()
    if solver.lower() == "pyscipopt":
        outcome = _solve_with_pyscipopt(
            model, time_limit_s=time_limit_s, random_seed=random_seed
        )
        status = outcome["status"]
        termination = outcome["termination_condition"]
        solver_version = outcome.get("solver_version")
        gap = outcome.get("gap")
    else:
        optimizer = pyo.SolverFactory(solver)
        if not optimizer.available(exception_flag=False):
            raise RuntimeError(f"MILP solver {solver!r} is not available")
        _configure_solver(
            optimizer,
            solver=solver,
            time_limit_s=time_limit_s,
            mip_gap=mip_gap,
            random_seed=random_seed,
        )
        results = optimizer.solve(model, tee=tee)
        status = str(getattr(results.solver, "status", "unknown"))
        termination = str(getattr(results.solver, "termination_condition", "unknown"))
        solver_version = _solver_version(results)
        if solver_version is None:
            solver_version = _installed_solver_version(solver)
        gap = _solver_gap(results)
    elapsed = perf_counter() - started

    feasible = _is_feasible_termination(termination, status)
    objective_value = float(pyo.value(model.objective)) if feasible else None
    actions = _selected_actions(model) if feasible else []
    states = _state_samples(model) if feasible else []
    breakdown = _objective_breakdown(model) if feasible else {}
    optimal = _is_optimal_termination(termination)
    fixed_candidate = candidate_actions is not None
    if optimal and gap is None and not fixed_candidate:
        gap = 0.0
    if fixed_candidate and feasible:
        # The solver proved optimality only for the fully/partially fixed
        # subproblem.  That is feasibility evidence for the original GMCNF,
        # never a global optimization certificate.
        claim = "feasible"
        published_status = "feasible"
        gap = None
    else:
        claim = (
            "optimal"
            if optimal
            else ("feasible" if feasible else _failure_claim(termination))
        )
        published_status = (
            "optimal" if optimal else ("feasible" if feasible else termination.lower())
        )

    return GmcnfMilpResult(
        status=published_status,
        termination_condition=termination,
        solver=solver,
        solver_version=solver_version,
        objective_value=objective_value,
        gap=gap,
        wall_time_s=elapsed,
        random_seed=random_seed,
        optimality_claim=claim,
        actions=actions,
        states=states,
        objective_breakdown=breakdown,
        diagnostics={
            "package_version": __version__,
            "canonical_interface_version": model._gmcnf_lowered["canonical_interface_version"],
            "problem_hash": model._gmcnf_lowered["problem_hash"],
            "route_table_hash": model._gmcnf_lowered["route_table_hash"],
            "candidate_mode": (
                "fixed_candidate" if candidate_actions is not None else "free_search"
            ),
            "exact_candidate": bool(candidate_actions is not None and exact_candidate),
            "fixed_subproblem_solver_status": termination if fixed_candidate else None,
            "global_optimality_suppressed": bool(fixed_candidate and optimal),
            "action_count": len(actions),
            "state_sample_count": len(states),
        },
    )


def _ensure_lowered(value: Mapping[str, Any] | Any) -> dict[str, Any]:
    if isinstance(value, Mapping) and value.get("schema_version") == LOWERING_SCHEMA:
        return deepcopy(dict(value))
    return lower_to_current_slo(value)


def _service_transfer_specs(
    lowered: Mapping[str, Any],
) -> dict[tuple[str, str, int, int], dict[str, Any]]:
    params = lowered["params"]
    services = params["services"]
    answer: dict[tuple[str, str, int, int], dict[str, Any]] = {}
    for vehicle_id, service_id, start in lowered["sets"]["VST"]:
        effect = services[service_id].get("effect") or {}
        for index, spec in enumerate(effect.get("variable_transfers") or []):
            row = dict(spec)
            direction = str(row.get("direction") or "")
            if direction not in {"vehicle_to_node", "node_to_vehicle"}:
                raise ValueError(
                    f"service {service_id} uses unsupported transfer direction {direction!r}"
                )
            quantity = row.get("quantity")
            if quantity is not None:
                row["minimum"] = float(quantity)
                row["maximum"] = float(quantity)
            answer[vehicle_id, service_id, start, index] = row
    return answer


def _reservation_terms(model, lowered, transfer_specs):
    """Gross inputs at every boundary of an active service [start, finish).

    Route effects are posted at the first boundary after departure. Route
    propellant fuel and fixed deltas are already combined by load_balance;
    vehicle exclusivity prevents that route from sharing its vehicle inputs.
    """
    params = lowered["params"]
    services = params["services"]
    node_inputs = defaultdict(list)
    vehicle_inputs = defaultdict(list)

    def reserve(groups, owner, commodity, start, finish, amount):
        for step in range(start, finish):
            groups[owner, commodity, step].append(amount)

    for key, spec in transfer_specs.items():
        vehicle, service_id, start, _index = key
        service = services[service_id]
        finish = start + int(service["duration_steps"])
        groups, owner = (
            (node_inputs, service["node_id"])
            if spec["direction"] == "node_to_vehicle" else (vehicle_inputs, vehicle)
        )
        reserve(groups, owner, spec["commodity"], start, finish, model.service_amount[key])

    for vehicle, service_id, start in model.VST:
        service = services[service_id]
        finish = start + int(service["duration_steps"])
        selected = model.service_use[vehicle, service_id, start]
        effect = _effect(service)
        for groups, owner, field in (
            (node_inputs, service["node_id"], "fixed_node_delta"),
            (vehicle_inputs, vehicle, "fixed_vehicle_delta"),
        ):
            for commodity, quantity in (effect.get(field) or {}).items():
                if quantity < 0:
                    reserve(groups, owner, commodity, start, finish, -float(quantity) * selected)

    for vehicle, route_id in model.VQ:
        route = params["routes"][route_id]
        start = int(route["start_step"])
        selected = model.route_use[vehicle, route_id]
        effect = _effect(route)
        for groups, owner, field in (
            (node_inputs, route["src"], "fixed_node_delta"),
            (vehicle_inputs, vehicle, "fixed_vehicle_delta"),
        ):
            for commodity, quantity in (effect.get(field) or {}).items():
                if quantity < 0:
                    reserve(groups, owner, commodity, start, start + 1, -float(quantity) * selected)

    for node, vehicle, step in model.NVT_refill:
        commodity = params["propellant_commodity"][vehicle]
        reserve(node_inputs, node, commodity, step, step + 1, model.refill_amount[node, vehicle, step])
    return dict(sorted(node_inputs.items())), dict(sorted(vehicle_inputs.items()))


def _resource_upper_bounds(lowered: Mapping[str, Any]) -> dict[str, float]:
    params = lowered["params"]
    answer: dict[str, float] = {}
    service_count = Counter(s for _, s, _ in lowered["sets"]["VST"])
    route_count = Counter(q for _, q in lowered["sets"]["VQ"])
    for commodity in lowered["sets"]["K"]:
        total = sum(
            value for (_, key), value in params["initial_inventory"].items()
            if key == commodity
        ) + sum(
            value for (_, key), value in params["initial_load"].items()
            if key == commodity
        )
        # Overestimate production using the actual finite candidate counts.
        # In particular, a repeatable service may produce stock more than once.
        for rows, counts in ((params["services"], service_count), (params["routes"], route_count)):
            for action_id, row in rows.items():
                count = counts[action_id]
                if "repeatable" in row and not row["repeatable"]:
                    count = min(count, 1)
                effect = _effect(row)
                total += count * sum(
                    max(0.0, float((effect.get(field) or {}).get(commodity, 0.0)))
                    for field in ("fixed_node_delta", "fixed_vehicle_delta")
                )
        answer[commodity] = max(1.0, total)
    return answer


def _relation_for(
    lowered: Mapping[str, Any], vehicle_id: str, route_id: str
) -> dict[str, Any]:
    params = lowered["params"]
    type_id = params["vehicle_type_of"][vehicle_id]
    relation = params["fuel_relations"].get((route_id, type_id))
    if relation is not None:
        return relation
    propulsion = params["vehicle_types"][type_id].get("propulsion") or {}
    if str(propulsion.get("fuel_model", "none")) in {"none", ""}:
        return {"constant_kg": 0.0, "load_coefficients": {}}
    raise ValueError(f"missing common IR fuel relation for {route_id}/{type_id}")


def _fuel_expression(
    model: Any, vehicle_id: str, step: int, relation: Mapping[str, Any]
):
    expression = float(relation.get("constant_kg", 0.0))
    for commodity, coefficient in (relation.get("load_coefficients") or {}).items():
        expression += (
            float(coefficient) * model.vehicle_load[vehicle_id, commodity, step]
        )
    return expression


def _fuel_expression_upper(
    relation: Mapping[str, Any],
    vehicle_id: str,
    params: Mapping[str, Any],
    resource_upper: Mapping[str, float],
) -> float:
    value = max(0.0, float(relation.get("constant_kg", 0.0)))
    for commodity, coefficient in (relation.get("load_coefficients") or {}).items():
        if float(coefficient) <= 0:
            continue
        capacity = params["load_capacity"].get((vehicle_id, commodity))
        value += float(coefficient) * float(
            capacity if capacity is not None else resource_upper[commodity]
        )
    return max(value, 1e-9)


def _effect(row: Mapping[str, Any]) -> Mapping[str, Any]:
    value = row.get("effect") or {}
    return value if isinstance(value, Mapping) else {}


def _route_fixed_vehicle_delta(route: Mapping[str, Any], commodity: str) -> float:
    return float((_effect(route).get("fixed_vehicle_delta") or {}).get(commodity, 0.0))


def _route_fixed_node_delta(route: Mapping[str, Any], commodity: str) -> float:
    return float((_effect(route).get("fixed_node_delta") or {}).get(commodity, 0.0))


def _service_fixed_vehicle_delta(service: Mapping[str, Any], commodity: str) -> float:
    return float(
        (_effect(service).get("fixed_vehicle_delta") or {}).get(commodity, 0.0)
    )


def _service_fixed_node_delta(service: Mapping[str, Any], commodity: str) -> float:
    return float((_effect(service).get("fixed_node_delta") or {}).get(commodity, 0.0))


def _configure_solver(
    optimizer: Any,
    *,
    solver: str,
    time_limit_s: float | None,
    mip_gap: float | None,
    random_seed: int,
) -> None:
    name = solver.lower()
    if name in {"appsi_highs", "highs"}:
        if time_limit_s is not None:
            optimizer.options["time_limit"] = float(time_limit_s)
        if mip_gap is not None:
            optimizer.options["mip_rel_gap"] = float(mip_gap)
        optimizer.options["random_seed"] = int(random_seed)
    elif name == "gurobi":
        if time_limit_s is not None:
            optimizer.options["TimeLimit"] = float(time_limit_s)
        if mip_gap is not None:
            optimizer.options["MIPGap"] = float(mip_gap)
        optimizer.options["Seed"] = int(random_seed)
    elif name == "scip":
        if time_limit_s is not None:
            optimizer.options["limits/time"] = float(time_limit_s)
        if mip_gap is not None:
            optimizer.options["limits/gap"] = float(mip_gap)
        optimizer.options["randomization/randomseedshift"] = int(random_seed)


def _solve_with_pyscipopt(
    model: Any, *, time_limit_s: float | None, random_seed: int,
    feasibility_tolerance: float | None = None
) -> dict[str, Any]:
    try:
        import pyscipopt
    except ImportError as exc:  # pragma: no cover - optional dependency audit
        raise RuntimeError("solver='pyscipopt' requires pyscipopt") from exc

    from pyomo.core.expr import value
    from pyomo.opt import ProblemFormat

    with tempfile.TemporaryDirectory(prefix="slopt-gmcnf-") as directory:
        path = Path(directory) / "model.lp"
        _filename, symbol_map_id = model.write(
            str(path),
            format=ProblemFormat.cpxlp,
            io_options={"symbolic_solver_labels": True},
        )
        symbol_map = model.solutions.symbol_map[symbol_map_id]
        scip = pyscipopt.Model("gmcnf")
        scip.hideOutput()
        scip.readProblem(str(path))
        if time_limit_s is not None:
            scip.setRealParam("limits/time", float(time_limit_s))
        scip.setIntParam("randomization/randomseedshift", int(random_seed))
        if feasibility_tolerance is not None:
            scip.setRealParam("numerics/feastol", float(feasibility_tolerance))
        scip.optimize()
        status = str(scip.getStatus())
        solution = scip.getBestSol()
        if solution is not None:
            by_name = {variable.name: variable for variable in scip.getVars()}
            for symbol, component in symbol_map.bySymbol.items():
                variable = by_name.get(symbol)
                if variable is not None and hasattr(component, "set_value"):
                    component.set_value(float(scip.getSolVal(solution, variable)))
        try:
            gap = float(scip.getGap())
        except Exception:  # pragma: no cover - SCIP state dependent
            gap = None
        # Force evaluation now to detect incomplete value import.
        if solution is not None:
            value(model.objective)
        return {
            "status": status,
            "termination_condition": status,
            "solver_version": (
                f"PySCIPOpt {pyscipopt.__version__} / SCIP {scip.version()}"
            ),
            "gap": gap,
        }


def _selected_actions(model: Any) -> list[dict[str, Any]]:
    import pyomo.environ as pyo

    lowered = model._gmcnf_lowered
    params = lowered["params"]
    routes = params["routes"]
    services = params["services"]
    actions: list[dict[str, Any]] = []
    for vehicle_id, route_id in model.VQ:
        if pyo.value(model.route_use[vehicle_id, route_id]) < 0.5:
            continue
        route = routes[route_id]
        relation = _relation_for(lowered, vehicle_id, route_id)
        propellant = params["propellant_commodity"][vehicle_id]
        fuel = float(pyo.value(model.route_fuel[vehicle_id, route_id]))
        route_vehicle_delta = {
            str(commodity): _route_fixed_vehicle_delta(route, str(commodity))
            for commodity in model.K
            if _route_fixed_vehicle_delta(route, str(commodity)) != 0
        }
        if propellant:
            route_vehicle_delta[str(propellant)] = (
                route_vehicle_delta.get(str(propellant), 0.0) - fuel
            )
        route_node_delta = {
            str(commodity): _route_fixed_node_delta(route, str(commodity))
            for commodity in model.K
            if _route_fixed_node_delta(route, str(commodity)) != 0
        }
        quantities: dict[str, float] = {}
        for fixed_mapping in (
            _effect(route).get("fixed_node_delta") or {},
            _effect(route).get("fixed_vehicle_delta") or {},
        ):
            for commodity, value in fixed_mapping.items():
                if float(value) != 0:
                    quantities[str(commodity)] = quantities.get(
                        str(commodity), 0.0
                    ) + abs(float(value))
        if propellant and fuel > 0:
            quantities[str(propellant)] = quantities.get(str(propellant), 0.0) + fuel
        total_propellant_consumed = (
            quantities.get(str(propellant), 0.0)
            if propellant
            else quantities.get("vehicle_bipropellant_kg", 0.0)
        )
        actions.append(
            {
                "id": f"milp:route:{vehicle_id}:{route_id}:t{int(route['start_step'])}",
                "kind": "route",
                "start_step": int(route["start_step"]),
                "finish_step": int(route["arrival_step"]),
                "vehicle_id": vehicle_id,
                "src": str(route["src"]),
                "dst": str(route["dst"]),
                "route_id": route_id,
                "route_opportunity_id": route_id,
                "route_template_id": route.get("route_template_id"),
                "departure_step": int(route["start_step"]),
                "arrival_step": int(route["arrival_step"]),
                "vehicle_class": params["vehicle_types"][
                    params["vehicle_type_of"][vehicle_id]
                ].get("vehicle_class"),
                "physics_record_id": relation.get("physics_record_id"),
                "canonical_opportunity_id": route_id,
                "quantities": quantities,
                "attrs": {
                    "option_id": route.get("option_id"),
                    "route_template_id": route.get("route_template_id"),
                    "physics_record_id": relation.get("physics_record_id"),
                    "propellant_commodity": propellant,
                    "propellant_consumed_kg": total_propellant_consumed,
                    "ir_route_fuel_kg": fuel,
                    "resource_deltas": {
                        "phase": "start",
                        "node_inventory": {str(route["src"]): route_node_delta},
                        "vehicle_load": {vehicle_id: route_vehicle_delta},
                    },
                },
            }
        )
    for vehicle_id, service_id, start in model.VST:
        if pyo.value(model.service_use[vehicle_id, service_id, start]) < 0.5:
            continue
        service = services[service_id]
        machine_binding = model._gmcnf_machine_bindings.get(service_id)
        node_delta: dict[str, float] = {}
        vehicle_delta: dict[str, float] = {}
        for commodity in model.K:
            fixed_vehicle = _service_fixed_vehicle_delta(service, commodity)
            fixed_node = _service_fixed_node_delta(service, commodity)
            if fixed_vehicle != 0:
                vehicle_delta[str(commodity)] = fixed_vehicle
            if fixed_node != 0:
                node_delta[str(commodity)] = fixed_node
        actions.append(
            {
                "id": f"milp:service:{vehicle_id}:{service_id}:t{start}",
                "kind": "service",
                "start_step": int(start),
                "finish_step": int(start + int(service["duration_steps"])),
                "vehicle_id": vehicle_id,
                "node_id": str(service["node_id"]),
                "service_id": service_id,
                "canonical_opportunity_id": service_id,
                "quantities": {},
                "attrs": {
                    "service_kind": service.get("service_kind"),
                    "machine_transition_id": (
                        machine_binding.get("transition_id")
                        if machine_binding
                        else None
                    ),
                    "machine_from_state": (
                        machine_binding.get("from_state") if machine_binding else None
                    ),
                    "machine_to_state": (
                        machine_binding.get("to_state") if machine_binding else None
                    ),
                    "from_state": (
                        machine_binding.get("from_state") if machine_binding else None
                    ),
                    "to_state": (
                        machine_binding.get("to_state") if machine_binding else None
                    ),
                    "resource_deltas": {
                        "phase": "finish",
                        "node_inventory": {str(service["node_id"]): node_delta},
                        "vehicle_load": {vehicle_id: vehicle_delta},
                    },
                },
            }
        )
        for key in model.VSTX:
            if key[:3] != (vehicle_id, service_id, start):
                continue
            _v, _s, _t, transfer_index = key
            spec = model._gmcnf_transfer_specs[key]
            commodity = str(spec["commodity"])
            amount = float(pyo.value(model.service_amount[key]))
            # Keep explicit zero rows so a full trace can be fixed and replayed.
            direction = str(spec["direction"])
            transfer_node_delta = amount if direction == "vehicle_to_node" else -amount
            transfer_vehicle_delta = -transfer_node_delta
            actions.append(
                {
                    "id": (
                        f"milp:transfer:{vehicle_id}:{service_id}:"
                        f"x{transfer_index}:t{start}"
                    ),
                    "kind": "transfer",
                    "start_step": int(start),
                    "finish_step": int(start + int(service["duration_steps"])),
                    "vehicle_id": vehicle_id,
                    "node_id": str(service["node_id"]),
                    "service_id": service_id,
                    "canonical_opportunity_id": (
                        f"service-transfer:{service_id}:{transfer_index}:t{start}"
                    ),
                    "quantities": {commodity: amount},
                    "attrs": {
                        "transfer_index": int(transfer_index),
                        "direction": direction,
                        "transfer_timing": "finish",
                        "resource_deltas": {
                            "phase": "finish",
                            "node_inventory": {
                                str(service["node_id"]): {
                                    commodity: transfer_node_delta
                                }
                            },
                            "vehicle_load": {
                                vehicle_id: {commodity: transfer_vehicle_delta}
                            },
                        },
                    },
                }
            )
    for node_id, vehicle_id, step in model.NVT_refill:
        amount = float(pyo.value(model.refill_amount[node_id, vehicle_id, step]))
        if amount <= 1e-9:
            continue
        commodity = params["propellant_commodity"][vehicle_id]
        actions.append(
            {
                "id": f"milp:transfer:{node_id}:{vehicle_id}:t{step}",
                "kind": "transfer",
                "start_step": int(step),
                "finish_step": int(step + 1),
                "vehicle_id": vehicle_id,
                "node_id": node_id,
                "canonical_opportunity_id": f"refill:{node_id}:{vehicle_id}:t{step}",
                "quantities": {str(commodity): amount},
                "attrs": {
                    "direction": "node_to_vehicle",
                    "transfer_timing": "finish",
                    "resource_deltas": {
                        "phase": "finish",
                        "node_inventory": {node_id: {str(commodity): -amount}},
                        "vehicle_load": {vehicle_id: {str(commodity): amount}},
                    },
                },
            }
        )
    return sorted(actions, key=lambda row: (row["start_step"], row["kind"], row["id"]))


def _state_samples(model: Any) -> list[dict[str, Any]]:
    import pyomo.environ as pyo

    lowered = model._gmcnf_lowered
    params = lowered["params"]
    routes = params["routes"]
    samples: list[dict[str, Any]] = []
    for step in model.T:
        position: dict[str, str] = {}
        transit: dict[str, dict[str, Any]] = {}
        for vehicle_id in model.V:
            nodes = [
                node_id
                for node_id in model.N
                if pyo.value(model.position[vehicle_id, node_id, step]) > 0.5
            ]
            if nodes:
                position[vehicle_id] = nodes[0]
            else:
                active = [
                    route_id
                    for v, route_id in model.VQ
                    if v == vehicle_id
                    and pyo.value(model.route_use[v, route_id]) > 0.5
                    and int(routes[route_id]["start_step"])
                    < step
                    < int(routes[route_id]["arrival_step"])
                ]
                if active:
                    route_id = active[0]
                    route = routes[route_id]
                    transit[vehicle_id] = {
                        "route_id": route_id,
                        "src": route["src"],
                        "dst": route["dst"],
                        "start_step": int(route["start_step"]),
                        "arrival_step": int(route["arrival_step"]),
                    }
        vehicle_load = {
            vehicle_id: {
                commodity: float(
                    pyo.value(model.vehicle_load[vehicle_id, commodity, step])
                )
                for commodity in model.K
            }
            for vehicle_id in model.V
        }
        wet_mass = {
            vehicle_id: float(params["dry_mass"][vehicle_id])
            + sum(
                float(params["mass_factor"][commodity])
                * vehicle_load[vehicle_id][commodity]
                for commodity in model.K
            )
            for vehicle_id in model.V
        }
        samples.append(
            {
                "step": int(step),
                "node_inventory": {
                    node_id: {
                        commodity: float(
                            pyo.value(model.inventory[node_id, commodity, step])
                        )
                        for commodity in model.K
                    }
                    for node_id in model.N
                },
                "vehicle_load": vehicle_load,
                "vehicle_position": position,
                "vehicle_transit": transit,
                "node_state": {
                    node_id: state
                    for node_id, state in model.MNS
                    if pyo.value(model.state_active[node_id, state, step]) > 0.5
                },
                "vehicle_wet_mass_kg": wet_mass,
                "attrs": {
                    "state_encoding": "full",
                    "wet_mass_derivation": {
                        "formula_id": "dry_plus_mass_equivalent_load.v1",
                        "input_hash": lowered["ir_hash"],
                        "computed_by": f"space-logistics-optimization {__version__}",
                    },
                },
            }
        )
    return samples


def _machine_bindings(
    lowered: Mapping[str, Any],
) -> tuple[
    dict[str, dict[str, str]],
    list[tuple[str, str]],
    dict[str, str],
]:
    params = lowered["params"]
    services = params["services"]
    bindings: dict[str, dict[str, str]] = {}
    states: list[tuple[str, str]] = []
    initial: dict[str, str] = {}
    for machine in params.get("machines") or []:
        node_id = str(machine["node_id"])
        initial[node_id] = str(machine["initial_state"])
        states.extend((node_id, str(state)) for state in machine.get("states") or [])
        for transition in machine.get("transitions") or []:
            if bool(transition.get("autonomous", False)):
                raise ValueError(
                    f"autonomous machine transition {transition['id']} is not supported by the SLO adapter"
                )
            if transition.get("effect"):
                raise ValueError(
                    f"machine transition {transition['id']} has a direct physical effect; "
                    "move it to the bound canonical service"
                )
            attrs = transition.get("attrs") or {}
            service_id = attrs.get("service_id")
            if service_id is None:
                raise ValueError(
                    f"machine transition {transition['id']} lacks a canonical service binding"
                )
            service_id = str(service_id)
            if service_id not in services:
                raise ValueError(
                    f"machine transition {transition['id']} references unknown service {service_id}"
                )
            if str(services[service_id]["node_id"]) != node_id:
                raise ValueError(
                    f"machine transition {transition['id']} and service {service_id} have different nodes"
                )
            if service_id in bindings:
                raise ValueError(
                    f"service {service_id} binds multiple machine transitions"
                )
            bindings[service_id] = {
                "node_id": node_id,
                "transition_id": str(transition["id"]),
                "from_state": str(transition["from_state"]),
                "to_state": str(transition["to_state"]),
            }
    return bindings, states, initial


def _objective_breakdown(model: Any) -> dict[str, float]:
    import pyomo.environ as pyo

    params = model._gmcnf_lowered["params"]
    route_cost = sum(
        float(params["routes"][q].get("cost", 0.0))
        * float(pyo.value(model.route_use[v, q]))
        for v, q in model.VQ
    )
    service_revenue = sum(
        float(params["services"][s].get("revenue", 0.0))
        * float(pyo.value(model.service_use[v, s, start]))
        for v, s, start in model.VST
    )
    delay_cost = sum(
        float(params["services"][s].get("delay_cost_per_step", 0.0))
        * (int(start) - int(params["services"][s]["window_start_step"]))
        * float(pyo.value(model.service_use[v, s, start]))
        for v, s, start in model.VST
    )
    return {
        "route_cost": route_cost,
        "service_revenue": service_revenue,
        "delay_cost": delay_cost,
        "objective": float(pyo.value(model.objective)),
    }


def _action_dict(value: Mapping[str, Any] | Any) -> dict[str, Any]:
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json", exclude_none=False)
    if isinstance(value, Mapping):
        return dict(value)
    raise TypeError(f"candidate action must be a mapping, got {type(value).__name__}")


def _is_optimal_termination(value: str) -> bool:
    normalized = value.lower().replace(" ", "")
    return normalized in {"optimal", "globallyoptimal"}


def _is_feasible_termination(termination: str, status: str) -> bool:
    normalized = termination.lower().replace(" ", "")
    # Do not infer a feasible incumbent from a substring in a compound status.
    return normalized in {"optimal", "globallyoptimal", "locallyoptimal", "feasible"}


def _failure_claim(termination: str) -> str:
    return "infeasible" if termination.lower().strip() == "infeasible" else "unknown"


def _solver_version(results: Any) -> str | None:
    value = getattr(results.solver, "version", None)
    if value is None:
        return None
    if isinstance(value, tuple):
        return ".".join(str(item) for item in value)
    return str(value)


def _installed_solver_version(solver: str) -> str | None:
    name = solver.lower()
    if name in {"appsi_highs", "highs"}:
        try:
            import highspy

            return str(highspy.Highs().version())
        except (ImportError, AttributeError):
            return None
    if name == "gurobi":
        try:
            import gurobipy

            return ".".join(str(item) for item in gurobipy.gurobi.version())
        except (ImportError, AttributeError):
            return None
    return None


def _solver_gap(results: Any) -> float | None:
    for name in ("gap", "mip_gap"):
        value = getattr(results.solver, name, None)
        if value is not None:
            try:
                return float(value)
            except (TypeError, ValueError):
                pass
    return None


__all__ = [
    "GmcnfMilpResult",
    "build_gmcnf_physical_model",
    "fix_gmcnf_candidate",
    "solve_gmcnf_milp",
]
