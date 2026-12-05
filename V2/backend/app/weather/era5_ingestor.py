"""Resumable monthly ERA5 hourly ingestion pipeline for TARVYOM V2 (Bengaluru).

Retrieves `reanalysis-era5-single-levels` in monthly chunks, validates ZIP and
split-stream NetCDF files, selects the nearest 0.25-deg grid point to Bengaluru
(12.97N, 77.59E), converts units to match the project's established 22-column
schema, and tracks state in `retrieval_manifest.json`.

Never prints, logs, or exposes CDS credentials.
"""

from __future__ import annotations

import argparse
import calendar
import json
import math
import os
import time
import zipfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import numpy as np
import pandas as pd
import xarray as xr

BENGALURU_LAT = 12.97
BENGALURU_LON = 77.59
BBOX_MARGIN_DEG = 0.25
AREA_BBOX = [
    BENGALURU_LAT + BBOX_MARGIN_DEG,  # North
    BENGALURU_LON - BBOX_MARGIN_DEG,  # West
    BENGALURU_LAT - BBOX_MARGIN_DEG,  # South
    BENGALURU_LON + BBOX_MARGIN_DEG,  # East
]

ERA5_VARIABLES = (
    "total_cloud_cover",
    "total_precipitation",
    "total_column_cloud_liquid_water",
    "total_column_cloud_ice_water",
    "2m_temperature",
    "2m_dewpoint_temperature",
    "surface_pressure",
    "total_column_water_vapour",
)

# Short NetCDF names -> (dataset_name, processed_col)
VAR_ALIASES: dict[str, tuple[str, ...]] = {
    "total_cloud_cover": ("tcc", "total_cloud_cover"),
    "total_precipitation": ("tp", "total_precipitation"),
    "total_column_cloud_liquid_water": ("tclw", "total_column_cloud_liquid_water"),
    "total_column_cloud_ice_water": ("tciw", "total_column_cloud_ice_water"),
    "2m_temperature": ("t2m", "2m_temperature"),
    "2m_dewpoint_temperature": ("d2m", "2m_dewpoint_temperature"),
    "surface_pressure": ("sp", "surface_pressure"),
    "total_column_water_vapour": ("tcwv", "total_column_water_vapour"),
}

DEFAULT_CDSAPIRC = Path(r"D:\CDS_Config\.cdsapirc")
DEFAULT_ERA5_ROOT = Path(__file__).resolve().parents[2] / "data" / "era5" / "bengaluru"


class Era5IngestionError(RuntimeError):
    """Base error for ERA5 retrieval, validation, or processing failures."""


class Era5AuthError(Era5IngestionError):
    """Raised when CDS credentials are missing or unreadable."""


@dataclass(frozen=True)
class MonthPaths:
    month: str
    raw_dir: Path
    zip_path: Path
    partial_zip_path: Path
    processed_csv: Path


def get_month_paths(month: str, root_dir: Path = DEFAULT_ERA5_ROOT) -> MonthPaths:
    """Return consistent raw and processed file paths for a YYYY-MM month."""
    if len(month) != 7 or month[4] != "-" or not (month[:4].isdigit() and month[5:].isdigit()):
        raise ValueError(f"month must be YYYY-MM, got {month!r}")
    m_num = int(month[5:])
    if m_num < 1 or m_num > 12:
        raise ValueError(f"Invalid month number in {month!r}")

    raw_dir = root_dir / "raw" / month
    processed_dir = root_dir / "processed"
    return MonthPaths(
        month=month,
        raw_dir=raw_dir,
        zip_path=raw_dir / f"era5_bengaluru_{month}.zip",
        partial_zip_path=raw_dir / f"era5_bengaluru_{month}.partial.zip",
        processed_csv=processed_dir / f"era5_bengaluru_{month}_hourly.csv",
    )


def build_cds_request(month: str) -> dict[str, Any]:
    """Build the monthly CDS API request dictionary for reanalysis-era5-single-levels."""
    year, mon = int(month[:4]), int(month[5:])
    days_in_month = calendar.monthrange(year, mon)[1]
    return {
        "product_type": ["reanalysis"],
        "variable": list(ERA5_VARIABLES),
        "year": [f"{year:04d}"],
        "month": [f"{mon:02d}"],
        "day": [f"{d:02d}" for d in range(1, days_in_month + 1)],
        "time": [f"{h:02d}:00" for h in range(24)],
        "data_format": "netcdf",
        "download_format": "zip",
        "area": AREA_BBOX,
    }


