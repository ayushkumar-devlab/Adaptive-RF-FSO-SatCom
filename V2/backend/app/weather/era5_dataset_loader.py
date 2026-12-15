"""Manifest-driven read-only loader for validated multi-month ERA5 datasets."""

from __future__ import annotations

import calendar
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

import pandas as pd

from app.schemas import DataProvenance
from app.weather.era5_ingestor import DEFAULT_ERA5_ROOT, get_month_paths

REQUIRED_PROCESSED_COLUMNS = (
    "timestamp_utc",
    "station_name",
    "grid_latitude_deg",
    "grid_longitude_deg",
    "era5_total_cloud_cover_fraction",
    "era5_total_precipitation_mm",
    "era5_total_column_cloud_liquid_water_kg_m2",
    "era5_total_column_cloud_ice_water_kg_m2",
    "era5_temperature_2m_degC",
    "era5_dewpoint_temperature_2m_degC",
    "era5_surface_pressure_Pa",
    "era5_total_column_water_vapour_kg_m2",
    "era5_relative_humidity_pct",
)

VARIABLES_UNITS: dict[str, str] = {
    "era5_total_cloud_cover_fraction": "fraction (0-1)",
    "era5_total_precipitation_mm": "mm per hourly accumulation",
    "era5_total_column_cloud_liquid_water_kg_m2": "kg/m^2 (LWP)",
    "era5_total_column_cloud_ice_water_kg_m2": "kg/m^2",
    "era5_temperature_2m_degC": "degC",
    "era5_dewpoint_temperature_2m_degC": "degC",
    "era5_surface_pressure_Pa": "Pa",
    "era5_total_column_water_vapour_kg_m2": "kg/m^2",
    "era5_relative_humidity_pct": "% (Magnus approx.)",
}


class Era5DatasetError(RuntimeError):
    """Raised when the manifest or monthly ERA5 datasets fail validation."""


@dataclass(frozen=True)
class Era5DatasetMetadata:
    provenance: DataProvenance
    dataset: str
    station_name: str
    grid_latitude_deg: float
    grid_longitude_deg: float
    loaded_months: list[str]
    missing_months: list[str]
    row_count: int
    first_timestamp_utc: str | None
    last_timestamp_utc: str | None
    continuous_hourly: bool
    missing_intervals: list[dict[str, str]]
    total_missing_values: int
    variables_units: dict[str, str]
    validation_status: str


@dataclass(frozen=True)
class Era5DatasetResult:
    dataframe: pd.DataFrame
    metadata: Era5DatasetMetadata


@dataclass(frozen=True)
class Era5DatasetReadiness:
    manifest_accessible: bool
    validated_months: int
    available_hourly_records: int | None
    first_timestamp_utc: str | None
    last_timestamp_utc: str | None
    readiness_status: str


def _read_manifest(root_dir: Path) -> tuple[dict, str | None]:
    """Read retrieval_manifest.json and return (manifest_dict, error_kind)."""
    manifest_path = root_dir / "retrieval_manifest.json"
    if not manifest_path.exists():
        return {}, "missing"

    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}, "invalid_json"

    if not isinstance(manifest, dict):
        return {}, "invalid_schema"

    completed_map = manifest.get("completed_months")
    if not isinstance(completed_map, dict):
        return {}, "invalid_schema"

    return manifest, None


def _resolve_processed_csv(root_dir: Path, ym: str, entry: dict) -> Path:
    rel_csv = entry.get("processed_csv")
    return (root_dir / rel_csv) if rel_csv else get_month_paths(ym, root_dir).processed_csv


