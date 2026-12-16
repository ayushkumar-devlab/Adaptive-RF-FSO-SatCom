"""Monthly, seasonal, and weather-conditioned RF-FSO comparative analysis over ERA5."""

from __future__ import annotations

import calendar
from datetime import datetime
import math
from pathlib import Path

import numpy as np
import pandas as pd

from app.schemas import DataProvenance
from app.weather.era5_dataset_loader import Era5DatasetError, get_era5_dataset_readiness, load_era5_multimonth_dataset
from app.weather.era5_ingestor import DEFAULT_ERA5_ROOT
from app.weather.era5_link_analysis import (
    _log10_arithmetic_mean_ber,
    _opt_max,
    _opt_mean,
    _outage_pct,
    analyze_era5_historical_links,
)

INDIAN_SEASONS: list[tuple[str, str, tuple[int, ...]]] = [
    ("Winter", "January–February", (1, 2)),
    ("Pre-monsoon", "March–May", (3, 4, 5)),
    ("Southwest monsoon", "June–September", (6, 7, 8, 9)),
    ("Post-monsoon", "October–December", (10, 11, 12)),
]


def _pearson_r(xs: list[float], ys: list[float]) -> float | None:
    if len(xs) < 3 or len(xs) != len(ys):
        return None
    x_arr = np.asarray(xs, dtype=float)
    y_arr = np.asarray(ys, dtype=float)
    x_std = float(np.std(x_arr))
    y_std = float(np.std(y_arr))
    if x_std <= 1e-12 or y_std <= 1e-12:
        return None
    corr = float(np.corrcoef(x_arr, y_arr)[0, 1])
    return round(corr, 4) if math.isfinite(corr) else None


def _summarize_bucket(rows: list[dict[str, object]]) -> dict[str, object]:
    rf_attens = [float(r["rf_total_attenuation_db"]) for r in rows if r["rf_total_attenuation_db"] is not None]
    fso_attens = [float(r["fso_cloud_attenuation_db"]) for r in rows if r["fso_cloud_attenuation_db"] is not None]
    rf_snrs = [float(r["rf_effective_snr_db"]) for r in rows if r["rf_effective_snr_db"] is not None]
    fso_snrs = [float(r["fso_effective_snr_db"]) for r in rows if r["fso_effective_snr_db"] is not None]
    hyb_snrs = [float(r["hybrid_effective_snr_db"]) for r in rows if r["hybrid_effective_snr_db"] is not None]
    rf_lbers = [float(r["rf_theoretical_log10_ber"]) for r in rows if r["rf_theoretical_log10_ber"] is not None]
    fso_lbers = [float(r["fso_theoretical_log10_ber"]) for r in rows if r["fso_theoretical_log10_ber"] is not None]
    hyb_lbers = [float(r["hybrid_theoretical_log10_ber"]) for r in rows if r["hybrid_theoretical_log10_ber"] is not None]

    rf_out = sum(1 for r in rows if r["rf_outage"])
    fso_out = sum(1 for r in rows if r["fso_outage"])
    hyb_out = sum(1 for r in rows if r["hybrid_outage"])
    n = len(rows)

    return {
        "record_count": n,
        "rf_valid_hours": len(rf_snrs),
        "rf_missing_hours": n - len(rf_snrs),
        "fso_valid_hours": len(fso_snrs),
        "fso_missing_hours": n - len(fso_snrs),
        "hybrid_valid_hours": len(hyb_snrs),
        "hybrid_missing_hours": n - len(hyb_snrs),
        "rf_attenuation_mean_db": _opt_mean(rf_attens),
        "rf_attenuation_max_db": _opt_max(rf_attens),
        "fso_cloud_attenuation_mean_db": _opt_mean(fso_attens),
        "fso_cloud_attenuation_max_db": _opt_max(fso_attens),
        "rf_effective_snr_mean_db": _opt_mean(rf_snrs),
        "fso_effective_snr_mean_db": _opt_mean(fso_snrs),
        "hybrid_effective_snr_mean_db": _opt_mean(hyb_snrs),
        "rf_arithmetic_mean_log10_ber": _log10_arithmetic_mean_ber(rf_lbers),
        "fso_arithmetic_mean_log10_ber": _log10_arithmetic_mean_ber(fso_lbers),
        "hybrid_arithmetic_mean_log10_ber": _log10_arithmetic_mean_ber(hyb_lbers),
        "rf_outage_hours": rf_out,
        "fso_outage_hours": fso_out,
        "hybrid_outage_hours": hyb_out,
        "rf_outage_pct": _outage_pct(rf_out, len(rf_snrs)),
        "fso_outage_pct": _outage_pct(fso_out, len(fso_snrs)),
        "hybrid_outage_pct": _outage_pct(hyb_out, len(hyb_snrs)),
        "rf_selected_hours": sum(1 for r in rows if r["selected_link"] == "RF"),
        "fso_selected_hours": sum(1 for r in rows if r["selected_link"] == "FSO"),
        "none_selected_hours": sum(1 for r in rows if r["selected_link"] == "NONE"),
        "hybrid_switches": sum(1 for r in rows if r["switched"]),
    }