def resolve_cds_credentials(rc_path: Path = DEFAULT_CDSAPIRC) -> dict[str, str]:
    """Verify CDS credentials exist and are readable without ever logging or printing secrets."""
    env_url = os.environ.get("CDSAPI_URL", "").strip()
    env_key = os.environ.get("CDSAPI_KEY", "").strip()
    if env_url and env_key:
        return {"url": env_url, "key": env_key}

    rc_env = os.environ.get("CDSAPI_RC", "").strip()
    target_rc = Path(rc_env) if rc_env else rc_path
    if not target_rc.is_file() or not os.access(target_rc, os.R_OK):
        raise Era5AuthError(
            f"CDS credentials unavailable: {target_rc} does not exist or is not readable, "
            "and CDSAPI_URL/CDSAPI_KEY environment variables are not set."
        )

    url_val = ""
    key_val = ""
    for raw_line in target_rc.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or ":" not in line:
            continue
        k, v = line.split(":", 1)
        k_clean = k.strip().lower()
        v_clean = v.strip()
        if k_clean == "url":
            url_val = v_clean
        elif k_clean == "key":
            key_val = v_clean

    if not url_val or not key_val:
        raise Era5AuthError("CDS credential file is missing required 'url' or 'key' fields.")
    return {"url": url_val, "key": key_val}


def validate_zip_and_extract(zip_path: Path, extract_dir: Path) -> list[Path]:
    """Validate ZIP integrity and extract NetCDF files."""
    if not zip_path.exists() or zip_path.stat().st_size == 0:
        raise Era5IngestionError(f"Archive missing or empty: {zip_path}")
    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            bad = zf.testzip()
            if bad is not None:
                raise Era5IngestionError(f"Corrupt ZIP entry {bad!r} in {zip_path}")
            nc_members = [n for n in zf.namelist() if n.endswith(".nc")]
            if not nc_members:
                raise Era5IngestionError(f"No .nc files found inside {zip_path}")
            extract_dir.mkdir(parents=True, exist_ok=True)
            extracted: list[Path] = []
            for member in nc_members:
                out_file = extract_dir / Path(member).name
                with zf.open(member) as src, open(out_file, "wb") as dst:
                    dst.write(src.read())
                extracted.append(out_file)
            return extracted
    except zipfile.BadZipFile as exc:
        raise Era5IngestionError(f"Invalid ZIP archive {zip_path}: {exc}") from exc


def _find_var_name(ds: xr.Dataset, canonical: str) -> str | None:
    for alias in VAR_ALIASES[canonical]:
        if alias in ds.data_vars:
            return alias
    return None


def _select_nearest_grid_point(ds: xr.Dataset) -> tuple[xr.Dataset, float, float]:
    lat_name = "latitude" if "latitude" in ds.coords else "lat"
    lon_name = "longitude" if "longitude" in ds.coords else "lon"
    if lat_name not in ds.coords or lon_name not in ds.coords:
        raise Era5IngestionError("NetCDF dataset is missing latitude/longitude coordinates.")

    lats = np.asarray(ds.coords[lat_name].values, dtype=float)
    lons = np.asarray(ds.coords[lon_name].values, dtype=float)
    best_lat = float(lats[int(np.argmin(np.abs(lats - BENGALURU_LAT)))])
    best_lon = float(lons[int(np.argmin(np.abs(lons - BENGALURU_LON)))])
    selected = ds.sel({lat_name: best_lat, lon_name: best_lon})
    return selected, best_lat, best_lon


