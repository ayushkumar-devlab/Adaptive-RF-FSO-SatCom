"""Unit and route tests for TARVYOM V2 backend."""

from __future__ import annotations

import json
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app import main as app_main  # noqa: E402
from app.main import app, health_check, platform_meta  # noqa: E402
from app.schemas import DataProvenance  # noqa: E402
from app.weather.era5_dataset_loader import get_era5_dataset_readiness  # noqa: E402


def test_health_handler_returns_ok() -> None:
    response = health_check()
    assert response.status == "ok"
    assert response.service == "tarvyom-v2-api"
    assert response.version.startswith("2.")
    assert response.dataset_readiness.readiness_status in {
        "ready",
        "empty",
        "degraded",
        "unavailable",
        "error",
    }


def test_health_dataset_readiness_valid_manifest(tmp_path: Path, monkeypatch) -> None:
    csv_rel = Path("processed/era5_bengaluru_2024-01_hourly.csv")
    csv_file = tmp_path / csv_rel
    csv_file.parent.mkdir(parents=True, exist_ok=True)
    csv_file.write_text("timestamp_utc\n2024-01-01T00:00:00Z\n", encoding="utf-8")

    manifest = {
        "completed_months": {
            "2024-01": {
                "status": "completed",
                "processed_csv": str(csv_rel),
                "row_count": 744,
                "first_timestamp_utc": "2024-01-01T00:00:00Z",
                "last_timestamp_utc": "2024-01-31T23:00:00Z",
            },
            "2024-02": {
                "status": "completed",
                "processed_csv": "processed/era5_bengaluru_2024-02_hourly.csv",
                "row_count": 696,
                "first_timestamp_utc": "2024-02-01T00:00:00Z",
                "last_timestamp_utc": "2024-02-29T23:00:00Z",
            },
        }
    }
    csv_feb = tmp_path / "processed/era5_bengaluru_2024-02_hourly.csv"
    csv_feb.write_text("timestamp_utc\n2024-02-01T00:00:00Z\n", encoding="utf-8")
    (tmp_path / "retrieval_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    monkeypatch.setattr(app_main, "get_era5_dataset_readiness", lambda: get_era5_dataset_readiness(tmp_path))
    response = health_check()
    payload = response.model_dump()
    assert payload["status"] == "ok"
    assert payload["service"] == "tarvyom-v2-api"
    assert payload["dataset_readiness"] == {
        "manifest_accessible": True,
        "validated_months": 2,
        "available_hourly_records": 1440,
        "first_timestamp_utc": "2024-01-01T00:00:00Z",
        "last_timestamp_utc": "2024-02-29T23:00:00Z",
        "readiness_status": "ready",
    }
    assert str(tmp_path) not in response.model_dump_json()


def test_health_dataset_readiness_missing_manifest(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(app_main, "get_era5_dataset_readiness", lambda: get_era5_dataset_readiness(tmp_path))
    response = health_check()
    assert response.model_dump()["dataset_readiness"] == {
        "manifest_accessible": False,
        "validated_months": 0,
        "available_hourly_records": 0,
        "first_timestamp_utc": None,
        "last_timestamp_utc": None,
        "readiness_status": "unavailable",
    }
    assert str(tmp_path) not in response.model_dump_json()


def test_health_dataset_readiness_corrupted_manifest(tmp_path: Path, monkeypatch) -> None:
    (tmp_path / "retrieval_manifest.json").write_text("{corrupted json", encoding="utf-8")
    monkeypatch.setattr(app_main, "get_era5_dataset_readiness", lambda: get_era5_dataset_readiness(tmp_path))
    response = health_check()
    assert response.model_dump()["dataset_readiness"] == {
        "manifest_accessible": False,
        "validated_months": 0,
        "available_hourly_records": 0,
        "first_timestamp_utc": None,
        "last_timestamp_utc": None,
        "readiness_status": "error",
    }


def test_health_dataset_readiness_empty_manifest(tmp_path: Path, monkeypatch) -> None:
    (tmp_path / "retrieval_manifest.json").write_text(json.dumps({"completed_months": {}}), encoding="utf-8")
    monkeypatch.setattr(app_main, "get_era5_dataset_readiness", lambda: get_era5_dataset_readiness(tmp_path))
    response = health_check()
    assert response.model_dump()["dataset_readiness"] == {
        "manifest_accessible": True,
        "validated_months": 0,
        "available_hourly_records": 0,
        "first_timestamp_utc": None,
        "last_timestamp_utc": None,
        "readiness_status": "empty",
    }


def test_platform_meta_and_provenance() -> None:
    meta = platform_meta()
    assert meta.product == "TARVYOM"
    assert meta.tagline == "Intelligent Links. Beyond Limits."
    assert meta.modes == ["Explorer Mode", "Research Mode"]
    assert set(meta.provenance_categories) == set(DataProvenance)


def test_routes_registered_on_fastapi_app() -> None:
    paths = {route.path for route in app.routes}
    assert "/health" in paths
    assert "/api/v2/meta" in paths
