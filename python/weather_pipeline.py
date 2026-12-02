"""ERA5 retrieval and offline preprocessing for the Bengaluru station."""

from __future__ import annotations

import calendar
import json
import math
import os
import re
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Iterable

import numpy as np
import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "config" / "era5_bengaluru.json"
PROCESSING_VERSION = "1.0.0"
CDS_DATASET = "reanalysis-era5-single-levels"
CDS_API_URL = "https://cds.climate.copernicus.eu/api"
DEFAULT_CDS_RC = Path(r"D:\CDS_Config\.cdsapirc")


class WeatherPipelineError(RuntimeError):
    """Raised when weather retrieval or validation cannot safely continue."""


@dataclass(frozen=True)
class VariableSpec:
    dataset_name: str
    raw_unit: str
    aliases: tuple[str, ...]
    processed_column: str
    processed_unit: str
    lower_bound: float | None = None
    upper_bound: float | None = None


VARIABLE_SPECS: tuple[VariableSpec, ...] = (
    VariableSpec(
        "total_cloud_cover",
        "1 (fraction)",
        ("tcc", "total_cloud_cover"),
        "era5_total_cloud_cover_fraction",
        "1 (fraction)",
        0.0,
        1.0,
    ),
    VariableSpec(
        "total_precipitation",
        "m (hourly accumulation)",
        ("tp", "total_precipitation"),
        "era5_total_precipitation_mm",
        "mm per hour (from m per hourly accumulation)",
        0.0,
    ),
    VariableSpec(
        "total_column_cloud_liquid_water",
        "kg m-2",
        ("tclw", "total_column_cloud_liquid_water"),
        "era5_total_column_cloud_liquid_water_kg_m2",
        "kg m-2",
        0.0,
    ),
    VariableSpec(
        "total_column_cloud_ice_water",
        "kg m-2",
        ("tciw", "total_column_cloud_ice_water"),
        "era5_total_column_cloud_ice_water_kg_m2",
        "kg m-2",
        0.0,
    ),
    VariableSpec(
        "2m_temperature",
        "K",
        ("t2m", "2m_temperature"),
        "era5_temperature_2m_degC",
        "degC",
        150.0,
        350.0,
    ),
    VariableSpec(
        "2m_dewpoint_temperature",
        "K",
        ("d2m", "2m_dewpoint_temperature"),
        "era5_dewpoint_temperature_2m_degC",
        "degC",
        150.0,
        350.0,
    ),
    VariableSpec(
        "surface_pressure",
        "Pa",
        ("sp", "surface_pressure"),
        "era5_surface_pressure_Pa",
        "Pa",
        0.0,
    ),
    VariableSpec(
        "total_column_water_vapour",
        "kg m-2",
        ("tcwv", "total_column_water_vapour"),
        "era5_total_column_water_vapour_kg_m2",
        "kg m-2",
        0.0,
    ),
)

SPEC_BY_NAME = {spec.dataset_name: spec for spec in VARIABLE_SPECS}
REQUIRED_METADATA_KEYS = {
    "source",
    "dataset",
    "retrieval_timestamp_utc",
    "requested_coordinates",
    "selected_grid_point",
    "date_range_utc",
    "temporal_resolution_hours",
    "variables",
    "row_count",
    "missing_values_per_variable",
    "invalid_values_per_variable",
    "rows_dropped",
    "hourly_continuity",
    "processing_version",
}


def _parse_utc_date(value: str, field_name: str) -> date:
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError) as exc:
        raise WeatherPipelineError(
            f"{field_name} must be an ISO date in YYYY-MM-DD format."
        ) from exc


