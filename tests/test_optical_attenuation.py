import json
import math
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "python"))

from optical_attenuation import (  # noqa: E402
    ELEVATION_ANGLES_DEG,
    LWP_COLUMN,
    OpticalAttenuationError,
    calculate_cloud_attenuation,
    process_csv,
)


def make_input(lwp_values=(0.1,)):
    return pd.DataFrame(
        {
            "timestamp_utc": [
                f"2025-06-01T{hour:02d}:00:00Z"
                for hour in range(len(lwp_values))
            ],
            LWP_COLUMN: list(lwp_values),
            "station_name": ["Bengaluru"] * len(lwp_values),
        }
    )


def test_calculates_optical_depth_for_known_lwp():
    result = calculate_cloud_attenuation(make_input())

    assert result.loc[0, "cloud_optical_depth_1550"] == pytest.approx(15.0)


def test_calculates_vertical_attenuation():
    result = calculate_cloud_attenuation(make_input())

    assert result.loc[0, "cloud_attenuation_vertical_db"] == pytest.approx(
        4.343 * 15.0
    )


@pytest.mark.parametrize("angle", ELEVATION_ANGLES_DEG)
def test_calculates_slant_attenuation_for_each_elevation(angle):
    result = calculate_cloud_attenuation(make_input())
    column = f"cloud_attenuation_{angle}deg_db"
    expected = (4.343 * 15.0) / math.sin(math.radians(angle))

    assert result.loc[0, column] == pytest.approx(expected)


def test_zero_lwp_produces_zero_attenuation():
    result = calculate_cloud_attenuation(make_input((0.0,)))
    output_columns = [
        "cloud_optical_depth_1550",
        "cloud_attenuation_vertical_db",
        "cloud_attenuation_30deg_db",
        "cloud_attenuation_45deg_db",
        "cloud_attenuation_60deg_db",
        "cloud_attenuation_90deg_db",
    ]

    assert (result[output_columns] == 0.0).all().all()


def test_negative_lwp_is_rejected():
    with pytest.raises(OpticalAttenuationError, match="negative"):
        calculate_cloud_attenuation(make_input((-0.01,)))


@pytest.mark.parametrize("value", [np.nan, np.inf, -np.inf])
def test_nan_and_infinite_lwp_are_rejected(value):
    with pytest.raises(OpticalAttenuationError, match="finite|missing"):
        calculate_cloud_attenuation(make_input((value,)))


def test_missing_lwp_column_is_rejected():
    with pytest.raises(OpticalAttenuationError, match="column is missing"):
        calculate_cloud_attenuation(pd.DataFrame({"timestamp_utc": ["2025-06-01"]}))


def test_input_csv_is_not_modified(tmp_path):
    input_csv = tmp_path / "input.csv"
    output_csv = tmp_path / "output.csv"
    metadata_json = tmp_path / "metadata.json"
    make_input((0.0, 0.1)).to_csv(input_csv, index=False)
    input_before = input_csv.read_bytes()

    process_csv(input_csv, output_csv, metadata_json)

    assert input_csv.read_bytes() == input_before


def test_output_preserves_input_columns_and_timestamps(tmp_path):
    input_csv = tmp_path / "input.csv"
    output_csv = tmp_path / "output.csv"
    metadata_json = tmp_path / "metadata.json"
    original = make_input((0.0, 0.1))
    original.to_csv(input_csv, index=False)

    process_csv(input_csv, output_csv, metadata_json)
    output = pd.read_csv(output_csv)

    assert output.columns[: len(original.columns)].tolist() == original.columns.tolist()
    assert output["timestamp_utc"].tolist() == original["timestamp_utc"].tolist()
    pd.testing.assert_frame_equal(
        output[original.columns],
        pd.read_csv(input_csv),
        check_dtype=False,
    )


def test_metadata_records_model_assumptions_and_wavelength(tmp_path):
    input_csv = tmp_path / "input.csv"
    output_csv = tmp_path / "output.csv"
    metadata_json = tmp_path / "metadata.json"
    make_input().to_csv(input_csv, index=False)

    _, metadata = process_csv(input_csv, output_csv, metadata_json)
    saved_metadata = json.loads(metadata_json.read_text(encoding="utf-8"))

    assert metadata["wavelength_nm"] == 1550
    assert saved_metadata["wavelength_nm"] == 1550
    assert "plane-parallel" in " ".join(saved_metadata["assumptions"])
    assert "horizontally uniform" in " ".join(saved_metadata["assumptions"])
    assert "not measured FSO attenuation" in " ".join(saved_metadata["limitations"])
    assert saved_metadata["input_record_count"] == 1
    assert saved_metadata["output_record_count"] == 1
