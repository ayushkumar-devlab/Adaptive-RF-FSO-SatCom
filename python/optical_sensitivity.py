"""Scientific sensitivity analysis for the 1550 nm cloud attenuation estimate.

ERA5 total column cloud liquid water is a grid-cell atmospheric quantity, not a
direct measurement of the liquid water path intersected by a satellite optical
beam. Results from this module are model-derived sensitivities, not measured
FSO attenuation.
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
    PROJECT_ROOT
    / "data"
    / "weather"
    / "processed"
    / "bengaluru_era5_cloud_attenuation_1550nm.csv"
)
DEFAULT_OUTPUT_CSV = (
    PROJECT_ROOT
    / "data"
    / "weather"
    / "processed"
    / "bengaluru_era5_optical_sensitivity.csv"
)
DEFAULT_METADATA_JSON = (
    PROJECT_ROOT
    / "data"
    / "weather"
    / "processed"
    / "bengaluru_era5_optical_sensitivity_metadata.json"
)
DEFAULT_REPORT_TXT = (
    PROJECT_ROOT
    / "data"
    / "weather"
    / "processed"
    / "bengaluru_era5_optical_sensitivity_report.txt"
)

TIMESTAMP_COLUMN = "timestamp_utc"
CLOUD_COVER_COLUMN = "era5_total_cloud_cover_fraction"
LWP_COLUMN = "era5_total_column_cloud_liquid_water_kg_m2"
WAVELENGTH_NM = 1550
MODEL_NAME = "First-order liquid-cloud optical-depth sensitivity analysis"
MODEL_VERSION = "1.0.0"
EXTINCTION_EFFICIENCY = 2.0
WATER_DENSITY_KG_M3 = 1000.0
EFFECTIVE_DROPLET_RADII_UM = (5, 10, 15, 20)
ELEVATION_ANGLES_DEG = (30, 45, 60, 90)
ATTENUATION_CONSTANT = 4.343


class OpticalSensitivityError(ValueError):
    """Raised when source data cannot support a valid sensitivity analysis."""


def _validated_source_values(
    data: pd.DataFrame,
) -> tuple[np.ndarray, np.ndarray]:
    for column in (TIMESTAMP_COLUMN, CLOUD_COVER_COLUMN, LWP_COLUMN):
        if column not in data.columns:
            raise OpticalSensitivityError(
                f"Required input column is missing: {column}"
            )

    cloud_cover = pd.to_numeric(data[CLOUD_COVER_COLUMN], errors="coerce")
    lwp = pd.to_numeric(data[LWP_COLUMN], errors="coerce")
    if cloud_cover.isna().any():
        raise OpticalSensitivityError(
            f"{CLOUD_COVER_COLUMN} contains missing or non-numeric values."
        )
    if lwp.isna().any():
        raise OpticalSensitivityError(
            f"{LWP_COLUMN} contains missing or non-numeric values."
        )

    cloud_values = cloud_cover.to_numpy(dtype=float)
    lwp_values = lwp.to_numpy(dtype=float)
    if not np.isfinite(cloud_values).all():
        raise OpticalSensitivityError(
            f"{CLOUD_COVER_COLUMN} must contain only finite values."
        )
    if not np.isfinite(lwp_values).all():
        raise OpticalSensitivityError(f"{LWP_COLUMN} must contain only finite values.")
    if ((cloud_values < 0.0) | (cloud_values > 1.0)).any():
        raise OpticalSensitivityError(
            f"{CLOUD_COVER_COLUMN} values must be within 0 and 1."
        )
    if (lwp_values < 0.0).any():
        raise OpticalSensitivityError(f"{LWP_COLUMN} must not contain negative values.")
    if len(data) == 0:
        raise OpticalSensitivityError("Input data contains no records.")
    return cloud_values, lwp_values


def calculate_sensitivity(data: pd.DataFrame) -> pd.DataFrame:
    """Return all radius/elevation scenarios while preserving source columns."""
    _, lwp = _validated_source_values(data)
    result = data.copy()

    with np.errstate(over="ignore", invalid="ignore", divide="ignore"):
        for radius_um in EFFECTIVE_DROPLET_RADII_UM:
            radius_m = radius_um * 1e-6
            optical_depth = (
                3.0 * EXTINCTION_EFFICIENCY * lwp
            ) / (4.0 * WATER_DENSITY_KG_M3 * radius_m)
            vertical_attenuation = ATTENUATION_CONSTANT * optical_depth
            result[f"cloud_optical_depth_{radius_um}um"] = optical_depth
            for angle in ELEVATION_ANGLES_DEG:
                slant_attenuation = vertical_attenuation / np.sin(
                    np.deg2rad(float(angle))
                )
                result[
                    f"cloud_attenuation_{radius_um}um_{angle}deg_db"
                ] = slant_attenuation

    added_columns = [
        column
        for column in result.columns
        if column not in data.columns
    ]
    output_values = result[added_columns].to_numpy(dtype=float)
    if not np.isfinite(output_values).all() or (output_values < 0.0).any():
        raise OpticalSensitivityError(
            "Source LWP values produce non-finite or negative sensitivity results."
        )
    return result


def _distribution(values: np.ndarray) -> dict[str, float | int]:
    series = pd.Series(values, dtype=float)
    quantiles = series.quantile([0.25, 0.5, 0.75])
    return {
        "count": int(series.count()),
        "minimum": float(series.min()),
        "mean": float(series.mean()),
        "standard_deviation": float(series.std(ddof=0)),
        "25th_percentile": float(quantiles.loc[0.25]),
        "median": float(quantiles.loc[0.5]),
        "75th_percentile": float(quantiles.loc[0.75]),
        "maximum": float(series.max()),
    }


def cloud_data_diagnostics(data: pd.DataFrame) -> dict[str, object]:
    """Summarize cloud cover and LWP without treating cover as attenuation."""
    cloud_cover, lwp = _validated_source_values(data)
    cloud_series = pd.Series(cloud_cover)
    lwp_series = pd.Series(lwp)
    if cloud_series.nunique() < 2 or lwp_series.nunique() < 2:
        pearson = spearman = np.nan
    else:
        pearson = cloud_series.corr(lwp_series, method="pearson")
        spearman = cloud_series.corr(lwp_series, method="spearman")

    return {
        "total_cloud_cover_distribution": _distribution(cloud_cover),
        "liquid_water_path_distribution": _distribution(lwp),
        "zero_lwp_record_count": int((lwp == 0.0).sum()),
        "positive_lwp_record_count": int((lwp > 0.0).sum()),
        "cloud_cover_lwp_relationship": {
            "pearson_correlation": (
                float(pearson) if np.isfinite(pearson) else None
            ),
            "spearman_correlation": (
                float(spearman) if np.isfinite(spearman) else None
            ),
        },
        "cloud_cover_below_0_1_with_positive_lwp_record_count": int(
            ((cloud_cover < 0.1) & (lwp > 0.0)).sum()
        ),
    }


def _metadata_path(path: Path) -> str:
    resolved = path.resolve()
    try:
        return resolved.relative_to(PROJECT_ROOT).as_posix()
    except ValueError:
        return str(resolved)


def _sensitivity_summaries(
    result: pd.DataFrame,
) -> tuple[list[dict[str, float | int]], list[dict[str, float | int]]]:
    radius_summary = []
    for radius_um in EFFECTIVE_DROPLET_RADII_UM:
        radius_summary.append(
            {
                "effective_droplet_radius_um": radius_um,
                "mean_cloud_optical_depth": float(
                    result[f"cloud_optical_depth_{radius_um}um"].mean()
                ),
                "mean_vertical_attenuation_db": float(
                    result[
                        f"cloud_attenuation_{radius_um}um_90deg_db"
                    ].mean()
                ),
            }
        )

    elevation_summary = []
    for angle in ELEVATION_ANGLES_DEG:
        elevation_summary.append(
            {
                "elevation_angle_deg": angle,
                "mean_slant_attenuation_db_at_10um": float(
                    result[f"cloud_attenuation_10um_{angle}deg_db"].mean()
                ),
            }
        )
    return radius_summary, elevation_summary


def _build_metadata(
    input_path: Path,
    output_path: Path,
    input_records: int,
    output_records: int,
    diagnostics: dict[str, object],
    radius_summary: list[dict[str, float | int]],
    elevation_summary: list[dict[str, float | int]],
) -> dict[str, object]:
    return {
        "wavelength_nm": WAVELENGTH_NM,
        "model_name": MODEL_NAME,
        "model_version": MODEL_VERSION,
        "input_file": _metadata_path(input_path),
        "output_file": _metadata_path(output_path),
        "cloud_cover_input_column": CLOUD_COVER_COLUMN,
        "cloud_cover_input_units": "fraction (diagnostic only)",
        "lwp_input_column": LWP_COLUMN,
        "lwp_input_units": "kg/m^2",
        "extinction_efficiency_q_ext": EXTINCTION_EFFICIENCY,
        "water_density_kg_m3": WATER_DENSITY_KG_M3,
        "effective_droplet_radii_micrometres": list(
            EFFECTIVE_DROPLET_RADII_UM
        ),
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
            "ERA5 total column cloud liquid water is used as a grid-cell "
            "atmospheric quantity and is not assumed to be a direct beam-path "
            "measurement.",
            "The plane-parallel, horizontally uniform cloud assumption is used "
            "for the 1/sin(elevation) slant-path correction.",
            "Q_ext is fixed at 2 and water density is fixed at 1000 kg/m^3.",
            "The tested effective droplet radii are 5, 10, 15, and 20 micrometres.",
            "Cloud cover is used only for diagnostics, never as an attenuation "
            "multiplier or liquid-cloud fraction.",
            "Zero attenuation occurs only when the input LWP is exactly zero.",
        ],
        "limitations": [
            "Grid-mean LWP may not represent the liquid water intersected by an "
            "individual satellite optical beam; sub-grid cloud structure and "
            "beam-path location are unknown.",
            "This is a model-derived sensitivity estimate, not measured FSO "
            "attenuation.",
            "The model excludes ice-cloud, fog, aerosol, and rain attenuation.",
            "The plane-parallel, horizontally uniform cloud assumption is an "
            "approximation and does not model cloud geometry or horizontal "
            "variability.",
        ],
        "diagnostics": diagnostics,
        "radius_sensitivity_summary": radius_summary,
        "elevation_sensitivity_summary": elevation_summary,
        "generation_timestamp_utc": (
            datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        ),
        "input_record_count": input_records,
        "output_record_count": output_records,
    }


def _build_report(metadata: dict[str, object]) -> str:
    diagnostics = metadata["diagnostics"]
    radius_summary = metadata["radius_sensitivity_summary"]
    elevation_summary = metadata["elevation_sensitivity_summary"]
    cloud_stats = diagnostics["total_cloud_cover_distribution"]
    lwp_stats = diagnostics["liquid_water_path_distribution"]
    relationship = diagnostics["cloud_cover_lwp_relationship"]

    lines = [
        "1550 nm ERA5 Liquid-Cloud Optical Sensitivity",
        "=" * 47,
        "Model-derived sensitivity analysis; not measured FSO attenuation.",
        f"Records: {metadata['input_record_count']}",
        "",
        "Baseline assumptions",
        f"- Q_ext: {EXTINCTION_EFFICIENCY:g}",
        f"- Water density: {WATER_DENSITY_KG_M3:g} kg/m^3",
        f"- Effective droplet radii: {', '.join(map(str, EFFECTIVE_DROPLET_RADII_UM))} um",
        f"- Elevation angles: {', '.join(map(str, ELEVATION_ANGLES_DEG))} degrees",
        "",
        "Droplet-radius sensitivity (record means)",
        "radius_um, mean_tau_cloud, mean_vertical_attenuation_db",
    ]
    for row in radius_summary:
        lines.append(
            f"{row['effective_droplet_radius_um']}, "
            f"{row['mean_cloud_optical_depth']:.8f}, "
            f"{row['mean_vertical_attenuation_db']:.8f}"
        )

    lines.extend(
        [
            "",
            "Elevation sensitivity at 10 um (mean slant attenuation, dB)",
            "elevation_deg, mean_slant_attenuation_db",
        ]
    )
    for row in elevation_summary:
        lines.append(
            f"{row['elevation_angle_deg']}, "
            f"{row['mean_slant_attenuation_db_at_10um']:.8f}"
        )

    lines.extend(
        [
            "",
            "Cloud-data diagnostics",
            (
                "Total cloud cover: "
                f"min={cloud_stats['minimum']:.6f}, "
                f"mean={cloud_stats['mean']:.6f}, "
                f"median={cloud_stats['median']:.6f}, "
                f"max={cloud_stats['maximum']:.6f}"
            ),
            (
                "Liquid water path (kg/m^2): "
                f"min={lwp_stats['minimum']:.8f}, "
                f"mean={lwp_stats['mean']:.8f}, "
                f"median={lwp_stats['median']:.8f}, "
                f"max={lwp_stats['maximum']:.8f}"
            ),
            f"Zero-LWP records: {diagnostics['zero_lwp_record_count']}",
            f"Positive-LWP records: {diagnostics['positive_lwp_record_count']}",
            (
                "Cloud cover below 0.1 with positive LWP: "
                f"{diagnostics['cloud_cover_below_0_1_with_positive_lwp_record_count']}"
            ),
            (
                "Cloud cover/LWP correlation: "
                f"Pearson={relationship['pearson_correlation']}, "
                f"Spearman={relationship['spearman_correlation']}"
            ),
            "",
            "Interpretation and limitations",
            "- Cloud cover is diagnostic only; it is not an attenuation multiplier.",
            "- ERA5 grid-mean LWP is not a direct measurement of beam-intersected LWP.",
            "- The slant correction assumes a plane-parallel, horizontally uniform cloud.",
            "- No ice-cloud, fog, aerosol, or rain attenuation is included.",
            "- Results are model-derived and should not be presented as measured link loss.",
            "",
        ]
    )
    return "\n".join(lines)


def process_sensitivity(
    input_csv: Path | str = DEFAULT_INPUT_CSV,
    output_csv: Path | str = DEFAULT_OUTPUT_CSV,
    metadata_json: Path | str = DEFAULT_METADATA_JSON,
    report_txt: Path | str = DEFAULT_REPORT_TXT,
) -> tuple[pd.DataFrame, dict[str, object]]:
    """Analyze the existing attenuation dataset and write sensitivity outputs."""
    input_path = Path(input_csv)
    output_path = Path(output_csv)
    metadata_path = Path(metadata_json)
    report_path = Path(report_txt)
    resolved_paths = [
        input_path.resolve(),
        output_path.resolve(),
        metadata_path.resolve(),
        report_path.resolve(),
    ]
    if len(set(resolved_paths)) != len(resolved_paths):
        raise OpticalSensitivityError(
            "Input, CSV, metadata, and report paths must all be different."
        )

    try:
        source = pd.read_csv(input_path)
    except (OSError, UnicodeError, pd.errors.ParserError, pd.errors.EmptyDataError) as exc:
        raise OpticalSensitivityError(
            f"Unable to read sensitivity input CSV {input_path}: {exc}"
        ) from exc

    result = calculate_sensitivity(source)
    diagnostics = cloud_data_diagnostics(source)
    radius_summary, elevation_summary = _sensitivity_summaries(result)
    metadata = _build_metadata(
        input_path,
        output_path,
        input_records=len(source),
        output_records=len(result),
        diagnostics=diagnostics,
        radius_summary=radius_summary,
        elevation_summary=elevation_summary,
    )
    report = _build_report(metadata)

    try:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        metadata_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.parent.mkdir(parents=True, exist_ok=True)
        result.to_csv(output_path, index=False)
        metadata_path.write_text(
            json.dumps(metadata, indent=2, allow_nan=False) + "\n",
            encoding="utf-8",
        )
        report_path.write_text(report, encoding="utf-8")
    except OSError as exc:
        raise OpticalSensitivityError(
            f"Unable to write optical sensitivity outputs: {exc}"
        ) from exc

    return result, metadata


def main() -> int:
    try:
        _, metadata = process_sensitivity()
    except OpticalSensitivityError as exc:
        print(f"Optical sensitivity error: {exc}", file=sys.stderr)
        return 2
    print(f"Processed records: {metadata['input_record_count']}")
    print(f"Sensitivity CSV: {_metadata_path(DEFAULT_OUTPUT_CSV)}")
    print(f"Metadata JSON: {_metadata_path(DEFAULT_METADATA_JSON)}")
    print(f"Text report: {_metadata_path(DEFAULT_REPORT_TXT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
