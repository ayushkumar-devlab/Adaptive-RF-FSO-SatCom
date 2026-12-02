"""Safe monthly download and local processing for the 2024-2025 ERA5 expansion."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile
import zipfile
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

from optical_attenuation import OpticalAttenuationError
from optical_attenuation import process_csv as process_attenuation_csv
from optical_sensitivity import (
    OpticalSensitivityError,
    process_sensitivity,
)
from weather_pipeline import (
    CDS_DATASET,
    PROJECT_ROOT,
    SPEC_BY_NAME,
    VARIABLE_SPECS,
    WeatherPipelineError,
    _make_cds_client,
    _resolve_project_path,
    build_monthly_requests,
    load_config,
    process_hourly_dataframe,
    read_netcdf_nearest_gridpoint,
    read_netcdf_nearest_gridpoints,
    validate_config,
)


DEFAULT_CONFIG_PATH = (
    PROJECT_ROOT / "config" / "era5_bengaluru_expanded.json"
)
PILOT_RAW_DIR = PROJECT_ROOT / "data" / "weather" / "raw"
PILOT_PROCESSED_DIR = PROJECT_ROOT / "data" / "weather" / "processed"
RAW_MANIFEST_NAME = "retrieval_manifest.json"
EXPECTED_START = date(2024, 1, 1)
EXPECTED_END = date(2025, 12, 31)
EXPECTED_HOURLY_RECORDS = 17_544


class ExpandedEra5Error(RuntimeError):
    """Raised when an expanded ERA5 request or local processing step fails."""


def _paths_overlap(first: Path, second: Path) -> bool:
    first = first.resolve()
    second = second.resolve()
    return first == second or first in second.parents or second in first.parents


def _validate_expanded_paths(config: dict[str, Any]) -> tuple[Path, Path]:
    directories = config["output_directories"]
    raw_dir = _resolve_project_path(directories["raw"])
    processed_dir = _resolve_project_path(directories["processed"])
    if _paths_overlap(raw_dir, processed_dir):
        raise ExpandedEra5Error(
            "Expanded raw and processed directories must be separate."
        )
    for expanded_path in (raw_dir, processed_dir):
        if _paths_overlap(expanded_path, PILOT_RAW_DIR) or _paths_overlap(
            expanded_path, PILOT_PROCESSED_DIR
        ):
            raise ExpandedEra5Error(
                "Expanded output paths must not overlap the existing pilot "
                "weather directories."
            )
    expected_variables = set(SPEC_BY_NAME)
    if set(config["variables"]) != expected_variables:
        raise ExpandedEra5Error(
            "Expanded ERA5 configuration must request all eight configured "
            "weather variables."
        )
    return raw_dir, processed_dir


def load_expanded_config(path: Path | str = DEFAULT_CONFIG_PATH) -> dict[str, Any]:
    config = load_config(path)
    start, end = validate_config(config)
    if start != EXPECTED_START or end != EXPECTED_END:
        raise ExpandedEra5Error(
            "Expanded config must cover 2024-01-01 through 2025-12-31."
        )
    _validate_expanded_paths(config)
    return config


def build_expanded_plan(config: dict[str, Any]) -> dict[str, Any]:
    """Describe request count and temporal scope without checking credentials."""
    start, end = validate_config(config)
    raw_dir, _ = _validate_expanded_paths(config)
    requests = build_monthly_requests(config)
    months = []
    total_hours = 0
    for _, request, _ in requests:
        month = f"{request['year'][0]}-{request['month'][0]}"
        hours = len(request["day"]) * len(request["time"])
        total_hours += hours
        months.append(
            {
                "month": month,
                "days": len(request["day"]),
                "hourly_time_steps": hours,
                "source_directory": (raw_dir / month).relative_to(PROJECT_ROOT).as_posix(),
                "expected_sources": [
                    f"bengaluru_era5_{month}.nc",
                    "data_stream-oper_stepType-instant.nc",
                    "data_stream-oper_stepType-accum.nc",
                ],
            }
        )
    request_sample = requests[0][1]
    return {
        "dataset": CDS_DATASET,
        "period_utc": {
            "start_date": start.isoformat(),
            "end_date": end.isoformat(),
        },
        "monthly_request_count": len(requests),
        "total_hourly_time_steps": total_hours,
        "expected_processed_hourly_records": EXPECTED_HOURLY_RECORDS,
        "station": config["station"],
        "bounding_box_area_north_west_south_east": request_sample["area"],
        "variables": config["variables"],
        "times_per_day": len(request_sample["time"]),
        "download_directory": raw_dir.relative_to(PROJECT_ROOT).as_posix(),
        "estimated_download_bytes": None,
        "download_size_note": (
            "Exact bytes depend on CDS NetCDF encoding and are not estimated "
            "without downloading."
        ),
        "months": months,
    }


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _read_manifest(raw_dir: Path) -> dict[str, Any]:
    manifest_path = raw_dir / RAW_MANIFEST_NAME
    if not manifest_path.exists():
        return {
            "dataset": CDS_DATASET,
            "completed_months": {},
            "failed_months": {},
        }
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ExpandedEra5Error(
            f"Expanded retrieval manifest is unreadable: {manifest_path}"
        ) from exc
    if not isinstance(manifest, dict):
        raise ExpandedEra5Error(
            f"Expanded retrieval manifest is invalid: {manifest_path}"
        )
    manifest.setdefault("completed_months", {})
    manifest.setdefault("failed_months", {})
    if not isinstance(manifest["completed_months"], dict) or not isinstance(
        manifest["failed_months"], dict
    ):
        raise ExpandedEra5Error(
            f"Expanded retrieval manifest has invalid month records: {manifest_path}"
        )
    manifest["dataset"] = CDS_DATASET
    return manifest


def _write_manifest(raw_dir: Path, manifest: dict[str, Any]) -> None:
    manifest_path = raw_dir / RAW_MANIFEST_NAME
    temporary_path = manifest_path.with_name(manifest_path.name + ".tmp")
    temporary_path.write_text(
        json.dumps(manifest, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary_path, manifest_path)


def _month_source_files(
    month_directory: Path,
    station: dict[str, Any],
) -> tuple[list[Path], pd.DataFrame, tuple[float, float]]:
    if not month_directory.is_dir():
        raise ExpandedEra5Error(
            f"Monthly source directory is absent: {month_directory}"
        )
    netcdf_files = sorted(month_directory.glob("*.nc"))
    if not netcdf_files:
        raise ExpandedEra5Error(
            f"Monthly source directory has no NetCDF files: {month_directory}"
        )

    instant_files = [
        path for path in netcdf_files if "stepType-instant" in path.name
    ]
    accum_files = [
        path for path in netcdf_files if "stepType-accum" in path.name
    ]
    try:
        if instant_files or accum_files:
            if len(instant_files) > 1 or len(accum_files) > 1:
                raise ExpandedEra5Error(
                    f"Multiple split stream files exist for {month_directory.name}."
                )
            if not instant_files:
                raise ExpandedEra5Error(
                    f"Monthly source {month_directory.name} is missing the instant stream."
                )
            if not accum_files:
                raise ExpandedEra5Error(
                    f"Monthly source {month_directory.name} is missing the accum stream."
                )
            if len(netcdf_files) != 2:
                raise ExpandedEra5Error(
                    f"Unexpected NetCDF files are present for {month_directory.name}."
                )
            frame, grid_point = read_netcdf_nearest_gridpoints(
                [instant_files[0], accum_files[0]], station
            )
            return [instant_files[0], accum_files[0]], frame, grid_point

        if len(netcdf_files) != 1:
            raise ExpandedEra5Error(
                f"Expected one combined NetCDF file for {month_directory.name}; "
                f"found {len(netcdf_files)}."
            )
        frame, grid_point = read_netcdf_nearest_gridpoint(netcdf_files[0], station)
        return netcdf_files, frame, grid_point
    except WeatherPipelineError as exc:
        raise ExpandedEra5Error(
            f"Monthly NetCDF validation failed for {month_directory.name}: {exc}"
        ) from exc


def _materialize_download(
    response_path: Path,
    staging_directory: Path,
    month: str,
    station: dict[str, Any],
) -> list[Path]:
    if not response_path.is_file() or response_path.stat().st_size == 0:
        raise ExpandedEra5Error(
            f"CDS returned no non-empty source file for {month}."
        )

    if zipfile.is_zipfile(response_path):
        try:
            with zipfile.ZipFile(response_path) as archive:
                netcdf_members = [
                    info
                    for info in archive.infolist()
                    if not info.is_dir() and Path(info.filename).suffix.lower() == ".nc"
                ]
                if not netcdf_members:
                    raise ExpandedEra5Error(
                        f"CDS archive for {month} contains no NetCDF sources."
                    )
                member_names = [Path(info.filename).name for info in netcdf_members]
                if len(set(member_names)) != len(member_names):
                    raise ExpandedEra5Error(
                        f"CDS archive for {month} contains duplicate NetCDF names."
                    )
                for info, filename in zip(netcdf_members, member_names):
                    destination = staging_directory / filename
                    with archive.open(info) as source, destination.open("xb") as target:
                        shutil.copyfileobj(source, target)
        except zipfile.BadZipFile as exc:
            raise ExpandedEra5Error(
                f"CDS returned a corrupt ZIP archive for {month}."
            ) from exc

        archive_path = staging_directory / f"bengaluru_era5_{month}_download.zip"
        response_path.rename(archive_path)
    else:
        combined_path = staging_directory / f"bengaluru_era5_{month}.nc"
        response_path.rename(combined_path)

    source_files, _, _ = _month_source_files(staging_directory, station)
    return source_files


def _month_from_request(request: dict[str, Any]) -> str:
    return f"{request['year'][0]}-{request['month'][0]}"


def download_expanded_months(
    config: dict[str, Any],
    client: Any | None = None,
    retry_failed_only: bool = False,
) -> dict[str, Any]:
    """Download only missing months, validating every existing month before skip."""
    validate_config(config)
    raw_dir, _ = _validate_expanded_paths(config)
    requests = build_monthly_requests(config)
    raw_dir.mkdir(parents=True, exist_ok=True)
    manifest = _read_manifest(raw_dir)
    previously_failed = set(manifest["failed_months"])
    if retry_failed_only and not previously_failed:
        return {
            "completed_months": [],
            "skipped_months": [],
            "failed_months": {},
        }

    completed: list[str] = []
    skipped: list[str] = []
    for dataset, request, _ in requests:
        month = _month_from_request(request)
        if retry_failed_only and month not in previously_failed:
            continue
        month_directory = raw_dir / month
        if month_directory.exists():
            try:
                source_files, _, _ = _month_source_files(
                    month_directory, config["station"]
                )
            except ExpandedEra5Error as exc:
                manifest["failed_months"][month] = {
                    "failed_at_utc": _utc_now(),
                    "failure_type": type(exc).__name__,
                    "status": "existing_month_sources_are_incomplete_or_invalid",
                }
                _write_manifest(raw_dir, manifest)
                continue
            manifest["completed_months"][month] = {
                "completed_at_utc": manifest["completed_months"]
                .get(month, {})
                .get("completed_at_utc", _utc_now()),
                "source_files": [
                    path.relative_to(raw_dir).as_posix() for path in source_files
                ],
            }
            manifest["failed_months"].pop(month, None)
            _write_manifest(raw_dir, manifest)
            skipped.append(month)
            continue

        if client is None:
            try:
                client = _make_cds_client()
            except WeatherPipelineError as exc:
                raise ExpandedEra5Error(
                    "Unable to initialize the CDS client. Verify local CDS "
                    "configuration; credential values are not displayed."
                ) from exc

        try:
            with tempfile.TemporaryDirectory(
                prefix=f".staging-{month}-",
                dir=str(raw_dir),
            ) as temporary_directory:
                staging_directory = Path(temporary_directory)
                response_path = staging_directory / "response.download"
                client.retrieve(dataset, request, str(response_path))
                source_files = _materialize_download(
                    response_path,
                    staging_directory,
                    month,
                    config["station"],
                )
                if month_directory.exists():
                    raise ExpandedEra5Error(
                        f"Monthly source directory appeared during download: "
                        f"{month_directory}"
                    )
                staging_directory.rename(month_directory)
        except Exception as exc:
            manifest["failed_months"][month] = {
                "failed_at_utc": _utc_now(),
                "failure_type": type(exc).__name__,
                "status": "download_or_validation_failed",
            }
            _write_manifest(raw_dir, manifest)
            continue

        relative_sources = [
            (month_directory / path.name).relative_to(raw_dir).as_posix()
            for path in source_files
        ]
        manifest["completed_months"][month] = {
            "completed_at_utc": _utc_now(),
            "source_files": relative_sources,
        }
        manifest["failed_months"].pop(month, None)
        _write_manifest(raw_dir, manifest)
        completed.append(month)

    failures = {
        month: manifest["failed_months"][month]
        for month in manifest["failed_months"]
        if month in {_month_from_request(request) for _, request, _ in requests}
    }
    return {
        "completed_months": completed,
        "skipped_months": skipped,
        "failed_months": failures,
    }


def process_expanded_dataset(config: dict[str, Any]) -> tuple[Path, Path, Path]:
    """Process validated monthly source folders using existing ERA5 functions."""
    start, end = validate_config(config)
    raw_dir, processed_dir = _validate_expanded_paths(config)
    requests = build_monthly_requests(config)
    frames: list[pd.DataFrame] = []
    source_files: list[str] = []
    selected_grid_point: tuple[float, float] | None = None
    month_sources: list[dict[str, Any]] = []

    for _, request, _ in requests:
        month = _month_from_request(request)
        month_directory = raw_dir / month
        files, frame, grid_point = _month_source_files(
            month_directory, config["station"]
        )
        if selected_grid_point is None:
            selected_grid_point = grid_point
        elif grid_point != selected_grid_point:
            raise ExpandedEra5Error(
                f"Nearest grid point differs in monthly source {month}."
            )
        frames.append(frame)
        relative_names = [
            path.relative_to(raw_dir).as_posix() for path in files
        ]
        source_files.extend(relative_names)
        month_sources.append({"month": month, "source_files": relative_names})

    data = pd.concat(frames, ignore_index=True)
    timestamps = pd.to_datetime(data["timestamp_utc"], utc=True, errors="coerce")
    if timestamps.isna().any():
        raise ExpandedEra5Error("Monthly sources contain invalid timestamps.")
    start_timestamp = pd.Timestamp(start, tz="UTC")
    end_timestamp = pd.Timestamp(end, tz="UTC") + pd.Timedelta(hours=23)
    in_range = timestamps.ge(start_timestamp) & timestamps.le(end_timestamp)
    data = data.loc[in_range].copy()
    timestamps = timestamps.loc[in_range]
    if data.empty:
        raise ExpandedEra5Error("No hourly rows fall inside the expanded period.")
    if timestamps.duplicated().any():
        raise ExpandedEra5Error("Expanded source files contain duplicate timestamps.")

    data["timestamp_utc"] = timestamps
    data = data.sort_values("timestamp_utc").reset_index(drop=True)
    actual_index = pd.DatetimeIndex(data["timestamp_utc"])
    expected_index = pd.date_range(
        start_timestamp,
        end_timestamp,
        freq="h",
        tz="UTC",
    )
    expected_hourly_count = len(expected_index)
    missing_hours = expected_index.difference(actual_index)
    required_names = [spec.dataset_name for spec in VARIABLE_SPECS]
    if any(name not in data.columns for name in required_names):
        raise ExpandedEra5Error(
            "Processed monthly input is missing one or more of the eight "
            "required ERA5 variables."
        )

    retrieval_timestamp = None
    manifest = _read_manifest(raw_dir)
    completed_timestamps = [
        entry["completed_at_utc"]
        for entry in manifest["completed_months"].values()
        if isinstance(entry, dict) and entry.get("completed_at_utc")
    ]
    if completed_timestamps:
        retrieval_timestamp = max(completed_timestamps)
    raw_table, processed_table, metadata = process_hourly_dataframe(
        data,
        config["station"],
        requested_period=config["date_range_utc"],
        retrieval_timestamp_utc=retrieval_timestamp,
        source_files=source_files,
    )

    metadata["expanded_validation"] = {
        "expected_hourly_count": expected_hourly_count,
        "actual_hourly_count": len(processed_table),
        "first_timestamp_utc": (
            actual_index.min().isoformat().replace("+00:00", "Z")
        ),
        "last_timestamp_utc": (
            actual_index.max().isoformat().replace("+00:00", "Z")
        ),
        "duplicate_timestamp_count": 0,
        "missing_hour_count": len(missing_hours),
        "first_missing_hours_utc": [
            value.isoformat().replace("+00:00", "Z")
            for value in missing_hours[:100]
        ],
        "required_era5_variables_present": required_names,
        "nearest_grid_point_latitude_longitude": list(selected_grid_point),
        "monthly_source_streams": month_sources,
        "input_record_count": len(data),
        "output_record_count": len(processed_table),
        "record_count_matches_metadata": (
            len(data) == len(processed_table) == len(raw_table)
        ),
    }
    if len(processed_table) != len(raw_table):
        raise ExpandedEra5Error(
            "Raw and processed expanded outputs have different record counts."
        )

    raw_output = processed_dir / "bengaluru_era5_hourly_raw_units.csv"
    processed_output = processed_dir / "bengaluru_era5_hourly.csv"
    metadata_output = processed_dir / "bengaluru_era5_metadata.json"
    try:
        processed_dir.mkdir(parents=True, exist_ok=True)
        raw_table.to_csv(raw_output, index=False)
        processed_table.to_csv(processed_output, index=False)
        metadata["raw_units_table"] = raw_output.name
        metadata["processed_table"] = processed_output.name
        metadata_output.write_text(
            json.dumps(metadata, indent=2, allow_nan=False) + "\n",
            encoding="utf-8",
        )
    except OSError as exc:
        raise ExpandedEra5Error(
            f"Unable to write expanded processed outputs: {exc}"
        ) from exc
    return raw_output, processed_output, metadata_output


def process_expanded_attenuation(config: dict[str, Any]) -> tuple[Path, Path]:
    _, processed_dir = _validate_expanded_paths(config)
    input_csv = processed_dir / "bengaluru_era5_hourly.csv"
    output_csv = processed_dir / "bengaluru_era5_cloud_attenuation_1550nm.csv"
    metadata_json = (
        processed_dir / "bengaluru_era5_cloud_attenuation_metadata.json"
    )
    try:
        _, metadata = process_attenuation_csv(
            input_csv=input_csv,
            output_csv=output_csv,
            metadata_json=metadata_json,
        )
    except OpticalAttenuationError as exc:
        raise ExpandedEra5Error(str(exc)) from exc
    if metadata["input_record_count"] != metadata["output_record_count"]:
        raise ExpandedEra5Error(
            "Expanded attenuation input/output record counts do not match."
        )
    return output_csv, metadata_json


def process_expanded_sensitivity(
    config: dict[str, Any],
) -> tuple[Path, Path, Path]:
    _, processed_dir = _validate_expanded_paths(config)
    input_csv = (
        processed_dir / "bengaluru_era5_cloud_attenuation_1550nm.csv"
    )
    output_csv = processed_dir / "bengaluru_era5_optical_sensitivity.csv"
    metadata_json = (
        processed_dir / "bengaluru_era5_optical_sensitivity_metadata.json"
    )
    report_txt = (
        processed_dir / "bengaluru_era5_optical_sensitivity_report.txt"
    )
    try:
        _, metadata = process_sensitivity(
            input_csv=input_csv,
            output_csv=output_csv,
            metadata_json=metadata_json,
            report_txt=report_txt,
        )
    except OpticalSensitivityError as exc:
        raise ExpandedEra5Error(str(exc)) from exc
    if metadata["input_record_count"] != metadata["output_record_count"]:
        raise ExpandedEra5Error(
            "Expanded sensitivity input/output record counts do not match."
        )
    return output_csv, metadata_json, report_txt


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Manage the separate 2024-2025 Bengaluru ERA5 expansion."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    plan = commands.add_parser(
        "plan",
        help="Print all monthly requests and scope without accessing credentials.",
    )
    plan.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH)
    download = commands.add_parser(
        "download",
        help="Download missing months; live CDS requests are made only by this command.",
    )
    download.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH)
    download.add_argument(
        "--retry-failed",
        action="store_true",
        help="Retry only months recorded as failed in the expanded retrieval manifest.",
    )
    process = commands.add_parser(
        "process", help="Process downloaded monthly files locally."
    )
    process.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH)
    attenuation = commands.add_parser(
        "attenuation",
        help="Create expanded 1550 nm liquid-cloud attenuation outputs locally.",
    )
    attenuation.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH)
    sensitivity = commands.add_parser(
        "sensitivity",
        help="Create expanded optical sensitivity outputs locally.",
    )
    sensitivity.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH)
    return parser


def main() -> int:
    parser = _build_parser()
    args = parser.parse_args()
    try:
        config = load_expanded_config(args.config)
        if args.command == "plan":
            print(json.dumps(build_expanded_plan(config), indent=2))
            return 0
        if args.command == "download":
            result = download_expanded_months(
                config,
                retry_failed_only=args.retry_failed,
            )
            print(f"Downloaded months: {result['completed_months']}")
            print(f"Already valid months skipped: {result['skipped_months']}")
            if result["failed_months"]:
                for month, failure in sorted(result["failed_months"].items()):
                    next_step = (
                        "inspect and move the invalid monthly directory aside "
                        "before retrying."
                        if failure["status"]
                        == "existing_month_sources_are_incomplete_or_invalid"
                        else "retry with --retry-failed."
                    )
                    print(
                        f"Failed month {month} ({failure['failure_type']}); "
                        f"{next_step}",
                        file=sys.stderr,
                    )
                return 1
            return 0
        if args.command == "process":
            outputs = process_expanded_dataset(config)
            for path in outputs:
                print(path)
            return 0
        if args.command == "attenuation":
            for path in process_expanded_attenuation(config):
                print(path)
            return 0
        if args.command == "sensitivity":
            for path in process_expanded_sensitivity(config):
                print(path)
            return 0
    except (ExpandedEra5Error, WeatherPipelineError) as exc:
        print(f"Expanded ERA5 error: {exc}", file=sys.stderr)
        return 2
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
