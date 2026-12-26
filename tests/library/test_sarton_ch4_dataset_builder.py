from __future__ import annotations

from pathlib import Path

import pytest

from space_logistics_optimization.datasets.sarton_ch4 import build_visible_labeled_8geo_dataset


FIXTURE_ROUTE_TABLE = Path(__file__).resolve().parents[1] / "fixtures" / "sarton_ch4_route_opportunities_sample.csv"


@pytest.fixture()
def route_table() -> Path:
    return FIXTURE_ROUTE_TABLE


def test_sarton_ch4_dataset_builder_requires_explicit_route_table(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SARTON_CH4_ROUTE_TABLE", raising=False)

    with pytest.raises(FileNotFoundError, match="SARTON_CH4_ROUTE_TABLE"):
        build_visible_labeled_8geo_dataset(horizon_steps=12)


def test_sarton_ch4_dataset_builder_uses_explicit_route_table(route_table: Path) -> None:
    data = build_visible_labeled_8geo_dataset(horizon_steps=12, route_table=route_table)

    assert data["meta"]["scenario_id"] == "sarton_ch4_shortterm_visible"
    assert data["sets"]["V"] == ["S1", "S2", "S3", "S4"]
    assert "service_payload_policy" in data["params"]
    assert len(data["route_opportunities"]) > 0
    assert any(route["route_id"].startswith("R_") for route in data["route_opportunities"])


def test_sarton_ch4_dataset_builder_uses_env_route_table(monkeypatch: pytest.MonkeyPatch, route_table: Path) -> None:
    monkeypatch.setenv("SARTON_CH4_ROUTE_TABLE", str(route_table))
    data = build_visible_labeled_8geo_dataset(horizon_steps=12)

    assert data["meta"]["scenario_id"] == "sarton_ch4_shortterm_visible"
    assert data["sets"]["V"] == ["S1", "S2", "S3", "S4"]
    assert "service_payload_policy" in data["params"]
    assert len(data["route_opportunities"]) > 0
    assert any(route["route_id"].startswith("R_") for route in data["route_opportunities"])
