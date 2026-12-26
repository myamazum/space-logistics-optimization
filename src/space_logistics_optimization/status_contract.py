"""Structured V7 verification and release status contract."""

from __future__ import annotations

from typing import Any


V7_STATUS_SCHEMA = "sarton_ch4.v7_status_contract.v1"
V7_LEGACY_STATUS = "PASS_WITH_LIMITATIONS"


def build_v7_status_contract(verification_status: str = "PASS") -> dict[str, str]:
    """Return the V7 status dimensions without conflating scope with failure."""

    passed = verification_status == "PASS"
    return {
        "schema_version": V7_STATUS_SCHEMA,
        "verification_status": verification_status,
        "release_status": "PASS" if passed else "BLOCKED",
        "scope_status": "DECLARED_SCOPE",
        "solution_space_status": "LOWER_BOUND_ONLY",
        "auxiliary_analysis_status": "UNKNOWN_TIMEOUT",
        "legacy_status": V7_LEGACY_STATUS if passed else verification_status,
    }


def validate_v7_status_contract(value: Any) -> list[str]:
    """Return validation errors for the canonical successful V7 contract."""

    if not isinstance(value, dict):
        return ["status_contract must be an object"]
    expected = build_v7_status_contract()
    return [
        f"status_contract.{key} must be {expected_value}"
        for key, expected_value in expected.items()
        if value.get(key) != expected_value
    ]