def _compute_weather_correlations(
    df_weather: pd.DataFrame,
    hourly_points: list[dict[str, object]],
) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    by_ts = {str(p["timestamp_utc"]): p for p in hourly_points}
    merged_rows: list[dict[str, object]] = []
    for row in df_weather.itertuples(index=False):
        ts_str = str(row.timestamp_utc)
        pt = by_ts.get(ts_str)
        if pt is None:
            continue
        merged_rows.append(
            {
                "precip": None if bool(getattr(row, "era5_total_precipitation_mm_invalid", False)) or pd.isna(row.era5_total_precipitation_mm) else float(row.era5_total_precipitation_mm),
                "lwp": None if bool(getattr(row, "era5_total_column_cloud_liquid_water_kg_m2_invalid", False)) or pd.isna(row.era5_total_column_cloud_liquid_water_kg_m2) else float(row.era5_total_column_cloud_liquid_water_kg_m2),
                "tcc": None if bool(getattr(row, "era5_total_cloud_cover_fraction_invalid", False)) or pd.isna(row.era5_total_cloud_cover_fraction) else float(row.era5_total_cloud_cover_fraction),
                "temp": None if bool(getattr(row, "era5_temperature_2m_degC_invalid", False)) or pd.isna(row.era5_temperature_2m_degC) else float(row.era5_temperature_2m_degC),
                "rh": None if bool(getattr(row, "era5_relative_humidity_invalid", False)) or pd.isna(row.era5_relative_humidity_pct) else float(row.era5_relative_humidity_pct),
                "rf_atten": pt["rf_total_attenuation_db"],
                "fso_atten": pt["fso_cloud_attenuation_db"],
                "rf_snr": pt["rf_effective_snr_db"],
                "fso_snr": pt["fso_effective_snr_db"],
                "hyb_snr": pt["hybrid_effective_snr_db"],
                "rf_outage": pt["rf_outage"],
                "fso_outage": pt["fso_outage"],
                "hyb_outage": pt["hybrid_outage"],
            }
        )

    pairs_spec = [
        ("era5_total_precipitation_mm", "Total Precipitation (mm/h)", "precip", "rf_atten", "RF Total Attenuation (dB)"),
        ("era5_total_precipitation_mm", "Total Precipitation (mm/h)", "precip", "rf_snr", "RF Effective SNR (dB)"),
        ("era5_total_column_cloud_liquid_water_kg_m2", "Cloud Liquid Water (kg/m²)", "lwp", "fso_atten", "FSO Cloud Attenuation (dB)"),
        ("era5_total_column_cloud_liquid_water_kg_m2", "Cloud Liquid Water (kg/m²)", "lwp", "fso_snr", "FSO Effective SNR (dB)"),
        ("era5_total_cloud_cover_fraction", "Total Cloud Cover (0–1)", "tcc", "fso_snr", "FSO Effective SNR (dB)"),
        ("era5_total_cloud_cover_fraction", "Total Cloud Cover (0–1)", "tcc", "hyb_snr", "Hybrid Effective SNR (dB)"),
        ("era5_temperature_2m_degC", "2m Temperature (°C)", "temp", "rf_atten", "RF Total Attenuation (dB)"),
        ("era5_relative_humidity_pct", "Relative Humidity (%)", "rh", "rf_atten", "RF Total Attenuation (dB)"),
    ]

    correlations: list[dict[str, object]] = []
    total_rows = len(merged_rows)
    for var_id, var_label, w_key, l_key, link_label in pairs_spec:
        xs: list[float] = []
        ys: list[float] = []
        for mr in merged_rows:
            wv, lv = mr[w_key], mr[l_key]
            if wv is not None and lv is not None:
                xs.append(float(wv))
                ys.append(float(lv))
        correlations.append(
            {
                "weather_variable": var_id,
                "weather_label": var_label,
                "link_metric": l_key,
                "link_metric_label": link_label,
                "valid_pairs": len(xs),
                "excluded_pairs": total_rows - len(xs),
                "pearson_r": _pearson_r(xs, ys),
            }
        )

    # Weather-regime bins (valid pairs only)
    def _bin_stats(label: str, group: str, subset: list[dict[str, object]]) -> dict[str, object]:
        rf_snrs = [float(r["rf_snr"]) for r in subset if r["rf_snr"] is not None]
        fso_snrs = [float(r["fso_snr"]) for r in subset if r["fso_snr"] is not None]
        hyb_snrs = [float(r["hyb_snr"]) for r in subset if r["hyb_snr"] is not None]
        rf_out = sum(1 for r in subset if r["rf_outage"])
        fso_out = sum(1 for r in subset if r["fso_outage"])
        hyb_out = sum(1 for r in subset if r["hyb_outage"])
        return {
            "regime_group": group,
            "regime_label": label,
            "hour_count": len(subset),
            "rf_valid_hours": len(rf_snrs),
            "fso_valid_hours": len(fso_snrs),
            "hybrid_valid_hours": len(hyb_snrs),
            "rf_effective_snr_mean_db": _opt_mean(rf_snrs),
            "fso_effective_snr_mean_db": _opt_mean(fso_snrs),
            "hybrid_effective_snr_mean_db": _opt_mean(hyb_snrs),
            "rf_outage_pct": _outage_pct(rf_out, len(rf_snrs)),
            "fso_outage_pct": _outage_pct(fso_out, len(fso_snrs)),
            "hybrid_outage_pct": _outage_pct(hyb_out, len(hyb_snrs)),
        }

    regimes: list[dict[str, object]] = [
        _bin_stats("Dry (0 mm/h)", "Precipitation", [r for r in merged_rows if r["precip"] is not None and float(r["precip"]) == 0.0]),
        _bin_stats("Light Rain (0–2 mm/h)", "Precipitation", [r for r in merged_rows if r["precip"] is not None and 0.0 < float(r["precip"]) <= 2.0]),
        _bin_stats("Moderate/Heavy (>2 mm/h)", "Precipitation", [r for r in merged_rows if r["precip"] is not None and float(r["precip"]) > 2.0]),
        _bin_stats("Clear LWP (<0.01 kg/m²)", "Cloud Liquid Water", [r for r in merged_rows if r["lwp"] is not None and float(r["lwp"]) < 0.01]),
        _bin_stats("Moderate LWP (0.01–0.05 kg/m²)", "Cloud Liquid Water", [r for r in merged_rows if r["lwp"] is not None and 0.01 <= float(r["lwp"]) <= 0.05]),
        _bin_stats("Thick LWP (>0.05 kg/m²)", "Cloud Liquid Water", [r for r in merged_rows if r["lwp"] is not None and float(r["lwp"]) > 0.05]),
    ]

    return correlations, regimes


