"""Tests for Historical RF-FSO Link Performance Explorer (ERA5 reanalysis)."""

from __future__ import annotations

import inspect
import math
import sys
from pathlib import Path

from fastapi import HTTPException
import pandas as pd
import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app import routes_weather  # noqa: E402
from app.schemas import DataProvenance  # noqa: E402
from app.weather import era5_link_analysis  # noqa: E402
from app.weather.era5_link_analysis import (  # noqa: E402
    _log10_arithmetic_mean_ber,
    analyze_era5_historical_links,
)
from tests.test_era5_dataset_loader import _write_manifest, _write_synthetic_era5_month_csv  # noqa: E402


def test_valid_hourly_analysis_and_rf_fso_hybrid_ber_labels(tmp_path: Path) -> None:
    _write_synthetic_era5_month_csv(tmp_path, "2024-01")
    _write_manifest(tmp_path, {"2024-01": "completed"})

    res = analyze_era5_historical_links(
        start_date="2024-01-01",
        end_date="2024-01-02",
        frequency_ghz=20.0,
        elevation_deg=45.0,
        rf_clear_sky_snr_db=18.0,
        fso_clear_sky_snr_db=26.0,
        outage_threshold_db=10.0,
        granularity="hourly",
        root_dir=tmp_path,
    )
    assert res["weather_provenance"] == DataProvenance.REANALYSIS
    assert res["attenuation_provenance"] == DataProvenance.MODELLED
    assert res["ber_provenance"] == DataProvenance.MODELLED
    assert "theoretical" in res["assumptions"]["ber_label"].lower()
    assert "not measured" in res["assumptions"]["ber_label"].lower()
    assert len(res["assumptions"]["excluded_effects"]) >= 4

    assert res["record_count"] == 48
    assert len(res["hourly_points"]) == 48
    pt = res["hourly_points"][0]
    assert pt["rf_rain_attenuation_db"] >= 0.0
    assert pt["rf_gaseous_attenuation_db"] > 0.0
    assert pt["rf_total_attenuation_db"] == pytest.approx(
        pt["rf_rain_attenuation_db"] + pt["rf_gaseous_attenuation_db"], abs=1e-3
    )
    assert pt["fso_cloud_attenuation_db"] > 0.0
    assert pt["selected_link"] in {"RF", "FSO", "NONE"}
    assert pt["rf_theoretical_log10_ber"] < 0.0


def test_monthly_aggregation_and_hybrid_selection(tmp_path: Path) -> None:
    _write_synthetic_era5_month_csv(tmp_path, "2024-01")
    _write_synthetic_era5_month_csv(tmp_path, "2024-02")
    _write_manifest(tmp_path, {"2024-01": "completed", "2024-02": "completed"})

    res = analyze_era5_historical_links(
        start_date="2024-01-01",
        end_date="2024-02-29",
        granularity="monthly",
        root_dir=tmp_path,
    )
    assert res["hourly_points"] == []
    assert [m["month"] for m in res["monthly_summaries"]] == ["2024-01", "2024-02"]
    m1 = res["monthly_summaries"][0]
    assert m1["record_count"] == 744
    assert m1["rf_selected_hours"] + m1["fso_selected_hours"] + m1["none_selected_hours"] == 744


def test_missing_era5_inputs_never_silently_zero(tmp_path: Path) -> None:
    # nan_lwp_idx=3 sets hour 3 LWP to NaN -> FSO attenuation is None, NOT counted as confirmed outage
    _write_synthetic_era5_month_csv(tmp_path, "2024-01", nan_lwp_idx=3)
    _write_manifest(tmp_path, {"2024-01": "completed"})

    res = analyze_era5_historical_links(
        start_date="2024-01-01",
        end_date="2024-01-01",
        fso_clear_sky_snr_db=26.0,
        outage_threshold_db=10.0,
        granularity="hourly",
        root_dir=tmp_path,
    )
    assert res["fso_missing_input_hours"] == 1
    pt_missing = res["hourly_points"][3]
    assert pt_missing["fso_inputs_available"] is False
    assert pt_missing["fso_cloud_attenuation_db"] is None
    assert pt_missing["fso_effective_snr_db"] is None
    assert pt_missing["fso_outage"] is False
    assert pt_missing["selected_link"] == "RF"

    m = res["monthly_summaries"][0]
    assert m["record_count"] == 24
    assert m["fso_valid_hours"] == 23
    assert m["fso_missing_hours"] == 1
    assert m["fso_outage_hours"] == 23  # all 23 valid hours have high LWP -> outage; 1 missing hour excluded
    assert m["fso_outage_pct"] == 100.0