def process_netcdf_files_to_csv(
    nc_files: list[Path],
    output_csv: Path,
    month: str,
) -> dict[str, Any]:
    """Merge split-stream NetCDF files, validate timestamps/variables, and write processed CSV."""
    if not nc_files:
        raise Era5IngestionError("No NetCDF files provided for processing.")

    series_by_var: dict[str, pd.Series] = {}
    grid_lat: float | None = None
    grid_lon: float | None = None

    for nc_path in nc_files:
        try:
            with xr.open_dataset(nc_path, engine="netcdf4") as ds:
                sub, slat, slon = _select_nearest_grid_point(ds)
                grid_lat = slat if grid_lat is None else grid_lat
                grid_lon = slon if grid_lon is None else grid_lon

                time_coord = "valid_time" if "valid_time" in sub.coords else "time"
                if time_coord not in sub.coords:
                    raise Era5IngestionError(f"Missing time/valid_time coordinate in {nc_path.name}")

                raw_times = pd.to_datetime(sub.coords[time_coord].values, utc=True, errors="coerce")
                if raw_times.isna().any():
                    raise Era5IngestionError(f"Invalid UTC timestamps found in {nc_path.name}")

                for canonical in ERA5_VARIABLES:
                    vname = _find_var_name(sub, canonical)
                    if vname is None:
                        continue
                    vals = np.asarray(sub[vname].values, dtype=float).reshape(-1)
                    s = pd.Series(vals, index=raw_times, name=canonical)
                    if s.index.has_duplicates:
                        # Check whether duplicate timestamps conflict
                        grouped = s.groupby(level=0)
                        for ts_val, grp in grouped:
                            if grp.nunique(dropna=False) > 1:
                                raise Era5IngestionError(
                                    f"Conflicting duplicate timestamp {ts_val} for {canonical}"
                                )
                        s = s[~s.index.duplicated(keep="first")]
                    if canonical in series_by_var:
                        raise Era5IngestionError(f"Duplicate variable {canonical} across NetCDF files")
                    series_by_var[canonical] = s
        except Era5IngestionError:
            raise
        except Exception as exc:
            raise Era5IngestionError(f"Failed to read NetCDF {nc_path.name}: {exc}") from exc

    missing_vars = [v for v in ERA5_VARIABLES if v not in series_by_var]
    if missing_vars:
        raise Era5IngestionError(f"Missing required ERA5 variables: {missing_vars}")

    merged = pd.DataFrame(series_by_var).sort_index()
    if merged.index.tz is None:
        merged.index = merged.index.tz_localize("UTC")

    year, mon = int(month[:4]), int(month[5:])
    expected_hours = calendar.monthrange(year, mon)[1] * 24

    t2m_c = merged["2m_temperature"] - 273.15
    d2m_c = merged["2m_dewpoint_temperature"] - 273.15
    tp_mm = merged["total_precipitation"] * 1000.0
    tcc = merged["total_cloud_cover"]
    tclw = merged["total_column_cloud_liquid_water"]
    tciw = merged["total_column_cloud_ice_water"]
    sp = merged["surface_pressure"]
    tcwv = merged["total_column_water_vapour"]

    with np.errstate(over="ignore", invalid="ignore", divide="ignore"):
        rh = 100.0 * np.exp((17.67 * d2m_c) / (d2m_c + 243.5) - (17.67 * t2m_c) / (t2m_c + 243.5))

    out = pd.DataFrame(
        {
            "timestamp_utc": merged.index.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "station_name": "Bengaluru",
            "grid_latitude_deg": grid_lat,
            "grid_longitude_deg": grid_lon,
            "era5_total_cloud_cover_fraction": tcc.to_numpy(),
            "era5_total_cloud_cover_fraction_invalid": (~np.isfinite(tcc) | (tcc < 0) | (tcc > 1)).to_numpy(),
            "era5_total_precipitation_mm": tp_mm.to_numpy(),
            "era5_total_precipitation_mm_invalid": (~np.isfinite(tp_mm) | (tp_mm < 0)).to_numpy(),
            "era5_total_column_cloud_liquid_water_kg_m2": tclw.to_numpy(),
            "era5_total_column_cloud_liquid_water_kg_m2_invalid": (~np.isfinite(tclw) | (tclw < 0)).to_numpy(),
            "era5_total_column_cloud_ice_water_kg_m2": tciw.to_numpy(),
            "era5_total_column_cloud_ice_water_kg_m2_invalid": (~np.isfinite(tciw) | (tciw < 0)).to_numpy(),
            "era5_temperature_2m_degC": t2m_c.to_numpy(),
            "era5_temperature_2m_degC_invalid": (~np.isfinite(t2m_c)).to_numpy(),
            "era5_dewpoint_temperature_2m_degC": d2m_c.to_numpy(),
            "era5_dewpoint_temperature_2m_degC_invalid": (~np.isfinite(d2m_c)).to_numpy(),
            "era5_surface_pressure_Pa": sp.to_numpy(),
            "era5_surface_pressure_Pa_invalid": (~np.isfinite(sp) | (sp <= 0)).to_numpy(),
            "era5_total_column_water_vapour_kg_m2": tcwv.to_numpy(),
            "era5_total_column_water_vapour_kg_m2_invalid": (~np.isfinite(tcwv) | (tcwv < 0)).to_numpy(),
            "era5_relative_humidity_pct": rh.to_numpy(),
            "era5_relative_humidity_invalid": (~np.isfinite(rh) | (rh < 0) | (rh > 100)).to_numpy(),
        }
    )

    output_csv.parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(output_csv, index=False)

    missing_counts = {col: int(out[col].isna().sum()) for col in out.columns if not col.endswith("_invalid")}
    return {
        "row_count": len(out),
        "expected_hours": expected_hours,
        "continuous_hours": len(out) == expected_hours,
        "grid_latitude_deg": grid_lat,
        "grid_longitude_deg": grid_lon,
        "first_timestamp_utc": str(out["timestamp_utc"].iloc[0]),
        "last_timestamp_utc": str(out["timestamp_utc"].iloc[-1]),
        "total_missing_values": sum(missing_counts.values()),
    }