def get_era5_dataset_readiness(root_dir: Path = DEFAULT_ERA5_ROOT) -> Era5DatasetReadiness:
    """Return lightweight local ERA5 dataset readiness from the manifest without loading CSVs."""
    manifest, err = _read_manifest(root_dir)
    completed_map = manifest.get("completed_months", {})
    if err == "missing":
        return Era5DatasetReadiness(
            manifest_accessible=False,
            validated_months=0,
            available_hourly_records=0,
            first_timestamp_utc=None,
            last_timestamp_utc=None,
            readiness_status="unavailable",
        )
    if err is not None:
        return Era5DatasetReadiness(
            manifest_accessible=False,
            validated_months=0,
            available_hourly_records=0,
            first_timestamp_utc=None,
            last_timestamp_utc=None,
            readiness_status="error",
        )

    completed_entries = [
        (ym, entry)
        for ym, entry in sorted(completed_map.items())
        if isinstance(entry, dict) and entry.get("status") == "completed"
    ]
    if not completed_entries:
        return Era5DatasetReadiness(
            manifest_accessible=True,
            validated_months=0,
            available_hourly_records=0,
            first_timestamp_utc=None,
            last_timestamp_utc=None,
            readiness_status="empty",
        )

    validated_count = 0
    missing_csv_count = 0
    total_records: int | None = 0
    first_ts: str | None = None
    last_ts: str | None = None

    for ym, entry in completed_entries:
        if not _resolve_processed_csv(root_dir, ym, entry).exists():
            missing_csv_count += 1
            continue

        validated_count += 1
        row_count = entry.get("row_count")
        if isinstance(row_count, int) and not isinstance(row_count, bool) and row_count >= 0:
            if total_records is not None:
                total_records += row_count
        else:
            total_records = None

        entry_first = entry.get("first_timestamp_utc")
        if isinstance(entry_first, str) and entry_first:
            first_ts = entry_first if first_ts is None else min(first_ts, entry_first)

        entry_last = entry.get("last_timestamp_utc")
        if isinstance(entry_last, str) and entry_last:
            last_ts = entry_last if last_ts is None else max(last_ts, entry_last)

    if validated_count == 0:
        status = "degraded"
        total_records = 0
    elif missing_csv_count > 0:
        status = "degraded"
    else:
        status = "ready"

    return Era5DatasetReadiness(
        manifest_accessible=True,
        validated_months=validated_count,
        available_hourly_records=total_records,
        first_timestamp_utc=first_ts,
        last_timestamp_utc=last_ts,
        readiness_status=status,
    )


def _validate_month_str(ym: str) -> None:
    if len(ym) != 7 or ym[4] != "-" or not (ym[:4].isdigit() and ym[5:].isdigit()):
        raise ValueError(f"Month must be YYYY-MM, got {ym!r}")
    m_num = int(ym[5:])
    if m_num < 1 or m_num > 12:
        raise ValueError(f"Invalid month number in {ym!r}")


def _expand_month_range(start_month: str, end_month: str) -> list[str]:
    _validate_month_str(start_month)
    _validate_month_str(end_month)
    if start_month > end_month:
        raise ValueError(f"start_month ({start_month}) must be <= end_month ({end_month}).")
    sy, sm = int(start_month[:4]), int(start_month[5:])
    ey, em = int(end_month[:4]), int(end_month[5:])
    out: list[str] = []
    y, m = sy, sm
    while (y, m) <= (ey, em):
        out.append(f"{y:04d}-{m:02d}")
        m += 1
        if m > 12:
            m = 1
            y += 1
    return out