def validate_config(
    config: dict[str, Any],
    allow_multi_year_override: bool = False,
) -> tuple[date, date]:
    required_top_level = {
        "station",
        "bounding_box_margin_deg",
        "date_range_utc",
        "dataset",
        "variables",
        "output_directories",
    }
    missing = sorted(required_top_level - config.keys())
    if missing:
        raise WeatherPipelineError(f"Configuration is missing fields: {missing}")
    if config["dataset"] != CDS_DATASET:
        raise WeatherPipelineError(
            f"Only {CDS_DATASET!r} is supported, got {config['dataset']!r}."
        )

    station = config["station"]
    for key in ("name", "latitude_deg", "longitude_deg"):
        if key not in station:
            raise WeatherPipelineError(f"station.{key} is required.")
    latitude = float(station["latitude_deg"])
    longitude = float(station["longitude_deg"])
    if not math.isfinite(latitude) or not -90 <= latitude <= 90:
        raise WeatherPipelineError("station.latitude_deg must be between -90 and 90.")
    if not math.isfinite(longitude) or not -180 <= longitude <= 180:
        raise WeatherPipelineError("station.longitude_deg must be between -180 and 180.")

    margin = float(config["bounding_box_margin_deg"])
    if not math.isfinite(margin) or not 0 < margin <= 5:
        raise WeatherPipelineError(
            "bounding_box_margin_deg must be greater than 0 and no more than 5."
        )
    date_range = config["date_range_utc"]
    start = _parse_utc_date(date_range.get("start_date"), "date_range_utc.start_date")
    end = _parse_utc_date(date_range.get("end_date"), "date_range_utc.end_date")
    if end < start:
        raise WeatherPipelineError("date_range_utc.end_date precedes start_date.")
    spans_years = start.year != end.year
    if (
        spans_years
        and not config.get("allow_multi_year_downloads", False)
        and not allow_multi_year_override
    ):
        raise WeatherPipelineError(
            "Multi-year retrieval is disabled until the configured small test-period "
            "download succeeds. After verifying it, set allow_multi_year_downloads "
            "to true or pass --allow-multiple-years."
        )

    variables = config["variables"]
    if not isinstance(variables, list) or not variables:
        raise WeatherPipelineError("variables must be a non-empty list.")
    unsupported = sorted(set(variables) - set(SPEC_BY_NAME))
    if unsupported:
        raise WeatherPipelineError(
            f"Unsupported ERA5 single-level variables: {unsupported}"
        )
    if len(variables) != len(set(variables)):
        raise WeatherPipelineError("variables contains duplicate names.")
    output_directories = config["output_directories"]
    if not {"raw", "processed"} <= output_directories.keys():
        raise WeatherPipelineError(
            "output_directories must define both 'raw' and 'processed'."
        )
    return start, end


