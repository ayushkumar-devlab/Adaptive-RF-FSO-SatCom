import hashlib
import json
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "python"))

from optical_sensitivity import (  # noqa: E402
    LWP_COLUMN,
    OpticalSensitivityError,
    calculate_sensitivity,
    cloud_data_diagnostics,
    process_sensitivity,
)


def make_source(lwp_values=(0.1,), cloud_cover_values=None):
    if cloud_cover_values is None:
        cloud_cover_values = (0.5,) * len(lwp_values)
    lwp = np.asarray(lwp_values, dtype=float)
    optical_depth = 150.0 * lwp
    vertical = 4.343 * optical_depth
    data = pd.DataFrame(
        {
            "timestamp_utc": [
                f"2025-06-01T{hour:02d}:00:00Z"
                for hour in range(len(lwp_values))
            ],
            "station_name": ["Bengaluru"] * len(lwp_values),
            "era5_total_cloud_cover_fraction": cloud_cover_values,
            LWP_COLUMN: lwp_values,
            "cloud_optical_depth_1550": optical_depth,
            "cloud_attenuation_vertical_db": vertical,
            "cloud_attenuation_30deg_db": vertical / math.sin(math.radians(30)),
            "cloud_attenuation_45deg_db": vertical / math.sin(math.radians(45)),
            "cloud_attenuation_60deg_db": vertical / math.sin(math.radians(60)),
            "cloud_attenuation_90deg_db": vertical,
        }
    )
    return data


def test_optical_depth_is_inversely_related_to_effective_radius():
    result = calculate_sensitivity(make_source())

    assert result.loc[0, "cloud_optical_depth_5um"] == pytest.approx(2.0 * 15.0)
    assert result.loc[0, "cloud_optical_depth_10um"] == pytest.approx(15.0)
    assert result.loc[0, "cloud_optical_depth_15um"] == pytest.approx(15.0 * 2 / 3)
    assert result.loc[0, "cloud_optical_depth_20um"] == pytest.approx(15.0 / 2)


def test_slant_attenuation_follows_inverse_sine_elevation_relationship():
    result = calculate_sensitivity(make_source())
    vertical = result.loc[0, "cloud_attenuation_10um_90deg_db"]

    for angle in (30, 45, 60, 90):
        attenuation = result.loc[0, f"cloud_attenuation_10um_{angle}deg_db"]
        assert attenuation * math.sin(math.radians(angle)) == pytest.approx(vertical)


def test_all_sensitivity_values_are_finite_and_non_negative():
    result = calculate_sensitivity(make_source((0.0, 0.1, 0.3)))
    output_columns = [
        column
        for column in result.columns
        if column.startswith("cloud_optical_depth_")
        or column.startswith("cloud_attenuation_")
    ]
    values = result[output_columns].to_numpy(dtype=float)

    assert np.isfinite(values).all()
    assert (values >= 0.0).all()


def test_source_is_unchanged_and_baseline_outputs_are_preserved(tmp_path):
    input_csv = tmp_path / "baseline.csv"
    output_csv = tmp_path / "sensitivity.csv"
    metadata_json = tmp_path / "metadata.json"
    report_txt = tmp_path / "report.txt"
    source = make_source((0.0, 0.1, 0.2))
    source.to_csv(input_csv, index=False)
    original_hash = hashlib.sha256(input_csv.read_bytes()).hexdigest()

    result, _ = process_sensitivity(input_csv, output_csv, metadata_json, report_txt)

    assert hashlib.sha256(input_csv.read_bytes()).hexdigest() == original_hash
    for column in (
        "cloud_optical_depth_1550",
        "cloud_attenuation_vertical_db",
        "cloud_attenuation_30deg_db",
        "cloud_attenuation_45deg_db",
        "cloud_attenuation_60deg_db",
        "cloud_attenuation_90deg_db",
    ):
        assert result[column].tolist() == source[column].tolist()
    assert result["timestamp_utc"].tolist() == source["timestamp_utc"].tolist()


def test_diagnostics_count_zero_positive_and_low_cover_positive_lwp():
    source = make_source(
        lwp_values=(0.0, 0.1, 0.2, 0.0),
        cloud_cover_values=(0.05, 0.2, 0.05, 0.7),
    )

    diagnostics = cloud_data_diagnostics(source)

    assert diagnostics["zero_lwp_record_count"] == 2
    assert diagnostics["positive_lwp_record_count"] == 2
    assert (
        diagnostics["cloud_cover_below_0_1_with_positive_lwp_record_count"] == 1
    )
    assert diagnostics["total_cloud_cover_distribution"]["count"] == 4
    assert diagnostics["liquid_water_path_distribution"]["count"] == 4
    assert diagnostics["cloud_cover_lwp_relationship"]["pearson_correlation"] is not None


def test_low_cloud_cover_does_not_zero_positive_lwp_attenuation():
    source = make_source((0.2,), cloud_cover_values=(0.01,))

    result = calculate_sensitivity(source)

    assert result.loc[0, LWP_COLUMN] > 0.0
    assert result.loc[0, "cloud_attenuation_10um_30deg_db"] > 0.0


def test_metadata_documents_model_assumptions_and_limitations(tmp_path):
    input_csv = tmp_path / "baseline.csv"
    output_csv = tmp_path / "sensitivity.csv"
    metadata_json = tmp_path / "metadata.json"
    report_txt = tmp_path / "report.txt"
    make_source().to_csv(input_csv, index=False)

    _, metadata = process_sensitivity(input_csv, output_csv, metadata_json, report_txt)
    saved_metadata = json.loads(metadata_json.read_text(encoding="utf-8"))
    assumptions = " ".join(saved_metadata["assumptions"])
    limitations = " ".join(saved_metadata["limitations"])

    assert metadata["wavelength_nm"] == 1550
    assert saved_metadata["effective_droplet_radii_micrometres"] == [5, 10, 15, 20]
    assert saved_metadata["elevation_angles_deg"] == [30, 45, 60, 90]
    assert "grid-cell atmospheric quantity" in assumptions
    assert "plane-parallel" in assumptions
    assert "direct beam-path measurement" in assumptions
    assert "not measured FSO attenuation" in limitations
    assert "individual satellite optical beam" in limitations
    assert "Cloud cover is used only for diagnostics" in assumptions
    assert report_txt.is_file()
    assert "model-derived" in report_txt.read_text(encoding="utf-8").lower()


def test_required_lwp_column_is_validated():
    with pytest.raises(OpticalSensitivityError, match=LWP_COLUMN):
        calculate_sensitivity(
            pd.DataFrame(
                {
                    "timestamp_utc": ["2025-06-01T00:00:00Z"],
                    "era5_total_cloud_cover_fraction": [0.5],
                }
            )
        )