def analyze_era5_comparative_performance(
    start_date: str | None = None,
    end_date: str | None = None,
    frequency_ghz: float = 20.0,
    elevation_deg: float = 45.0,
    rf_clear_sky_snr_db: float = 18.0,
    fso_clear_sky_snr_db: float = 26.0,
    outage_threshold_db: float = 10.0,
    root_dir: Path = DEFAULT_ERA5_ROOT,
) -> dict[str, object]:
    """Compute monthly, seasonal (Indian meteorological), and weather-conditioned comparisons."""
    readiness = get_era5_dataset_readiness(root_dir=root_dir)
    if not readiness.manifest_accessible or readiness.validated_months == 0:
        raise Era5DatasetError("No validated ERA5 months are currently available.")
    if not readiness.first_timestamp_utc or not readiness.last_timestamp_utc:
        raise Era5DatasetError("Validated ERA5 manifest is missing coverage timestamps.")

    eff_start = start_date or readiness.first_timestamp_utc[:10]
    eff_end = end_date or readiness.last_timestamp_utc[:10]

    try:
        datetime.strptime(eff_start, "%Y-%m-%d")
        datetime.strptime(eff_end, "%Y-%m-%d")
    except ValueError as exc:
        raise ValueError(f"Dates must be valid YYYY-MM-DD calendar dates: {exc}") from exc
    if eff_start > eff_end:
        raise ValueError("start_date must be <= end_date.")

    dataset = load_era5_multimonth_dataset(
        root_dir=root_dir,
        start_month=eff_start[:7],
        end_month=eff_end[:7],
        strict=True,
    )

    link_res = analyze_era5_historical_links(
        start_date=eff_start,
        end_date=eff_end,
        frequency_ghz=frequency_ghz,
        elevation_deg=elevation_deg,
        rf_clear_sky_snr_db=rf_clear_sky_snr_db,
        fso_clear_sky_snr_db=fso_clear_sky_snr_db,
        outage_threshold_db=outage_threshold_db,
        granularity="hourly",
        root_dir=root_dir,
        preloaded_dataset=dataset,
        preloaded_readiness=readiness,
    )

    hourly_points: list[dict[str, object]] = link_res["hourly_points"]  # type: ignore[assignment]
    loaded_months: list[str] = link_res["loaded_months"]  # type: ignore[assignment]

    df_w = dataset.dataframe.copy()
    ts = pd.to_datetime(df_w["timestamp_utc"], utc=True)
    df_w = df_w.loc[
        (ts >= pd.Timestamp(f"{eff_start}T00:00:00Z"))
        & (ts <= pd.Timestamp(f"{eff_end}T23:59:59Z"))
    ].copy()

    # Seasonal grouping by (year, season)
    years = sorted({int(ym[:4]) for ym in loaded_months})
    seasonal_summaries: list[dict[str, object]] = []
    unavailable_seasons: list[str] = []

    for yr in years:
        for s_name, s_months_desc, month_nums in INDIAN_SEASONS:
            expected_yms = [f"{yr:04d}-{m:02d}" for m in month_nums]
            included_yms = [ym for ym in expected_yms if ym in loaded_months]
            if not included_yms:
                unavailable_seasons.append(f"{s_name} {yr} ({s_months_desc})")
                continue

            season_rows = [p for p in hourly_points if str(p["timestamp_utc"])[:7] in included_yms]
            month_counts: dict[str, int] = {}
            for p in season_rows:
                ym_key = str(p["timestamp_utc"])[:7]
                month_counts[ym_key] = month_counts.get(ym_key, 0) + 1

            expected_hours_by_month = {
                ym: calendar.monthrange(yr, int(ym[5:]))[1] * 24 for ym in expected_yms
            }
            missing_yms = [ym for ym in expected_yms if ym not in included_yms]
            clipped_yms = [
                ym
                for ym in included_yms
                if month_counts.get(ym, 0) < expected_hours_by_month[ym]
            ]
            is_partial = bool(missing_yms or clipped_yms)
            expected_season_hours = sum(expected_hours_by_month.values())

            if missing_yms:
                coverage_label = (
                    f"Partial ({len(included_yms)}/{len(expected_yms)} months: "
                    f"{', '.join(included_yms)}; missing {', '.join(missing_yms)})"
                )
            elif clipped_yms:
                coverage_label = (
                    f"Partial ({len(included_yms)}/{len(expected_yms)} months, date-clipped: "
                    f"{len(season_rows)}/{expected_season_hours} hours)"
                )
            else:
                coverage_label = f"Complete ({len(included_yms)}/{len(expected_yms)} months)"

            seasonal_summaries.append(
                {
                    "season": f"{s_name} {yr}",
                    "season_name": s_name,
                    "season_months_definition": s_months_desc,
                    "year": yr,
                    "expected_months": expected_yms,
                    "included_months": included_yms,
                    "missing_months": missing_yms,
                    "is_partial": is_partial,
                    "coverage_label": coverage_label,
                    **_summarize_bucket(season_rows),
                }
            )

    correlations, regimes = _compute_weather_correlations(df_w, hourly_points)

    return {
        "weather_provenance": DataProvenance.REANALYSIS,
        "attenuation_provenance": DataProvenance.MODELLED,
        "ber_provenance": DataProvenance.MODELLED,
        "source_name": link_res["source_name"],
        "station_name": link_res["station_name"],
        "grid_latitude_deg": link_res["grid_latitude_deg"],
        "grid_longitude_deg": link_res["grid_longitude_deg"],
        "start_date": eff_start,
        "end_date": eff_end,
        "frequency_ghz": frequency_ghz,
        "elevation_deg": elevation_deg,
        "rf_clear_sky_snr_db": rf_clear_sky_snr_db,
        "fso_clear_sky_snr_db": fso_clear_sky_snr_db,
        "outage_threshold_db": outage_threshold_db,
        "available_coverage": link_res["available_coverage"],
        "loaded_months": loaded_months,
        "record_count": link_res["record_count"],
        "rf_missing_input_hours": link_res["rf_missing_input_hours"],
        "fso_missing_input_hours": link_res["fso_missing_input_hours"],
        "unavailable_seasons": unavailable_seasons,
        "assumptions": {
            **link_res["assumptions"],  # type: ignore[dict-item]
            "correlation_note": (
                "Pearson correlation r is computed only over valid paired hours and reflects linear "
                "association with modelled outputs; correlation does not establish causation."
            ),
            "partial_season_note": (
                "Partial seasons (e.g. Southwest monsoon when only June–July are validated) must not "
                "be interpreted as complete seasonal climatology or compared as equal temporal coverage."
            ),
        },
        "monthly_summaries": link_res["monthly_summaries"],
        "seasonal_summaries": seasonal_summaries,
        "weather_correlations": correlations,
        "weather_regimes": regimes,
    }