def load_config(path: Path | str = DEFAULT_CONFIG_PATH) -> dict[str, Any]:
    config_path = Path(path)
    try:
        config = json.loads(config_path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise WeatherPipelineError(f"Cannot read config file: {config_path}") from exc
    except json.JSONDecodeError as exc:
        raise WeatherPipelineError(f"Invalid JSON config file: {config_path}") from exc
    validate_config(config)
    return config


def _resolve_project_path(value: str) -> Path:
    path = Path(value)
    return path if path.is_absolute() else PROJECT_ROOT / path


def haversine_distance_km(
    latitude_a_deg: float,
    longitude_a_deg: float,
    latitude_b_deg: float,
    longitude_b_deg: float,
) -> float:
    """Great-circle distance in km between two latitude/longitude points."""
    earth_radius_km = 6371.0088
    lat_a = math.radians(latitude_a_deg)
    lat_b = math.radians(latitude_b_deg)
    delta_lat = lat_b - lat_a
    delta_lon = math.radians(longitude_b_deg - longitude_a_deg)
    value = (
        math.sin(delta_lat / 2) ** 2
        + math.cos(lat_a) * math.cos(lat_b) * math.sin(delta_lon / 2) ** 2
    )
    return 2 * earth_radius_km * math.asin(math.sqrt(min(1.0, value)))


def _month_intervals(start: date, end: date) -> Iterable[tuple[int, int, list[str]]]:
    year, month = start.year, start.month
    while (year, month) <= (end.year, end.month):
        first_day = start.day if (year, month) == (start.year, start.month) else 1
        last_day = (
            end.day
            if (year, month) == (end.year, end.month)
            else calendar.monthrange(year, month)[1]
        )
        yield year, month, [f"{day:02d}" for day in range(first_day, last_day + 1)]
        if month == 12:
            year, month = year + 1, 1
        else:
            month += 1


def build_monthly_requests(
    config: dict[str, Any],
    allow_multi_year_override: bool = False,
) -> list[tuple[str, dict[str, Any], Path]]:
    """Build exact, resumable month-sized CDS requests for the configured range."""
    start, end = validate_config(config, allow_multi_year_override)
    station = config["station"]
    margin = float(config["bounding_box_margin_deg"])
    raw_dir = _resolve_project_path(config["output_directories"]["raw"])
    area = [
        round(float(station["latitude_deg"]) + margin, 4),
        round(float(station["longitude_deg"]) - margin, 4),
        round(float(station["latitude_deg"]) - margin, 4),
        round(float(station["longitude_deg"]) + margin, 4),
    ]
    requests = []
    for year, month, days in _month_intervals(start, end):
        request = {
            "product_type": ["reanalysis"],
            "variable": config["variables"],
            "year": [str(year)],
            "month": [f"{month:02d}"],
            "day": days,
            "time": [f"{hour:02d}:00" for hour in range(24)],
            "area": area,
            "data_format": "netcdf",
            "download_format": "unarchived",
        }
        filename = f"bengaluru_era5_{year}-{month:02d}.nc"
        requests.append((CDS_DATASET, request, raw_dir / filename))
    return requests


def _read_cds_credentials() -> tuple[str, str] | None:
    url = os.environ.get("CDSAPI_URL", "").strip()
    key = os.environ.get("CDSAPI_KEY", "").strip()
    if url or key:
        return (url, key) if url and key else None

    credentials_path = Path(os.environ.get("CDSAPI_RC", str(DEFAULT_CDS_RC)))
    try:
        lines = credentials_path.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        reason = exc.strerror or "access failed"
        raise WeatherPipelineError(
            f"Unable to read CDS API credentials file '{credentials_path}': {reason}."
        ) from exc
    except UnicodeError as exc:
        raise WeatherPipelineError(
            f"CDS API credentials file '{credentials_path}' is not valid UTF-8."
        ) from exc

    fields: dict[str, str] = {}
    for line in lines:
        name, separator, value = line.partition(":")
        if separator and name.strip().lower() in {"url", "key"} and value.strip():
            fields[name.strip().lower()] = value.strip()
    url = fields.get("url", "")
    key = fields.get("key", "")
    return (url, key) if url and key else None


def cds_credentials_available() -> bool:
    """Check credential presence without returning or logging secret values."""
    try:
        return _read_cds_credentials() is not None
    except WeatherPipelineError:
        return False


def _make_cds_client() -> Any:
    credentials = _read_cds_credentials()
    if credentials is None:
        raise WeatherPipelineError(
            "CDS API credentials are unavailable. Set both CDSAPI_URL and "
            "CDSAPI_KEY, or configure a readable CDSAPI_RC file (default: "
            r"D:\CDS_Config\.cdsapirc"
            "). No request was sent."
        )
    try:
        import cdsapi
    except ImportError as exc:
        raise WeatherPipelineError(
            "The cdsapi package is required for retrieval. Install the declared "
            "weather dependencies from requirements.txt after approval."
        ) from exc

    url, key = credentials
    return cdsapi.Client(url=url, key=key)


def download_raw_files(
    config: dict[str, Any],
    allow_multi_year_override: bool = False,
    client: Any | None = None,
) -> list[Path]:
    requests = build_monthly_requests(config, allow_multi_year_override)
    if client is None:
        client = _make_cds_client()

    raw_dir = _resolve_project_path(config["output_directories"]["raw"])
    manifest_path = raw_dir / "retrieval_manifest.json"
    manifest: dict[str, Any] = {"dataset": CDS_DATASET, "downloads": {}}
    if manifest_path.exists():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise WeatherPipelineError(
                f"Existing retrieval manifest is unreadable: {manifest_path}"
            ) from exc
    manifest.setdefault("downloads", {})

    completed: list[Path] = []
    for dataset, request, target in requests:
        if target.exists():
            if target.stat().st_size == 0:
                raise WeatherPipelineError(
                    f"Existing raw file is empty: {target}. Inspect it before "
                    "removing or replacing it."
                )
            completed.append(target)
            continue

        raw_dir.mkdir(parents=True, exist_ok=True)
        temporary_target = target.with_name(target.stem + ".partial" + target.suffix)
        try:
            client.retrieve(dataset, request, str(temporary_target))
            if not temporary_target.is_file() or temporary_target.stat().st_size == 0:
                raise WeatherPipelineError(
                    f"CDS returned without creating a non-empty file for {target.name}."
                )
            os.replace(temporary_target, target)
        except Exception:
            if temporary_target.exists():
                temporary_target.unlink()
            raise

        downloaded_at = datetime.now(timezone.utc).isoformat()
        manifest["downloads"][target.name] = {
            "retrieved_at_utc": downloaded_at,
            "dataset": dataset,
            "request": request,
            "file_size_bytes": target.stat().st_size,
        }
        _write_json_atomic(manifest_path, manifest)
        completed.append(target)
    return completed


def _canonicalize_input_columns(data: pd.DataFrame) -> pd.DataFrame:
    frame = data.copy()
    if "timestamp_utc" not in frame.columns:
        for candidate in ("valid_time", "time", "datetime"):
            if candidate in frame.columns:
                frame = frame.rename(columns={candidate: "timestamp_utc"})
                break
    coordinate_aliases = {
        "latitude": ("latitude", "lat"),
        "longitude": ("longitude", "lon"),
    }
    for canonical, aliases in coordinate_aliases.items():
        if canonical not in frame.columns:
            found = next((name for name in aliases if name in frame.columns), None)
            if found:
                frame = frame.rename(columns={found: canonical})

    renames: dict[str, str] = {}
    for spec in VARIABLE_SPECS:
        present = [name for name in spec.aliases if name in frame.columns]
        if not present:
            continue
        if spec.dataset_name not in frame.columns:
            renames[present[0]] = spec.dataset_name
    frame = frame.rename(columns=renames)
    return frame


def _drop_and_validate_timestamps(
    frame: pd.DataFrame,
) -> tuple[pd.DataFrame, dict[str, int]]:
    if "timestamp_utc" not in frame.columns:
        raise WeatherPipelineError("Input data has no timestamp_utc/time column.")
    if "latitude" not in frame.columns or "longitude" not in frame.columns:
        raise WeatherPipelineError("Input data has no latitude/longitude coordinates.")
    missing_variables = [
        spec.dataset_name
        for spec in VARIABLE_SPECS
        if spec.dataset_name not in frame.columns
    ]
    if missing_variables:
        raise WeatherPipelineError(
            f"Input data is missing requested ERA5 variables: {missing_variables}"
        )

    output = frame.copy()
    timestamps = pd.to_datetime(
        output["timestamp_utc"],
        utc=True,
        errors="coerce",
        format="ISO8601",
    )
    invalid_timestamp_rows = int(timestamps.isna().sum())
    output = output.loc[timestamps.notna()].copy()
    output["timestamp_utc"] = timestamps.loc[timestamps.notna()]

    duplicate_count = 0
    conflicting: list[str] = []
    for timestamp, group in output.groupby("timestamp_utc", sort=False):
        if len(group) < 2:
            continue
        compared = group.drop(columns=["timestamp_utc"])
        if any(compared[column].nunique(dropna=False) > 1 for column in compared):
            conflicting.append(timestamp.isoformat())
        else:
            duplicate_count += len(group) - 1
    if conflicting:
        raise WeatherPipelineError(
            "Duplicate timestamps have conflicting values: "
            + ", ".join(conflicting[:5])
        )
    output = output.drop_duplicates(subset=["timestamp_utc"], keep="first")
    output = output.sort_values("timestamp_utc").reset_index(drop=True)
    if output.empty:
        raise WeatherPipelineError("No rows remain after timestamp validation.")
    return output, {
        "invalid_timestamp_rows": invalid_timestamp_rows,
        "duplicate_timestamp_rows": duplicate_count,
    }


def relative_humidity_pct(temperature_deg_c: Any, dewpoint_deg_c: Any) -> Any:
    """Magnus saturation-vapour-pressure ratio over liquid water, in percent."""
    temperature = np.asarray(temperature_deg_c, dtype=float)
    dewpoint = np.asarray(dewpoint_deg_c, dtype=float)
    temperature, dewpoint = np.broadcast_arrays(temperature, dewpoint)
    with np.errstate(over="ignore", invalid="ignore", divide="ignore"):
        rh = 100.0 * np.exp(
            17.67 * dewpoint / (dewpoint + 243.5)
            - 17.67 * temperature / (temperature + 243.5)
        )
    if rh.ndim == 0:
        return float(rh)
    return rh


def _haversine_maybe(latitude: Any, longitude: Any) -> tuple[float, float]:
    latitudes = pd.to_numeric(latitude, errors="coerce").to_numpy(dtype=float)
    longitudes = pd.to_numeric(longitude, errors="coerce").to_numpy(dtype=float)
    if (
        not np.isfinite(latitudes).all()
        or not np.isfinite(longitudes).all()
        or np.any(np.abs(latitudes) > 90)
        or np.any(np.abs(longitudes) > 360)
    ):
        raise WeatherPipelineError("Input contains invalid grid coordinates.")
    if not np.allclose(latitudes, latitudes[0]) or not np.allclose(
        longitudes, longitudes[0]
    ):
        raise WeatherPipelineError(
            "Input must contain one selected ERA5 grid point; select the nearest "
            "grid point before preprocessing."
        )
    return float(latitudes[0]), float(longitudes[0])


def process_hourly_dataframe(
    data: pd.DataFrame,
    station: dict[str, Any],
    requested_period: dict[str, str] | None = None,
    retrieval_timestamp_utc: str | None = None,
    source_files: list[str] | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, Any]]:
    """Validate hourly ERA5 rows and create raw-unit and converted tables.

    Missing and invalid data remain visible: no interpolation or imputation is
    performed. Invalid values are retained in the raw table, set to NaN in the
    processed table, and counted in metadata.
    """
    frame = _canonicalize_input_columns(data)
    frame, dropped = _drop_and_validate_timestamps(frame)
    latitude, longitude = _haversine_maybe(frame["latitude"], frame["longitude"])

    raw = frame[
        ["timestamp_utc", "latitude", "longitude"]
        + [spec.dataset_name for spec in VARIABLE_SPECS]
    ].copy()
    raw = raw.rename(
        columns={
            "latitude": "grid_latitude_deg",
            "longitude": "grid_longitude_deg",
        }
    )
    raw["timestamp_utc"] = raw["timestamp_utc"].map(
        lambda value: value.isoformat().replace("+00:00", "Z")
    )

    processed: dict[str, Any] = {
        "timestamp_utc": raw["timestamp_utc"],
        "station_name": station["name"],
        "grid_latitude_deg": latitude,
        "grid_longitude_deg": longitude,
    }
    missing_counts: dict[str, int] = {}
    invalid_counts: dict[str, int] = {}
    clean_values: dict[str, pd.Series] = {}
    invalid_masks: dict[str, pd.Series] = {}

    for spec in VARIABLE_SPECS:
        source = frame[spec.dataset_name]
        numeric = pd.to_numeric(source, errors="coerce")
        missing_mask = source.isna()
        finite_mask = pd.Series(
            np.isfinite(numeric.to_numpy(dtype=float, na_value=np.nan)),
            index=frame.index,
        )
        invalid_mask = (~missing_mask) & (~finite_mask | numeric.isna())
        if spec.lower_bound is not None:
            invalid_mask |= (~missing_mask) & numeric.lt(spec.lower_bound)
        if spec.upper_bound is not None:
            invalid_mask |= (~missing_mask) & numeric.gt(spec.upper_bound)

        clean = numeric.mask(invalid_mask)
        missing_counts[spec.dataset_name] = int(missing_mask.sum())
        invalid_counts[spec.dataset_name] = int(invalid_mask.sum())
        clean_values[spec.dataset_name] = clean
        invalid_masks[spec.dataset_name] = invalid_mask

        processed[spec.processed_column] = clean.to_numpy()
        processed[f"{spec.processed_column}_invalid"] = invalid_mask.to_numpy()

    processed["era5_total_precipitation_mm"] = (
        clean_values["total_precipitation"] * 1000.0
    ).to_numpy()
    processed["era5_temperature_2m_degC"] = (
        clean_values["2m_temperature"] - 273.15
    ).to_numpy()
    processed["era5_dewpoint_temperature_2m_degC"] = (
        clean_values["2m_dewpoint_temperature"] - 273.15
    ).to_numpy()

    rh = relative_humidity_pct(
        processed["era5_temperature_2m_degC"],
        processed["era5_dewpoint_temperature_2m_degC"],
    )
    rh_series = pd.Series(rh, index=frame.index, dtype=float)
    rh_invalid = rh_series.notna() & (
        ~np.isfinite(rh_series) | rh_series.lt(0.0) | rh_series.gt(100.0)
    )
    rh_series = rh_series.mask(rh_invalid)
    processed["era5_relative_humidity_pct"] = rh_series.to_numpy()
    processed["era5_relative_humidity_invalid"] = rh_invalid.to_numpy()
    invalid_counts["relative_humidity_derived"] = int(rh_invalid.sum())

    timestamps = pd.DatetimeIndex(pd.to_datetime(raw["timestamp_utc"], utc=True))
    expected_index = pd.date_range(
        timestamps.min(), timestamps.max(), freq="h", tz="UTC"
    )
    missing_hours = expected_index.difference(timestamps)
    if len(missing_hours):
        gap_samples = [
            value.isoformat().replace("+00:00", "Z")
            for value in missing_hours[:50]
        ]
    else:
        gap_samples = []

    requested_latitude = float(station["latitude_deg"])
    requested_longitude = float(station["longitude_deg"])
    variable_metadata = [
        {
            "dataset_name": spec.dataset_name,
            "raw_unit": spec.raw_unit,
            "processed_column": spec.processed_column,
            "processed_unit": spec.processed_unit,
            "netcdf_aliases": list(spec.aliases),
        }
        for spec in VARIABLE_SPECS
    ]
    metadata = {
        "source": "ERA5 reanalysis (historical, not real-time weather)",
        "dataset": CDS_DATASET,
        "station": station["name"],
        "retrieval_timestamp_utc": retrieval_timestamp_utc,
        "requested_coordinates": {
            "latitude_deg": requested_latitude,
            "longitude_deg": requested_longitude,
        },
        "selected_grid_point": {
            "latitude_deg": latitude,
            "longitude_deg": longitude,
            "selection_method": "nearest ERA5 latitude/longitude grid point",
            "distance_km": haversine_distance_km(
                requested_latitude,
                requested_longitude,
                latitude,
                longitude,
            ),
        },
        "date_range_utc": {
            "requested_start": (requested_period or {}).get("start_date"),
            "requested_end": (requested_period or {}).get("end_date"),
            "actual_start": timestamps.min().isoformat(),
            "actual_end": timestamps.max().isoformat(),
        },
        "temporal_resolution_hours": 1,
        "variables": variable_metadata,
        "row_count": len(processed["timestamp_utc"]),
        "raw_row_count": len(data),
        "missing_values_per_variable": missing_counts,
        "invalid_values_per_variable": invalid_counts,
        "rows_dropped": {
            **dropped,
            "total": sum(dropped.values()),
            "missing_or_invalid_weather_values": 0,
        },
        "hourly_continuity": {
            "continuous": len(missing_hours) == 0,
            "expected_hours_between_first_and_last": len(expected_index),
            "observed_hours": len(timestamps),
            "missing_hour_count": len(missing_hours),
            "first_missing_hours_utc": gap_samples,
        },
        "source_files": source_files or [],
        "processing_version": PROCESSING_VERSION,
        "processing_timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "unit_conversions": {
            "temperature": "K to degC: value - 273.15",
            "precipitation": "m per hourly accumulation to mm per hour: value * 1000",
            "relative_humidity": (
                "Magnus approximation over liquid water: "
                "100 * exp(17.67*Td/(Td+243.5) - 17.67*T/(T+243.5)); "
                "T and Td in degC. Values outside 0-100% are flagged, not clipped."
            ),
            "cloud_cover": "kept as dimensionless fraction; not converted to dB",
            "surface_pressure": "kept in Pa",
            "column_cloud_water_and_vapour": "kept in kg m-2",
        },
        "missing_value_policy": (
            "No imputation. Missing values remain null/NaN in the processed table. "
            "Invalid values remain unchanged in the raw-units table, are flagged, "
            "and become null/NaN in the processed table."
        ),
    }
    return raw, pd.DataFrame(processed), metadata


