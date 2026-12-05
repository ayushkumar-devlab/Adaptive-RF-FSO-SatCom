"""Unit and integration tests for ITU-R P.676-13 gaseous attenuation and P.618-14 readiness."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.main import app  # noqa: E402
from app.propagation.rf_gaseous_p676 import (  # noqa: E402
    compute_gaseous_attenuation_p676,
    derive_water_vapour_density_g_m3,
)
from app.propagation.rf_p618_readiness import (  # noqa: E402
    P618StatisticalRainRequest,
    evaluate_p618_readiness,
)
from app.routes_weather import simulate_weather_hour  # noqa: E402
from app.weather.schemas import WeatherSimRequest, WeatherSourceId  # noqa: E402


def test_p676_frequencies_and_22ghz_water_vapour_peak() -> None:
    # 22.235 GHz is the water-vapour resonance line, so H2O attenuation at 22.2 GHz > 14 GHz and > 30 GHz (at high RH)
    res_14 = compute_gaseous_attenuation_p676(14.0, 45.0, 25.0, 101325.0, 75.0)
    res_22 = compute_gaseous_attenuation_p676(22.235, 45.0, 25.0, 101325.0, 75.0)
    res_30 = compute_gaseous_attenuation_p676(30.0, 45.0, 25.0, 101325.0, 75.0)
    assert res_14 is not None and res_22 is not None and res_30 is not None
    assert res_22.water_vapour_attenuation_db > res_14.water_vapour_attenuation_db
    assert res_22.water_vapour_attenuation_db > res_30.water_vapour_attenuation_db
    assert res_22.is_approximate is True
    assert res_22.total_gaseous_attenuation_db == pytest.approx(
        res_22.oxygen_attenuation_db + res_22.water_vapour_attenuation_db, abs=1e-3
    )


def test_p676_elevation_dependence_and_dry_vs_humid() -> None:
    el_90 = compute_gaseous_attenuation_p676(20.0, 90.0, 25.0, 101325.0, 60.0)
    el_30 = compute_gaseous_attenuation_p676(20.0, 30.0, 25.0, 101325.0, 60.0)
    assert el_90 is not None and el_30 is not None
    assert el_30.total_gaseous_attenuation_db == pytest.approx(2.0 * el_90.total_gaseous_attenuation_db, rel=1e-3)

    dry = compute_gaseous_attenuation_p676(20.0, 45.0, 25.0, 101325.0, 10.0)
    humid = compute_gaseous_attenuation_p676(20.0, 45.0, 25.0, 101325.0, 90.0)
    assert dry is not None and humid is not None
    assert humid.water_vapour_attenuation_db > dry.water_vapour_attenuation_db
    assert humid.oxygen_attenuation_db == pytest.approx(dry.oxygen_attenuation_db, rel=1e-4)


def test_p676_unit_conversions_and_missing_inputs() -> None:
    _, rho = derive_water_vapour_density_g_m3(20.0, 50.0)
    # At 20 C, e_sat ~ 23.38 hPa, e ~ 11.69 hPa, rho ~ 8.64 g/m^3
    assert 8.4 < rho < 8.9

    # Missing humidity or pressure must return None (never silently 0)
    assert compute_gaseous_attenuation_p676(20.0, 45.0, 25.0, 101325.0, None) is None
    assert compute_gaseous_attenuation_p676(20.0, 45.0, 25.0, None, 60.0) is None
    assert compute_gaseous_attenuation_p676(20.0, 45.0, None, 101325.0, 60.0) is None


def test_p676_invalid_frequency_and_elevation_rejected() -> None:
    with pytest.raises(ValueError):
        compute_gaseous_attenuation_p676(0.5, 45.0, 25.0, 101325.0, 60.0)
    with pytest.raises(ValueError):
        compute_gaseous_attenuation_p676(60.0, 45.0, 25.0, 101325.0, 60.0)
    with pytest.raises(ValueError):
        compute_gaseous_attenuation_p676(20.0, 2.0, 25.0, 101325.0, 60.0)
    with pytest.raises(ValueError):
        compute_gaseous_attenuation_p676(20.0, 95.0, 25.0, 101325.0, 60.0)


def test_p618_readiness_missing_climatology() -> None:
    paths = {route.path for route in app.routes}
    assert "/api/v2/weather/p618-readiness" in paths
    assert "/api/v2/weather/p618-check" in paths

    unready = evaluate_p618_readiness(
        P618StatisticalRainRequest(
            frequency_ghz=20.0,
            latitude_deg=12.97,
            longitude_deg=77.59,
            elevation_deg=45.0,
        )
    )
    assert unready.status == "unavailable_missing_climatology"
    assert len(unready.missing_inputs) == 2

    ready_inputs = evaluate_p618_readiness(
        P618StatisticalRainRequest(
            rain_rate_001_mm_h=42.0,
            exceedance_percent=0.01,
            frequency_ghz=20.0,
            latitude_deg=12.97,
            longitude_deg=77.59,
            elevation_deg=45.0,
        )
    )
    assert ready_inputs.status == "ready_not_yet_implemented"
    assert ready_inputs.missing_inputs == []


def test_simulator_rf_breakdown_consistency_and_missing_gas() -> None:
    # Complete weather record: total == rain + oxygen + water_vapour
    sim_full = simulate_weather_hour(
        WeatherSimRequest(
            source=WeatherSourceId.ERA5_PILOT,
            timestamp_utc="2025-06-01T12:00:00Z",
            precipitation_mm_h=2.0,
            temperature_c=25.0,
            surface_pressure_pa=91400.0,
            relative_humidity_pct=75.0,
            cloud_liquid_water_kg_m2=0.001,
            elevation_deg=45.0,
            rf_frequency_ghz=20.0,
        )
    )
    att = sim_full.attenuation
    assert att.rf_atmospheric_complete is True
    assert att.rf_rain_attenuation_db is not None
    assert att.rf_gaseous_attenuation_db is not None
    assert att.rf_total_atmospheric_attenuation_db == pytest.approx(
        att.rf_rain_attenuation_db + att.rf_gaseous_attenuation_db, abs=1e-3
    )
    assert sim_full.rf_only.rf.total_loss_db == pytest.approx(att.rf_total_atmospheric_attenuation_db, abs=1e-3)
    assert sim_full.hybrid.selected_link == "FSO"

    # Missing humidity -> gaseous unavailable, total marked incomplete (None)
    sim_no_rh = simulate_weather_hour(
        WeatherSimRequest(
            source=WeatherSourceId.NASA_POWER,
            timestamp_utc="2025-06-01T12:00:00Z",
            precipitation_mm_h=2.0,
            temperature_c=25.0,
            surface_pressure_pa=91400.0,
            relative_humidity_pct=None,
            cloud_liquid_water_kg_m2=0.1,
            elevation_deg=45.0,
            rf_frequency_ghz=20.0,
        )
    )
    assert sim_no_rh.attenuation.rf_gaseous_attenuation_db is None
    assert sim_no_rh.attenuation.rf_atmospheric_complete is False
    assert sim_no_rh.attenuation.rf_total_atmospheric_attenuation_db is None
    assert sim_no_rh.hybrid.selected_link == "RF"
