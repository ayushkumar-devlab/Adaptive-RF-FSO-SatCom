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


class Era5TimeoutError(Era5IngestionError):
    """Raised when local polling times out while keeping the remote CDS job alive."""


class Era5ExpiredResultsError(Era5IngestionError):
    """Raised when an existing CDS job's downloadable results have expired."""

    def __init__(self, month: str, job_id: str, message: str) -> None:
        super().__init__(message)
        self.month = month
        self.job_id = job_id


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

                time_values = sub.coords[time_coord].values

                if np.issubdtype(time_values.dtype, np.datetime64):
                    # ERA5 NetCDF timestamps are naive UTC datetime64 values.
                    raw_times = pd.DatetimeIndex(time_values).tz_localize("UTC")
                else:
                    # Explicit ISO-8601 parsing avoids pandas format-inference warnings.
                    raw_times = pd.to_datetime(
                        time_values,
                        format="ISO8601",
                        utc=True,
                        errors="coerce",
                    )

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
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        data.setdefault("completed_months", {})
        data.setdefault("pending_months", {})
        data.setdefault("failed_months", {})
        data.setdefault("expired_jobs", {})
        return data
    return {
        "dataset": "reanalysis-era5-single-levels",
        "station": {"name": "Bengaluru", "latitude_deg": BENGALURU_LAT, "longitude_deg": BENGALURU_LON},
        "completed_months": {},
        "pending_months": {},
        "failed_months": {},
        "expired_jobs": {},
    }


def _save_manifest(manifest_path: Path, manifest: dict[str, Any]) -> None:
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")


def _get_datastores_client(timeout_s: int = 120) -> Any:
    creds = resolve_cds_credentials()
    import cdsapi  # imported only when live retrieval/inspection is needed

    api_client = cdsapi.Client(url=creds["url"], key=creds["key"], timeout=timeout_s, quiet=True)
    return api_client.client


def _expand_month_range(start_month: str, end_month: str) -> list[str]:
    get_month_paths(start_month)
    get_month_paths(end_month)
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


def _job_matches_month(job: dict[str, Any], month: str) -> bool:
    req = job.get("request") if isinstance(job, dict) else None
    if not isinstance(req, dict):
        return False
    year_val = req.get("year")
    month_val = req.get("month")
    expected_y, expected_m = month[:4], month[5:]
    y_ok = year_val == [expected_y] or year_val == expected_y
    m_ok = month_val == [expected_m] or month_val == expected_m
    return bool(y_ok and m_ok)


def _is_expired_results_error(exc: Exception) -> bool:
    """Return True only when CDS specifically reports HTTP 404 with 'results expired'."""
    resp = getattr(exc, "response", None)
    status_code = getattr(resp, "status_code", None)
    resp_text = str(getattr(resp, "text", "") or "").lower()
    err_text = str(exc).lower()
    is_404 = status_code == 404 or "404" in err_text
    has_expired_msg = "results expired" in resp_text or "results expired" in err_text
    return bool(is_404 and has_expired_msg)


def _submit_and_persist_pending(
    cds_client: Any,
    manifest: dict[str, Any],
    manifest_path: Path,
    month: str,
    req: dict[str, Any],
) -> Any:
    """Submit a fresh CDS job and immediately persist its job ID under pending_months."""
    remote = cds_client.submit("reanalysis-era5-single-levels", req)
    now_iso = datetime.now(timezone.utc).isoformat()
    manifest.setdefault("pending_months", {})[month] = {
        "job_id": str(remote.request_id),
        "status": str(getattr(remote, "status", "accepted")).lower(),
        "submitted_at_utc": now_iso,
        "updated_at_utc": now_iso,
        "collection_id": "reanalysis-era5-single-levels",
    }
    _save_manifest(manifest_path, manifest)
    return remote


