"""Tests for Monthly, Seasonal, and Weather-Conditioned ERA5 Comparative Analysis."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from fastapi import HTTPException
import pandas as pd
import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app import routes_weather  # noqa: E402
from app.weather.era5_comparative_analysis import analyze_era5_comparative_performance  # noqa: E402
from app.weather.schemas import Era5ComparativeAnalysisResponse  # noqa: E402
from tests.test_era5_dataset_loader import _write_synthetic_era5_month_csv  # noqa: E402


def _write_full_manifest(root_dir: Path, months: list[str]) -> None:
    import calendar

    completed = {}
    for ym in months:
        y, m = int(ym[:4]), int(ym[5:])
        days = calendar.monthrange(y, m)[1]
        completed[ym] = {
            "status": "completed",
            "row_count": days * 24,
            "first_timestamp_utc": f"{ym}-01T00:00:00Z",
            "last_timestamp_utc": f"{ym}-{days:02d}T23:00:00Z",
        }
    (root_dir / "retrieval_manifest.json").write_text(
        json.dumps({"completed_months": completed}),
        encoding="utf-8",
    )


def test_monthly_seasonal_grouping_partial_labels_and_schema(tmp_path: Path) -> None:
    months = ["2024-01", "2024-02", "2024-03", "2024-04", "2024-05", "2024-06"]
    for ym in months:
        _write_synthetic_era5_month_csv(tmp_path, ym, nan_lwp_idx=4 if ym == "2024-06" else None)
    _write_full_manifest(tmp_path, months)

    payload = analyze_era5_comparative_performance(
        start_date="2024-01-01",
        end_date="2024-06-30",
        root_dir=tmp_path,
    )
    validated = Era5ComparativeAnalysisResponse(**payload)

    assert [m.month for m in validated.monthly_summaries] == months
    seasons_by_name = {s.season_name: s for s in validated.seasonal_summaries}

    # Winter 2024 (Jan-Feb): complete 2/2
    assert seasons_by_name["Winter"].is_partial is False
    assert seasons_by_name["Winter"].included_months == ["2024-01", "2024-02"]

    # Pre-monsoon 2024 (Mar-May): complete 3/3
    assert seasons_by_name["Pre-monsoon"].is_partial is False
    assert seasons_by_name["Pre-monsoon"].included_months == ["2024-03", "2024-04", "2024-05"]

    # Southwest monsoon 2024 (only Jun present): partial 1/4 + missing LWP hour separated
    sw = seasons_by_name["Southwest monsoon"]
    assert sw.is_partial is True
    assert "Partial (1/4" in sw.coverage_label
    assert sw.fso_missing_hours == 1
    assert sw.fso_valid_hours == (30 * 24) - 1
    assert sw.fso_outage_hours <= sw.fso_valid_hours

    # Post-monsoon has no data -> unavailable
    assert any("Post-monsoon" in u for u in validated.unavailable_seasons)


def test_weather_conditioned_correlations_exclude_missing_values(tmp_path: Path) -> None:
    _write_synthetic_era5_month_csv(tmp_path, "2024-01")
    csv_path = tmp_path / "processed" / "era5_bengaluru_2024-01_hourly.csv"
    df = pd.read_csv(csv_path)
    # Vary precip and LWP so variance > 0 and leave 2 NaN values
    df.loc[0:99, "era5_total_precipitation_mm"] = 0.0
    df.loc[100:199, "era5_total_precipitation_mm"] = 4.0
    df.loc[0, "era5_total_precipitation_mm"] = float("nan")
    df.loc[1, "era5_total_column_cloud_liquid_water_kg_m2"] = float("nan")
    df.to_csv(csv_path, index=False)
    _write_full_manifest(tmp_path, ["2024-01"])

    payload = analyze_era5_comparative_performance(
        start_date="2024-01-01",
        end_date="2024-01-31",
        root_dir=tmp_path,
    )
    validated = Era5ComparativeAnalysisResponse(**payload)
    precip_corr = next(
        c for c in validated.weather_correlations if c.weather_variable == "era5_total_precipitation_mm"
    )
    assert precip_corr.valid_pairs == 743
    assert precip_corr.excluded_pairs == 1
    assert precip_corr.pearson_r is not None and precip_corr.pearson_r > 0.5

    # Regime summary separates total regime hours from link-specific valid evaluated hours
    dry_regime = next(r for r in validated.weather_regimes if r.regime_label == "Dry (0 mm/h)")
    assert dry_regime.hour_count == 99
    assert dry_regime.rf_valid_hours == 99
    assert dry_regime.fso_valid_hours == 98  # row 1 had NaN LWP inside the dry precip bin


def test_comparative_route_strict_validation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _write_synthetic_era5_month_csv(tmp_path, "2024-01")
    _write_full_manifest(tmp_path, ["2024-01"])

    monkeypatch.setattr(
        routes_weather,
        "analyze_era5_comparative_performance",
        lambda **kwargs: analyze_era5_comparative_performance(**kwargs, root_dir=tmp_path),
    )

    with pytest.raises(HTTPException) as exc_422:
        routes_weather.get_era5_comparative_analysis(
            start_date="2024-01-10",
            end_date="2024-01-01",
            frequency_ghz=20.0,
            elevation_deg=45.0,
            rf_clear_sky_snr_db=18.0,
            fso_clear_sky_snr_db=26.0,
            outage_threshold_db=10.0,
        )
    assert exc_422.value.status_code == 422

    with pytest.raises(HTTPException) as exc_404:
        routes_weather.get_era5_comparative_analysis(
            start_date="2024-08-01",
            end_date="2024-08-31",
            frequency_ghz=20.0,
            elevation_deg=45.0,
            rf_clear_sky_snr_db=18.0,
            fso_clear_sky_snr_db=26.0,
            outage_threshold_db=10.0,
        )
    assert exc_404.value.status_code == 404


def test_partial_season_date_clipping_leap_feb_and_single_load(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.weather import era5_comparative_analysis as comp_mod

    months = ["2024-01", "2024-02"]
    for ym in months:
        _write_synthetic_era5_month_csv(tmp_path, ym)
    _write_full_manifest(tmp_path, months)

    load_calls = 0
    orig_loader = comp_mod.load_era5_multimonth_dataset

    def _counting_loader(*args: object, **kwargs: object) -> object:
        nonlocal load_calls
        load_calls += 1
        return orig_loader(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(comp_mod, "load_era5_multimonth_dataset", _counting_loader)

    # 1) Full Winter 2024 including leap-year February (744 + 696 = 1440 hours) -> Complete
    full_res = analyze_era5_comparative_performance(
        start_date="2024-01-01",
        end_date="2024-02-29",
        root_dir=tmp_path,
    )
    assert load_calls == 1
    winter_full = full_res["seasonal_summaries"][0]
    assert winter_full["is_partial"] is False
    assert winter_full["record_count"] == 1440
    assert winter_full["coverage_label"] == "Complete (2/2 months)"

    # 2) Date-clipped Winter 2024 (2024-01-15 to 2024-02-15) -> must be Partial
    clipped_res = analyze_era5_comparative_performance(
        start_date="2024-01-15",
        end_date="2024-02-15",
        root_dir=tmp_path,
    )
    assert load_calls == 2
    winter_clipped = clipped_res["seasonal_summaries"][0]
    assert winter_clipped["is_partial"] is True
    assert "date-clipped" in winter_clipped["coverage_label"]
    assert winter_clipped["record_count"] == (17 + 15) * 24
