import json
import sys
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import xarray as xr


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "python"))

from expand_era5_dataset import (  # noqa: E402
    DEFAULT_CONFIG_PATH,
    ExpandedEra5Error,
    build_expanded_plan,
    download_expanded_months,
    load_expanded_config,
    process_expanded_dataset,
)
from weather_pipeline import CDS_DATASET, VARIABLE_SPECS  # noqa: E402


VARIABLE_BASES = {
    "tcc": 0.3,
    "tp": 0.0001,
    "tclw": 0.02,
    "tciw": 0.01,
    "t2m": 293.0,
    "d2m": 288.0,
    "sp": 100000.0,
    "tcwv": 20.0,
}
INSTANT_VARIABLES = ("tcc", "tclw", "tciw", "t2m", "d2m", "sp", "tcwv")


def make_config(raw_dir, processed_dir, start="2025-01-01", end="2025-01-31"):
    return {
        "station": {
            "name": "Bengaluru",
            "latitude_deg": 12.97,
            "longitude_deg": 77.59,
        },
        "bounding_box_margin_deg": 0.25,
        "date_range_utc": {"start_date": start, "end_date": end},
        "allow_multi_year_downloads": True,
        "dataset": CDS_DATASET,
        "temporal_resolution_hours": 1,
        "variables": [spec.dataset_name for spec in VARIABLE_SPECS],
        "output_directories": {
            "raw": str(raw_dir),
            "processed": str(processed_dir),
        },
    }


def write_netcdf(path, variables):
    times = np.asarray(
        ["2025-01-01T00:00:00", "2025-01-01T01:00:00"],
        dtype="datetime64[ns]",
    )
    data_vars = {
        name: (
            ("valid_time", "latitude", "longitude"),
            np.asarray([[[VARIABLE_BASES[name]]], [[VARIABLE_BASES[name]]]]),
        )
        for name in variables
    }
    xr.Dataset(
        data_vars,
        coords={
            "valid_time": times,
            "latitude": [13.0],
            "longitude": [77.5],
        },
    ).to_netcdf(path, engine="netcdf4")
    return Path(path)


def write_complete_netcdf(path):
    return write_netcdf(path, tuple(VARIABLE_BASES))


class NoCallClient:
    def retrieve(self, dataset, request, target):
        raise AssertionError("A valid monthly source must be skipped.")


def test_expanded_config_plans_24_months_without_touching_pilot_paths():
    config = load_expanded_config(DEFAULT_CONFIG_PATH)
    plan = build_expanded_plan(config)

    assert plan["monthly_request_count"] == 24
    assert plan["total_hourly_time_steps"] == 17544
    assert plan["expected_processed_hourly_records"] == 17544
    assert plan["period_utc"] == {
        "start_date": "2024-01-01",
        "end_date": "2025-12-31",
    }
    assert plan["months"][0]["month"] == "2024-01"
    assert plan["months"][-1]["month"] == "2025-12"
    assert config["output_directories"]["raw"].endswith("data/weather/expanded/raw")
    assert config["output_directories"]["processed"].endswith(
        "data/weather/expanded/processed"
    )


def test_downloader_refuses_pilot_raw_directory(tmp_path):
    pilot_raw_dir = PROJECT_ROOT / "data" / "weather" / "raw"
    config = make_config(pilot_raw_dir, tmp_path / "expanded-processed")

    with pytest.raises(ExpandedEra5Error, match="must not overlap"):
        download_expanded_months(config, client=NoCallClient())


def test_valid_existing_month_is_readable_and_skipped_without_overwrite(tmp_path):
    raw_dir = tmp_path / "expanded" / "raw"
    processed_dir = tmp_path / "expanded" / "processed"
    month_dir = raw_dir / "2025-01"
    month_dir.mkdir(parents=True)
    source_path = write_complete_netcdf(
        month_dir / "bengaluru_era5_2025-01.nc"
    )
    original_bytes = source_path.read_bytes()
    config = make_config(raw_dir, processed_dir)

    result = download_expanded_months(config, client=NoCallClient())

    assert result["skipped_months"] == ["2025-01"]
    assert result["failed_months"] == {}
    assert source_path.read_bytes() == original_bytes