def _load_manifest(manifest_path: Path) -> dict[str, Any]:
    if manifest_path.exists():
        return json.loads(manifest_path.read_text(encoding="utf-8"))
    return {
        "dataset": "reanalysis-era5-single-levels",
        "station": {"name": "Bengaluru", "latitude_deg": BENGALURU_LAT, "longitude_deg": BENGALURU_LON},
        "completed_months": {},
        "failed_months": {},
    }


def _save_manifest(manifest_path: Path, manifest: dict[str, Any]) -> None:
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")


def ingest_month(
    month: str,
    root_dir: Path = DEFAULT_ERA5_ROOT,
    max_retries: int = 3,
    timeout_s: int = 120,
    downloader: Callable[[dict[str, Any], Path], None] | None = None,
) -> dict[str, Any]:
    """Download (with resume & retry), validate, and process one YYYY-MM ERA5 month."""
    paths = get_month_paths(month, root_dir)
    manifest_path = root_dir / "retrieval_manifest.json"
    manifest = _load_manifest(manifest_path)

    # Resume check: skip if already validated and files exist
    if (
        month in manifest.get("completed_months", {})
        and paths.zip_path.exists()
        and paths.processed_csv.exists()
    ):
        return {**manifest["completed_months"][month], "status": "skipped_already_validated", "month": month}

    req = build_cds_request(month)

    if downloader is None:
        creds = resolve_cds_credentials()
        import cdsapi  # imported only when live retrieval is needed

        client = cdsapi.Client(url=creds["url"], key=creds["key"], timeout=timeout_s, quiet=True)

        def _cds_download(r: dict[str, Any], target: Path) -> None:
            client.retrieve("reanalysis-era5-single-levels", r, str(target))

        active_downloader = _cds_download
    else:
        active_downloader = downloader

    paths.raw_dir.mkdir(parents=True, exist_ok=True)

    # Download if zip missing or invalid
    need_download = True
    if paths.zip_path.exists():
        try:
            validate_zip_and_extract(paths.zip_path, paths.raw_dir)
            need_download = False
        except Era5IngestionError:
            need_download = True

    if need_download:
        last_exc: Exception | None = None
        for attempt in range(1, max_retries + 1):
            try:
                if paths.partial_zip_path.exists():
                    paths.partial_zip_path.unlink()
                active_downloader(req, paths.partial_zip_path)
                validate_zip_and_extract(paths.partial_zip_path, paths.raw_dir)
                paths.partial_zip_path.replace(paths.zip_path)
                last_exc = None
                break
            except Exception as exc:
                last_exc = exc
                if paths.partial_zip_path.exists():
                    paths.partial_zip_path.unlink()
                if attempt < max_retries:
                    time.sleep(min(2 ** attempt, 8))
        if last_exc is not None:
            manifest.setdefault("failed_months", {})[month] = {
                "failed_at_utc": datetime.now(timezone.utc).isoformat(),
                "error_type": type(last_exc).__name__,
                "error": str(last_exc),
            }
            _save_manifest(manifest_path, manifest)
            raise Era5IngestionError(f"Failed to download {month} after {max_retries} attempts: {last_exc}") from last_exc

    nc_files = validate_zip_and_extract(paths.zip_path, paths.raw_dir)
    summary = process_netcdf_files_to_csv(nc_files, paths.processed_csv, month)

    entry = {
        "status": "completed",
        "retrieved_at_utc": datetime.now(timezone.utc).isoformat(),
        "zip_path": str(paths.zip_path.relative_to(root_dir)),
        "zip_bytes": paths.zip_path.stat().st_size,
        "processed_csv": str(paths.processed_csv.relative_to(root_dir)),
        "processed_bytes": paths.processed_csv.stat().st_size,
        "variables": list(ERA5_VARIABLES),
        **summary,
    }
    manifest.setdefault("completed_months", {})[month] = entry
    manifest.get("failed_months", {}).pop(month, None)
    _save_manifest(manifest_path, manifest)
    return {"month": month, **entry}


def main() -> None:
    parser = argparse.ArgumentParser(description="Ingest a single YYYY-MM ERA5 month for Bengaluru.")
    parser.add_argument("--month", required=True, help="Target month in YYYY-MM format (e.g. 2024-01)")
    args = parser.parse_args()
    result = ingest_month(args.month)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