def _find_coordinate_name(dataset: Any, candidates: tuple[str, ...]) -> str:
    for name in candidates:
        if name in dataset.coords:
            return name
    raise WeatherPipelineError(
        f"NetCDF is missing expected coordinate; tried {candidates}."
    )


def read_netcdf_nearest_gridpoint(
    path: Path | str,
    station: dict[str, Any],
) -> tuple[pd.DataFrame, tuple[float, float]]:
    """Load one complete NetCDF file and select its nearest grid point."""
    return read_netcdf_nearest_gridpoints([path], station)


def read_netcdf_nearest_gridpoints(
    paths: Iterable[Path | str],
    station: dict[str, Any],
) -> tuple[pd.DataFrame, tuple[float, float]]:
    """Combine complementary NetCDF files on their shared coordinates."""
    try:
        import xarray as xr
    except ImportError as exc:
        raise WeatherPipelineError(
            "Reading downloaded NetCDF requires xarray and netCDF4. "
            "Install the declared dependencies from requirements.txt after approval."
        ) from exc

    file_paths = [Path(path) for path in paths]
    if not file_paths:
        raise WeatherPipelineError("At least one NetCDF file is required.")

    reference_time: np.ndarray | None = None
    reference_latitudes: np.ndarray | None = None
    reference_longitudes: np.ndarray | None = None
    reference_grid_point: tuple[float, float] | None = None
    reference_path: Path | None = None
    merged_variables: dict[str, np.ndarray] = {}
    variable_sources: dict[str, Path] = {}

    for file_path in file_paths:
        if not file_path.is_file() or file_path.stat().st_size == 0:
            raise WeatherPipelineError(f"NetCDF file is absent or empty: {file_path}")

        try:
            with xr.open_dataset(file_path) as dataset:
                time_name = _find_coordinate_name(dataset, ("valid_time", "time"))
                latitude_name = _find_coordinate_name(dataset, ("latitude", "lat"))
                longitude_name = _find_coordinate_name(dataset, ("longitude", "lon"))
                time_values = np.asarray(dataset[time_name].values)
                latitude_values = np.asarray(dataset[latitude_name].values, dtype=float)
                longitude_values = np.asarray(dataset[longitude_name].values, dtype=float)
                if time_values.ndim != 1:
                    raise WeatherPipelineError(
                        f"NetCDF time coordinate in {file_path} must be one-dimensional."
                    )
                if latitude_values.ndim != 1 or longitude_values.ndim != 1:
                    raise WeatherPipelineError(
                        "Only a regular one-dimensional ERA5 latitude/longitude grid is supported."
                    )

                request_lon = float(station["longitude_deg"])
                if np.nanmin(longitude_values) >= 0 and request_lon < 0:
                    request_lon %= 360.0
                selected = dataset.sel(
                    {
                        latitude_name: float(station["latitude_deg"]),
                        longitude_name: request_lon,
                    },
                    method="nearest",
                )
                actual_latitude = float(selected[latitude_name].values)
                actual_longitude = float(selected[longitude_name].values)
                if actual_longitude > 180:
                    actual_longitude -= 360
                grid_point = (actual_latitude, actual_longitude)

                file_variables: dict[str, np.ndarray] = {}
                time_size = selected.sizes[time_name]
                for spec in VARIABLE_SPECS:
                    variable_names = [
                        name for name in spec.aliases if name in selected.data_vars
                    ]
                    for variable_name in variable_names:
                        variable = selected[variable_name]
                        extra_dims = [
                            dim for dim in variable.dims if dim != time_name
                        ]
                        for dim in extra_dims:
                            if variable.sizes[dim] != 1:
                                raise WeatherPipelineError(
                                    f"Variable {variable_name} has unsupported "
                                    f"non-time dimension {dim!r} of size "
                                    f"{variable.sizes[dim]}."
                                )
                            variable = variable.isel({dim: 0})
                        values = np.asarray(variable.values)
                        if values.ndim == 0:
                            values = np.repeat(values.item(), time_size)
                        if values.ndim != 1 or len(values) != time_size:
                            raise WeatherPipelineError(
                                f"Variable {variable_name} does not align with "
                                "the time coordinate."
                            )
                        if spec.dataset_name in file_variables and not np.array_equal(
                            file_variables[spec.dataset_name],
                            values,
                            equal_nan=True,
                        ):
                            raise WeatherPipelineError(
                                f"NetCDF file {file_path} contains conflicting "
                                f"definitions for {spec.dataset_name!r}."
                            )
                        file_variables[spec.dataset_name] = values
        except WeatherPipelineError:
            raise
        except (
            OSError,
            ValueError,
            RuntimeError,
            EOFError,
            ImportError,
            TypeError,
            KeyError,
        ) as exc:
            raise WeatherPipelineError(
                f"Unable to open or read NetCDF file {file_path}: {exc}"
            ) from exc

        if reference_time is None:
            reference_time = time_values
            reference_latitudes = latitude_values
            reference_longitudes = longitude_values
            reference_grid_point = grid_point
            reference_path = file_path
        else:
            if not np.array_equal(reference_time, time_values):
                raise WeatherPipelineError(
                    f"NetCDF time coordinates differ between {reference_path} "
                    f"and {file_path}."
                )
            if not np.array_equal(reference_latitudes, latitude_values):
                raise WeatherPipelineError(
                    f"NetCDF latitude coordinates differ between {reference_path} "
                    f"and {file_path}."
                )
            if not np.array_equal(reference_longitudes, longitude_values):
                raise WeatherPipelineError(
                    f"NetCDF longitude coordinates differ between {reference_path} "
                    f"and {file_path}."
                )
            if grid_point != reference_grid_point:
                raise WeatherPipelineError(
                    "NetCDF files selected incompatible nearest grid points."
                )

        for variable_name, values in file_variables.items():
            if variable_name in merged_variables:
                if not np.array_equal(
                    merged_variables[variable_name],
                    values,
                    equal_nan=True,
                ):
                    raise WeatherPipelineError(
                        f"NetCDF files {variable_sources[variable_name]} and "
                        f"{file_path} contain conflicting values for "
                        f"{variable_name!r}."
                    )
            else:
                merged_variables[variable_name] = values
                variable_sources[variable_name] = file_path

    missing_variables = sorted(
        {spec.dataset_name for spec in VARIABLE_SPECS} - merged_variables.keys()
    )
    if missing_variables:
        raise WeatherPipelineError(
            "NetCDF input files are missing requested ERA5 variables: "
            f"{missing_variables}"
        )

    columns: dict[str, Any] = {
        "timestamp_utc": reference_time,
        "latitude": reference_grid_point[0],
        "longitude": reference_grid_point[1],
    }
    columns.update(
        {spec.dataset_name: merged_variables[spec.dataset_name] for spec in VARIABLE_SPECS}
    )
    return pd.DataFrame(columns), reference_grid_point