def _find_reusable_remote(cds_client: Any, manifest: dict[str, Any], month: str) -> Any | None:
    """Find an existing remote job for month from manifest or recent CDS jobs without duplicating."""
    pending_entry = manifest.get("pending_months", {}).get(month)
    if isinstance(pending_entry, dict) and pending_entry.get("job_id"):
        job_id = str(pending_entry["job_id"])
        try:
            return cds_client.get_remote(job_id)
        except Exception as exc:
            raise Era5IngestionError(
                f"Failed to retrieve existing CDS job {job_id} for {month}; "
                f"preserving pending manifest entry without submitting a duplicate: {exc}"
            ) from exc

    expired_ids = {
        str(item.get("job_id"))
        for item in manifest.get("expired_jobs", {}).get(month, [])
        if isinstance(item, dict) and item.get("job_id")
    }

    get_jobs_fn = getattr(cds_client, "get_jobs", None)
    if callable(get_jobs_fn):
        jobs_obj = get_jobs_fn(limit=25)
        jobs_list = getattr(jobs_obj, "json", {}).get("jobs", []) if hasattr(jobs_obj, "json") else []
        for job in jobs_list:
            job_id = job.get("jobID") or job.get("id")
            status = str(job.get("status", "")).lower()
            if not job_id or str(job_id) in expired_ids or status not in {"accepted", "running", "successful"}:
                continue
            remote = cds_client.get_remote(str(job_id))
            req = getattr(remote, "request", None)
            if isinstance(req, dict) and _job_matches_month({"request": req}, month):
                return remote
    return None


def _poll_and_download_remote(
    remote: Any,
    paths: MonthPaths,
    manifest: dict[str, Any],
    manifest_path: Path,
    month: str,
    poll_interval_s: float = 15.0,
    max_wait_s: float = 1800.0,
    sleep_fn: Callable[[float], None] = time.sleep,
    monotonic_fn: Callable[[], float] = time.monotonic,
) -> None:
    """Poll an existing CDS Remote job until successful, downloading atomically on completion."""
    start_t = monotonic_fn()
    job_id = str(remote.request_id)
    pending_entry = manifest.setdefault("pending_months", {}).setdefault(
        month,
        {
            "job_id": job_id,
            "submitted_at_utc": datetime.now(timezone.utc).isoformat(),
            "collection_id": "reanalysis-era5-single-levels",
        },
    )
    pending_entry["job_id"] = job_id

    try:
        while True:
            status = str(getattr(remote, "status", "unknown")).lower()
            pending_entry["status"] = status
            pending_entry["updated_at_utc"] = datetime.now(timezone.utc).isoformat()
            _save_manifest(manifest_path, manifest)

            if status == "successful" or getattr(remote, "results_ready", False):
                if paths.partial_zip_path.exists():
                    paths.partial_zip_path.unlink()
                try:
                    remote.download(str(paths.partial_zip_path))
                except Exception as exc:
                    if paths.partial_zip_path.exists():
                        paths.partial_zip_path.unlink()
                    if _is_expired_results_error(exc):
                        expired_list = manifest.setdefault("expired_jobs", {}).setdefault(month, [])
                        if not any(isinstance(e, dict) and e.get("job_id") == job_id for e in expired_list):
                            expired_list.append(
                                {
                                    "job_id": job_id,
                                    "expired_at_utc": datetime.now(timezone.utc).isoformat(),
                                    "reason": str(exc),
                                }
                            )
                        manifest.get("pending_months", {}).pop(month, None)
                        _save_manifest(manifest_path, manifest)
                        raise Era5ExpiredResultsError(
                            month=month,
                            job_id=job_id,
                            message=f"CDS job {job_id} results expired for {month}: {exc}",
                        ) from exc
                    raise
                validate_zip_and_extract(paths.partial_zip_path, paths.raw_dir)
                paths.partial_zip_path.replace(paths.zip_path)
                return

            if status in {"failed", "dismissed", "deleted"}:
                err_msg = str(getattr(remote, "error", "") or f"CDS job {job_id} ended with status {status}")
                manifest.setdefault("failed_months", {})[month] = {
                    "failed_at_utc": datetime.now(timezone.utc).isoformat(),
                    "job_id": job_id,
                    "error_type": "CdsJobFailed",
                    "error": err_msg,
                }
                manifest.get("pending_months", {}).pop(month, None)
                _save_manifest(manifest_path, manifest)
                raise Era5IngestionError(f"CDS job failed for {month} (job_id={job_id}): {err_msg}")

            elapsed = monotonic_fn() - start_t
            if elapsed >= max_wait_s:
                _save_manifest(manifest_path, manifest)
                raise Era5TimeoutError(
                    f"Timed out waiting for {month} after {elapsed:.1f}s "
                    f"(job_id={job_id}, status={status}). Remote job remains active; rerun to resume."
                )

            wait_s = min(poll_interval_s, max(0.0, max_wait_s - elapsed))
            if wait_s > 0:
                sleep_fn(wait_s)
            remote.update()
    except KeyboardInterrupt:
        if paths.partial_zip_path.exists():
            paths.partial_zip_path.unlink()
        pending_entry["status"] = str(getattr(remote, "status", pending_entry.get("status", "accepted"))).lower()
        pending_entry["updated_at_utc"] = datetime.now(timezone.utc).isoformat()
        pending_entry["interrupted_at_utc"] = pending_entry["updated_at_utc"]
        _save_manifest(manifest_path, manifest)
        raise


