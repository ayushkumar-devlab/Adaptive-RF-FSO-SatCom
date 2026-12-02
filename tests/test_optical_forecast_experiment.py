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

from optical_forecast_experiment import (  # noqa: E402
    CURRENT_FEATURES,
    LWP_COLUMN,
    TARGET_COLUMN,
    WEATHER_FEATURES,
    ForecastExperimentError,
    build_supervised_samples,
    calculate_metrics,
    chronological_split,
    coherent_bpsk_awgn_ber,
    coherent_bpsk_awgn_log10_ber,
    load_aligned_inputs,
    run_experiment,
    select_links_with_hysteresis,
    simulate_link_selection,
    slant_attenuation_db,
)


def make_hourly_data(record_count=72):
    hours = np.arange(record_count, dtype=float)
    lwp = 0.03 + 0.02 * (1.0 + np.sin(hours / 5.0))
    target_vertical = 4.343 * 150.0 * lwp
    return pd.DataFrame(
        {
            "timestamp_utc": pd.date_range(
                "2025-06-01T00:00:00Z", periods=record_count, freq="h"
            ),
            "era5_total_cloud_cover_fraction": 0.4 + 0.2 * np.sin(hours / 8.0),
            "era5_total_precipitation_mm": 0.1 + (hours % 5) * 0.01,
            LWP_COLUMN: lwp,
            "era5_total_column_cloud_ice_water_kg_m2": 0.01 + hours * 0.0001,
            "era5_temperature_2m_degC": 24.0 + np.sin(hours / 6.0),
            "era5_dewpoint_temperature_2m_degC": 18.0 + np.cos(hours / 7.0),
            "era5_surface_pressure_Pa": 90000.0 + hours,
            "era5_total_column_water_vapour_kg_m2": 25.0 + np.sin(hours / 9.0),
            TARGET_COLUMN: target_vertical,
        }
    )


def write_input_pair(directory, record_count=72):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    source = make_hourly_data(record_count)
    weather_csv = directory / "weather.csv"
    attenuation_csv = directory / "attenuation.csv"
    source[[*source.columns[:1], *WEATHER_FEATURES]].to_csv(
        weather_csv, index=False
    )
    source[[ "timestamp_utc", TARGET_COLUMN]].to_csv(attenuation_csv, index=False)
    return weather_csv, attenuation_csv, source


def test_target_is_next_hour_and_features_use_forecast_origin_or_earlier():
    data = make_hourly_data(40)
    samples = build_supervised_samples(data)
    sample_index = 2
    origin_index = 26

    assert samples.origin_timestamps[sample_index] == data.timestamp_utc.iloc[origin_index]
    assert samples.target_timestamps[sample_index] == data.timestamp_utc.iloc[origin_index + 1]
    assert samples.target_vertical_db[sample_index] == pytest.approx(
        data[TARGET_COLUMN].iloc[origin_index + 1]
    )
    assert samples.persistence_vertical_db[sample_index] == pytest.approx(
        data[TARGET_COLUMN].iloc[origin_index]
    )
    assert samples.features.loc[sample_index, f"{TARGET_COLUMN}__lag_0h"] == pytest.approx(
        data[TARGET_COLUMN].iloc[origin_index]
    )

    changed = data.copy()
    changed.loc[origin_index + 1, list(CURRENT_FEATURES)] += 1.0
    changed_samples = build_supervised_samples(changed)
    pd.testing.assert_series_equal(
        samples.features.iloc[sample_index],
        changed_samples.features.iloc[sample_index],
    )


def test_chronological_split_has_exact_contiguous_60_20_20_counts():
    split = chronological_split(143)

    assert (len(split.train), len(split.validation), len(split.test)) == (85, 29, 29)
    assert split.train[-1] < split.validation[0]
    assert split.validation[-1] < split.test[0]
    assert np.array_equal(
        np.concatenate([split.train, split.validation, split.test]),
        np.arange(143),
    )


@pytest.mark.parametrize(
    "change",
    [
        lambda frame: frame.drop(columns=[LWP_COLUMN]),
        lambda frame: frame.assign(**{LWP_COLUMN: frame[LWP_COLUMN].mask(frame.index == 30)}),
        lambda frame: frame.drop(index=30).reset_index(drop=True),
    ],
)
def test_missing_required_data_or_hourly_intervals_are_rejected(change):
    with pytest.raises(ForecastExperimentError):
        build_supervised_samples(change(make_hourly_data(72)))


def test_mae_and_rmse_are_calculated_from_aligned_values():
    metrics = calculate_metrics([1.0, 3.0], [2.0, 1.0])

    assert metrics["mae_db"] == pytest.approx(1.5)
    assert metrics["rmse_db"] == pytest.approx(math.sqrt(2.5))


@pytest.mark.parametrize("angle", [30, 45, 60, 90])
def test_slant_attenuation_uses_existing_inverse_sine_relationship(angle):
    vertical = 12.5

    assert slant_attenuation_db(vertical, angle) == pytest.approx(
        vertical / math.sin(math.radians(angle))
    )


