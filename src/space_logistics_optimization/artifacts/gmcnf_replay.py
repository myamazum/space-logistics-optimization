"""Canonical L0--L4 replay entry point for SLO-produced traces."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

try:
    from gmcnf_interface import (
        ExecutionTrace,
        GmcnfIR,
        GmcnfProblem,
        ReplayReport,
        RouteTable,
    )
    from gmcnf_interface.replay import validate_replay
except ImportError as exc:  # pragma: no cover - clean-install audit
    raise ImportError(
        "GMCNF replay requires the canonical gmcnf-interface 0.2.2 wheel"
    ) from exc

from space_logistics_optimization.adapters.gmcnf_v1 import lower_to_current_slo


def replay_execution_trace(
    trace: ExecutionTrace | Mapping[str, Any],
    *,
    bundle: Mapping[str, Any] | Any,
    expected_actions: Iterable[Mapping[str, Any] | Any] | None = None,
    comparison_mode: str | None = None,
    tolerance: float = 1e-8,
    signing_key: bytes | None = None,
) -> ReplayReport:
    """Validate publication evidence with the shared canonical validator.

    SLO does not implement a second replay authority.  This adapter only
    reconstructs the typed canonical inputs retained in the compile bundle and
    delegates identity, action, timing, resource, mission, report hashing, and
    optional HMAC signing to ``gmcnf_interface.replay.validate_replay``.
    """

    model = trace if isinstance(trace, ExecutionTrace) else ExecutionTrace.model_validate(trace)
    lowered = lower_to_current_slo(bundle)
    source = lowered["source"]
    problem_payload = _problem_payload(source)
    route_payload = source.get("route_table")
    ir_payload = source.get("ir")
    if not isinstance(route_payload, Mapping) or not isinstance(ir_payload, Mapping):
        raise ValueError(
            "canonical replay requires lossless problem, route_table, and ir payloads"
        )

    if expected_actions is not None:
        expected = sorted(_action_key(_dump(row)) for row in expected_actions)
        actual = sorted(
            _action_key(row)
            for row in model.model_dump(mode="python", exclude_none=False)["actions"]
        )
        if expected != actual:
            raise ValueError(
                f"fixed candidate differs from exported trace: expected={expected!r}, actual={actual!r}"
            )

    mode = comparison_mode
    if mode is None:
        mode = str(model.verification.get("candidate_mode") or "fixed_candidate")
        if mode not in {"fixed_candidate", "free_search"}:
            mode = "fixed_candidate"
    if mode not in {"fixed_candidate", "free_search"}:
        raise ValueError(f"unsupported comparison_mode: {mode}")

    return validate_replay(
        GmcnfProblem.model_validate(problem_payload),
        RouteTable.model_validate(route_payload),
        GmcnfIR.model_validate(ir_payload),
        [model],
        comparison_mode=mode,  # type: ignore[arg-type]
        tolerance=tolerance,
        report_id=f"slo-replay:{model.trace_id}",
        signing_key=signing_key,
    )


def _problem_payload(source: Mapping[str, Any]) -> Mapping[str, Any]:
    problem = source.get("problem")
    if isinstance(problem, Mapping):
        return problem
    fields = (
        "schema_version",
        "interface_revision",
        "metadata",
        "units",
        "time",
        "commodities",
        "nodes",
        "vehicle_types",
        "vehicles",
        "route_templates",
        "services",
        "machines",
        "objective",
        "verification",
        "viewer",
        "provenance",
        "attrs",
    )
    payload = {key: source[key] for key in fields if key in source}
    if "metadata" not in payload or "route_templates" not in payload:
        raise ValueError("compile bundle does not retain the canonical semantic problem")
    return payload


def _action_key(row: Mapping[str, Any]) -> tuple[Any, ...]:
    kind = str(row.get("kind") or "")
    if kind == "route":
        identity = row.get("route_opportunity_id") or row.get("route_id")
    elif kind == "service":
        identity = row.get("service_id")
    else:
        identity = (
            row.get("service_id"),
            row.get("node_id"),
            (row.get("attrs") or {}).get("transfer_index"),
        )
    return (
        kind,
        row.get("vehicle_id"),
        identity,
        int(row.get("start_step", 0)),
        int(row.get("finish_step", 0)),
        tuple(
            sorted(
                (str(key), round(float(value), 10))
                for key, value in (row.get("quantities") or {}).items()
            )
        ),
    )


def _dump(value: Mapping[str, Any] | Any) -> dict[str, Any]:
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="python", exclude_none=False)
    if isinstance(value, Mapping):
        return dict(value)
    raise TypeError(f"expected action mapping, got {type(value).__name__}")


__all__ = ["replay_execution_trace"]