def get_ingestion_status(
    root_dir: Path = DEFAULT_ERA5_ROOT,
    check_remote: bool = True,
    cds_client: Any | None = None,
) -> dict[str, Any]:
    """Read-only status summary of completed, pending (with optional live CDS check), and failed months."""
    manifest_path = root_dir / "retrieval_manifest.json"
    manifest = _load_manifest(manifest_path)
    completed = sorted(manifest.get("completed_months", {}).keys())
    pending_raw = manifest.get("pending_months", {})
    failed = manifest.get("failed_months", {})

    pending_out: dict[str, Any] = {}
    client = cds_client
    for ym, entry in sorted(pending_raw.items()):
        item = dict(entry)
        job_id = item.get("job_id")
        if check_remote and job_id:
            try:
                if client is None:
                    client = _get_datastores_client()
                remote = client.get_remote(str(job_id))
                item["live_status"] = str(getattr(remote, "status", "unknown")).lower()
                item["results_ready"] = bool(getattr(remote, "results_ready", False))
            except Exception as exc:
                item["live_status_error"] = str(exc)
        pending_out[ym] = item

    return {
        "completed_count": len(completed),
        "completed_months": completed,
        "pending_months": pending_out,
        "failed_months": failed,
    }


def ingest_month(
    month: str,
    root_dir: Path = DEFAULT_ERA5_ROOT,
    max_retries: int = 3,
    timeout_s: int = 120,
    downloader: Callable[[dict[str, Any], Path], None] | None = None,
    cds_client: Any | None = None,
    poll_interval_s: float = 15.0,
    max_wait_s: float = 1800.0,
    sleep_fn: Callable[[float], None] = time.sleep,
    monotonic_fn: Callable[[], float] = time.monotonic,
) -> dict[str, Any]:
    """Download (with async job reattachment, resume & retry), validate, and process one YYYY-MM month."""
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
        if downloader is not None:
            last_exc: Exception | None = None
            for attempt in range(1, max_retries + 1):
                try:
                    if paths.partial_zip_path.exists():
                        paths.partial_zip_path.unlink()
                    downloader(req, paths.partial_zip_path)
                    validate_zip_and_extract(paths.partial_zip_path, paths.raw_dir)
                    paths.partial_zip_path.replace(paths.zip_path)
                    last_exc = None
                    break
                except Exception as exc:
                    last_exc = exc
                    if paths.partial_zip_path.exists():
                        paths.partial_zip_path.unlink()
                    if attempt < max_retries:
                        sleep_fn(min(2 ** attempt, 8))
            if last_exc is not None:
                manifest.setdefault("failed_months", {})[month] = {
                    "failed_at_utc": datetime.now(timezone.utc).isoformat(),
                    "error_type": type(last_exc).__name__,
                    "error": str(last_exc),
                }
                _save_manifest(manifest_path, manifest)
                raise Era5IngestionError(f"Failed to download {month} after {max_retries} attempts: {last_exc}") from last_exc
        else:
            active_client = cds_client if cds_client is not None else _get_datastores_client(timeout_s=timeout_s)
            remote = _find_reusable_remote(active_client, manifest, month)
            if remote is None:
                remote = _submit_and_persist_pending(active_client, manifest, manifest_path, month, req)

            try:
                _poll_and_download_remote(
                    remote=remote,
                    paths=paths,
                    manifest=manifest,
                    manifest_path=manifest_path,
                    month=month,
                    poll_interval_s=poll_interval_s,
                    max_wait_s=max_wait_s,
                    sleep_fn=sleep_fn,
                    monotonic_fn=monotonic_fn,
                )
            except Era5ExpiredResultsError:
                # Results expired for old job; submit a single fresh request and resume polling.
                remote = _submit_and_persist_pending(active_client, manifest, manifest_path, month, req)
                _poll_and_download_remote(
                    remote=remote,
                    paths=paths,
                    manifest=manifest,
                    manifest_path=manifest_path,
                    month=month,
                    poll_interval_s=poll_interval_s,
                    max_wait_s=max_wait_s,
                    sleep_fn=sleep_fn,
                    monotonic_fn=monotonic_fn,
                )

    nc_files = validate_zip_and_extract(paths.zip_path, paths.raw_dir)
    summary = process_netcdf_files_to_csv(nc_files, paths.processed_csv, month)
    if summary["row_count"] != summary["expected_hours"] or not summary["continuous_hours"]:
        raise Era5IngestionError(
            f"{month}: expected {summary['expected_hours']} continuous hourly rows, got {summary['row_count']}."
        )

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
    manifest.get("pending_months", {}).pop(month, None)
    manifest.get("failed_months", {}).pop(month, None)
    _save_manifest(manifest_path, manifest)
    return {"month": month, **entry}


