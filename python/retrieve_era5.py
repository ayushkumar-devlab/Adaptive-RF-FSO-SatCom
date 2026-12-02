"""Command-line entry point for ERA5 retrieval and offline processing."""

import argparse

import json
import sys
from pathlib import Path

from weather_pipeline import (
    WeatherPipelineError,
    build_monthly_requests,
    cds_credentials_available,
    download_raw_files,
    load_config,
    process_raw_directory,
)


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG = PROJECT_ROOT / "config" / "era5_bengaluru.json"


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Retrieve and process ERA5 hourly data for Bengaluru.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    download = subparsers.add_parser(
        "download",
        help="Download configured monthly NetCDF files, skipping existing files.",
    )
    download.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    download.add_argument(
        "--allow-multiple-years",
        action="store_true",
        help="Explicitly allow a request spanning multiple calendar years.",
    )

    process = subparsers.add_parser(
        "process",
        help="Select the nearest ERA5 grid point and write validated CSV tables.",
    )
    process.add_argument("--config", type=Path, default=DEFAULT_CONFIG)

    subparsers.add_parser(
        "credentials",
        help="Report whether CDS credentials are configured, without showing them.",
    )

    subparsers.add_parser(
        "plan",
        help="Print the configured monthly CDS requests and target file names.",
    )
    plan = subparsers._name_parser_map["plan"]
    plan.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    plan.add_argument("--allow-multiple-years", action="store_true")
    return parser


def main() -> int:
    parser = _build_parser()
    args = parser.parse_args()
    if args.command == "credentials":
        available = cds_credentials_available()
        print(
            "CDS credentials: available"
            if available
            else "CDS credentials: unavailable"
        )
        return 0

    try:
        config = load_config(args.config)
        if args.command in ("download", "plan"):
            allow = getattr(args, "allow_multiple_years", False)
            requests = build_monthly_requests(config, allow)
            if args.command == "plan":
                for index, (dataset, request, target) in enumerate(requests, start=1):
                    print(
                        json.dumps(
                            {
                                "request": index,
                                "dataset": dataset,
                                "target": str(target),
                                "exists": target.is_file(),
                                "year": request["year"][0],
                                "month": request["month"][0],
                                "area": request["area"],
                            },
                            indent=2,
                        )
                    )
                return 0
            if not cds_credentials_available():
                print(
                    "CDS credentials are unavailable. No download was attempted.",
                    file=sys.stderr,
                )
                print(
                    "Create ~/.cdsapirc or set CDSAPI_URL and CDSAPI_KEY.",
                    file=sys.stderr,
                )
                return 2
            completed = download_raw_files(config, allow)
            for path in completed:
                print(f"{path.name}: {path.stat().st_size} bytes")
            return 0

        raw_output, processed_output, metadata_output = process_raw_directory(config)
        print(f"Raw units table: {raw_output}")
        print(f"Processed table: {processed_output}")
        print(f"Metadata: {metadata_output}")
        return 0
    except WeatherPipelineError as exc:
        print(f"Weather pipeline error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
