"""First-order 1550 nm liquid-cloud attenuation estimate for the ERA5 dataset.

The slant-path correction assumes a plane-parallel, horizontally uniform cloud,
so the cloud path length scales as 1 / sin(elevation). This is a model-derived
estimate, not measured FSO attenuation.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_INPUT_CSV = (
    PROJECT_ROOT / "data" / "weather" / "processed" / "bengaluru_era5_hourly.csv"
)
DEFAULT_OUTPUT_CSV = (
    PROJECT_ROOT
    / "data"
    / "weather"
    / "processed"
    / "bengaluru_era5_cloud_attenuation_1550nm.csv"
)
DEFAULT_METADATA_JSON = (
    PROJECT_ROOT
    / "data"
    / "weather"
    / "processed"
    / "bengaluru_era5_cloud_attenuation_metadata.json"
)

LWP_COLUMN = "era5_total_column_cloud_liquid_water_kg_m2"
WAVELENGTH_NM = 1550
MODEL_NAME = "First-order liquid-cloud optical-depth attenuation"
MODEL_VERSION = "1.0.0"
EXTINCTION_EFFICIENCY = 2.0
WATER_DENSITY_KG_M3 = 1000.0
EFFECTIVE_DROPLET_RADIUS_M = 10e-6
ELEVATION_ANGLES_DEG = (30, 45, 60, 90)
SLANT_OUTPUT_COLUMNS = {
    30: "cloud_attenuation_30deg_db",
    45: "cloud_attenuation_45deg_db",
    60: "cloud_attenuation_60deg_db",
    90: "cloud_attenuation_90deg_db",
}


class OpticalAttenuationError(ValueError):
    """Raised when input data cannot produce a valid attenuation estimate."""


def calculate_cloud_attenuation(data: pd.DataFrame) -> pd.DataFrame:
    """Return a copy of the input with liquid-cloud depth and attenuation columns."""
    if LWP_COLUMN not in data.columns:
        raise OpticalAttenuationError(
            f"Required liquid water path column is missing: {LWP_COLUMN}"
        )

    lwp_series = pd.to_numeric(data[LWP_COLUMN], errors="coerce")
    if lwp_series.isna().any():
        raise OpticalAttenuationError(
            f"{LWP_COLUMN} contains missing or non-numeric values."
        )
    lwp = lwp_series.to_numpy(dtype=float)
    if not np.isfinite(lwp).all():
        raise OpticalAttenuationError(f"{LWP_COLUMN} must contain only finite values.")
    if (lwp < 0).any():
        raise OpticalAttenuationError(f"{LWP_COLUMN} must not contain negative values.")

    with np.errstate(over="ignore", invalid="ignore", divide="ignore"):
        optical_depth = (
            3.0 * EXTINCTION_EFFICIENCY * lwp
        ) / (4.0 * WATER_DENSITY_KG_M3 * EFFECTIVE_DROPLET_RADIUS_M)
        vertical_attenuation = 4.343 * optical_depth
        slant_attenuation = {
            angle: vertical_attenuation
            / np.sin(np.deg2rad(float(angle)))
            for angle in ELEVATION_ANGLES_DEG
        }

    outputs = [optical_depth, vertical_attenuation, *slant_attenuation.values()]
    if any(
        not np.isfinite(values).all() or (values < 0).any()
        for values in outputs
    ):
        raise OpticalAttenuationError(
            "LWP values produce non-finite or negative attenuation outputs."
        )

    result = data.copy()
    result["cloud_optical_depth_1550"] = optical_depth
    result["cloud_attenuation_vertical_db"] = vertical_attenuation
    for angle, column in SLANT_OUTPUT_COLUMNS.items():
        result[column] = slant_attenuation[angle]
    return result


def _metadata_path(path: Path) -> str:
    resolved = path.resolve()
    try:
        return resolved.relative_to(PROJECT_ROOT).as_posix()
    except ValueError:
        return str(resolved)


def _build_metadata(
    input_path: Path,
    output_path: Path,
    input_records: int,
    output_records: int,
) -> dict[str, object]:
    return {
        "wavelength_nm": WAVELENGTH_NM,
        "model_name": MODEL_NAME,
        "model_version": MODEL_VERSION,
        "input_file": _metadata_path(input_path),
        "output_file": _metadata_path(output_path),
        "lwp_input_column": LWP_COLUMN,
        "lwp_input_units": "kg/m^2",
        "extinction_efficiency_q_ext": EXTINCTION_EFFICIENCY,
        "effective_droplet_radius": {
            "value_m": EFFECTIVE_DROPLET_RADIUS_M,
            "value_micrometres": EFFECTIVE_DROPLET_RADIUS_M * 1e6,
            "units": "m",
        },
        "water_density": {
            "value": WATER_DENSITY_KG_M3,
            "units": "kg/m^3",
        },
        "elevation_angles_deg": list(ELEVATION_ANGLES_DEG),
        "equations": {
            "cloud_optical_depth": (
                "tau_cloud = (3 * Q_ext * LWP) / (4 * rho_water * r_eff)"
            ),
            "vertical_attenuation_db": (
                "A_vertical_dB = 4.343 * tau_cloud"
            ),
            "slant_attenuation_db": (
                "A_slant_dB = A_vertical_dB / sin(theta), "
                "with theta converted from degrees to radians"
            ),
        },
        "assumptions": [
            "The cloud layer is plane-parallel and horizontally uniform.",
            "Slant-path cloud liquid water scales as 1 / sin(elevation).",
            "Extinction efficiency and effective droplet radius are fixed at "
            "the model baseline values.",
        ],
        "limitations": [
            "This is a model-derived first-order liquid-cloud attenuation "
            "estimate, not measured FSO attenuation.",
            "Only ERA5 total column cloud liquid water is used; cloud-cover "
            "fraction is not used.",
            "Ice-cloud, fog, aerosol, and rain attenuation are not included.",
        ],
        "generation_timestamp_utc": (
            datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        ),
        "input_record_count": input_records,
        "output_record_count": output_records,
    }


def process_csv(
    input_csv: Path | str = DEFAULT_INPUT_CSV,
    output_csv: Path | str = DEFAULT_OUTPUT_CSV,
    metadata_json: Path | str = DEFAULT_METADATA_JSON,
) -> tuple[pd.DataFrame, dict[str, object]]:
    """Read the input CSV and write an augmented CSV and model metadata."""
    input_path = Path(input_csv)
    output_path = Path(output_csv)
    metadata_path = Path(metadata_json)
    resolved_input = input_path.resolve()
    if resolved_input in {output_path.resolve(), metadata_path.resolve()}:
        raise OpticalAttenuationError(
            "Input CSV and output paths must be different; the input is never overwritten."
        )

    try:
        input_data = pd.read_csv(input_path)
    except (OSError, UnicodeError, pd.errors.ParserError, pd.errors.EmptyDataError) as exc:
        raise OpticalAttenuationError(
            f"Unable to read input CSV {input_path}: {exc}"
        ) from exc

    result = calculate_cloud_attenuation(input_data)
    metadata = _build_metadata(
        input_path,
        output_path,
        input_records=len(input_data),
        output_records=len(result),
    )
    try:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        metadata_path.parent.mkdir(parents=True, exist_ok=True)
        result.to_csv(output_path, index=False)
        metadata_path.write_text(
            json.dumps(metadata, indent=2, allow_nan=False) + "\n",
            encoding="utf-8",
        )
    except OSError as exc:
        raise OpticalAttenuationError(
            f"Unable to write attenuation outputs: {exc}"
        ) from exc
    return result, metadata


def _display_path(path: Path) -> str:
    return _metadata_path(path)


def main() -> int:
    try:
        result, _ = process_csv()
    except OpticalAttenuationError as exc:
        print(f"Optical attenuation error: {exc}", file=sys.stderr)
        return 2

    print(f"Records: {len(result)}")
    print(f"Wavelength: {WAVELENGTH_NM} nm")
    print(
        "Baseline assumptions: "
        f"Q_ext={EXTINCTION_EFFICIENCY:g}, "
        f"rho_water={WATER_DENSITY_KG_M3:g} kg/m^3, "
        f"r_eff={EFFECTIVE_DROPLET_RADIUS_M * 1e6:g} micrometres"
    )
    for angle in ELEVATION_ANGLES_DEG:
        values = result[SLANT_OUTPUT_COLUMNS[angle]]
        print(
            f"{angle} deg attenuation (dB): "
            f"min={values.min():.6f}, mean={values.mean():.6f}, "
            f"max={values.max():.6f}"
        )
    print(f"Output CSV: {_display_path(DEFAULT_OUTPUT_CSV)}")
    print(f"Metadata JSON: {_display_path(DEFAULT_METADATA_JSON)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