def test_coherent_bpsk_awgn_ber_matches_theoretical_expression():
    expected = 0.5 * math.erfc(math.sqrt(10.0 ** (10.0 / 10.0)))

    assert coherent_bpsk_awgn_ber(10.0) == pytest.approx(expected)


@pytest.mark.parametrize("snr_db", [-5.0, 0.0, 10.0, 20.0])
def test_stable_log10_ber_agrees_with_ordinary_ber_when_representable(snr_db):
    ordinary = coherent_bpsk_awgn_ber(snr_db)

    assert ordinary > 0.0
    assert coherent_bpsk_awgn_log10_ber(snr_db) == pytest.approx(
        math.log10(ordinary), abs=1e-12
    )


def test_stable_log10_ber_remains_finite_when_ordinary_ber_underflows():
    ordinary = coherent_bpsk_awgn_ber(60.0)
    stable = coherent_bpsk_awgn_log10_ber(60.0)
    gamma = 10.0 ** (60.0 / 10.0)
    asymptotic = -gamma / math.log(10.0) - math.log10(
        2.0 * math.sqrt(math.pi * gamma)
    )

    assert ordinary == 0.0
    assert np.isfinite(stable)
    assert stable < -400000.0
    assert stable == pytest.approx(asymptotic, abs=1e-6)


@pytest.mark.parametrize("snr_db", [np.nan, np.inf, -np.inf])
def test_log10_ber_rejects_non_finite_snr_like_existing_ber(snr_db):
    with pytest.raises(ForecastExperimentError, match="finite"):
        coherent_bpsk_awgn_log10_ber(snr_db)


def test_zero_db_snr_is_valid_for_raw_and_log10_ber():
    ordinary = coherent_bpsk_awgn_ber(0.0)

    assert ordinary == pytest.approx(0.5 * math.erfc(1.0))
    assert coherent_bpsk_awgn_log10_ber(0.0) == pytest.approx(
        math.log10(ordinary)
    )


def test_hysteresis_is_applied_consistently_to_link_decisions():
    selected = select_links_with_hysteresis(
        [49.0, 48.0, 51.0, 51.1, 50.0],
        rf_snr_db=10.0,
        clear_sky_fso_snr_db=60.0,
        hysteresis_db=1.0,
    )

    assert selected == ["RF", "FSO", "FSO", "RF", "RF"]


def test_switching_policies_use_identical_targets_and_correct_decision_inputs():
    target_times = pd.date_range(
        "2025-06-05T00:00:00Z", periods=3, freq="h"
    )
    predictions = pd.DataFrame(
        {
            "timestamp_utc": target_times,
            "forecast_origin_utc": target_times - pd.Timedelta(hours=1),
            "split": ["test"] * 3,
            "actual_vertical_attenuation_db": [10.0, 45.0, 15.0],
            "random_forest_vertical_forecast_db": [12.0, 30.0, 18.0],
            "persistence_vertical_forecast_db": [10.0, 10.0, 45.0],
        }
    )

    simulation, summaries = simulate_link_selection(predictions)
    at_90 = simulation.loc[simulation["elevation_deg"] == 90]
    reactive = at_90.loc[at_90["policy"] == "reactive_zero_latency"]
    proactive = at_90.loc[at_90["policy"] == "proactive_random_forest"]

    assert len(summaries) == 12
    assert reactive["timestamp_utc"].tolist() == proactive["timestamp_utc"].tolist()
    assert reactive["actual_target_attenuation_db"].tolist() == pytest.approx(
        predictions["actual_vertical_attenuation_db"].tolist()
    )
    assert proactive["decision_attenuation_db"].tolist() == pytest.approx(
        predictions["random_forest_vertical_forecast_db"].tolist()
    )
    assert reactive["switch_count"].nunique() == 1
    assert proactive["switch_count"].nunique() == 1
    evaluated_values = at_90[
        [
            "actual_target_attenuation_db",
            "decision_attenuation_db",
            "actual_target_fso_snr_db",
            "selected_theoretical_ber",
        ]
    ].to_numpy(dtype=float)
    assert np.isfinite(evaluated_values).all()
    assert (at_90["actual_target_attenuation_db"] >= 0.0).all()
    assert (at_90["selected_theoretical_ber"] >= 0.0).all()


def test_input_timestamps_must_match_exactly(tmp_path):
    weather_csv, attenuation_csv, source = write_input_pair(tmp_path)
    altered = source[["timestamp_utc", TARGET_COLUMN]].copy()
    altered["timestamp_utc"] += pd.Timedelta(hours=1)
    altered.to_csv(attenuation_csv, index=False)

    with pytest.raises(ForecastExperimentError, match="timestamps must match"):
        load_aligned_inputs(weather_csv, attenuation_csv)