def test_download_preserves_both_split_streams_from_mocked_zip(tmp_path):
    raw_dir = tmp_path / "expanded" / "raw"
    processed_dir = tmp_path / "expanded" / "processed"
    fixture_dir = tmp_path / "fixtures"
    raw_dir.mkdir(parents=True)
    fixture_dir.mkdir()
    instant = write_netcdf(fixture_dir / "instant.nc", INSTANT_VARIABLES)
    accum = write_netcdf(fixture_dir / "accum.nc", ("tp",))

    class ZipResponseClient:
        def retrieve(self, dataset, request, target):
            assert dataset == CDS_DATASET
            with zipfile.ZipFile(target, "w") as archive:
                archive.write(instant, arcname="data_stream-oper_stepType-instant.nc")
                archive.write(accum, arcname="data_stream-oper_stepType-accum.nc")

    config = make_config(raw_dir, processed_dir)
    result = download_expanded_months(
        config,
        client=ZipResponseClient(),
    )
    month_dir = raw_dir / "2025-01"

    assert result["completed_months"] == ["2025-01"]
    assert (month_dir / "data_stream-oper_stepType-instant.nc").is_file()
    assert (month_dir / "data_stream-oper_stepType-accum.nc").is_file()
    assert (month_dir / "bengaluru_era5_2025-01_download.zip").is_file()
    skipped = download_expanded_months(config, client=NoCallClient())
    assert skipped["skipped_months"] == ["2025-01"]


def test_failed_month_is_recorded_and_safe_retry_completes_it(tmp_path):
    raw_dir = tmp_path / "expanded" / "raw"
    processed_dir = tmp_path / "expanded" / "processed"
    raw_dir.mkdir(parents=True)
    config = make_config(raw_dir, processed_dir)

    class FailingClient:
        def retrieve(self, dataset, request, target):
            raise OSError("simulated network failure")

    failed = download_expanded_months(config, client=FailingClient())
    manifest_path = raw_dir / "retrieval_manifest.json"
    manifest_after_failure = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert "2025-01" in failed["failed_months"]
    assert manifest_after_failure["failed_months"]["2025-01"]["status"] == (
        "download_or_validation_failed"
    )

    class SuccessfulClient:
        def retrieve(self, dataset, request, target):
            write_complete_netcdf(target)

    retried = download_expanded_months(
        config,
        client=SuccessfulClient(),
        retry_failed_only=True,
    )
    manifest_after_retry = json.loads(manifest_path.read_text(encoding="utf-8"))

    assert retried["completed_months"] == ["2025-01"]
    assert retried["failed_months"] == {}
    assert "2025-01" not in manifest_after_retry["failed_months"]
    assert (raw_dir / "2025-01" / "bengaluru_era5_2025-01.nc").is_file()


def test_corrupt_existing_month_is_not_skipped_or_overwritten(tmp_path):
    raw_dir = tmp_path / "expanded" / "raw"
    processed_dir = tmp_path / "expanded" / "processed"
    month_dir = raw_dir / "2025-01"
    month_dir.mkdir(parents=True)
    corrupt_path = month_dir / "bengaluru_era5_2025-01.nc"
    corrupt_path.write_bytes(b"invalid netcdf content")
    original_bytes = corrupt_path.read_bytes()
    config = make_config(raw_dir, processed_dir)

    class NoDownloadClient:
        def retrieve(self, dataset, request, target):
            raise AssertionError("Corrupt existing sources must not be overwritten.")

    result = download_expanded_months(config, client=NoDownloadClient())

    assert "2025-01" in result["failed_months"]
    assert "2025-01" not in result["skipped_months"]
    assert corrupt_path.read_bytes() == original_bytes


def test_expanded_processor_uses_existing_split_reader_and_records_sources(tmp_path):
    raw_dir = tmp_path / "expanded" / "raw"
    processed_dir = tmp_path / "expanded" / "processed"
    month_dir = raw_dir / "2025-01"
    month_dir.mkdir(parents=True)
    write_netcdf(month_dir / "data_stream-oper_stepType-instant.nc", INSTANT_VARIABLES)
    write_netcdf(month_dir / "data_stream-oper_stepType-accum.nc", ("tp",))
    config = make_config(
        raw_dir,
        processed_dir,
        start="2025-01-01",
        end="2025-01-01",
    )

    raw_output, processed_output, metadata_output = process_expanded_dataset(config)
    raw_table = pd.read_csv(raw_output)
    processed_table = pd.read_csv(processed_output)
    metadata = json.loads(metadata_output.read_text(encoding="utf-8"))

    assert len(raw_table) == len(processed_table) == 2
    validation = metadata["expanded_validation"]
    assert validation["input_record_count"] == validation["output_record_count"] == 2
    assert validation["nearest_grid_point_latitude_longitude"] == [13.0, 77.5]
    assert validation["missing_hour_count"] == 22
    assert metadata["source_files"] == [
        "2025-01/data_stream-oper_stepType-instant.nc",
        "2025-01/data_stream-oper_stepType-accum.nc",
    ]
