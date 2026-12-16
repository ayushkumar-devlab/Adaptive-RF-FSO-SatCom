"""Historical RF, FSO, and Hybrid link performance analysis over validated ERA5 reanalysis."""

from __future__ import annotations

from datetime import datetime
import math
from pathlib import Path
from typing import Literal

import pandas as pd
from scipy.special import logsumexp

from app.propagation.optical import compute_liquid_cloud_attenuation
from app.propagation.rf_gaseous_p676 import (
    MAX_ELEVATION_DEG,
    MIN_ELEVATION_DEG,
    MIN_FREQ_GHZ,
    compute_gaseous_attenuation_p676,
)
from app.propagation.rf_itu import compute_rf_rain_attenuation
from app.schemas import DataProvenance
from app.simulator import DEFAULT_ASSUMPTIONS, compute_bpsk_awgn_ber, select_link
from app.simulator_schemas import LinkChoice, SimulationMode
from app.weather.era5_dataset_loader import (
    Era5DatasetError,
    Era5DatasetReadiness,
    Era5DatasetResult,
    get_era5_dataset_readiness,
    load_era5_multimonth_dataset,
)
from app.weather.era5_ingestor import DEFAULT_ERA5_ROOT

MAX_LINK_ANALYSIS_FREQ_GHZ = 50.0  # Intersection of P.838-3 (1-50 GHz) and P.676-13 (1-54 GHz)


def _finite_or_none(row: object, col: str, invalid_col: str | None = None) -> float | None:
    if invalid_col is not None and bool(getattr(row, invalid_col, False)):
        return None
    val = getattr(row, col, None)
    if val is None or pd.isna(val):
        return None
    fval = float(val)
    return fval if pd.notna(fval) else None


def _opt_mean(values: list[float], digits: int = 4) -> float | None:
    if not values:
        return None
    return round(sum(values) / len(values), digits)


def _opt_max(values: list[float], digits: int = 4) -> float | None:
    if not values:
        return None
    return round(max(values), digits)


def _log10_arithmetic_mean_ber(log10_bers: list[float], digits: int = 4) -> float | None:
    """Return log10(mean(BER)) computed stably via logsumexp over hourly log10(BER) values."""
    if not log10_bers:
        return None
    ln_10 = math.log(10.0)
    ln_bers = [v * ln_10 for v in log10_bers]
    log_mean_ln = float(logsumexp(ln_bers)) - math.log(len(log10_bers))
    return round(log_mean_ln / ln_10, digits)


def _outage_pct(outage_hours: int, valid_hours: int) -> float | None:
    if valid_hours <= 0:
        return None
    return round((outage_hours / valid_hours) * 100.0, 2)


