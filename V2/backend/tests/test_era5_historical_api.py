"""Unit and route-handler tests for Historical Weather Explorer ERA5 endpoint."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from fastapi import HTTPException
import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app import routes_weather  # noqa: E402
from app.schemas import DataProvenance  # noqa: E402
from app.weather.era5_dataset_loader import query_era5_historical  # noqa: E402
from tests.test_era5_dataset_loader import _write_manifest, _write_synthetic_era5_month_csv  # noqa: E402


def test_era5_historical_filtering_and_monthly_aggregation(tmp_path: Path) -> None:
    _write_synthetic_era5_month_csv(tmp_path, "2024-01", nan_lwp_idx=2)
    _write_synthetic_era5_month_csv(tmp_path, "2024-02")
    _write_manifest(tmp_path, {"2024-01": "completed", "2024-02": "completed"})

    res = query_era5_historical(
        start_date="2024-01-15",
        end_date="2024-02-10",
        granularity="monthly",
        root_dir=tmp_path,
    )
    assert res["provenance"] == DataProvenance.REANALYSIS
    assert res["loaded_months"] == ["2024-01", "2024-02"]
    assert res["record_count"] == (17 * 24) + (10 * 24)
    assert res["hourly_records"] == []
    assert [m["month"] for m in res["monthly_aggregates"]] == ["2024-01", "2024-02"]
    assert res["monthly_aggregates"][0]["record_count"] == 17 * 24
    assert res["monthly_aggregates"][1]["record_count"] == 10 * 24
    assert res["monthly_aggregates"][0]["precipitation_mm_total"] is not None
    assert res["monthly_aggregates"][0]["cloud_ice_water_kg_m2_mean"] is not None
    assert res["monthly_aggregates"][0]["water_vapour_kg_m2_mean"] is not None


def test_era5_historical_hourly_mode(tmp_path: Path) -> None:
    _write_synthetic_era5_month_csv(tmp_path, "2024-01")
    _write_manifest(tmp_path, {"2024-01": "completed"})

    res = query_era5_historical(
        start_date="2024-01-01",
        end_date="2024-01-02",
        granularity="hourly",
        root_dir=tmp_path,
    )
    assert res["record_count"] == 48
    assert len(res["hourly_records"]) == 48
    assert res["hourly_records"][0]["timestamp_utc"] == "2024-01-01T00:00:00Z"
    assert res["hourly_records"][-1]["timestamp_utc"] == "2024-01-02T23:00:00Z"


def test_era5_historical_invalid_dates_and_unavailable_period(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _write_synthetic_era5_month_csv(tmp_path, "2024-01")
    _write_manifest(tmp_path, {"2024-01": "completed"})

    monkeypatch.setattr(
        routes_weather,
        "query_era5_historical",
        lambda start_date, end_date, granularity: query_era5_historical(
            start_date=start_date,
            end_date=end_date,
            granularity=granularity,
            root_dir=tmp_path,
        ),
    )

    # Inverted range -> 422
    with pytest.raises(HTTPException) as exc_inv:
        routes_weather.get_era5_historical_weather(
            start_date="2024-01-10", end_date="2024-01-01", granularity="monthly"
        )
    assert exc_inv.value.status_code == 422

    # Invalid calendar date -> 422
    with pytest.raises(HTTPException) as exc_cal:
        routes_weather.get_era5_historical_weather(
            start_date="2024-02-30", end_date="2024-02-30", granularity="monthly"
        )
    assert exc_cal.value.status_code == 422

    # Unavailable month (must fail rather than fabricate data) -> 404
    with pytest.raises(HTTPException) as exc_unavail:
        routes_weather.get_era5_historical_weather(
            start_date="2024-08-01", end_date="2024-08-31", granularity="monthly"
        )
    assert exc_unavail.value.status_code == 404
