"""Unit tests for TARVYOM V2 manifest-driven ERA5 multi-month dataset loader."""

from __future__ import annotations

import calendar
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.schemas import DataProvenance  # noqa: E402
from app.weather.era5_dataset_loader import (  # noqa: E402
    Era5DatasetError,
    load_era5_multimonth_dataset,
)
from app.weather.era5_local import load_era5_pilot_hourly  # noqa: E402


def _write_synthetic_era5_month_csv(
    root: Path,
    ym: str,
    drop_hour_idx: int | None = None,
    duplicate_first: bool = False,
    nan_lwp_idx: int | None = None,
) -> Path:
    y, m = int(ym[:4]), int(ym[5:])
    hours = calendar.monthrange(y, m)[1] * 24
    ts = pd.date_range(f"{ym}-01T00:00:00Z", periods=hours, freq="1h", tz="UTC")
    if drop_hour_idx is not None:
        ts = ts.delete(drop_hour_idx)
    if duplicate_first:
        ts = ts.append(pd.DatetimeIndex([ts[0]]))

    n = len(ts)
    lwp = np.full(n, 0.03, dtype=float)
    if nan_lwp_idx is not None:
        lwp[nan_lwp_idx] = np.nan

    df = pd.DataFrame(
        {
            "timestamp_utc": ts.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "station_name": "Bengaluru",
            "grid_latitude_deg": 13.0,
            "grid_longitude_deg": 77.5,
            "era5_total_cloud_cover_fraction": np.full(n, 0.4),
            "era5_total_cloud_cover_fraction_invalid": np.zeros(n, dtype=bool),
            "era5_total_precipitation_mm": np.full(n, 0.1),
            "era5_total_precipitation_mm_invalid": np.zeros(n, dtype=bool),
            "era5_total_column_cloud_liquid_water_kg_m2": lwp,
            "era5_total_column_cloud_liquid_water_kg_m2_invalid": np.isnan(lwp),
            "era5_total_column_cloud_ice_water_kg_m2": np.full(n, 0.001),
            "era5_total_column_cloud_ice_water_kg_m2_invalid": np.zeros(n, dtype=bool),
            "era5_temperature_2m_degC": np.full(n, 24.0),
            "era5_temperature_2m_degC_invalid": np.zeros(n, dtype=bool),
            "era5_dewpoint_temperature_2m_degC": np.full(n, 18.0),
            "era5_dewpoint_temperature_2m_degC_invalid": np.zeros(n, dtype=bool),
            "era5_surface_pressure_Pa": np.full(n, 91400.0),
            "era5_surface_pressure_Pa_invalid": np.zeros(n, dtype=bool),
            "era5_total_column_water_vapour_kg_m2": np.full(n, 30.0),
            "era5_total_column_water_vapour_kg_m2_invalid": np.zeros(n, dtype=bool),
            "era5_relative_humidity_pct": np.full(n, 69.0),
            "era5_relative_humidity_invalid": np.zeros(n, dtype=bool),
        }
    )
    csv_path = root / "processed" / f"era5_bengaluru_{ym}_hourly.csv"
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(csv_path, index=False)
    return csv_path


def _write_manifest(root: Path, months_status: dict[str, str]) -> None:
    completed = {}
    for ym, st in months_status.items():
        completed[ym] = {
            "status": st,
            "processed_csv": f"processed/era5_bengaluru_{ym}_hourly.csv",
        }
    manifest = {
        "dataset": "reanalysis-era5-single-levels",
        "station": {"name": "Bengaluru", "latitude_deg": 12.97, "longitude_deg": 77.59},
        "completed_months": completed,
        "failed_months": {},
    }
    (root / "retrieval_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")