def analyze_era5_historical_links(
    start_date: str = "2024-01-01",
    end_date: str = "2024-07-31",
    frequency_ghz: float = 20.0,
    elevation_deg: float = 45.0,
    rf_clear_sky_snr_db: float = 18.0,
    fso_clear_sky_snr_db: float = 26.0,
    outage_threshold_db: float = 10.0,
    granularity: Literal["hourly", "monthly"] = "monthly",
    hysteresis_margin_db: float = 1.5,
    root_dir: Path = DEFAULT_ERA5_ROOT,
    preloaded_dataset: Era5DatasetResult | None = None,
    preloaded_readiness: Era5DatasetReadiness | None = None,
) -> dict[str, object]:
    """Evaluate RF, FSO, and Hybrid link performance over validated local ERA5 hours."""
    try:
        datetime.strptime(start_date, "%Y-%m-%d")
        datetime.strptime(end_date, "%Y-%m-%d")
    except ValueError as exc:
        raise ValueError(f"Dates must be valid YYYY-MM-DD calendar dates: {exc}") from exc

    if start_date > end_date:
        raise ValueError("start_date must be <= end_date.")
    if not (MIN_FREQ_GHZ <= frequency_ghz <= MAX_LINK_ANALYSIS_FREQ_GHZ):
        raise ValueError(
            f"frequency_ghz must be in [{MIN_FREQ_GHZ}, {MAX_LINK_ANALYSIS_FREQ_GHZ}] GHz "
            "(intersection of ITU-R P.838-3 and P.676-13)."
        )
    if not (MIN_ELEVATION_DEG <= elevation_deg <= MAX_ELEVATION_DEG):
        raise ValueError(
            f"elevation_deg must be in [{MIN_ELEVATION_DEG}, {MAX_ELEVATION_DEG}] degrees."
        )

    readiness = preloaded_readiness if preloaded_readiness is not None else get_era5_dataset_readiness(root_dir=root_dir)
    if not readiness.manifest_accessible or readiness.validated_months == 0:
        raise Era5DatasetError("No validated ERA5 months are currently available.")

    dataset = (
        preloaded_dataset
        if preloaded_dataset is not None
        else load_era5_multimonth_dataset(
            root_dir=root_dir,
            start_month=start_date[:7],
            end_month=end_date[:7],
            strict=True,
        )
    )

    df = dataset.dataframe.copy()
    ts = pd.to_datetime(df["timestamp_utc"], utc=True)
    start_ts = pd.Timestamp(f"{start_date}T00:00:00Z")
    end_ts = pd.Timestamp(f"{end_date}T23:59:59Z")
    df = df.loc[(ts >= start_ts) & (ts <= end_ts)].copy()
    if df.empty:
        raise Era5DatasetError(f"No ERA5 records found between {start_date} and {end_date}.")

    lat_deg = float(dataset.metadata.grid_latitude_deg)
    current_link: LinkChoice | None = None

    hourly_points: list[dict[str, object]] = []
    month_buckets: dict[str, list[dict[str, object]]] = {}

    rf_missing_hours = 0
    fso_missing_hours = 0
    total_switches = 0

    for row in df.itertuples(index=False):
        ts_str = str(row.timestamp_utc)
        ym = ts_str[:7]

        precip_mm_h = _finite_or_none(
            row, "era5_total_precipitation_mm", "era5_total_precipitation_mm_invalid"
        )
        temp_c = _finite_or_none(row, "era5_temperature_2m_degC", "era5_temperature_2m_degC_invalid")
        pressure_pa = _finite_or_none(
            row, "era5_surface_pressure_Pa", "era5_surface_pressure_Pa_invalid"
        )
        rh_pct = _finite_or_none(
            row, "era5_relative_humidity_pct", "era5_relative_humidity_invalid"
        )
        lwp_kg_m2 = _finite_or_none(
            row,
            "era5_total_column_cloud_liquid_water_kg_m2",
            "era5_total_column_cloud_liquid_water_kg_m2_invalid",
        )

        # RF: ITU-R P.838-3 rain + ITU-R P.676-13 gaseous (never zero-fill missing inputs)
        rain_res = compute_rf_rain_attenuation(
            rain_rate_mm_h=precip_mm_h,
            frequency_ghz=frequency_ghz,
            elevation_deg=elevation_deg,
            latitude_deg=lat_deg,
            polarization="C",
        )
        gas_res = compute_gaseous_attenuation_p676(
            frequency_ghz=frequency_ghz,
            elevation_deg=elevation_deg,
            temperature_c=temp_c,
            surface_pressure_pa=pressure_pa,
            relative_humidity_pct=rh_pct,
        )

        rf_rain_db = rain_res.attenuation_db if rain_res is not None else None
        rf_gas_db = gas_res.total_gaseous_attenuation_db if gas_res is not None else None
        if rf_rain_db is not None and rf_gas_db is not None:
            rf_total_atten_db: float | None = round(rf_rain_db + rf_gas_db, 4)
            rf_eff_snr_db: float | None = round(rf_clear_sky_snr_db - rf_total_atten_db, 4)
            rf_ber, rf_log10_ber, _ = compute_bpsk_awgn_ber(rf_eff_snr_db)
            rf_log10_ber = round(rf_log10_ber, 4)
        else:
            rf_total_atten_db = None
            rf_eff_snr_db = None
            rf_ber = None
            rf_log10_ber = None
            rf_missing_hours += 1

        # FSO: 1550 nm liquid-cloud model from LWP only (never from total cloud cover)
        if lwp_kg_m2 is not None:
            opt_res = compute_liquid_cloud_attenuation(
                lwp_kg_m2=lwp_kg_m2,
                elevation_deg=elevation_deg,
            )
            fso_atten_db: float | None = opt_res.slant_attenuation_db
            fso_eff_snr_db: float | None = round(fso_clear_sky_snr_db - fso_atten_db, 4)
            fso_ber, fso_log10_ber, _ = compute_bpsk_awgn_ber(fso_eff_snr_db)
            fso_log10_ber = round(fso_log10_ber, 4)
            fso_ms_regime = opt_res.multiple_scattering_regime
        else:
            fso_atten_db = None
            fso_eff_snr_db = None
            fso_ber = None
            fso_log10_ber = None
            fso_ms_regime = False
            fso_missing_hours += 1

        selected_link, switched, reason = select_link(
            mode=SimulationMode.HYBRID,
            rf_available=rf_eff_snr_db is not None,
            rf_eff_db=rf_eff_snr_db if rf_eff_snr_db is not None else -999.0,
            fso_available=fso_eff_snr_db is not None,
            fso_eff_db=fso_eff_snr_db if fso_eff_snr_db is not None else -999.0,
            threshold_db=outage_threshold_db,
            hysteresis_db=hysteresis_margin_db,
            min_hold_time_s=0.0,
            current_link=current_link,
            hold_elapsed_s=3600.0,
        )
        if switched:
            total_switches += 1
        current_link = selected_link if selected_link in ("RF", "FSO") else None

        if selected_link == "RF" and rf_eff_snr_db is not None:
            hybrid_eff_snr_db: float | None = rf_eff_snr_db
            hybrid_ber = rf_ber
            hybrid_log10_ber = rf_log10_ber
        elif selected_link == "FSO" and fso_eff_snr_db is not None:
            hybrid_eff_snr_db = fso_eff_snr_db
            hybrid_ber = fso_ber
            hybrid_log10_ber = fso_log10_ber
        else:
            hybrid_eff_snr_db = None
            hybrid_ber = None
            hybrid_log10_ber = None

        rec = {
            "timestamp_utc": ts_str,
            "rf_rain_attenuation_db": rf_rain_db,
            "rf_gaseous_attenuation_db": rf_gas_db,
            "rf_total_attenuation_db": rf_total_atten_db,
            "fso_cloud_attenuation_db": fso_atten_db,
            "fso_multiple_scattering_regime": fso_ms_regime,
            "rf_effective_snr_db": rf_eff_snr_db,
            "fso_effective_snr_db": fso_eff_snr_db,
            "hybrid_effective_snr_db": hybrid_eff_snr_db,
            "rf_theoretical_ber": rf_ber,
            "rf_theoretical_log10_ber": rf_log10_ber,
            "fso_theoretical_ber": fso_ber,
            "fso_theoretical_log10_ber": fso_log10_ber,
            "hybrid_theoretical_ber": hybrid_ber,
            "hybrid_theoretical_log10_ber": hybrid_log10_ber,
            "selected_link": selected_link,
            "switched": switched,
            "decision_reason": reason,
            "rf_outage": rf_eff_snr_db is not None and rf_eff_snr_db < outage_threshold_db,
            "fso_outage": fso_eff_snr_db is not None and fso_eff_snr_db < outage_threshold_db,
            "hybrid_outage": hybrid_eff_snr_db is not None and hybrid_eff_snr_db < outage_threshold_db,
            "rf_inputs_available": rf_eff_snr_db is not None,
            "fso_inputs_available": fso_eff_snr_db is not None,
        }
        month_buckets.setdefault(ym, []).append(rec)
        if granularity == "hourly":
            hourly_points.append(rec)

    monthly_summaries: list[dict[str, object]] = []
    for ym in sorted(month_buckets.keys()):
        rows_m = month_buckets[ym]
        rf_attens = [r["rf_total_attenuation_db"] for r in rows_m if r["rf_total_attenuation_db"] is not None]
        fso_attens = [r["fso_cloud_attenuation_db"] for r in rows_m if r["fso_cloud_attenuation_db"] is not None]
        rf_snrs = [r["rf_effective_snr_db"] for r in rows_m if r["rf_effective_snr_db"] is not None]
        fso_snrs = [r["fso_effective_snr_db"] for r in rows_m if r["fso_effective_snr_db"] is not None]
        hyb_snrs = [r["hybrid_effective_snr_db"] for r in rows_m if r["hybrid_effective_snr_db"] is not None]
        rf_lbers = [r["rf_theoretical_log10_ber"] for r in rows_m if r["rf_theoretical_log10_ber"] is not None]
        fso_lbers = [r["fso_theoretical_log10_ber"] for r in rows_m if r["fso_theoretical_log10_ber"] is not None]
        hyb_lbers = [r["hybrid_theoretical_log10_ber"] for r in rows_m if r["hybrid_theoretical_log10_ber"] is not None]

        rf_outage_hours = sum(1 for r in rows_m if r["rf_outage"])
        fso_outage_hours = sum(1 for r in rows_m if r["fso_outage"])
        hybrid_outage_hours = sum(1 for r in rows_m if r["hybrid_outage"])

        monthly_summaries.append(
            {
                "month": ym,
                "record_count": len(rows_m),
                "rf_valid_hours": len(rf_snrs),
                "rf_missing_hours": len(rows_m) - len(rf_snrs),
                "fso_valid_hours": len(fso_snrs),
                "fso_missing_hours": len(rows_m) - len(fso_snrs),
                "hybrid_valid_hours": len(hyb_snrs),
                "hybrid_missing_hours": len(rows_m) - len(hyb_snrs),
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
                "rf_outage_hours": rf_outage_hours,
                "fso_outage_hours": fso_outage_hours,
                "hybrid_outage_hours": hybrid_outage_hours,
                "rf_outage_pct": _outage_pct(rf_outage_hours, len(rf_snrs)),
                "fso_outage_pct": _outage_pct(fso_outage_hours, len(fso_snrs)),
                "hybrid_outage_pct": _outage_pct(hybrid_outage_hours, len(hyb_snrs)),
                "rf_selected_hours": sum(1 for r in rows_m if r["selected_link"] == "RF"),
                "fso_selected_hours": sum(1 for r in rows_m if r["selected_link"] == "FSO"),
                "none_selected_hours": sum(1 for r in rows_m if r["selected_link"] == "NONE"),
                "hybrid_switches": sum(1 for r in rows_m if r["switched"]),
            }
        )

    avail_start = readiness.first_timestamp_utc[:7] if readiness.first_timestamp_utc else None
    avail_end = readiness.last_timestamp_utc[:7] if readiness.last_timestamp_utc else None

    return {
        "weather_provenance": DataProvenance.REANALYSIS,
        "attenuation_provenance": DataProvenance.MODELLED,
        "ber_provenance": DataProvenance.MODELLED,
        "source_name": "ECMWF ERA5 Single Levels (reanalysis-era5-single-levels)",
        "station_name": dataset.metadata.station_name,
        "grid_latitude_deg": dataset.metadata.grid_latitude_deg,
        "grid_longitude_deg": dataset.metadata.grid_longitude_deg,
        "start_date": start_date,
        "end_date": end_date,
        "granularity": granularity,
        "frequency_ghz": frequency_ghz,
        "elevation_deg": elevation_deg,
        "rf_clear_sky_snr_db": rf_clear_sky_snr_db,
        "fso_clear_sky_snr_db": fso_clear_sky_snr_db,
        "outage_threshold_db": outage_threshold_db,
        "hysteresis_margin_db": hysteresis_margin_db,
        "available_coverage": {
            "start_month": avail_start,
            "end_month": avail_end,
            "first_timestamp_utc": readiness.first_timestamp_utc,
            "last_timestamp_utc": readiness.last_timestamp_utc,
            "validated_months": readiness.validated_months,
            "available_hourly_records": readiness.available_hourly_records,
        },
        "loaded_months": dataset.metadata.loaded_months,
        "record_count": int(len(df)),
        "rf_missing_input_hours": rf_missing_hours,
        "fso_missing_input_hours": fso_missing_hours,
        "total_hybrid_switches": total_switches,
        "assumptions": {
            "ber_model": DEFAULT_ASSUMPTIONS.modulation,
            "channel_model": DEFAULT_ASSUMPTIONS.channel_model,
            "ber_label": "Theoretical coherent BPSK/AWGN BER (modelled, uncoded; not measured satellite BER)",
            "precipitation_proxy_note": (
                "ERA5 hourly total precipitation (mm/h) is used as a reanalysis precipitation-rate proxy "
                "for ITU-R P.838-3, not measured instantaneous rainfall intensity."
            ),
            "p618_statistical_status": (
                "Unavailable — statistical link availability per ITU-R P.618-14 requires climatological "
                "R0.01 and exceedance probability; hourly reanalysis is not statistical availability."
            ),
            "excluded_effects": [
                "Atmospheric optical turbulence / scintillation",
                "Pointing, acquisition, and tracking (PAT) errors",
                "Forward error correction (FEC) coding gain",
                "Hardware impairments, amplifier nonlinearity, and phase noise",
                "Ice-cloud extinction, aerosols, and fog",
            ],
        },
        "monthly_summaries": monthly_summaries,
        "hourly_points": hourly_points,
    }
