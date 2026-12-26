"""Add Rev4.4 explicit procedure events to a Sarton Ch.4 candidate."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


SERVICE_PROCEDURE = "customer_service"
REFILL_PROCEDURE = "depot_refill"


def _route_id(item: dict[str, Any]) -> str:
    return str(item.get("route_id") or item.get("route") or "")


def _service_id(item: dict[str, Any]) -> str:
    return str(item.get("service_id") or item.get("service") or "")


def _vehicle_id(item: dict[str, Any]) -> str:
    return str(item.get("vehicle_id") or item.get("vehicle") or "")


def procedure_events_for_candidate(
    candidate: dict[str, Any],
    *,
    refill_duration_steps: int = 0,
) -> list[dict[str, Any]]:
    """Derive deterministic procedure state transitions from a fixed MILP candidate."""

    events: list[dict[str, Any]] = []
    for refill in candidate.get("refill_events") or []:
        vehicle = _vehicle_id(refill)
        load_step = int(refill.get("load_step", refill.get("step", 0)))
        complete_step = load_step + int(refill_duration_steps)
        event_base = {
            "vehicle_id": vehicle,
            "node_id": str(refill.get("node_id", "DEPOT_170W")),
            "route_id": _route_id(refill),
            "refill_event_id": str(refill.get("event_id", f"refill_{vehicle}_{load_step}")),
            "procedure": REFILL_PROCEDURE,
            "duration_steps": int(refill_duration_steps),
        }
        transitions = [
            ("at_depot", "refill_ready", load_step),
            ("refill_ready", "refill_active", load_step),
            ("refill_active", "refill_complete", complete_step),
            ("refill_complete", "depart_allowed", complete_step),
        ]
        for index, (state_from, state_to, step) in enumerate(transitions):
            events.append(
                {
                    **event_base,
                    "event_id": f"{event_base['refill_event_id']}_{index:02d}_{state_to}",
                    "state_from": state_from,
                    "state_to": state_to,
                    "step": step,
                }
            )

    for service in candidate.get("selected_services") or candidate.get("service_starts") or []:
        vehicle = _vehicle_id(service)
        service_id = _service_id(service)
        start_step = int(service["start_step"])
        duration = int(service.get("duration_steps", 1))
        service_end_step = int(service.get("finish_step", start_step + duration - 1)) + 1
        event_base = {
            "vehicle_id": vehicle,
            "node_id": str(service.get("node_id", "")),
            "service_id": service_id,
            "procedure": SERVICE_PROCEDURE,
            "duration_steps": duration,
        }
        transitions = [
            ("arrived_at_customer", "rendezvous_ready", start_step),
            ("rendezvous_ready", "docked_or_captured", start_step),
            ("docked_or_captured", "service_active", start_step),
            ("service_active", "service_complete", service_end_step),
            ("service_complete", "undocked", service_end_step),
            ("undocked", "depart_allowed", service_end_step),
        ]
        for index, (state_from, state_to, step) in enumerate(transitions):
            events.append(
                {
                    **event_base,
                    "event_id": f"{service_id}_{vehicle}_{index:02d}_{state_to}",
                    "state_from": state_from,
                    "state_to": state_to,
                    "step": step,
                }
            )

    return sorted(
        events,
        key=lambda item: (
            str(item["vehicle_id"]),
            int(item["step"]),
            str(item["procedure"]),
            str(item.get("service_id") or item.get("refill_event_id") or ""),
            str(item["event_id"]),
        ),
    )


def augment_candidate(
    candidate: dict[str, Any],
    *,
    refill_duration_steps: int = 0,
) -> dict[str, Any]:
    augmented = dict(candidate)
    if not augmented.get("objective_mode"):
        constraints = augmented.get("commodity_constraints") or {}
        augmented["objective_mode"] = (
            "rev43_payload_no_procurement"
            if constraints.get("status") == "constraint_enabled"
            else "rev4_route_service_only"
        )
    augmented["procedure_semantics"] = {
        "schema_version": "sarton_ch4_procedure_semantics.v1",
        "scope": "fixed-candidate postprocessed procedure events",
        "depot_refill_duration_steps": int(refill_duration_steps),
        "service_procedure": SERVICE_PROCEDURE,
        "depot_refill_procedure": REFILL_PROCEDURE,
        "claim_boundary": "Rev4.4 smoke model; MILP variables are not extended with procedure state.",
    }
    augmented["procedure_events"] = procedure_events_for_candidate(
        candidate,
        refill_duration_steps=refill_duration_steps,
    )
    return augmented


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--refill-duration-steps", type=int, default=0)
    args = parser.parse_args(argv)

    candidate = json.loads(args.candidate.read_text(encoding="utf-8"))
    augmented = augment_candidate(candidate, refill_duration_steps=args.refill_duration_steps)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(augmented, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "output": str(args.output),
                "procedure_event_count": len(augmented["procedure_events"]),
                "refill_duration_steps": args.refill_duration_steps,
            },
            indent=2,
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