def test_successful_multimonth_and_leap_year_february(tmp_path: Path) -> None:
    _write_synthetic_era5_month_csv(tmp_path, "2024-01", nan_lwp_idx=5)
    _write_synthetic_era5_month_csv(tmp_path, "2024-02")  # Leap year: 696 hours
    _write_synthetic_era5_month_csv(tmp_path, "2024-03")
    _write_manifest(tmp_path, {"2024-01": "completed", "2024-02": "completed", "2024-03": "completed"})

    res = load_era5_multimonth_dataset(root_dir=tmp_path, start_month="2024-01", end_month="2024-03")
    assert res.metadata.provenance == DataProvenance.REANALYSIS
    assert res.metadata.loaded_months == ["2024-01", "2024-02", "2024-03"]
    assert res.metadata.missing_months == []
    assert res.metadata.row_count == 744 + 696 + 744
    assert res.metadata.continuous_hourly is True
    assert res.metadata.validation_status == "validated"
    assert res.metadata.total_missing_values == 1
    # Missing LWP must remain NaN, never silently zero-filled
    assert pd.isna(res.dataframe["era5_total_column_cloud_liquid_water_kg_m2"].iloc[5])


def test_missing_month_strict_and_non_strict(tmp_path: Path) -> None:
    _write_synthetic_era5_month_csv(tmp_path, "2024-01")
    _write_synthetic_era5_month_csv(tmp_path, "2024-03")
    _write_manifest(tmp_path, {"2024-01": "completed", "2024-03": "completed"})

    with pytest.raises(Era5DatasetError, match="2024-02"):
        load_era5_multimonth_dataset(root_dir=tmp_path, start_month="2024-01", end_month="2024-03", strict=True)

    res = load_era5_multimonth_dataset(root_dir=tmp_path, start_month="2024-01", end_month="2024-03", strict=False)
    assert res.metadata.loaded_months == ["2024-01", "2024-03"]
    assert res.metadata.missing_months == ["2024-02"]
    assert res.metadata.continuous_hourly is False
    assert len(res.metadata.missing_intervals) == 1
    assert res.metadata.validation_status == "partial_with_gaps"


def test_duplicate_timestamps_rejected(tmp_path: Path) -> None:
    _write_synthetic_era5_month_csv(tmp_path, "2024-01", duplicate_first=True)
    _write_manifest(tmp_path, {"2024-01": "completed"})

    with pytest.raises(Era5DatasetError, match="duplicate timestamps"):
        load_era5_multimonth_dataset(root_dir=tmp_path, months=["2024-01"])


def test_missing_hourly_timestamp_detected(tmp_path: Path) -> None:
    _write_synthetic_era5_month_csv(tmp_path, "2024-01", drop_hour_idx=10)
    _write_manifest(tmp_path, {"2024-01": "completed"})

    with pytest.raises(Era5DatasetError, match="expected 744 hourly rows"):
        load_era5_multimonth_dataset(root_dir=tmp_path, months=["2024-01"], strict=True)

    res = load_era5_multimonth_dataset(root_dir=tmp_path, months=["2024-01"], strict=False)
    assert res.metadata.continuous_hourly is False
    assert len(res.metadata.missing_intervals) == 1


def test_invalid_or_incomplete_manifest_and_empty_dataset(tmp_path: Path) -> None:
    with pytest.raises(Era5DatasetError, match="Retrieval manifest not found"):
        load_era5_multimonth_dataset(root_dir=tmp_path)

    (tmp_path / "retrieval_manifest.json").write_text("{bad json", encoding="utf-8")
    with pytest.raises(Era5DatasetError, match="Invalid JSON"):
        load_era5_multimonth_dataset(root_dir=tmp_path)

    # Empty completed_months
    _write_manifest(tmp_path, {})
    with pytest.raises(Era5DatasetError, match="No completed and validated ERA5 months"):
        load_era5_multimonth_dataset(root_dir=tmp_path)

    # Incomplete status in manifest is ignored
    _write_synthetic_era5_month_csv(tmp_path, "2024-01")
    _write_manifest(tmp_path, {"2024-01": "failed"})
    with pytest.raises(Era5DatasetError, match="missing or not marked completed"):
        load_era5_multimonth_dataset(root_dir=tmp_path, months=["2024-01"])
    with pytest.raises(Era5DatasetError, match="No completed and validated ERA5 months"):
        load_era5_multimonth_dataset(root_dir=tmp_path, months=["2024-01"], strict=False)


def test_existing_june_2025_pilot_loader_preserved() -> None:
    pilot = load_era5_pilot_hourly("2025-06-01", "2025-06-07")
    assert pilot.provenance == DataProvenance.REANALYSIS
    assert pilot.record_count == 168
