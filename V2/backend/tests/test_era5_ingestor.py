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

import json
from app.weather.era5_ingestor import (  # noqa: E402
    Era5AuthError,
    Era5ExpiredResultsError,
    Era5IngestionError,
    Era5TimeoutError,
    get_ingestion_status,
    get_month_paths,
    ingest_batch,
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


class _MockRemote:
    def __init__(
        self,
        request_id: str,
        statuses: list[str],
        month: str = "2024-08",
        hours: int = 744,
        interrupt_on_update: bool = False,
        error: str = "",
    ) -> None:
        self.request_id = request_id
        self._statuses = list(statuses)
        self._idx = 0
        self.month = month
        self.hours = hours
        self.interrupt_on_update = interrupt_on_update
        self.error = error
        self.deleted = False
        self.request = {"year": [month[:4]], "month": [month[5:]]}

    @property
    def status(self) -> str:
        return self._statuses[min(self._idx, len(self._statuses) - 1)]

    @property
    def results_ready(self) -> bool:
        return self.status == "successful"

    def update(self) -> None:
        if self.interrupt_on_update:
            raise KeyboardInterrupt()
        if self._idx < len(self._statuses) - 1:
            self._idx += 1

    def download(self, target: str) -> str:
        _create_mock_era5_zip(Path(target), month=self.month, hours=self.hours)
        return target

    def delete(self) -> None:
        self.deleted = True


class _MockJobs:
    def __init__(self, jobs: list[dict]) -> None:
        self.json = {"jobs": jobs}


class _MockCdsClient:
    def __init__(self, remotes: dict[str, _MockRemote] | None = None, jobs: list[dict] | None = None) -> None:
        self.remotes: dict[str, _MockRemote] = remotes or {}
        self._jobs = jobs or []
        self.submit_calls: list[tuple[str, dict]] = []
        self.get_remote_calls: list[str] = []

    def submit(self, collection_id: str, request: dict) -> _MockRemote:
        self.submit_calls.append((collection_id, request))
        job_id = f"job-{len(self.submit_calls)}"
        month = f"{request['year'][0]}-{request['month'][0]}"
        remote = _MockRemote(job_id, ["accepted", "running", "successful"], month=month, hours=744)
        self.remotes[job_id] = remote
        return remote

    def get_remote(self, request_id: str) -> _MockRemote:
        self.get_remote_calls.append(request_id)
        return self.remotes[request_id]

    def get_jobs(self, limit: int = 25) -> _MockJobs:
        return _MockJobs(self._jobs[:limit])


def test_async_submit_polling_and_manifest_consistency(tmp_path: Path) -> None:
    client = _MockCdsClient()
    res = ingest_month(
        "2024-08",
        root_dir=tmp_path,
        cds_client=client,
        poll_interval_s=0.0,
        max_wait_s=60.0,
        sleep_fn=lambda _s: None,
    )
    assert len(client.submit_calls) == 1
    assert res["status"] == "completed"
    assert res["row_count"] == 744
    manifest = json.loads((tmp_path / "retrieval_manifest.json").read_text(encoding="utf-8"))
    assert "2024-08" in manifest["completed_months"]
    assert "2024-08" not in manifest["pending_months"]


def test_existing_pending_job_reattached_without_duplicate_submit(tmp_path: Path) -> None:
    remote = _MockRemote("existing-aug-id", ["accepted", "successful"], month="2024-08", hours=744)
    client = _MockCdsClient(remotes={"existing-aug-id": remote})
    (tmp_path / "retrieval_manifest.json").write_text(
        json.dumps(
            {
                "completed_months": {},
                "pending_months": {"2024-08": {"job_id": "existing-aug-id", "status": "accepted"}},
                "failed_months": {},
            }
        ),
        encoding="utf-8",
    )
    res = ingest_month(
        "2024-08",
        root_dir=tmp_path,
        cds_client=client,
        poll_interval_s=0.0,
        max_wait_s=60.0,
        sleep_fn=lambda _s: None,
    )
    assert len(client.submit_calls) == 0
    assert "existing-aug-id" in client.get_remote_calls
    assert res["status"] == "completed"
    assert res["row_count"] == 744


def test_get_jobs_prevents_duplicate_submission_when_manifest_lacks_job_id(tmp_path: Path) -> None:
    remote = _MockRemote("cds-found-id", ["successful"], month="2024-08", hours=744)
    client = _MockCdsClient(
        remotes={"cds-found-id": remote},
        jobs=[{"jobID": "cds-found-id", "status": "successful"}],
    )
    res = ingest_month(
        "2024-08",
        root_dir=tmp_path,
        cds_client=client,
        poll_interval_s=0.0,
        max_wait_s=60.0,
        sleep_fn=lambda _s: None,
    )
    assert len(client.submit_calls) == 0
    assert res["status"] == "completed"


def test_timeout_and_ctrl_c_persist_pending_job_without_cancel(tmp_path: Path) -> None:
    # 1) Timeout persistence
    slow_remote = _MockRemote("slow-job-1", ["accepted", "accepted"], month="2024-08")
    client = _MockCdsClient(remotes={"slow-job-1": slow_remote})
    (tmp_path / "retrieval_manifest.json").write_text(
        json.dumps({"completed_months": {}, "pending_months": {"2024-08": {"job_id": "slow-job-1"}}, "failed_months": {}}),
        encoding="utf-8",
    )
    t_vals = iter([0.0, 10.0, 25.0])
    with pytest.raises(Era5TimeoutError, match="slow-job-1"):
        ingest_month(
            "2024-08",
            root_dir=tmp_path,
            cds_client=client,
            poll_interval_s=10.0,
            max_wait_s=20.0,
            sleep_fn=lambda _s: None,
            monotonic_fn=lambda: next(t_vals),
        )
    assert slow_remote.deleted is False
    manifest = json.loads((tmp_path / "retrieval_manifest.json").read_text(encoding="utf-8"))
    assert manifest["pending_months"]["2024-08"]["job_id"] == "slow-job-1"

    # 2) Ctrl+C persistence
    int_remote = _MockRemote("int-job-1", ["running"], month="2024-09", interrupt_on_update=True)
    client2 = _MockCdsClient(remotes={"int-job-1": int_remote})
    manifest["pending_months"]["2024-09"] = {"job_id": "int-job-1", "status": "accepted"}
    (tmp_path / "retrieval_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(KeyboardInterrupt):
        ingest_month(
            "2024-09",
            root_dir=tmp_path,
            cds_client=client2,
            poll_interval_s=0.0,
            max_wait_s=60.0,
            sleep_fn=lambda _s: None,
        )
    assert int_remote.deleted is False
    manifest2 = json.loads((tmp_path / "retrieval_manifest.json").read_text(encoding="utf-8"))
    assert manifest2["pending_months"]["2024-09"]["job_id"] == "int-job-1"
    assert "interrupted_at_utc" in manifest2["pending_months"]["2024-09"]


def test_failed_job_handling_and_status_command(tmp_path: Path) -> None:
    bad_remote = _MockRemote("bad-job", ["failed"], month="2024-08", error="CDS worker error")
    client = _MockCdsClient(remotes={"bad-job": bad_remote})
    (tmp_path / "retrieval_manifest.json").write_text(
        json.dumps({"completed_months": {}, "pending_months": {"2024-08": {"job_id": "bad-job"}}, "failed_months": {}}),
        encoding="utf-8",
    )
    with pytest.raises(Era5IngestionError, match="CDS job failed"):
        ingest_month("2024-08", root_dir=tmp_path, cds_client=client, poll_interval_s=0.0, sleep_fn=lambda _s: None)

    status = get_ingestion_status(root_dir=tmp_path, check_remote=False)
    assert "2024-08" in status["failed_months"]
    assert "2024-08" not in status["pending_months"]


def test_batch_resume_skips_completed_and_stops_on_timeout(tmp_path: Path) -> None:
    r_jul = _MockRemote("job-jul", ["successful"], month="2024-07", hours=744)
    r_aug = _MockRemote("job-aug", ["accepted", "successful"], month="2024-08", hours=744)
    r_sep = _MockRemote("job-sep", ["accepted", "accepted"], month="2024-09", hours=720)
    client = _MockCdsClient(remotes={"job-jul": r_jul, "job-aug": r_aug, "job-sep": r_sep})
    (tmp_path / "retrieval_manifest.json").write_text(
        json.dumps(
            {
                "completed_months": {},
                "pending_months": {
                    "2024-07": {"job_id": "job-jul"},
                    "2024-08": {"job_id": "job-aug"},
                    "2024-09": {"job_id": "job-sep"},
                },
                "failed_months": {},
            }
        ),
        encoding="utf-8",
    )
    # Complete July first
    ingest_month("2024-07", root_dir=tmp_path, cds_client=client, poll_interval_s=0.0, sleep_fn=lambda _s: None)
    # Batch July-September: skips July, completes August, times out on September
    t_vals = iter([0.0, 1.0, 0.0, 5.0, 100.0])
    with pytest.raises(Era5TimeoutError):
        ingest_batch(
            ["2024-07", "2024-08", "2024-09"],
            root_dir=tmp_path,
            cds_client=client,
            poll_interval_s=0.0,
            max_wait_s=50.0,
            sleep_fn=lambda _s: None,
            monotonic_fn=lambda: next(t_vals),
        )
    assert len(client.submit_calls) == 0
    manifest = json.loads((tmp_path / "retrieval_manifest.json").read_text(encoding="utf-8"))
    assert sorted(manifest["completed_months"].keys()) == ["2024-07", "2024-08"]
    assert manifest["pending_months"]["2024-09"]["job_id"] == "job-sep"


def test_unfamiliar_manifest_job_status_reused_without_duplicate_submit(tmp_path: Path) -> None:
    remote = _MockRemote("queued-job-1", ["queued_custom_status", "successful"], month="2024-08", hours=744)
    client = _MockCdsClient(remotes={"queued-job-1": remote})
    (tmp_path / "retrieval_manifest.json").write_text(
        json.dumps(
            {
                "completed_months": {},
                "pending_months": {"2024-08": {"job_id": "queued-job-1", "status": "accepted"}},
                "failed_months": {},
            }
        ),
        encoding="utf-8",
    )
    res = ingest_month(
        "2024-08",
        root_dir=tmp_path,
        cds_client=client,
        poll_interval_s=0.0,
        max_wait_s=60.0,
        sleep_fn=lambda _s: None,
    )
    assert len(client.submit_calls) == 0
    assert client.get_remote_calls == ["queued-job-1"]
    assert res["status"] == "completed"


def test_get_remote_failure_preserves_pending_manifest_without_duplicate_submit(tmp_path: Path) -> None:
    class _FailingGetRemoteClient(_MockCdsClient):
        def get_remote(self, request_id: str) -> _MockRemote:
            self.get_remote_calls.append(request_id)
            raise RuntimeError("temporary CDS lookup failure")

    client = _FailingGetRemoteClient()
    (tmp_path / "retrieval_manifest.json").write_text(
        json.dumps(
            {
                "completed_months": {},
                "pending_months": {"2024-08": {"job_id": "locked-job-1", "status": "accepted"}},
                "failed_months": {},
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(Era5IngestionError, match="preserving pending manifest entry"):
        ingest_month(
            "2024-08",
            root_dir=tmp_path,
            cds_client=client,
            poll_interval_s=0.0,
            sleep_fn=lambda _s: None,
        )
    assert len(client.submit_calls) == 0
    manifest = json.loads((tmp_path / "retrieval_manifest.json").read_text(encoding="utf-8"))
    assert manifest["pending_months"]["2024-08"]["job_id"] == "locked-job-1"


class _FakeHttpResponse:
    def __init__(self, status_code: int, text: str) -> None:
        self.status_code = status_code
        self.text = text


class _FailingDownloadRemote(_MockRemote):
    def __init__(self, request_id: str, exc: Exception, month: str = "2024-08") -> None:
        super().__init__(request_id, ["successful"], month=month, hours=744)
        self._exc = exc

    def download(self, target: str) -> str:
        raise self._exc


def test_expired_results_recorded_resubmits_once_and_preserves_completed(tmp_path: Path) -> None:
    import requests

    resp = _FakeHttpResponse(404, '{"detail": "results expired"}')
    err = requests.exceptions.HTTPError("404 Client Error: Not Found", response=resp)
    expired_remote = _FailingDownloadRemote("expired-aug-id", err, month="2024-08")
    client = _MockCdsClient(remotes={"expired-aug-id": expired_remote})

    (tmp_path / "retrieval_manifest.json").write_text(
        json.dumps(
            {
                "completed_months": {"2024-07": {"status": "completed", "row_count": 744}},
                "pending_months": {"2024-08": {"job_id": "expired-aug-id", "status": "successful"}},
                "failed_months": {},
            }
        ),
        encoding="utf-8",
    )

    res = ingest_month(
        "2024-08",
        root_dir=tmp_path,
        cds_client=client,
        poll_interval_s=0.0,
        max_wait_s=60.0,
        sleep_fn=lambda _s: None,
    )
    assert len(client.submit_calls) == 1
    assert res["status"] == "completed"
    assert res["row_count"] == 744

    manifest = json.loads((tmp_path / "retrieval_manifest.json").read_text(encoding="utf-8"))
    assert manifest["completed_months"]["2024-07"] == {"status": "completed", "row_count": 744}
    assert "2024-08" in manifest["completed_months"]
    assert "2024-08" not in manifest["pending_months"]
    assert manifest["expired_jobs"]["2024-08"][0]["job_id"] == "expired-aug-id"


def test_expired_results_single_resubmit_bound_prevents_loop(tmp_path: Path) -> None:
    import requests

    resp = _FakeHttpResponse(404, "results expired")
    err = requests.exceptions.HTTPError("404 Client Error: Not Found", response=resp)
    expired_1 = _FailingDownloadRemote("expired-1", err, month="2024-08")
    expired_2 = _FailingDownloadRemote("expired-2", err, month="2024-08")

    class _AlwaysExpiringClient(_MockCdsClient):
        def submit(self, collection_id: str, request: dict) -> _MockRemote:
            self.submit_calls.append((collection_id, request))
            self.remotes["expired-2"] = expired_2
            return expired_2

    client = _AlwaysExpiringClient(remotes={"expired-1": expired_1})
    (tmp_path / "retrieval_manifest.json").write_text(
        json.dumps(
            {
                "completed_months": {},
                "pending_months": {"2024-08": {"job_id": "expired-1", "status": "successful"}},
                "failed_months": {},
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(Era5ExpiredResultsError):
        ingest_month(
            "2024-08",
            root_dir=tmp_path,
            cds_client=client,
            poll_interval_s=0.0,
            sleep_fn=lambda _s: None,
        )
    # Must attempt at most 1 fresh submission per invocation
    assert len(client.submit_calls) == 1


def test_generic_404_and_network_error_not_classified_as_expired(tmp_path: Path) -> None:
    import requests

    # Generic 404 without "results expired"
    generic_404 = requests.exceptions.HTTPError(
        "404 Client Error: Not Found",
        response=_FakeHttpResponse(404, "endpoint not found"),
    )
    remote_404 = _FailingDownloadRemote("job-404", generic_404, month="2024-08")
    client_404 = _MockCdsClient(remotes={"job-404": remote_404})
    (tmp_path / "retrieval_manifest.json").write_text(
        json.dumps(
            {
                "completed_months": {},
                "pending_months": {"2024-08": {"job_id": "job-404", "status": "successful"}},
                "failed_months": {},
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(requests.exceptions.HTTPError):
        ingest_month("2024-08", root_dir=tmp_path, cds_client=client_404, poll_interval_s=0.0, sleep_fn=lambda _s: None)
    assert len(client_404.submit_calls) == 0
    m1 = json.loads((tmp_path / "retrieval_manifest.json").read_text(encoding="utf-8"))
    assert m1["pending_months"]["2024-08"]["job_id"] == "job-404"
    assert m1.get("expired_jobs", {}) == {}

    # Unrelated network failure
    remote_net = _FailingDownloadRemote("job-net", ConnectionError("network reset"), month="2024-08")
    client_net = _MockCdsClient(remotes={"job-net": remote_net})
    (tmp_path / "retrieval_manifest.json").write_text(
        json.dumps(
            {
                "completed_months": {},
                "pending_months": {"2024-08": {"job_id": "job-net", "status": "successful"}},
                "failed_months": {},
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ConnectionError):
        ingest_month("2024-08", root_dir=tmp_path, cds_client=client_net, poll_interval_s=0.0, sleep_fn=lambda _s: None)
    assert len(client_net.submit_calls) == 0