def load_era5_multimonth_dataset(
    root_dir: Path = DEFAULT_ERA5_ROOT,
    year: int | None = None,
    start_month: str | None = None,
    end_month: str | None = None,
    months: Sequence[str] | None = None,
    strict: bool = True,
) -> Era5DatasetResult:
    """Discover completed ERA5 months via retrieval_manifest.json and load into one DataFrame.

    Never modifies raw ZIPs, processed CSVs, or the manifest, and never fills missing
    weather values with zero.
    """
    manifest, err = _read_manifest(root_dir)
    if err == "missing":
        raise Era5DatasetError(f"Retrieval manifest not found: {root_dir / 'retrieval_manifest.json'}")
    if err == "invalid_json":
        raise Era5DatasetError(f"Invalid JSON in retrieval manifest {root_dir / 'retrieval_manifest.json'}")
    if err is not None:
        raise Era5DatasetError("Manifest is missing a valid 'completed_months' object.")
    completed_map = manifest["completed_months"]

    # Filter to entries explicitly marked completed
    validated_available = sorted(
        ym
        for ym, entry in completed_map.items()
        if isinstance(entry, dict) and entry.get("status") == "completed"
    )

    if months is not None:
        for ym in months:
            _validate_month_str(ym)
        requested_months = sorted(dict.fromkeys(months))
    elif start_month is not None or end_month is not None:
        if start_month is None or end_month is None:
            raise ValueError("Both start_month and end_month must be provided together.")
        requested_months = _expand_month_range(start_month, end_month)
    elif year is not None:
        prefix = f"{year:04d}-"
        requested_months = [ym for ym in validated_available if ym.startswith(prefix)]
        if not requested_months:
            requested_months = [f"{year:04d}-{m:02d}" for m in range(1, 13)]
    else:
        requested_months = validated_available

    missing_months = [ym for ym in requested_months if ym not in validated_available]
    if missing_months and strict:
        raise Era5DatasetError(
            f"Requested ERA5 months are missing or not marked completed in manifest: {missing_months}"
        )

    months_to_load = [ym for ym in requested_months if ym in validated_available]
    if not months_to_load:
        raise Era5DatasetError("No completed and validated ERA5 months found matching the selection.")

    frames: list[pd.DataFrame] = []
    for ym in months_to_load:
        csv_path = _resolve_processed_csv(root_dir, ym, completed_map[ym])
        if not csv_path.exists():
            raise Era5DatasetError(f"Processed CSV listed in manifest does not exist: {csv_path}")

        df = pd.read_csv(csv_path)
        missing_cols = [c for c in REQUIRED_PROCESSED_COLUMNS if c not in df.columns]
        if missing_cols:
            raise Era5DatasetError(f"{ym}: missing required columns {missing_cols}")

        ts = pd.to_datetime(df["timestamp_utc"], utc=True, errors="coerce")
        if ts.isna().any():
            raise Era5DatasetError(f"{ym}: contains invalid UTC timestamps.")
        if ts.duplicated().any():
            raise Era5DatasetError(f"{ym}: contains duplicate timestamps.")

        y_int, m_int = int(ym[:4]), int(ym[5:])
        expected_rows = calendar.monthrange(y_int, m_int)[1] * 24
        if len(df) != expected_rows and strict:
            raise Era5DatasetError(
                f"{ym}: expected {expected_rows} hourly rows, found {len(df)}."
            )

        df = df.copy()
        df["_ts"] = ts
        frames.append(df)

    combined = pd.concat(frames, ignore_index=True).sort_values("_ts").reset_index(drop=True)
    if combined["_ts"].duplicated().any():
        raise Era5DatasetError("Duplicate timestamps found across merged monthly ERA5 datasets.")

    diffs = combined["_ts"].diff()
    gap_mask = diffs.notna() & (diffs != pd.Timedelta(hours=1))
    missing_intervals: list[dict[str, str]] = []
    if gap_mask.any():
        for idx in combined.index[gap_mask]:
            missing_intervals.append(
                {
                    "gap_start_utc": str(combined.loc[idx - 1, "timestamp_utc"]),
                    "gap_end_utc": str(combined.loc[idx, "timestamp_utc"]),
                }
            )
        if strict:
            raise Era5DatasetError(
                f"Hourly timestamp discontinuity detected: {missing_intervals}"
            )

    combined = combined.drop(columns=["_ts"])
    data_cols = [c for c in VARIABLES_UNITS if c in combined.columns]
    total_missing_values = int(combined[data_cols].isna().sum().sum())

    grid_lat = float(combined["grid_latitude_deg"].iloc[0])
    grid_lon = float(combined["grid_longitude_deg"].iloc[0])
    station_name = str(combined["station_name"].iloc[0])

    metadata = Era5DatasetMetadata(
        provenance=DataProvenance.REANALYSIS,
        dataset=str(manifest.get("dataset", "reanalysis-era5-single-levels")),
        station_name=station_name,
        grid_latitude_deg=grid_lat,
        grid_longitude_deg=grid_lon,
        loaded_months=months_to_load,
        missing_months=missing_months,
        row_count=len(combined),
        first_timestamp_utc=str(combined["timestamp_utc"].iloc[0]),
        last_timestamp_utc=str(combined["timestamp_utc"].iloc[-1]),
        continuous_hourly=len(missing_intervals) == 0,
        missing_intervals=missing_intervals,
        total_missing_values=total_missing_values,
        variables_units=dict(VARIABLES_UNITS),
        validation_status=(
            "validated"
            if not missing_months and not missing_intervals
            else "partial_with_gaps"
        ),
    )
    return Era5DatasetResult(dataframe=combined, metadata=metadata)
