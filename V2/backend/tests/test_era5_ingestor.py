"""Unit tests for TARVYOM V2 ERA5 monthly ingestion pipeline (no live CDS calls)."""

from __future__ import annotations

import sys
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import xarray as xr

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.weather.era5_ingestor import (  # noqa: E402
    Era5AuthError,
    Era5IngestionError,
    get_month_paths,
    ingest_month,
    process_netcdf_files_to_csv,
    resolve_cds_credentials,
    validate_zip_and_extract,
)


def _create_mock_era5_zip(
    zip_path: Path,
    month: str = "2024-01",
    hours: int = 744,
    drop_var: str | None = None,
    duplicate_identical: bool = False,
    duplicate_conflict: bool = False,
    nan_first_tcc: bool = False,
) -> None:
    times = pd.date_range(f"{month}-01T00:00:00Z", periods=hours, freq="1h", tz="UTC")
    time_vals = times.tz_localize(None).to_numpy()
    if duplicate_identical or duplicate_conflict:
        time_vals = np.append(time_vals, time_vals[0])

    n = len(time_vals)
    lats = np.array([13.0, 12.75], dtype=float)
    lons = np.array([77.5, 77.75], dtype=float)

    tcc = np.full((n, 2, 2), 0.5, dtype=float)
    if nan_first_tcc:
        tcc[1, 0, 0] = np.nan
    if duplicate_conflict:
        tcc[-1, 0, 0] = 0.9

    instant_vars = {
        "tcc": (("valid_time", "latitude", "longitude"), tcc),
        "tclw": (("valid_time", "latitude", "longitude"), np.full((n, 2, 2), 0.04)),
        "tciw": (("valid_time", "latitude", "longitude"), np.full((n, 2, 2), 0.002)),
        "t2m": (("valid_time", "latitude", "longitude"), np.full((n, 2, 2), 295.15)),
        "d2m": (("valid_time", "latitude", "longitude"), np.full((n, 2, 2), 289.15)),
        "sp": (("valid_time", "latitude", "longitude"), np.full((n, 2, 2), 91400.0)),
        "tcwv": (("valid_time", "latitude", "longitude"), np.full((n, 2, 2), 32.0)),
    }
    if drop_var and drop_var in instant_vars:
        del instant_vars[drop_var]

    ds_inst = xr.Dataset(
        instant_vars,
        coords={"valid_time": time_vals, "latitude": lats, "longitude": lons},
    )
    ds_acc = xr.Dataset(
        {"tp": (("valid_time", "latitude", "longitude"), np.full((n, 2, 2), 0.0005))},
        coords={"valid_time": time_vals, "latitude": lats, "longitude": lons},
    )

    tmp_dir = zip_path.parent
    tmp_dir.mkdir(parents=True, exist_ok=True)
    inst_nc = tmp_dir / "instant.nc"
    acc_nc = tmp_dir / "accum.nc"
    ds_inst.to_netcdf(inst_nc, engine="netcdf4")
    ds_acc.to_netcdf(acc_nc, engine="netcdf4")

    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.write(inst_nc, arcname="data_stream-oper_stepType-instant.nc")
        zf.write(acc_nc, arcname="data_stream-oper_stepType-accum.nc")
    inst_nc.unlink()
    acc_nc.unlink()


def test_monthly_file_naming(tmp_path: Path) -> None:
    paths = get_month_paths("2024-01", root_dir=tmp_path)
    assert paths.zip_path == tmp_path / "raw" / "2024-01" / "era5_bengaluru_2024-01.zip"
    assert paths.processed_csv == tmp_path / "processed" / "era5_bengaluru_2024-01_hourly.csv"
    with pytest.raises(ValueError):
        get_month_paths("2024-13", root_dir=tmp_path)