def test_monthly_arithmetic_mean_ber_logsumexp_and_empty_samples(tmp_path: Path) -> None:
    # Arithmetic mean of 1e-1 and 1e-10 is 0.05000000005 -> log10 ≈ -1.3010 (not geometric mean -5.5)
    expected = round(math.log10((0.1 + 1e-10) / 2.0), 4)
    assert _log10_arithmetic_mean_ber([-1.0, -10.0]) == expected

    # Very small BER values that would underflow float64 to 0.0 must remain stable in log space
    assert _log10_arithmetic_mean_ber([-400.0, -400.0]) == -400.0
    assert _log10_arithmetic_mean_ber([]) is None

    # All-missing RF & FSO inputs -> valid_hours == 0, BER is None, outage_pct is None, outage_hours == 0
    _write_synthetic_era5_month_csv(tmp_path, "2024-03")
    csv_path = tmp_path / "processed" / "era5_bengaluru_2024-03_hourly.csv"
    df = pd.read_csv(csv_path)
    df["era5_total_precipitation_mm"] = float("nan")
    df["era5_total_column_cloud_liquid_water_kg_m2"] = float("nan")
    df.to_csv(csv_path, index=False)
    _write_manifest(tmp_path, {"2024-03": "completed"})

    res = analyze_era5_historical_links(
        start_date="2024-03-01",
        end_date="2024-03-01",
        granularity="monthly",
        root_dir=tmp_path,
    )
    m = res["monthly_summaries"][0]
    assert m["rf_valid_hours"] == 0
    assert m["rf_missing_hours"] == 24
    assert m["rf_outage_hours"] == 0
    assert m["rf_outage_pct"] is None
    assert m["rf_arithmetic_mean_log10_ber"] is None
    assert m["fso_arithmetic_mean_log10_ber"] is None
    assert m["hybrid_arithmetic_mean_log10_ber"] is None


def test_dynamic_available_coverage_reflects_manifest(tmp_path: Path) -> None:
    import json

    _write_synthetic_era5_month_csv(tmp_path, "2024-03")
    _write_synthetic_era5_month_csv(tmp_path, "2024-04")
    (tmp_path / "retrieval_manifest.json").write_text(
        json.dumps(
            {
                "completed_months": {
                    "2024-03": {
                        "status": "completed",
                        "row_count": 744,
                        "first_timestamp_utc": "2024-03-01T00:00:00Z",
                        "last_timestamp_utc": "2024-03-31T23:00:00Z",
                    },
                    "2024-04": {
                        "status": "completed",
                        "row_count": 720,
                        "first_timestamp_utc": "2024-04-01T00:00:00Z",
                        "last_timestamp_utc": "2024-04-30T23:00:00Z",
                    },
                }
            }
        ),
        encoding="utf-8",
    )

    res = analyze_era5_historical_links(
        start_date="2024-03-01",
        end_date="2024-04-30",
        granularity="monthly",
        root_dir=tmp_path,
    )
    cov = res["available_coverage"]
    assert cov["start_month"] == "2024-03"
    assert cov["end_month"] == "2024-04"
    assert cov["first_timestamp_utc"] == "2024-03-01T00:00:00Z"
    assert cov["last_timestamp_utc"] == "2024-04-30T23:00:00Z"
    assert cov["validated_months"] == 2


def test_invalid_parameters_and_unavailable_ranges(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _write_synthetic_era5_month_csv(tmp_path, "2024-01")
    _write_manifest(tmp_path, {"2024-01": "completed"})

    monkeypatch.setattr(
        routes_weather,
        "analyze_era5_historical_links",
        lambda **kwargs: analyze_era5_historical_links(**kwargs, root_dir=tmp_path),
    )

    def _call(**overrides: object) -> object:
        params: dict[str, object] = {
            "start_date": "2024-01-01",
            "end_date": "2024-01-31",
            "frequency_ghz": 20.0,
            "elevation_deg": 45.0,
            "rf_clear_sky_snr_db": 18.0,
            "fso_clear_sky_snr_db": 26.0,
            "outage_threshold_db": 10.0,
            "granularity": "monthly",
        }
        params.update(overrides)
        return routes_weather.get_era5_historical_link_analysis(**params)  # type: ignore[arg-type]

    # Invalid frequency (> 50 GHz) -> 422
    with pytest.raises(HTTPException) as exc_f:
        _call(frequency_ghz=60.0)
    assert exc_f.value.status_code == 422

    # Invalid elevation (< 5 deg) -> 422
    with pytest.raises(HTTPException) as exc_el:
        _call(elevation_deg=2.0)
    assert exc_el.value.status_code == 422

    # Inverted date range -> 422
    with pytest.raises(HTTPException) as exc_d:
        _call(start_date="2024-01-10", end_date="2024-01-01")
    assert exc_d.value.status_code == 422

    # Unavailable month -> 404
    with pytest.raises(HTTPException) as exc_404:
        _call(start_date="2024-08-01", end_date="2024-08-31")
    assert exc_404.value.status_code == 404


def test_zero_synthetic_dataset_dependency() -> None:
    src = inspect.getsource(era5_link_analysis)
    assert "hybrid_link_dataset" not in src
    assert "joblib" not in src
