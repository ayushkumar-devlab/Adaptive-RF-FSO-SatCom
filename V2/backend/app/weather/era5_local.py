"""Read-only loader for the verified local 168-hour Bengaluru ERA5 pilot dataset."""

from __future__ import annotations

import math
from pathlib import Path

import pandas as pd

from app.schemas import DataProvenance
from app.weather.nasa_power import WeatherSourceError
from app.weather.schemas import HourlyWeatherRecord, WeatherQueryResponse, WeatherSourceId

# Read-only reference to existing V1 pilot artifact (never modified or overwritten)
REPO_ROOT = Path(__file__).resolve().parents[4]
ERA5_PILOT_CSV = REPO_ROOT / "data" / "weather" / "processed" / "bengaluru_era5_hourly.csv"


def _opt_float(val: object) -> float | None:
    if val is None:
        return None
    try:
        f = float(val)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def load_era5_pilot_hourly(
    start_date: str,
    end_date: str,
    csv_path: Path = ERA5_PILOT_CSV,
) -> WeatherQueryResponse:
    """Load and filter the 168-hour Bengaluru ERA5 pilot CSV (2025-06-01 to 2025-06-07 UTC)."""
    if not csv_path.exists():
        raise WeatherSourceError(
            "Local ERA5 pilot CSV is not present. Expanded multi-year ERA5 data has not been downloaded."
        )

    df = pd.read_csv(csv_path)
    if "timestamp_utc" not in df.columns:
        raise WeatherSourceError("ERA5 pilot CSV is missing timestamp_utc column.")

    df["_ts"] = pd.to_datetime(df["timestamp_utc"], utc=True, errors="coerce")
    start_ts = pd.Timestamp(f"{start_date}T00:00:00Z")
    end_ts = pd.Timestamp(f"{end_date}T23:59:59Z")
    filtered = df[(df["_ts"] >= start_ts) & (df["_ts"] <= end_ts)].copy()

    if filtered.empty:
        raise WeatherSourceError(
            "No ERA5 pilot records found for that date range. Available local pilot window is 2025-06-01 to 2025-06-07 UTC (Bengaluru only)."
        )

    records: list[HourlyWeatherRecord] = []
    missing_count = 0
    for _, row in filtered.iterrows():
        rec = HourlyWeatherRecord(
            timestamp_utc=str(row["timestamp_utc"]),
            temperature_c=_opt_float(row.get("era5_temperature_2m_degC")),
            relative_humidity_pct=_opt_float(row.get("era5_relative_humidity_pct")),
            precipitation_mm_h=_opt_float(row.get("era5_total_precipitation_mm")),
            surface_pressure_pa=_opt_float(row.get("era5_surface_pressure_Pa")),
            cloud_cover_fraction=_opt_float(row.get("era5_total_cloud_cover_fraction")),
            cloud_liquid_water_kg_m2=_opt_float(row.get("era5_total_column_cloud_liquid_water_kg_m2")),
            cloud_ice_water_kg_m2=_opt_float(row.get("era5_total_column_cloud_ice_water_kg_m2")),
            water_vapour_kg_m2=_opt_float(row.get("era5_total_column_water_vapour_kg_m2")),
        )
        for v in (
            rec.temperature_c,
            rec.relative_humidity_pct,
            rec.precipitation_mm_h,
            rec.surface_pressure_pa,
            rec.cloud_cover_fraction,
            rec.cloud_liquid_water_kg_m2,
        ):
            if v is None:
                missing_count += 1
        records.append(rec)

    return WeatherQueryResponse(
        source=WeatherSourceId.ERA5_PILOT,
        provenance=DataProvenance.REANALYSIS,
        variable_provenance={
            "temperature_c": DataProvenance.REANALYSIS,
            "relative_humidity_pct": DataProvenance.REANALYSIS,
            "precipitation_mm_h": DataProvenance.REANALYSIS,
            "surface_pressure_pa": DataProvenance.REANALYSIS,
            "cloud_cover_fraction": DataProvenance.REANALYSIS,
            "cloud_liquid_water_kg_m2": DataProvenance.REANALYSIS,
            "cloud_ice_water_kg_m2": DataProvenance.REANALYSIS,
            "water_vapour_kg_m2": DataProvenance.REANALYSIS,
        },
        latitude_deg=12.97,
        longitude_deg=77.59,
        start_date=start_date,
        end_date=end_date,
        record_count=len(records),
        missing_value_count=missing_count,
        cached=True,
        variables_units={
            "temperature_c": "degC",
            "relative_humidity_pct": "% (Magnus approx.)",
            "precipitation_mm_h": "mm per hourly accumulation",
            "surface_pressure_pa": "Pa",
            "cloud_cover_fraction": "fraction (0-1)",
            "cloud_liquid_water_kg_m2": "kg/m^2 (LWP)",
            "cloud_ice_water_kg_m2": "kg/m^2",
            "water_vapour_kg_m2": "kg/m^2",
        },
        records=records,
        notes=[
            "Source: ERA5 hourly reanalysis pilot (nearest 0.25-deg grid point: 13.0N, 77.5E, 10.3 km from Bengaluru).",
            "Only the June 1-7, 2025 pilot (168 hours) is available locally; expanded 2024-2025 ERA5 data is not downloaded.",
            "ERA5 is historical reanalysis, not real-time observation or measured optical attenuation.",
        ],
    )
