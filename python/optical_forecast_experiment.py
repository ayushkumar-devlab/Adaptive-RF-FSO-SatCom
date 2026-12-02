"""Pilot-data next-hour optical attenuation forecasting and link simulation.

Forecast targets are derived vertical liquid-cloud attenuation estimates from
ERA5 grid-mean LWP, not measured beam-path attenuation. All forecast features
are available at the forecast origin or earlier.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import shutil
import sys
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.special import log_ndtr
from sklearn.ensemble import RandomForestRegressor


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_WEATHER_CSV = (
    PROJECT_ROOT / "data" / "weather" / "processed" / "bengaluru_era5_hourly.csv"
)
DEFAULT_ATTENUATION_CSV = (
    PROJECT_ROOT
    / "data"
    / "weather"
    / "processed"
    / "bengaluru_era5_cloud_attenuation_1550nm.csv"
)
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "data" / "weather" / "forecast_experiment"

TIMESTAMP_COLUMN = "timestamp_utc"
TARGET_COLUMN = "cloud_attenuation_vertical_db"
LWP_COLUMN = "era5_total_column_cloud_liquid_water_kg_m2"
WEATHER_FEATURES = (
    "era5_total_cloud_cover_fraction",
    "era5_total_precipitation_mm",
    LWP_COLUMN,
    "era5_total_column_cloud_ice_water_kg_m2",
    "era5_temperature_2m_degC",
    "era5_dewpoint_temperature_2m_degC",
    "era5_surface_pressure_Pa",
    "era5_total_column_water_vapour_kg_m2",
)
CURRENT_FEATURES = (*WEATHER_FEATURES, TARGET_COLUMN)
HISTORICAL_FEATURES = (LWP_COLUMN, TARGET_COLUMN)
LAG_HOURS = (0, 1, 3, 6, 12, 24)
ELEVATION_ANGLES_DEG = (30, 45, 60, 90)
WAVELENGTH_NM = 1550
RF_SNR_ASSUMED_DB = 10.0
FSO_CLEAR_SKY_SNR_ASSUMED_DB = 60.0
HYSTERESIS_ASSUMED_DB = 1.0

RANDOM_FOREST_PARAMETERS: dict[str, Any] = {
    "n_estimators": 200,
    "max_depth": 3,
    "min_samples_leaf": 3,
    "random_state": 42,
    "n_jobs": 1,
}

OUTPUT_FILENAMES = (
    "forecast_predictions.csv",
    "link_selection_simulation.csv",
    "evaluation_metrics.json",
    "experiment_report.txt",
    "forecast_test.png",
    "switching_results.png",
)


class ForecastExperimentError(ValueError):
    """Raised when pilot inputs or experiment outputs are invalid."""


@dataclass(frozen=True)
class SupervisedSamples:
    features: pd.DataFrame
    target_vertical_db: np.ndarray
    persistence_vertical_db: np.ndarray
    origin_timestamps: pd.DatetimeIndex
    target_timestamps: pd.DatetimeIndex


@dataclass(frozen=True)
class ChronologicalSplit:
    train: np.ndarray
    validation: np.ndarray
    test: np.ndarray


def _read_csv(path: Path, label: str) -> pd.DataFrame:
    try:
        return pd.read_csv(path)
    except (
        OSError,
        UnicodeError,
        pd.errors.ParserError,
        pd.errors.EmptyDataError,
    ) as exc:
        raise ForecastExperimentError(f"Unable to read {label} CSV {path}: {exc}") from exc


def _validated_timestamps(frame: pd.DataFrame, label: str) -> pd.DataFrame:
    if TIMESTAMP_COLUMN not in frame.columns:
        raise ForecastExperimentError(
            f"{label} is missing the required {TIMESTAMP_COLUMN} column."
        )
    result = frame.copy()
    timestamps = pd.to_datetime(
        result[TIMESTAMP_COLUMN], utc=True, errors="coerce"
    )
    if timestamps.isna().any():
        raise ForecastExperimentError(f"{label} contains invalid timestamps.")
    result[TIMESTAMP_COLUMN] = timestamps
    result = result.sort_values(TIMESTAMP_COLUMN).reset_index(drop=True)
    if result[TIMESTAMP_COLUMN].duplicated().any():
        raise ForecastExperimentError(f"{label} contains duplicate timestamps.")
    timestamp_index = pd.DatetimeIndex(result[TIMESTAMP_COLUMN])
    if len(timestamp_index) < 2:
        raise ForecastExperimentError(f"{label} must contain at least two records.")
    differences = np.diff(timestamp_index.asi8)
    one_hour_ns = pd.Timedelta(hours=1).value
    if not np.all(differences == one_hour_ns):
        raise ForecastExperimentError(
            f"{label} must have a continuous hourly timestamp index."
        )
    return result


def load_aligned_inputs(
    weather_csv: Path | str = DEFAULT_WEATHER_CSV,
    attenuation_csv: Path | str = DEFAULT_ATTENUATION_CSV,
) -> tuple[pd.DataFrame, dict[str, str]]:
    """Read, validate, and align pilot weather and baseline attenuation inputs."""
    weather_path = Path(weather_csv)
    attenuation_path = Path(attenuation_csv)
    weather = _validated_timestamps(
        _read_csv(weather_path, "weather"), "Weather input"
    )
    attenuation = _validated_timestamps(
        _read_csv(attenuation_path, "attenuation"), "Attenuation input"
    )

    required_weather = (TIMESTAMP_COLUMN, *WEATHER_FEATURES)
    required_attenuation = (TIMESTAMP_COLUMN, TARGET_COLUMN)
    missing_weather = sorted(set(required_weather) - set(weather.columns))
    missing_attenuation = sorted(set(required_attenuation) - set(attenuation.columns))
    if missing_weather:
        raise ForecastExperimentError(
            f"Weather input is missing required columns: {missing_weather}"
        )
    if missing_attenuation:
        raise ForecastExperimentError(
            f"Attenuation input is missing required columns: {missing_attenuation}"
        )
    if not weather[TIMESTAMP_COLUMN].equals(attenuation[TIMESTAMP_COLUMN]):
        raise ForecastExperimentError(
            "Weather and attenuation timestamps must match exactly."
        )

    for coordinate in ("grid_latitude_deg", "grid_longitude_deg"):
        if coordinate in weather.columns and coordinate in attenuation.columns:
            left = pd.to_numeric(weather[coordinate], errors="coerce").to_numpy(float)
            right = pd.to_numeric(attenuation[coordinate], errors="coerce").to_numpy(float)
            if not np.isfinite(left).all() or not np.isfinite(right).all():
                raise ForecastExperimentError(
                    f"Input coordinate {coordinate} must be finite."
                )
            if not np.array_equal(left, right):
                raise ForecastExperimentError(
                    f"Weather and attenuation {coordinate} values differ."
                )

    for column in WEATHER_FEATURES:
        invalid_flag = f"{column}_invalid"
        if invalid_flag in weather.columns and weather[invalid_flag].fillna(True).astype(bool).any():
            raise ForecastExperimentError(
                f"Weather input contains invalid values flagged in {invalid_flag}."
            )

    aligned = weather[[TIMESTAMP_COLUMN, *WEATHER_FEATURES]].copy()
    aligned[TARGET_COLUMN] = pd.to_numeric(
        attenuation[TARGET_COLUMN], errors="coerce"
    )
    numeric = aligned[[*WEATHER_FEATURES, TARGET_COLUMN]].apply(
        pd.to_numeric, errors="coerce"
    )
    values = numeric.to_numpy(dtype=float)
    if not np.isfinite(values).all():
        raise ForecastExperimentError(
            "Required weather features and attenuation targets must be present "
            "and finite; missing values are not imputed."
        )
    if (numeric[TARGET_COLUMN] < 0.0).any() or (numeric[LWP_COLUMN] < 0.0).any():
        raise ForecastExperimentError(
            "Liquid-water and attenuation values must be non-negative."
        )
    aligned[[*WEATHER_FEATURES, TARGET_COLUMN]] = numeric

    input_hashes = {
        "weather_csv_sha256": hashlib.sha256(weather_path.read_bytes()).hexdigest(),
        "attenuation_csv_sha256": hashlib.sha256(
            attenuation_path.read_bytes()
        ).hexdigest(),
    }
    return aligned, input_hashes


def build_supervised_samples(
    data: pd.DataFrame,
    lag_hours: tuple[int, ...] = LAG_HOURS,
) -> SupervisedSamples:
    """Build t-to-t+1 targets using only observations available by t."""
    required = {TIMESTAMP_COLUMN, *CURRENT_FEATURES}
    missing = sorted(required - set(data.columns))
    if missing:
        raise ForecastExperimentError(
            f"Supervised input is missing required columns: {missing}"
        )
    if not lag_hours or any(
        not isinstance(lag, int) or lag < 0 for lag in lag_hours
    ):
        raise ForecastExperimentError("lag_hours must contain non-negative integers.")
    if len(set(lag_hours)) != len(lag_hours) or 0 not in lag_hours:
        raise ForecastExperimentError(
            "lag_hours must be unique and include the forecast-origin lag 0."
        )
    ordered_lags = tuple(sorted(lag_hours))

    frame = _validated_timestamps(data, "Supervised input")
    numeric = frame[[*CURRENT_FEATURES]].apply(pd.to_numeric, errors="coerce")
    values = numeric.to_numpy(dtype=float)
    if not np.isfinite(values).all():
        raise ForecastExperimentError(
            "Supervised features and targets must be finite; missing values "
            "are not imputed."
        )
    if (numeric[TARGET_COLUMN] < 0.0).any() or (numeric[LWP_COLUMN] < 0.0).any():
        raise ForecastExperimentError(
            "Liquid-water and attenuation values must be non-negative."
        )

    maximum_lag = max(ordered_lags)
    if len(frame) <= maximum_lag + 1:
        raise ForecastExperimentError(
            f"At least {maximum_lag + 2} hourly records are required for "
            "lagged next-hour samples."
        )

    feature_columns = [
        f"{column}__lag_{lag}h"
        for lag in ordered_lags
        for column in (
            CURRENT_FEATURES if lag == 0 else HISTORICAL_FEATURES
        )
    ]
    feature_rows: list[list[float]] = []
    target_values: list[float] = []
    persistence_values: list[float] = []
    origin_times: list[pd.Timestamp] = []
    target_times: list[pd.Timestamp] = []
    target_position = numeric.columns.get_loc(TARGET_COLUMN)

    for origin_index in range(maximum_lag, len(frame) - 1):
        row: list[float] = []
        for lag in ordered_lags:
            source_index = origin_index - lag
            columns = CURRENT_FEATURES if lag == 0 else HISTORICAL_FEATURES
            row.extend(
                float(numeric.iloc[source_index][column]) for column in columns
            )
        feature_rows.append(row)
        target_values.append(
            float(numeric.iloc[origin_index + 1, target_position])
        )
        persistence_values.append(
            float(numeric.iloc[origin_index, target_position])
        )
        origin_times.append(frame.iloc[origin_index][TIMESTAMP_COLUMN])
        target_times.append(frame.iloc[origin_index + 1][TIMESTAMP_COLUMN])

    features = pd.DataFrame(feature_rows, columns=feature_columns)
    target_timestamps = pd.DatetimeIndex(target_times)
    origin_timestamps = pd.DatetimeIndex(origin_times)
    if not np.all(
        target_timestamps.asi8 - origin_timestamps.asi8
        == pd.Timedelta(hours=1).value
    ):
        raise ForecastExperimentError(
            "Every forecast target must be exactly one hour after its origin."
        )
    return SupervisedSamples(
        features=features,
        target_vertical_db=np.asarray(target_values, dtype=float),
        persistence_vertical_db=np.asarray(persistence_values, dtype=float),
        origin_timestamps=origin_timestamps,
        target_timestamps=target_timestamps,
    )


def chronological_split(sample_count: int) -> ChronologicalSplit:
    """Split ordered samples into contiguous 60/20/20 train/validation/test."""
    if sample_count < 5:
        raise ForecastExperimentError(
            "At least five supervised samples are required for chronological splits."
        )
    train_end = int(np.floor(sample_count * 0.60))
    validation_end = int(np.floor(sample_count * 0.80))
    if train_end < 1 or validation_end <= train_end or validation_end >= sample_count:
        raise ForecastExperimentError(
            "The sample count cannot produce non-empty 60/20/20 splits."
        )
    return ChronologicalSplit(
        train=np.arange(0, train_end),
        validation=np.arange(train_end, validation_end),
        test=np.arange(validation_end, sample_count),
    )


def calculate_metrics(
    actual: np.ndarray | list[float],
    predicted: np.ndarray | list[float],
) -> dict[str, float]:
    """Calculate MAE and RMSE after validating finite, aligned arrays."""
    actual_values = np.asarray(actual, dtype=float)
    predicted_values = np.asarray(predicted, dtype=float)
    if (
        actual_values.ndim != 1
        or predicted_values.ndim != 1
        or actual_values.shape != predicted_values.shape
        or actual_values.size == 0
    ):
        raise ForecastExperimentError(
            "Metric inputs must be non-empty one-dimensional arrays of equal length."
        )
    if not np.isfinite(actual_values).all() or not np.isfinite(
        predicted_values
    ).all():
        raise ForecastExperimentError("Metric inputs must contain only finite values.")
    errors = predicted_values - actual_values
    return {
        "mae_db": float(np.mean(np.abs(errors))),
        "rmse_db": float(np.sqrt(np.mean(np.square(errors)))),
    }


def fit_and_evaluate(
    samples: SupervisedSamples,
) -> tuple[pd.DataFrame, dict[str, Any], RandomForestRegressor]:
    """Fit fixed RF parameters on train only and evaluate validation/test."""
    split = chronological_split(len(samples.target_vertical_db))
    model = RandomForestRegressor(**RANDOM_FOREST_PARAMETERS)
    model.fit(
        samples.features.iloc[split.train],
        samples.target_vertical_db[split.train],
    )
    if not hasattr(model, "feature_names_in_"):
        raise ForecastExperimentError("Random Forest did not retain feature names.")

    predictions: dict[str, dict[str, np.ndarray]] = {}
    split_indices = {
        "train": split.train,
        "validation": split.validation,
        "test": split.test,
    }
    metrics: dict[str, Any] = {
        "sample_counts": {
            "total_supervised_samples": len(samples.target_vertical_db),
            "train": len(split.train),
            "validation": len(split.validation),
            "test": len(split.test),
        },
        "split_ranges_utc": {},
        "metrics_by_split": {},
    }

    prediction_rows: list[pd.DataFrame] = []
    for split_name in ("train", "validation", "test"):
        indices = split_indices[split_name]
        metrics["split_ranges_utc"][split_name] = {
            "first_target": samples.target_timestamps[indices[0]].isoformat(),
            "last_target": samples.target_timestamps[indices[-1]].isoformat(),
        }
        if split_name == "train":
            continue
        x_values = samples.features.iloc[indices]
        forest_prediction = np.asarray(model.predict(x_values), dtype=float)
        persistence_prediction = samples.persistence_vertical_db[indices]
        if (
            not np.isfinite(forest_prediction).all()
            or (forest_prediction < 0.0).any()
        ):
            raise ForecastExperimentError(
                "Random Forest produced non-finite or negative attenuation forecasts."
            )
        actual = samples.target_vertical_db[indices]
        predictions[split_name] = {
            "actual": actual,
            "random_forest": forest_prediction,
            "persistence": persistence_prediction,
        }
        metrics["metrics_by_split"][split_name] = {
            "random_forest": calculate_metrics(actual, forest_prediction),
            "persistence": calculate_metrics(actual, persistence_prediction),
        }
        prediction_rows.append(
            pd.DataFrame(
                {
                    TIMESTAMP_COLUMN: samples.target_timestamps[indices],
                    "forecast_origin_utc": samples.origin_timestamps[indices],
                    "split": split_name,
                    "actual_vertical_attenuation_db": actual,
                    "random_forest_vertical_forecast_db": forest_prediction,
                    "persistence_vertical_forecast_db": persistence_prediction,
                }
            )
        )

    metrics["random_forest_parameters"] = dict(RANDOM_FOREST_PARAMETERS)
    metrics["forecast_target"] = TARGET_COLUMN
    metrics["forecast_horizon_hours"] = 1
    metrics["feature_lag_hours"] = list(LAG_HOURS)
    predictions_frame = pd.concat(prediction_rows, ignore_index=True)
    return predictions_frame, metrics, model


def slant_attenuation_db(
    vertical_attenuation_db: float | np.ndarray,
    elevation_deg: float,
) -> float | np.ndarray:
    """Convert vertical attenuation to slant attenuation using 1/sin(theta)."""
    if not np.isfinite(elevation_deg) or not 0.0 < elevation_deg <= 90.0:
        raise ForecastExperimentError(
            "Elevation angle must be finite and in the interval (0, 90] degrees."
        )
    values = np.asarray(vertical_attenuation_db, dtype=float)
    if not np.isfinite(values).all() or (values < 0.0).any():
        raise ForecastExperimentError(
            "Vertical attenuation must be finite and non-negative."
        )
    result = values / np.sin(np.deg2rad(float(elevation_deg)))
    if not np.isfinite(result).all() or (result < 0.0).any():
        raise ForecastExperimentError(
            "Slant attenuation must be finite and non-negative."
        )
    if result.ndim == 0:
        return float(result)
    return result


def coherent_bpsk_awgn_ber(eb_n0_db: float) -> float:
    """Return theoretical coherent BPSK BER over an AWGN-equivalent channel."""
    linear_eb_n0 = _linear_eb_n0(eb_n0_db)
    ber = 0.5 * math.erfc(math.sqrt(linear_eb_n0))
    if not np.isfinite(ber) or not 0.0 <= ber <= 0.5:
        raise ForecastExperimentError("The calculated BPSK BER is invalid.")
    return ber


def _linear_eb_n0(eb_n0_db: float) -> float:
    if not np.isfinite(eb_n0_db):
        raise ForecastExperimentError("Eb/N0 must be finite.")
    with np.errstate(over="raise", under="ignore", invalid="raise"):
        try:
            linear_eb_n0 = float(np.power(10.0, float(eb_n0_db) / 10.0))
        except FloatingPointError as exc:
            raise ForecastExperimentError(
                "Eb/N0 is outside the representable numerical range."
            ) from exc
    if not np.isfinite(linear_eb_n0):
        raise ForecastExperimentError(
            "Eb/N0 is outside the representable numerical range."
        )
    return linear_eb_n0


def coherent_bpsk_awgn_log10_ber(eb_n0_db: float) -> float:
    """Return log10 coherent-BPSK AWGN BER without erfc underflow.

    Since 0.5*erfc(sqrt(gamma)) equals Phi(-sqrt(2*gamma)), the log-CDF
    implementation evaluates the same probability stably in the log domain.
    """
    linear_eb_n0 = _linear_eb_n0(eb_n0_db)
    log10_ber = float(
        log_ndtr(-math.sqrt(2.0 * linear_eb_n0)) / math.log(10.0)
    )
    if not np.isfinite(log10_ber) or log10_ber > math.log10(0.5):
        raise ForecastExperimentError(
            "The calculated log10 BPSK BER is invalid or unrepresentable."
        )
    return log10_ber


def select_links_with_hysteresis(
    estimated_attenuation_db: np.ndarray | list[float],
    rf_snr_db: float = RF_SNR_ASSUMED_DB,
    clear_sky_fso_snr_db: float = FSO_CLEAR_SKY_SNR_ASSUMED_DB,
    hysteresis_db: float = HYSTERESIS_ASSUMED_DB,
    initial_link: str = "RF",
) -> list[str]:
    """Choose RF/FSO using the same SNR hysteresis rule for each policy."""
    estimates = np.asarray(estimated_attenuation_db, dtype=float)
    if estimates.ndim != 1 or not estimates.size:
        raise ForecastExperimentError(
            "Estimated attenuation must be a non-empty one-dimensional sequence."
        )
    if not np.isfinite(estimates).all() or (estimates < 0.0).any():
        raise ForecastExperimentError(
            "Estimated attenuation must be finite and non-negative."
        )
    if not np.isfinite([rf_snr_db, clear_sky_fso_snr_db, hysteresis_db]).all():
        raise ForecastExperimentError("SNR assumptions and hysteresis must be finite.")
    if hysteresis_db < 0.0 or initial_link not in {"RF", "FSO"}:
        raise ForecastExperimentError(
            "Hysteresis must be non-negative and initial_link must be RF or FSO."
        )

    selected: list[str] = []
    current_link = initial_link
    for attenuation in estimates:
        estimated_fso_snr_db = clear_sky_fso_snr_db - float(attenuation)
        advantage_db = estimated_fso_snr_db - rf_snr_db
        if current_link == "RF" and advantage_db > hysteresis_db:
            current_link = "FSO"
        elif current_link == "FSO" and advantage_db < -hysteresis_db:
            current_link = "RF"
        selected.append(current_link)
    return selected


def _count_switches(selected: list[str], initial_link: str = "RF") -> int:
    previous = initial_link
    count = 0
    for link in selected:
        if link != previous:
            count += 1
            previous = link
    return count


def simulate_link_selection(
    predictions: pd.DataFrame,
    rf_snr_db: float = RF_SNR_ASSUMED_DB,
    clear_sky_fso_snr_db: float = FSO_CLEAR_SKY_SNR_ASSUMED_DB,
    hysteresis_db: float = HYSTERESIS_ASSUMED_DB,
) -> tuple[pd.DataFrame, list[dict[str, Any]]]:
    """Compare zero-latency reactive and one-hour-ahead forecast policies."""
    required = {
        TIMESTAMP_COLUMN,
        "forecast_origin_utc",
        "actual_vertical_attenuation_db",
        "random_forest_vertical_forecast_db",
        "persistence_vertical_forecast_db",
    }
    missing = sorted(required - set(predictions.columns))
    if missing:
        raise ForecastExperimentError(
            f"Forecast predictions are missing columns: {missing}"
        )
    test = predictions.loc[predictions["split"] == "test"].copy()
    if test.empty:
        raise ForecastExperimentError("No chronological test predictions to simulate.")
    test = test.sort_values(TIMESTAMP_COLUMN).reset_index(drop=True)
    targets = pd.DatetimeIndex(pd.to_datetime(test[TIMESTAMP_COLUMN], utc=True))
    origins = pd.DatetimeIndex(pd.to_datetime(test["forecast_origin_utc"], utc=True))
    if not np.all(targets.asi8 - origins.asi8 == pd.Timedelta(hours=1).value):
        raise ForecastExperimentError(
            "Proactive forecasts must originate exactly one hour before each target."
        )
    if len(targets) > 1 and not np.all(
        np.diff(targets.asi8) == pd.Timedelta(hours=1).value
    ):
        raise ForecastExperimentError(
            "Test target timestamps must be a continuous hourly sequence."
        )

    actual_vertical = test["actual_vertical_attenuation_db"].to_numpy(float)
    forecast_vertical = test["random_forest_vertical_forecast_db"].to_numpy(float)
    persistence_vertical = test["persistence_vertical_forecast_db"].to_numpy(float)
    result_rows: list[pd.DataFrame] = []
    summaries: list[dict[str, Any]] = []
    policies = (
        ("reactive_zero_latency", actual_vertical),
        ("proactive_random_forest", forecast_vertical),
        ("proactive_persistence", persistence_vertical),
    )

    for elevation in ELEVATION_ANGLES_DEG:
        actual_slant = np.asarray(
            slant_attenuation_db(actual_vertical, elevation), dtype=float
        )
        rf_slant = np.asarray(
            slant_attenuation_db(forecast_vertical, elevation), dtype=float
        )
        persistence_slant = np.asarray(
            slant_attenuation_db(persistence_vertical, elevation), dtype=float
        )
        slant_by_policy = {
            "reactive_zero_latency": actual_slant,
            "proactive_random_forest": rf_slant,
            "proactive_persistence": persistence_slant,
        }

        for policy, decision_attenuation in policies:
            decision_slant = slant_by_policy[policy]
            selected = select_links_with_hysteresis(
                decision_slant,
                rf_snr_db=rf_snr_db,
                clear_sky_fso_snr_db=clear_sky_fso_snr_db,
                hysteresis_db=hysteresis_db,
            )
            switch_count = _count_switches(selected)
            actual_fso_snr = clear_sky_fso_snr_db - actual_slant
            decision_fso_snr = clear_sky_fso_snr_db - decision_slant
            rf_ber = coherent_bpsk_awgn_ber(rf_snr_db)
            rf_log10_ber = coherent_bpsk_awgn_log10_ber(rf_snr_db)
            fso_ber = np.asarray(
                [coherent_bpsk_awgn_ber(value) for value in actual_fso_snr],
                dtype=float,
            )
            fso_log10_ber = np.asarray(
                [coherent_bpsk_awgn_log10_ber(value) for value in actual_fso_snr],
                dtype=float,
            )
            selected_ber = np.where(
                np.asarray(selected) == "RF", rf_ber, fso_ber
            )
            selected_log10_ber = np.where(
                np.asarray(selected) == "RF", rf_log10_ber, fso_log10_ber
            )
            if (
                not np.isfinite(fso_ber).all()
                or not np.isfinite(fso_log10_ber).all()
                or not np.isfinite(selected_ber).all()
                or not np.isfinite(selected_log10_ber).all()
                or (fso_ber < 0.0).any()
                or (selected_ber < 0.0).any()
            ):
                raise ForecastExperimentError(
                    "Simulation produced non-finite or negative BER values."
                )

            frame = pd.DataFrame(
                {
                    TIMESTAMP_COLUMN: targets,
                    "forecast_origin_utc": origins,
                    "elevation_deg": elevation,
                    "policy": policy,
                    "decision_attenuation_db": decision_slant,
                    "actual_target_attenuation_db": actual_slant,
                    "rf_snr_assumed_db": rf_snr_db,
                    "fso_clear_sky_snr_assumed_db": clear_sky_fso_snr_db,
                    "decision_fso_snr_db": decision_fso_snr,
                    "actual_target_fso_snr_db": actual_fso_snr,
                    "selected_link": selected,
                    "rf_theoretical_ber": rf_ber,
                    "fso_theoretical_ber": fso_ber,
                    "selected_theoretical_ber": selected_ber,
                    "switch_count": switch_count,
                    "rf_theoretical_log10_ber": rf_log10_ber,
                    "fso_theoretical_log10_ber": fso_log10_ber,
                    "selected_theoretical_log10_ber": selected_log10_ber,
                }
            )
            result_rows.append(frame)
            summaries.append(
                {
                    "elevation_deg": elevation,
                    "policy": policy,
                    "test_record_count": len(frame),
                    "switch_count": switch_count,
                    "mean_selected_theoretical_ber": float(selected_ber.mean()),
                    "median_selected_theoretical_ber": float(
                        np.median(selected_ber)
                    ),
                    "mean_log10_selected_theoretical_ber": float(
                        selected_log10_ber.mean()
                    ),
                    "median_log10_selected_theoretical_ber": float(
                        np.median(selected_log10_ber)
                    ),
                    "mean_rf_theoretical_ber": float(rf_ber),
                    "mean_fso_theoretical_ber": float(fso_ber.mean()),
                    "mean_log10_rf_theoretical_ber": float(rf_log10_ber),
                    "mean_log10_fso_theoretical_ber": float(
                        fso_log10_ber.mean()
                    ),
                }
            )
    return pd.concat(result_rows, ignore_index=True), summaries


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _build_metadata(
    weather_path: Path,
    attenuation_path: Path,
    input_hashes: dict[str, str],
    aligned_data: pd.DataFrame,
    samples: SupervisedSamples,
    forecast_metrics: dict[str, Any],
    simulation: pd.DataFrame,
    simulation_summaries: list[dict[str, Any]],
) -> dict[str, Any]:
    target_times = samples.target_timestamps
    ber_zero_counts = {
        column: int((simulation[column] == 0.0).sum())
        for column in (
            "rf_theoretical_ber",
            "fso_theoretical_ber",
            "selected_theoretical_ber",
        )
    }
    return {
        "experiment_name": "Bengaluru pilot next-hour optical attenuation forecast",
        "wavelength_nm": WAVELENGTH_NM,
        "input_files": {
            "weather_csv": weather_path.resolve().relative_to(PROJECT_ROOT).as_posix()
            if weather_path.resolve().is_relative_to(PROJECT_ROOT)
            else str(weather_path.resolve()),
            "attenuation_csv": (
                attenuation_path.resolve().relative_to(PROJECT_ROOT).as_posix()
                if attenuation_path.resolve().is_relative_to(PROJECT_ROOT)
                else str(attenuation_path.resolve())
            ),
            **input_hashes,
        },
        "input_record_count": len(aligned_data),
        "supervised_sample_count": len(samples.target_vertical_db),
        "first_input_timestamp_utc": aligned_data[TIMESTAMP_COLUMN].iloc[0].isoformat(),
        "last_input_timestamp_utc": aligned_data[TIMESTAMP_COLUMN].iloc[-1].isoformat(),
        "first_supervised_target_utc": target_times[0].isoformat(),
        "last_supervised_target_utc": target_times[-1].isoformat(),
        "forecast": {
            "target": TARGET_COLUMN,
            "target_units": "dB",
            "horizon_hours": 1,
            "feature_availability": (
                "Features are measured or derived at the forecast origin or "
                "earlier; the target is exactly one hour later."
            ),
            "feature_columns": list(samples.features.columns),
            **forecast_metrics,
        },
        "attenuation_model_interpretation": [
            "Vertical attenuation is the existing first-order 1550 nm "
            "liquid-cloud estimate derived from ERA5 total column cloud liquid water.",
            "ERA5 LWP is a grid-cell atmospheric quantity and is not a direct "
            "measurement of the LWP intersected by the satellite beam.",
            "Slant attenuation is derived as vertical attenuation divided by "
            "sin(elevation), using the existing plane-parallel, horizontally "
            "uniform cloud approximation.",
            "The attenuation values are model-derived grid-mean-equivalent "
            "estimates, not measured beam-path attenuation.",
        ],
        "link_simulation_assumptions": {
            "rf_snr_db": RF_SNR_ASSUMED_DB,
            "clear_sky_fso_snr_db": FSO_CLEAR_SKY_SNR_ASSUMED_DB,
            "assumption_status": (
                "Illustrative simulation assumptions only; not measured RF/FSO data."
            ),
            "fso_snr_equation": (
                "FSO SNR (dB) = assumed clear-sky FSO SNR (dB) - "
                "model-derived cloud attenuation (dB)"
            ),
            "ber_equation": (
                "BER = 0.5 * erfc(sqrt(10^(Eb/N0_dB / 10))); "
                "coherent BPSK over an AWGN-equivalent channel"
            ),
            "log10_ber_equation": (
                "log10(BER) = log_ndtr(-sqrt(2*gamma)) / ln(10), "
                "where gamma = 10^(Eb/N0_dB / 10); "
                "log_ndtr is scipy.special.log_ndtr"
            ),
            "log10_ber_columns": {
                "rf": "rf_theoretical_log10_ber",
                "fso": "fso_theoretical_log10_ber",
                "selected": "selected_theoretical_log10_ber",
            },
            "ber_numerical_underflow": {
                "raw_ber_zero_counts_by_column": ber_zero_counts,
                "total_zero_entries_across_raw_ber_columns": sum(
                    ber_zero_counts.values()
                ),
                "interpretation": (
                    "Raw zero BER values are double-precision erfc underflow, "
                    "not physically zero BER or perfect communication. Stable "
                    "log10 BER values are retained in the corresponding columns."
                ),
                "context": (
                    "The assumed SNR conditions can produce extremely small "
                    "theoretical BER values."
                ),
            },
            "hysteresis_db": HYSTERESIS_ASSUMED_DB,
            "initial_selected_link": "RF",
            "reactive_policy": (
                "Uses actual target-hour model-derived attenuation; this is a "
                "zero-forecast-latency benchmark, not a practical forecast."
            ),
            "proactive_policies": (
                "Use Random Forest or persistence forecasts made exactly one "
                "hour before the target hour."
            ),
            "evaluation": (
                "All policies are evaluated on identical target-hour attenuation "
                "and assumed link scenarios."
            ),
        },
        "switching_simulation_summaries": simulation_summaries,
        "limitations": [
            "The input dataset contains only seven days and cannot establish "
            "seasonal or annual generalization.",
            "The dataset is a short pilot period; validation and test metrics "
            "are exploratory and may have high sampling variance.",
            "ERA5 total column cloud liquid water is a grid-mean quantity and "
            "may not represent the liquid water intersected by an individual "
            "satellite optical beam.",
            "Cloud attenuation is a first-order model-derived estimate, not "
            "measured FSO attenuation.",
            "RF SNR, clear-sky FSO SNR, and BER are simulation assumptions, "
            "not measured link data; outputs do not establish link availability.",
            "The simulation omits measured channel variability, switching "
            "latency, turbulence, pointing error, fog, aerosol, rain, and "
            "non-liquid-cloud attenuation.",
            "Raw double-precision erfc BER values may underflow to zero; "
            "such zeros are numerical representation limits, not physically "
            "perfect communication. Stable log10 BER values are supplied.",
            "Random Forest parameters are fixed in advance; no test-set tuning "
            "is performed.",
        ],
        "generation_timestamp_utc": datetime.now(timezone.utc)
        .isoformat()
        .replace("+00:00", "Z"),
    }


def _build_report(metadata: dict[str, Any]) -> str:
    forecast = metadata["forecast"]
    counts = forecast["sample_counts"]
    metrics_by_split = forecast["metrics_by_split"]
    simulation = metadata["switching_simulation_summaries"]
    lines = [
        "Bengaluru 1550 nm Pilot Forecast and Link-Selection Simulation",
        "=" * 66,
        "Exploratory analysis of a seven-day ERA5 pilot; not measured link data.",
        f"Input records: {metadata['input_record_count']}",
        f"Supervised samples after lag construction: {counts['total_supervised_samples']}",
        (
            "Chronological samples: "
            f"train={counts['train']}, validation={counts['validation']}, "
            f"test={counts['test']}"
        ),
        f"Target: next-hour {TARGET_COLUMN} (vertical attenuation, dB)",
        "",
        "Forecast metrics",
        "Split,Model,MAE_dB,RMSE_dB",
    ]
    for split_name in ("validation", "test"):
        for model_name in ("random_forest", "persistence"):
            metric = metrics_by_split[split_name][model_name]
            lines.append(
                f"{split_name},{model_name},{metric['mae_db']:.8f},"
                f"{metric['rmse_db']:.8f}"
            )

    test_forest = metrics_by_split["test"]["random_forest"]
    test_persistence = metrics_by_split["test"]["persistence"]
    if test_forest["mae_db"] < test_persistence["mae_db"]:
        comparison = "Random Forest test MAE is lower than persistence for this pilot."
    elif test_forest["mae_db"] > test_persistence["mae_db"]:
        comparison = "Random Forest test MAE is higher than persistence for this pilot."
    else:
        comparison = "Random Forest and persistence test MAE are equal for this pilot."
    lines.extend(
        [
            "",
            comparison,
            "No general superiority claim is made from this seven-day dataset.",
            "",
            "Simulation assumptions",
            f"- Wavelength: {WAVELENGTH_NM} nm.",
            f"- Illustrative RF SNR: {RF_SNR_ASSUMED_DB:g} dB (assumed, not measured).",
            (
                "- Illustrative clear-sky FSO SNR: "
                f"{FSO_CLEAR_SKY_SNR_ASSUMED_DB:g} dB (assumed, not measured)."
            ),
            f"- Hysteresis: {HYSTERESIS_ASSUMED_DB:g} dB; initial link: RF.",
            "- BER: coherent BPSK over an AWGN-equivalent channel.",
            "- FSO SNR (dB) = assumed clear-sky FSO SNR (dB) minus model-derived cloud attenuation (dB).",
            "- Reactive policy uses actual target-hour attenuation as a zero-forecast-latency benchmark.",
            "- Proactive policies use forecasts made one hour before the target; all policies share target-hour scenarios.",
            "",
            "Switching results (test hours)",
            (
                "Elevation_deg,Policy,Switch_count,"
                "Mean_selected_theoretical_BER,Mean_log10_selected_theoretical_BER"
            ),
        ]
    )
    for row in simulation:
        lines.append(
            f"{row['elevation_deg']},{row['policy']},{row['switch_count']},"
            f"{row['mean_selected_theoretical_ber']:.12g},"
            f"{row['mean_log10_selected_theoretical_ber']:.12g}"
        )
    underflow = metadata["link_simulation_assumptions"]["ber_numerical_underflow"]
    lines.extend(
        [
            "",
            "BER numerical representation",
            (
                "Raw BER zero counts (double-precision erfc underflow): "
                + ", ".join(
                    f"{column}={count}"
                    for column, count in underflow[
                        "raw_ber_zero_counts_by_column"
                    ].items()
                )
            ),
            (
                "These zeros are numerical underflow, not physically zero BER "
                "or perfect communication."
            ),
            (
                "The assumed SNR conditions can produce extremely small "
                "theoretical BER values; log10 BER is reported in the "
                "simulation CSV and summaries."
            ),
        ]
    )
    lines.extend(
        [
            "",
            "Scientific limitations",
            "- Seven days cannot establish seasonal or annual generalization.",
            "- Attenuation is a first-order ERA5 grid-mean-equivalent estimate, not measured beam-path attenuation.",
            "- RF/FSO values are simulation assumptions; BER is theoretical, and no real link availability is claimed.",
            "- Raw BER values are not floored; underflow is disclosed and stable log10 values are provided.",
            "",
        ]
    )
    return "\n".join(lines)


def _forecast_plot(predictions: pd.DataFrame) -> bytes:
    test = predictions.loc[predictions["split"] == "test"]
    figure, axis = plt.subplots(figsize=(10.5, 5.2), constrained_layout=True)
    axis.plot(
        test[TIMESTAMP_COLUMN],
        test["actual_vertical_attenuation_db"],
        color="#111827",
        linewidth=2.0,
        marker="o",
        markersize=3,
        label="Actual pilot target (model-derived)",
    )
    axis.plot(
        test[TIMESTAMP_COLUMN],
        test["random_forest_vertical_forecast_db"],
        color="#0071b3",
        linewidth=1.8,
        marker="s",
        markersize=3,
        label="Random Forest forecast",
    )
    axis.plot(
        test[TIMESTAMP_COLUMN],
        test["persistence_vertical_forecast_db"],
        color="#f5842f",
        linewidth=1.6,
        linestyle="--",
        label="Persistence forecast",
    )
    axis.set_title("Chronological test: next-hour vertical cloud attenuation")
    axis.set_xlabel("Target hour (UTC)")
    axis.set_ylabel("Vertical liquid-cloud attenuation estimate (dB)")
    axis.grid(True, alpha=0.25)
    axis.legend(frameon=False, loc="best")
    axis.xaxis.set_major_formatter(mdates.DateFormatter("%b %d\n%H:%M", tz=timezone.utc))
    figure.autofmt_xdate()
    return _figure_bytes(figure)


def _switching_plot(simulation: pd.DataFrame) -> bytes:
    summary = (
        simulation.groupby(["elevation_deg", "policy"], as_index=False)
        .agg(
            mean_selected_theoretical_ber=("selected_theoretical_ber", "mean"),
            switch_count=("switch_count", "first"),
        )
    )
    policies = list(summary["policy"].drop_duplicates())
    angles = list(ELEVATION_ANGLES_DEG)
    x = np.arange(len(angles), dtype=float)
    width = 0.8 / len(policies)
    colors = ("#111827", "#0071b3", "#f5842f")
    figure, axes = plt.subplots(
        2, 1, figsize=(9.5, 7.0), sharex=True, constrained_layout=True
    )
    for index, policy in enumerate(policies):
        rows = summary.loc[summary["policy"] == policy].set_index("elevation_deg")
        offset = (index - (len(policies) - 1) / 2.0) * width
        axes[0].bar(
            x + offset,
            [rows.loc[angle, "mean_selected_theoretical_ber"] for angle in angles],
            width=width,
            label=policy.replace("_", " "),
            color=colors[index],
        )
        axes[1].bar(
            x + offset,
            [rows.loc[angle, "switch_count"] for angle in angles],
            width=width,
            color=colors[index],
        )
    axes[0].set_yscale("symlog", linthresh=1e-8)
    axes[0].set_ylabel("Mean selected theoretical BER")
    axes[0].set_title("Matched target-hour simulation scenarios")
    axes[0].legend(frameon=False, fontsize=8)
    axes[1].set_ylabel("Switches during test period")
    axes[1].set_xlabel("Satellite elevation angle (degrees)")
    axes[1].set_xticks(x, [str(angle) for angle in angles])
    axes[1].grid(axis="y", alpha=0.25)
    return _figure_bytes(figure)


def _figure_bytes(figure: plt.Figure) -> bytes:
    from io import BytesIO

    buffer = BytesIO()
    figure.savefig(buffer, format="png", dpi=300, bbox_inches="tight")
    plt.close(figure)
    return buffer.getvalue()


def _regenerate_existing_outputs(
    destination: Path,
    predictions: pd.DataFrame,
    simulation: pd.DataFrame,
    outputs: dict[str, bytes],
) -> None:
    """Update BER-reporting outputs only after protecting existing results."""
    missing_outputs = [
        filename
        for filename in OUTPUT_FILENAMES
        if not (destination / filename).is_file()
    ]
    if missing_outputs:
        raise ForecastExperimentError(
            "Cannot safely regenerate an incomplete experiment directory; "
            f"missing outputs: {missing_outputs}"
        )

    existing_forecasts = (destination / "forecast_predictions.csv").read_bytes()
    if existing_forecasts != outputs["forecast_predictions.csv"]:
        raise ForecastExperimentError(
            "Regenerated forecasts differ from the existing forecast CSV; "
            "refusing to alter the experiment."
        )

    simulation_path = destination / "link_selection_simulation.csv"
    existing_simulation = pd.read_csv(simulation_path)
    existing_columns = list(existing_simulation.columns)
    if existing_columns != list(simulation.columns[: len(existing_columns)]):
        raise ForecastExperimentError(
            "Existing simulation columns are not a prefix of regenerated output."
        )
    regenerated_raw_simulation = (
        simulation[existing_columns].to_csv(index=False).encode("utf-8")
    )
    if simulation_path.read_bytes() != regenerated_raw_simulation:
        raise ForecastExperimentError(
            "Regenerated switching decisions or raw BER values differ from "
            "the existing simulation; refusing to alter the experiment."
        )

    replacements = {
        "link_selection_simulation.csv": outputs["link_selection_simulation.csv"],
        "evaluation_metrics.json": outputs["evaluation_metrics.json"],
        "experiment_report.txt": outputs["experiment_report.txt"],
    }
    staging_dir = Path(
        tempfile.mkdtemp(prefix=".ber_underflow_update.", dir=destination)
    )
    try:
        for filename, contents in replacements.items():
            (staging_dir / filename).write_bytes(contents)
        for filename in replacements:
            os.replace(staging_dir / filename, destination / filename)
    except OSError as exc:
        raise ForecastExperimentError(
            f"Unable to safely regenerate BER outputs in {destination}: {exc}"
        ) from exc
    finally:
        if staging_dir.exists():
            shutil.rmtree(staging_dir)


def run_experiment(
    weather_csv: Path | str = DEFAULT_WEATHER_CSV,
    attenuation_csv: Path | str = DEFAULT_ATTENUATION_CSV,
    output_dir: Path | str = DEFAULT_OUTPUT_DIR,
    regenerate_existing: bool = False,
) -> dict[str, Any]:
    """Create new outputs or perform a guarded BER-only regeneration."""
    weather_path = Path(weather_csv)
    attenuation_path = Path(attenuation_csv)
    destination = Path(output_dir)
    if destination.exists() and not regenerate_existing:
        raise ForecastExperimentError(
            f"Refusing to overwrite existing experiment output directory: {destination}"
        )
    if regenerate_existing and not destination.is_dir():
        raise ForecastExperimentError(
            f"Cannot regenerate outputs because the destination is not an existing "
            f"directory: {destination}"
        )
    try:
        aligned, input_hashes = load_aligned_inputs(weather_path, attenuation_path)
        samples = build_supervised_samples(aligned)
        predictions, forecast_metrics, _ = fit_and_evaluate(samples)
        simulation, simulation_summaries = simulate_link_selection(predictions)
        metadata = _build_metadata(
            weather_path,
            attenuation_path,
            input_hashes,
            aligned,
            samples,
            forecast_metrics,
            simulation,
            simulation_summaries,
        )
        report = _build_report(metadata)
        outputs: dict[str, bytes] = {
            "forecast_predictions.csv": predictions.to_csv(index=False).encode("utf-8"),
            "link_selection_simulation.csv": simulation.to_csv(index=False).encode(
                "utf-8"
            ),
            "evaluation_metrics.json": (
                json.dumps(metadata, indent=2, allow_nan=False) + "\n"
            ).encode("utf-8"),
            "experiment_report.txt": report.encode("utf-8"),
            "forecast_test.png": _forecast_plot(predictions),
            "switching_results.png": _switching_plot(simulation),
        }
    except ForecastExperimentError:
        raise
    except (OSError, ValueError, TypeError, ImportError) as exc:
        raise ForecastExperimentError(
            f"Unable to complete forecast experiment: {exc}"
        ) from exc

    if regenerate_existing:
        _regenerate_existing_outputs(destination, predictions, simulation, outputs)
        return metadata

    destination.parent.mkdir(parents=True, exist_ok=True)
    staging_dir = Path(
        tempfile.mkdtemp(prefix=".forecast_experiment.", dir=destination.parent)
    )
    try:
        for filename in OUTPUT_FILENAMES:
            (staging_dir / filename).write_bytes(outputs[filename])
        if destination.exists():
            raise ForecastExperimentError(
                f"Refusing to overwrite existing experiment output directory: {destination}"
            )
        os.replace(staging_dir, destination)
    except OSError as exc:
        if staging_dir.exists():
            shutil.rmtree(staging_dir)
        raise ForecastExperimentError(
            f"Unable to safely write experiment outputs to {destination}: {exc}"
        ) from exc
    except Exception:
        if staging_dir.exists():
            shutil.rmtree(staging_dir)
        raise
    return metadata


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--regenerate",
        action="store_true",
        help=(
            "Update only the BER simulation CSV, metrics JSON, and report after "
            "verifying existing forecasts and raw simulation values are unchanged."
        ),
    )
    arguments = parser.parse_args(argv)
    try:
        metadata = run_experiment(regenerate_existing=arguments.regenerate)
    except ForecastExperimentError as exc:
        print(f"Optical forecast experiment error: {exc}", file=sys.stderr)
        return 2
    counts = metadata["forecast"]["sample_counts"]
    print(f"Input records: {metadata['input_record_count']}")
    print(
        "Chronological samples: "
        f"train={counts['train']}, validation={counts['validation']}, "
        f"test={counts['test']}"
    )
    for split in ("validation", "test"):
        for model_name in ("random_forest", "persistence"):
            values = metadata["forecast"]["metrics_by_split"][split][model_name]
            print(
                f"{split} {model_name}: MAE={values['mae_db']:.6f} dB, "
                f"RMSE={values['rmse_db']:.6f} dB"
            )
    print(f"Output directory: {DEFAULT_OUTPUT_DIR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