def test_experiment_writes_isolated_outputs_and_refuses_overwrite(tmp_path):
    weather_csv, attenuation_csv, _ = write_input_pair(tmp_path / "inputs")
    output_dir = tmp_path / "forecast_experiment"
    weather_hash = hashlib.sha256(weather_csv.read_bytes()).hexdigest()
    attenuation_hash = hashlib.sha256(attenuation_csv.read_bytes()).hexdigest()

    metadata = run_experiment(weather_csv, attenuation_csv, output_dir)

    counts = metadata["forecast"]["sample_counts"]
    assert counts == {
        "total_supervised_samples": 47,
        "train": 28,
        "validation": 9,
        "test": 10,
    }
    assert metadata["forecast"]["horizon_hours"] == 1
    assert "made exactly one hour" in metadata["link_simulation_assumptions"][
        "proactive_policies"
    ]
    assert any(
        "seven days" in limitation
        for limitation in metadata["limitations"]
    )
    assert sorted(path.name for path in output_dir.iterdir()) == sorted(
        [
            "forecast_predictions.csv",
            "link_selection_simulation.csv",
            "evaluation_metrics.json",
            "experiment_report.txt",
            "forecast_test.png",
            "switching_results.png",
        ]
    )
    assert hashlib.sha256(weather_csv.read_bytes()).hexdigest() == weather_hash
    assert hashlib.sha256(attenuation_csv.read_bytes()).hexdigest() == attenuation_hash
    report = (output_dir / "experiment_report.txt").read_text(encoding="utf-8")
    assert "Random Forest test MAE is higher than persistence" in report
    assert "not measured" in report
    assert "not physically zero BER" in report
    assert "underflow" in report.lower()

    metrics_path = output_dir / "evaluation_metrics.json"
    saved_metadata = json.loads(metrics_path.read_text(encoding="utf-8"))
    assert saved_metadata == metadata
    simulation_path = output_dir / "link_selection_simulation.csv"
    simulation = pd.read_csv(simulation_path)
    log_columns = [
        "rf_theoretical_log10_ber",
        "fso_theoretical_log10_ber",
        "selected_theoretical_log10_ber",
    ]
    assert np.isfinite(simulation[log_columns].to_numpy(dtype=float)).all()
    underflow_info = metadata["link_simulation_assumptions"][
        "ber_numerical_underflow"
    ]
    zero_counts = {
        column: int((simulation[column] == 0.0).sum())
        for column in (
            "rf_theoretical_ber",
            "fso_theoretical_ber",
            "selected_theoretical_ber",
        )
    }
    assert underflow_info["raw_ber_zero_counts_by_column"] == zero_counts
    assert underflow_info["total_zero_entries_across_raw_ber_columns"] == sum(
        zero_counts.values()
    )
    for raw_column, log_column in zip(
        (
            "rf_theoretical_ber",
            "fso_theoretical_ber",
            "selected_theoretical_ber",
        ),
        log_columns,
    ):
        positive = simulation[raw_column] > 0.0
        assert np.allclose(
            np.log10(simulation.loc[positive, raw_column]),
            simulation.loc[positive, log_column],
            rtol=0.0,
            atol=1e-10,
        )
        assert np.isfinite(simulation.loc[~positive, log_column]).all()

    for summary in metadata["switching_simulation_summaries"]:
        rows = simulation.loc[
            (simulation.elevation_deg == summary["elevation_deg"])
            & (simulation.policy == summary["policy"])
        ]
        assert len(rows) == summary["test_record_count"]
        assert int(rows.switch_count.iloc[0]) == summary["switch_count"]
        assert rows.selected_theoretical_ber.mean() == pytest.approx(
            summary["mean_selected_theoretical_ber"]
        )
        assert rows.selected_theoretical_log10_ber.mean() == pytest.approx(
            summary["mean_log10_selected_theoretical_ber"]
        )
        assert (
            f"{summary['mean_log10_selected_theoretical_ber']:.12g}"
            in report
        )

    existing_hashes = {
        path.name: hashlib.sha256(path.read_bytes()).hexdigest()
        for path in output_dir.iterdir()
    }
    forecast_bytes = (output_dir / "forecast_predictions.csv").read_bytes()
    plot_bytes = (output_dir / "forecast_test.png").read_bytes()
    legacy_simulation = simulation.drop(columns=log_columns)
    run_experiment(
        weather_csv,
        attenuation_csv,
        output_dir,
        regenerate_existing=True,
    )
    assert (output_dir / "forecast_predictions.csv").read_bytes() == forecast_bytes
    assert (output_dir / "forecast_test.png").read_bytes() == plot_bytes
    regenerated_simulation = pd.read_csv(simulation_path)
    pd.testing.assert_frame_equal(
        regenerated_simulation[legacy_simulation.columns],
        legacy_simulation,
        check_dtype=False,
        check_exact=True,
    )
    assert all(column in regenerated_simulation for column in log_columns)
    existing_hashes = {
        path.name: hashlib.sha256(path.read_bytes()).hexdigest()
        for path in output_dir.iterdir()
    }
    with pytest.raises(ForecastExperimentError, match="Refusing to overwrite"):
        run_experiment(weather_csv, attenuation_csv, output_dir)
    assert existing_hashes == {
        path.name: hashlib.sha256(path.read_bytes()).hexdigest()
        for path in output_dir.iterdir()
    }
