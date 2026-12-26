from __future__ import annotations

from space_logistics_optimization.reproducibility import (
    sha256_json_payload,
    sha256_json_payload_without_fields,
)


def test_json_payload_hash_supports_tuple_keys_and_unordered_sets() -> None:
    first = {("route", 1): {"B", "A"}, "value": [1, 2]}
    second = {"value": [1, 2], ("route", 1): {"A", "B"}}

    assert sha256_json_payload(first) == sha256_json_payload(second)
    assert len(sha256_json_payload(first)) == 64


def test_json_payload_hash_can_exclude_nonsemantic_provenance_path() -> None:
    first = {"meta": {"route_model": {"path": "/checkout/a/routes.csv", "rows": 4}}}
    second = {"meta": {"route_model": {"path": "/tmp/b/routes.csv", "rows": 4}}}

    assert sha256_json_payload_without_fields(
        first, ("meta", "route_model", "path")
    ) == sha256_json_payload_without_fields(
        second, ("meta", "route_model", "path")
    )