def ingest_batch(
    months: list[str],
    root_dir: Path = DEFAULT_ERA5_ROOT,
    **kwargs: Any,
) -> list[dict[str, Any]]:
    """Sequentially ingest months, skipping already-completed ones and stopping on error/timeout/interrupt."""
    results: list[dict[str, Any]] = []
    for ym in months:
        results.append(ingest_month(ym, root_dir=root_dir, **kwargs))
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description="Resumable ERA5 hourly ingestion for Bengaluru.")
    parser.add_argument("--month", help="Single target month in YYYY-MM format (e.g. 2024-08)")
    parser.add_argument("--start-month", help="Batch start month in YYYY-MM format")
    parser.add_argument("--end-month", help="Batch end month in YYYY-MM format")
    parser.add_argument("--status-only", action="store_true", help="Inspect local manifest and pending CDS jobs read-only")
    parser.add_argument("--no-remote-check", action="store_true", help="Skip live CDS status lookup in --status-only mode")
    parser.add_argument("--poll-interval", type=float, default=15.0, help="Polling interval in seconds (default: 15)")
    parser.add_argument("--max-wait", type=float, default=1800.0, help="Max local wait seconds per month (default: 1800)")
    args = parser.parse_args()

    if args.status_only:
        print(json.dumps(get_ingestion_status(check_remote=not args.no_remote_check), indent=2))
        return

    if args.month:
        result = ingest_month(args.month, poll_interval_s=args.poll_interval, max_wait_s=args.max_wait)
        print(json.dumps(result, indent=2))
    elif args.start_month and args.end_month:
        months = _expand_month_range(args.start_month, args.end_month)
        results = ingest_batch(months, poll_interval_s=args.poll_interval, max_wait_s=args.max_wait)
        print(json.dumps(results, indent=2))
    else:
        parser.error("Provide --month, --start-month/--end-month, or --status-only.")


if __name__ == "__main__":
    main()
