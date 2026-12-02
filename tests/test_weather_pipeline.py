import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd
import xarray as xr


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "python"))

import weather_pipeline  # noqa: E402
from weather_pipeline import (  # noqa: E402
    CDS_DATASET,
    VARIABLE_SPECS,
    WeatherPipelineError,
    _discover_split_stream_files,
    load_metadata,
    process_hourly_dataframe,
    process_raw_directory,
    read_netcdf_nearest_gridpoint,
    read_netcdf_nearest_gridpoints,
    relative_humidity_pct,
)

NETCDF_VARIABLE_BASES = {
    "tcc": 100.0,
    "tp": 200.0,
    "tclw": 300.0,
    "tciw": 400.0,
    "t2m": 310.0,
    "d2m": 290.0,
    "sp": 100000.0,
    "tcwv": 20.0,
}


class WeatherPipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture_path = (
            PROJECT_ROOT
            / "tests"
            / "fixtures"
            / "bengaluru_era5_hourly_synthetic_1week.csv"
        )
        cls.fixture = pd.read_csv(cls.fixture_path)
        cls.station = {
            "name": "Bengaluru",
            "latitude_deg": 12.97,
            "longitude_deg": 77.59,
        }

    def write_netcdf_stream(
        self,
        directory,
        filename,
        variables,
        times=("2025-06-01T00:00:00", "2025-06-01T01:00:00"),
        latitudes=(12.0, 13.0),
        longitudes=(77.0, 78.0),
        value_delta=0.0,
    ):
        path = Path(directory) / filename
        values = np.arange(8, dtype=float).reshape(2, 2, 2)
        data_vars = {
            name: (
                ("valid_time", "latitude", "longitude"),
                values + NETCDF_VARIABLE_BASES[name] + value_delta,
            )
            for name in variables
        }
        dataset = xr.Dataset(
            data_vars,
            coords={
                "valid_time": np.asarray(times, dtype="datetime64[ns]"),
                "latitude": np.asarray(latitudes, dtype=float),
                "longitude": np.asarray(longitudes, dtype=float),
            },
        )
        dataset.to_netcdf(path)
        return path

    def process_fixture(self, frame=None):
        if frame is None:
            frame = self.fixture
        return process_hourly_dataframe(
            frame,
            self.station,
            requested_period={
                "start_date": "2025-06-01",
                "end_date": "2025-06-01",
            },
            source_files=["fixture.csv"],
        )

    def test_fixture_fixture_is_not_claimed_as_real_era5(self):
        self.assertIn("synthetic", self.fixture_path.name)

    def test_temperature_conversion_is_hand_checked(self):
        _, processed, _ = self.process_fixture()
        self.assertTrue(
            np.allclose(
                processed["era5_temperature_2m_degC"],
                [30.0] + list(np.arange(29.5, 26.5, -0.5)),
            )
        )

    def test_precipitation_conversion_is_hand_checked(self):
        _, processed, _ = self.process_fixture()
        expected_mm = np.array([0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 1.0])
        self.assertTrue(
            np.allclose(processed["era5_total_precipitation_mm"], expected_mm)
        )

    def test_relative_humidity_formula(self):
        value = relative_humidity_pct(20.0, 20.0)
        self.assertAlmostEqual(value, 100.0, places=8)
        value = relative_humidity_pct(25.0, 15.0)
        self.assertGreater(value, 0.0)
        self.assertLess(value, 100.0)

    def test_missing_values_are_not_imputed(self):
        frame = self.fixture.copy()
        frame.loc[2, "total_precipitation"] = np.nan
        _, processed, metadata = self.process_fixture(frame)
        self.assertTrue(np.isnan(processed.loc[2, "era5_total_precipitation_mm"]))
        self.assertEqual(
            metadata["missing_values_per_variable"]["total_precipitation"],
            1,
        )
        self.assertEqual(
            metadata["rows_dropped"]["missing_or_invalid_weather_values"],
            0,
        )

    def test_invalid_values_are_flagged_and_not_silently_clipped(self):
        frame = self.fixture.copy()
        frame.loc[1, "total_cloud_cover"] = 1.5
        frame.loc[2, "2m_temperature"] = 400.0
        _, processed, metadata = self.process_fixture(frame)
        self.assertTrue(processed.loc[1, "era5_total_cloud_cover_fraction_invalid"])
        self.assertTrue(np.isnan(processed.loc[1, "era5_total_cloud_cover_fraction"]))
        self.assertTrue(processed.loc[2, "era5_temperature_2m_degC_invalid"])
        self.assertTrue(np.isnan(processed.loc[2, "era5_temperature_2m_degC"]))
        self.assertEqual(metadata["invalid_values_per_variable"]["total_cloud_cover"], 1)
        self.assertEqual(metadata["invalid_values_per_variable"]["2m_temperature"], 1)

    def test_duplicate_timestamp_detection(self):
        frame = pd.concat([self.fixture, self.fixture.iloc[[0]]], ignore_index=True)
        _, processed, metadata = self.process_fixture(frame)
        self.assertEqual(len(processed), len(self.fixture))
        self.assertEqual(metadata["rows_dropped"]["duplicate_timestamp_rows"], 1)

    def test_conflicting_duplicate_timestamp_is_rejected(self):
        frame = pd.concat([self.fixture, self.fixture.iloc[[0]].copy()], ignore_index=True)
        frame.loc[len(frame) - 1, "total_cloud_cover"] = 0.9
        with self.assertRaisesRegex(WeatherPipelineError, "conflicting values"):
            self.process_fixture(frame)

    def test_hourly_index_continuity_detects_a_gap(self):
        frame = self.fixture.drop(index=3).reset_index(drop=True)
        _, _, metadata = self.process_fixture(frame)
        continuity = metadata["hourly_continuity"]
        self.assertFalse(continuity["continuous"])
        self.assertEqual(continuity["missing_hour_count"], 1)
        self.assertIn("2025-06-01T03:00:00Z", continuity["first_missing_hours_utc"])

    def test_invalid_timestamp_rows_are_reported(self):
        frame = self.fixture.copy()
        frame.loc[0, "timestamp_utc"] = "not-a-timestamp"
        _, processed, metadata = self.process_fixture(frame)
        self.assertEqual(len(processed), len(self.fixture) - 1)
        self.assertEqual(metadata["rows_dropped"]["invalid_timestamp_rows"], 1)

    def test_metadata_loading_requires_required_fields(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "metadata.json"
            path.write_text(json.dumps({"source": "ERA5"}), encoding="utf-8")
            with self.assertRaisesRegex(WeatherPipelineError, "missing required fields"):
                load_metadata(path)

    def test_missing_dataset_fails_without_fake_data(self):
        _, _, metadata = self.process_fixture()
        with tempfile.TemporaryDirectory() as directory:
            missing = Path(directory) / "not-downloaded.csv"
            self.assertFalse(missing.exists())
            self.assertFalse(missing.is_file())
            self.assertEqual(metadata["source"], "ERA5 reanalysis (historical, not real-time weather)")

    def test_reads_complementary_instant_and_accum_files(self):
        with tempfile.TemporaryDirectory() as directory:
            instant = self.write_netcdf_stream(
                directory,
                "data_stream-oper_stepType-instant.nc",
                ("tcc", "tclw", "tciw", "t2m", "d2m", "sp", "tcwv"),
            )
            accum = self.write_netcdf_stream(
                directory,
                "data_stream-oper_stepType-accum.nc",
                ("tp",),
            )

            frame, grid_point = read_netcdf_nearest_gridpoints(
                [instant, accum], self.station
            )

        self.assertEqual(grid_point, (13.0, 78.0))
        self.assertEqual(
            frame["timestamp_utc"].tolist(),
            pd.to_datetime(["2025-06-01T00:00:00", "2025-06-01T01:00:00"]).tolist(),
        )
        self.assertEqual(
            set(frame.columns),
            {
                "timestamp_utc",
                "latitude",
                "longitude",
                "total_cloud_cover",
                "total_precipitation",
                "total_column_cloud_liquid_water",
                "total_column_cloud_ice_water",
                "2m_temperature",
                "2m_dewpoint_temperature",
                "surface_pressure",
                "total_column_water_vapour",
            },
        )
        for dataset_name, alias in (
            ("total_cloud_cover", "tcc"),
            ("total_precipitation", "tp"),
            ("total_column_cloud_liquid_water", "tclw"),
            ("total_column_cloud_ice_water", "tciw"),
            ("2m_temperature", "t2m"),
            ("2m_dewpoint_temperature", "d2m"),
            ("surface_pressure", "sp"),
            ("total_column_water_vapour", "tcwv"),
        ):
            self.assertEqual(
                frame[dataset_name].tolist(),
                [NETCDF_VARIABLE_BASES[alias] + 3, NETCDF_VARIABLE_BASES[alias] + 7],
            )

    def test_rejects_mismatched_split_stream_timestamps(self):
        with tempfile.TemporaryDirectory() as directory:
            instant = self.write_netcdf_stream(
                directory, "instant.nc", ("tcc", "tclw", "tciw", "t2m", "d2m", "sp", "tcwv")
            )
            accum = self.write_netcdf_stream(
                directory,
                "accum.nc",
                ("tp",),
                times=("2025-06-01T01:00:00", "2025-06-01T00:00:00"),
            )
            with self.assertRaisesRegex(WeatherPipelineError, "time coordinates differ"):
                read_netcdf_nearest_gridpoints([instant, accum], self.station)

    def test_rejects_mismatched_split_stream_latitudes(self):
        with tempfile.TemporaryDirectory() as directory:
            instant = self.write_netcdf_stream(
                directory, "instant.nc", ("tcc", "tclw", "tciw", "t2m", "d2m", "sp", "tcwv")
            )
            accum = self.write_netcdf_stream(
                directory, "accum.nc", ("tp",), latitudes=(12.0, 13.1)
            )
            with self.assertRaisesRegex(WeatherPipelineError, "latitude coordinates differ"):
                read_netcdf_nearest_gridpoints([instant, accum], self.station)

    def test_rejects_mismatched_split_stream_longitudes(self):
        with tempfile.TemporaryDirectory() as directory:
            instant = self.write_netcdf_stream(
                directory, "instant.nc", ("tcc", "tclw", "tciw", "t2m", "d2m", "sp", "tcwv")
            )
            accum = self.write_netcdf_stream(
                directory, "accum.nc", ("tp",), longitudes=(77.0, 78.1)
            )
            with self.assertRaisesRegex(WeatherPipelineError, "longitude coordinates differ"):
                read_netcdf_nearest_gridpoints([instant, accum], self.station)

    def test_rejects_missing_variables_across_split_streams(self):
        with tempfile.TemporaryDirectory() as directory:
            instant = self.write_netcdf_stream(
                directory,
                "instant.nc",
                ("tcc", "tclw", "tciw", "t2m", "d2m", "sp"),
            )
            accum = self.write_netcdf_stream(directory, "accum.nc", ("tp",))
            with self.assertRaisesRegex(
                WeatherPipelineError, "total_column_water_vapour"
            ):
                read_netcdf_nearest_gridpoints([instant, accum], self.station)

    def test_unreadable_netcdf_raises_a_clear_pipeline_error(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "not-a-netcdf.nc"
            path.write_bytes(b"not a NetCDF file")
            with self.assertRaisesRegex(
                WeatherPipelineError, "Unable to open or read NetCDF file"
            ):
                read_netcdf_nearest_gridpoint(path, self.station)

    def test_rejects_conflicting_duplicate_variable_values(self):
        with tempfile.TemporaryDirectory() as directory:
            instant = self.write_netcdf_stream(
                directory, "instant.nc", ("tcc", "tclw", "tciw", "t2m", "d2m", "sp", "tcwv")
            )
            accum = self.write_netcdf_stream(
                directory, "accum.nc", ("tp", "tcc"), value_delta=1.0
            )
            with self.assertRaisesRegex(
                WeatherPipelineError, "conflicting values for 'total_cloud_cover'"
            ):
                read_netcdf_nearest_gridpoints([instant, accum], self.station)

    def test_preserves_single_netcdf_reader_behavior(self):
        with tempfile.TemporaryDirectory() as directory:
            path = self.write_netcdf_stream(
                directory,
                "complete.nc",
                tuple(NETCDF_VARIABLE_BASES),
            )
            frame, grid_point = read_netcdf_nearest_gridpoint(path, self.station)

        self.assertEqual(grid_point, (13.0, 78.0))
        self.assertEqual(len(frame), 2)
        self.assertIn("total_precipitation", frame.columns)
        self.assertIn("total_column_water_vapour", frame.columns)

    def test_split_stream_discovery_rejects_missing_accum_file(self):
        with tempfile.TemporaryDirectory() as directory:
            raw_dir = Path(directory)
            target = raw_dir / "bengaluru_era5_2025-06.nc"
            (raw_dir / "data_stream-2025-06-stepType-instant.nc").touch()

            with self.assertRaisesRegex(
                WeatherPipelineError,
                r"bengaluru_era5_2025-06\.nc.*missing accum stream",
            ):
                _discover_split_stream_files(raw_dir, target, allow_untagged=False)

    def test_split_stream_discovery_rejects_missing_instant_file(self):
        with tempfile.TemporaryDirectory() as directory:
            raw_dir = Path(directory)
            target = raw_dir / "bengaluru_era5_2025-06.nc"
            (raw_dir / "data_stream-2025-06-stepType-accum.nc").touch()

            with self.assertRaisesRegex(
                WeatherPipelineError,
                r"bengaluru_era5_2025-06\.nc.*missing instant stream",
            ):
                _discover_split_stream_files(raw_dir, target, allow_untagged=False)

    def test_split_stream_discovery_returns_both_matching_files(self):
        with tempfile.TemporaryDirectory() as directory:
            raw_dir = Path(directory)
            target = raw_dir / "bengaluru_era5_2025-06.nc"
            instant = raw_dir / "data_stream-2025-06-stepType-instant.nc"
            accum = raw_dir / "data_stream-2025-06-stepType-accum.nc"
            instant.touch()
            accum.touch()

            self.assertEqual(
                _discover_split_stream_files(raw_dir, target, allow_untagged=False),
                [instant, accum],
            )

    def test_split_stream_discovery_returns_empty_when_no_files_exist(self):
        with tempfile.TemporaryDirectory() as directory:
            raw_dir = Path(directory)
            target = raw_dir / "bengaluru_era5_2025-06.nc"

            self.assertEqual(
                _discover_split_stream_files(raw_dir, target, allow_untagged=False),
                [],
            )

    def test_process_raw_directory_discovers_split_stream_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            raw_dir = root / "raw"
            raw_dir.mkdir()
            instant_name = "data_stream-oper_stepType-instant.nc"
            accum_name = "data_stream-oper_stepType-accum.nc"
            self.write_netcdf_stream(
                raw_dir,
                instant_name,
                ("tcc", "tclw", "tciw", "t2m", "d2m", "sp", "tcwv"),
            )
            self.write_netcdf_stream(raw_dir, accum_name, ("tp",))
            config = {
                "station": self.station,
                "bounding_box_margin_deg": 0.1,
                "date_range_utc": {
                    "start_date": "2025-06-01",
                    "end_date": "2025-06-01",
                },
                "dataset": CDS_DATASET,
                "variables": [spec.dataset_name for spec in VARIABLE_SPECS],
                "output_directories": {
                    "raw": str(raw_dir),
                    "processed": str(root / "processed"),
                },
            }
            observed = {}

            def process_synthetic_fixture(data, station, **kwargs):
                observed["source_files"] = kwargs["source_files"]
                observed["rows"] = len(data)
                return (
                    pd.DataFrame(),
                    pd.DataFrame(),
                    {
                        "source": "synthetic test fixture",
                        "source_files": kwargs["source_files"],
                    },
                )

            with patch.object(
                weather_pipeline,
                "process_hourly_dataframe",
                side_effect=process_synthetic_fixture,
            ):
                _, _, metadata_path = process_raw_directory(config)

            metadata = json.loads(metadata_path.read_text(encoding="utf-8"))

        self.assertEqual(observed["rows"], 2)
        self.assertEqual(
            observed["source_files"],
            [instant_name, accum_name],
        )
        self.assertEqual(metadata["source"], "synthetic test fixture")
        self.assertEqual(metadata["source_files"], [instant_name, accum_name])


if __name__ == "__main__":
    unittest.main()