def test_ingest_resume_skip_and_manifest(tmp_path: Path) -> None:
    calls = 0

    def fake_dl(_req: dict, target: Path) -> None:
        nonlocal calls
        calls += 1
        _create_mock_era5_zip(target, month="2024-01", hours=744)

    first = ingest_month("2024-01", root_dir=tmp_path, downloader=fake_dl)
    assert calls == 1
    assert first["status"] == "completed"
    assert first["row_count"] == 744
    assert first["continuous_hours"] is True
    assert first["first_timestamp_utc"] == "2024-01-01T00:00:00Z"
    assert first["last_timestamp_utc"] == "2024-01-31T23:00:00Z"
    assert (tmp_path / "retrieval_manifest.json").exists()

    # Second run must skip download via resume
    second = ingest_month("2024-01", root_dir=tmp_path, downloader=fake_dl)
    assert calls == 1
    assert second["status"] == "skipped_already_validated"


def test_invalid_zip_and_invalid_netcdf_rejected(tmp_path: Path) -> None:
    bad_zip = tmp_path / "bad.zip"
    bad_zip.write_bytes(b"not a zip")
    with pytest.raises(Era5IngestionError):
        validate_zip_and_extract(bad_zip, tmp_path / "ext")

    bad_nc = tmp_path / "bad.nc"
    bad_nc.write_bytes(b"not netcdf")
    with pytest.raises(Era5IngestionError):
        process_netcdf_files_to_csv([bad_nc], tmp_path / "out.csv", "2024-01")


def test_missing_variables_rejected(tmp_path: Path) -> None:
    z = tmp_path / "missing_var.zip"
    _create_mock_era5_zip(z, month="2024-01", hours=24, drop_var="tclw")
    ncs = validate_zip_and_extract(z, tmp_path / "ext")
    with pytest.raises(Era5IngestionError, match="Missing required ERA5 variables"):
        process_netcdf_files_to_csv(ncs, tmp_path / "out.csv", "2024-01")


def test_duplicate_timestamps_and_missing_values(tmp_path: Path) -> None:
    # Identical duplicate is deduplicated cleanly, NaN is preserved as NaN & flagged
    z_ok = tmp_path / "dup_ok.zip"
    _create_mock_era5_zip(z_ok, month="2024-01", hours=24, duplicate_identical=True, nan_first_tcc=True)
    ncs_ok = validate_zip_and_extract(z_ok, tmp_path / "ext_ok")
    summary = process_netcdf_files_to_csv(ncs_ok, tmp_path / "out_ok.csv", "2024-01")
    assert summary["row_count"] == 24
    assert summary["total_missing_values"] == 1
    df = pd.read_csv(tmp_path / "out_ok.csv")
    assert pd.isna(df["era5_total_cloud_cover_fraction"].iloc[1])
    assert bool(df["era5_total_cloud_cover_fraction_invalid"].iloc[1]) is True

    # Conflicting duplicate must raise
    z_bad = tmp_path / "dup_bad.zip"
    _create_mock_era5_zip(z_bad, month="2024-01", hours=24, duplicate_conflict=True)
    ncs_bad = validate_zip_and_extract(z_bad, tmp_path / "ext_bad")
    with pytest.raises(Era5IngestionError, match="Conflicting duplicate"):
        process_netcdf_files_to_csv(ncs_bad, tmp_path / "out_bad.csv", "2024-01")


def test_invalid_utc_timestamp_rejected(tmp_path: Path) -> None:
    nc_path = tmp_path / "bad_ts.nc"
    ds = xr.Dataset(
        {"tcc": (("valid_time", "latitude", "longitude"), np.full((2, 1, 1), 0.5))},
        coords={"valid_time": ["not-a-date", "also-bad"], "latitude": [13.0], "longitude": [77.5]},
    )
    ds.to_netcdf(nc_path, engine="netcdf4")
    with pytest.raises(Era5IngestionError, match="Invalid UTC timestamps"):
        process_netcdf_files_to_csv([nc_path], tmp_path / "out.csv", "2024-01")


def test_auth_failure_handling(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CDSAPI_URL", raising=False)
    monkeypatch.delenv("CDSAPI_KEY", raising=False)
    monkeypatch.delenv("CDSAPI_RC", raising=False)
    with pytest.raises(Era5AuthError):
        resolve_cds_credentials(rc_path=tmp_path / "nonexistent.cdsapirc")