def _write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(
        json.dumps(payload, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, path)


def load_metadata(path: Path | str) -> dict[str, Any]:
    metadata_path = Path(path)
    try:
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise WeatherPipelineError(f"Metadata file is unavailable: {metadata_path}") from exc
    except json.JSONDecodeError as exc:
        raise WeatherPipelineError(f"Metadata JSON is invalid: {metadata_path}") from exc
    missing = sorted(REQUIRED_METADATA_KEYS - metadata.keys())
    if missing:
        raise WeatherPipelineError(f"Metadata is missing required fields: {missing}")
    return metadata


def _manifest_retrieval_timestamp(raw_dir: Path, source_files: list[Path]) -> str | None:
    manifest_path = raw_dir / "retrieval_manifest.json"
    if not manifest_path.is_file():
        return None
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise WeatherPipelineError(
            f"Retrieval manifest is unreadable: {manifest_path}"
        ) from exc
    entries = manifest.get("downloads", {})
    timestamps = [
        entries[path.name]["retrieved_at_utc"]
        for path in source_files
        if path.name in entries and entries[path.name].get("retrieved_at_utc")
    ]
    return max(timestamps) if timestamps else None


def _discover_split_stream_files(
    raw_dir: Path,
    target: Path,
    allow_untagged: bool,
) -> list[Path]:
    candidates = {
        stream: sorted(raw_dir.glob(f"*stepType-{stream}*.nc"))
        for stream in ("instant", "accum")
    }
    month_marker = target.stem.rsplit("_", 1)[-1]
    matching = {
        stream: [path for path in paths if month_marker in path.name]
        for stream, paths in candidates.items()
    }
    if any(matching.values()):
        selected = matching
    elif allow_untagged:
        selected = {
            stream: [
                path
                for path in paths
                if re.search(r"\d{4}-\d{2}", path.name) is None
            ]
            for stream, paths in candidates.items()
        }
    else:
        if any(
            re.search(r"\d{4}-\d{2}", path.name) is None
            for paths in candidates.values()
            for path in paths
        ):
            raise WeatherPipelineError(
                "Untagged split stream NetCDF files cannot be assigned to "
                "multiple missing monthly targets."
            )
        return []

    if not any(selected.values()):
        return []

    for stream, paths in selected.items():
        if len(paths) > 1:
            raise WeatherPipelineError(
                f"Multiple {stream} split NetCDF files match monthly target "
                f"{target.name}: {[path.name for path in paths]}"
            )
    missing_streams = [
        stream for stream, paths in selected.items() if not paths
    ]
    if missing_streams:
        raise WeatherPipelineError(
            f"Incomplete split stream files for monthly target {target.name}; "
            f"missing {' and '.join(missing_streams)} stream."
        )
    return [path for stream in ("instant", "accum") for path in selected[stream]]


def process_raw_directory(config: dict[str, Any]) -> tuple[Path, Path, Path]:
    start, end = validate_config(config)
    raw_dir = _resolve_project_path(config["output_directories"]["raw"])
    processed_dir = _resolve_project_path(config["output_directories"]["processed"])
    requests = build_monthly_requests(config)
    missing_request_count = sum(
        not target.is_file() for _, _, target in requests
    )
    file_groups: list[list[Path]] = []
    for _, _, target in requests:
        if target.is_file():
            file_groups.append([target])
            continue
        split_files = _discover_split_stream_files(
            raw_dir,
            target,
            allow_untagged=missing_request_count == 1,
        )
        if split_files:
            file_groups.append(split_files)

    raw_files = [path for group in file_groups for path in group]
    if not raw_files:
        raise WeatherPipelineError(
            f"No ERA5 NetCDF files or split stream files found in {raw_dir}. Run "
            "`python .\\python\\retrieve_era5.py download` after CDS setup."
        )

    frames: list[pd.DataFrame] = []
    grid_points: list[tuple[float, float]] = []
    for file_group in file_groups:
        if len(file_group) == 1:
            frame, grid_point = read_netcdf_nearest_gridpoint(
                file_group[0], config["station"]
            )
        else:
            frame, grid_point = read_netcdf_nearest_gridpoints(
                file_group, config["station"]
            )
        frames.append(frame)
        grid_points.append(grid_point)
    if any(point != grid_points[0] for point in grid_points[1:]):
        raise WeatherPipelineError(
            "Raw files selected different ERA5 grid points; refusing to merge them."
        )

    data = pd.concat(frames, ignore_index=True)
    timestamps = pd.to_datetime(data["timestamp_utc"], utc=True, errors="coerce")
    start_timestamp = pd.Timestamp(start, tz="UTC")
    end_timestamp = pd.Timestamp(end, tz="UTC") + pd.Timedelta(hours=23)
    data = data.loc[
        timestamps.ge(start_timestamp) & timestamps.le(end_timestamp)
    ].copy()
    if data.empty:
        raise WeatherPipelineError(
            "No hourly rows fall inside the configured UTC date range."
        )

    manifest_timestamp = _manifest_retrieval_timestamp(raw_dir, raw_files)
    raw_table, processed_table, metadata = process_hourly_dataframe(
        data,
        config["station"],
        requested_period=config["date_range_utc"],
        retrieval_timestamp_utc=manifest_timestamp,
        source_files=[path.name for path in raw_files],
    )
    raw_output = processed_dir / "bengaluru_era5_hourly_raw_units.csv"
    processed_output = processed_dir / "bengaluru_era5_hourly.csv"
    metadata_output = processed_dir / "bengaluru_era5_metadata.json"
    processed_dir.mkdir(parents=True, exist_ok=True)
    raw_table.to_csv(raw_output, index=False)
    processed_table.to_csv(processed_output, index=False)
    metadata["raw_units_table"] = raw_output.name
    metadata["processed_table"] = processed_output.name
    _write_json_atomic(metadata_output, metadata)
    return raw_output, processed_output, metadata_output
