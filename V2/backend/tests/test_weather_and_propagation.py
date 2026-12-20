"""Regression tests for weather parsing, missing/invalid values, propagation models, and simulator integration."""

from __future__ import annotations

import math
import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.main import app  # noqa: E402
from app.propagation.optical import (  # noqa: E402
    compute_liquid_cloud_attenuation,
    run_optical_sensitivity_experiment,
)
from app.propagation.rf_itu import compute_rf_rain_attenuation  # noqa: E402
from app.routes_weather import list_weather_sources, simulate_weather_hour  # noqa: E402
from app.schemas import DataProvenance  # noqa: E402
from app.weather.era5_local import load_era5_pilot_hourly  # noqa: E402
from app.weather.nasa_power import WeatherSourceError, parse_nasa_power_payload  # noqa: E402
from app.weather.schemas import WeatherSimRequest, WeatherSourceId  # noqa: E402


def test_nasa_power_parsing_units_and_mixed_provenance() -> None:
    sample_payload = {
        "header": {"fill_value": -999.0, "time_standard": "UTC"},
        "properties": {
            "parameter": {
                "T2M": {"2025060100": 21.5, "2025060101": -999.0},
                "RH2M": {"2025060100": 78.0, "2025060101": 80.0},
                "PRECTOTCORR": {"2025060100": 1.2, "2025060101": -999.0},
                "WS10M": {"2025060100": 3.4, "2025060101": 3.1},
                "PS": {"2025060100": 91.5, "2025060101": 91.4},
                "ALLSKY_SFC_SW_DWN": {"2025060100": 120.0, "2025060101": -999.0},
            }
        },
    }
    parsed = parse_nasa_power_payload(
        sample_payload,
        latitude_deg=12.97,
        longitude_deg=77.59,
        start_date="2025-06-01",
        end_date="2025-06-01",
        cached=False,
    )
    assert parsed.provenance == DataProvenance.REANALYSIS
    assert parsed.variable_provenance["temperature_c"] == DataProvenance.REANALYSIS
    assert parsed.variable_provenance["solar_irradiance_wh_m2"] == DataProvenance.SATELLITE_DERIVED
    assert "Wh/m^2" in parsed.variables_units["solar_irradiance_wh_m2"]
    assert parsed.record_count == 2
    assert parsed.missing_value_count == 3
    assert parsed.records[0].timestamp_utc == "2025-06-01T00:00:00Z"
    assert parsed.records[0].surface_pressure_pa == pytest.approx(91500.0)
    assert parsed.records[0].solar_irradiance_wh_m2 == pytest.approx(120.0)
    assert parsed.records[1].temperature_c is None
    assert parsed.records[1].precipitation_mm_h is None


def test_nasa_power_rejects_empty_payload() -> None:
    with pytest.raises(WeatherSourceError):
        parse_nasa_power_payload({}, 12.97, 77.59, "2025-06-01", "2025-06-01", False)


def test_optical_cloud_attenuation_equations_sensitivity_and_validation() -> None:
    res_90 = compute_liquid_cloud_attenuation(lwp_kg_m2=0.05, elevation_deg=90.0)
    res_30 = compute_liquid_cloud_attenuation(lwp_kg_m2=0.05, elevation_deg=30.0)
    expected_tau = (3.0 * 2.0 * 0.05) / (4.0 * 1000.0 * 10e-6)
    expected_vert = (10.0 / math.log(10.0)) * expected_tau
    assert res_90.optical_depth == pytest.approx(expected_tau, rel=1e-5)
    assert res_90.vertical_attenuation_db == pytest.approx(expected_vert, rel=1e-4)
    assert res_90.multiple_scattering_regime is True
    assert res_30.slant_attenuation_db == pytest.approx(res_90.vertical_attenuation_db / math.sin(math.radians(30.0)), rel=1e-4)

    matrix = run_optical_sensitivity_experiment()
    assert len(matrix) == 20  # 5 LWP values * 4 droplet radii
    # Smaller droplet radius produces higher optical depth for same LWP
    r5 = [r for r in matrix if r["lwp_kg_m2"] == 0.05 and r["effective_radius_um"] == 5.0][0]
    r20 = [r for r in matrix if r["lwp_kg_m2"] == 0.05 and r["effective_radius_um"] == 20.0][0]
    assert r5["optical_depth"] == pytest.approx(4.0 * float(r20["optical_depth"]), rel=1e-4)

    with pytest.raises(ValueError):
        compute_liquid_cloud_attenuation(lwp_kg_m2=-0.01, elevation_deg=45.0)
    with pytest.raises(ValueError):
        compute_liquid_cloud_attenuation(lwp_kg_m2=math.nan, elevation_deg=45.0)
    with pytest.raises(ValueError):
        compute_liquid_cloud_attenuation(lwp_kg_m2=0.05, elevation_deg=0.0)


def test_rf_itu_p838_coefficients_polarization_and_missing_input() -> None:
    assert compute_rf_rain_attenuation(rain_rate_mm_h=None, frequency_ghz=20.0, elevation_deg=45.0) is None

    # Verify exact ITU-R P.838-3 Table 1 at 20 GHz H and V
    res_h = compute_rf_rain_attenuation(rain_rate_mm_h=10.0, frequency_ghz=20.0, elevation_deg=45.0, polarization="H")
    res_v = compute_rf_rain_attenuation(rain_rate_mm_h=10.0, frequency_ghz=20.0, elevation_deg=45.0, polarization="V")
    assert res_h is not None and res_v is not None
    assert res_h.k == pytest.approx(0.09164, rel=1e-4)
    assert res_h.alpha == pytest.approx(1.0568, rel=1e-4)
    assert res_v.k == pytest.approx(0.09611, rel=1e-4)
    assert res_v.alpha == pytest.approx(0.9847, rel=1e-4)
    assert res_h.specific_attenuation_db_km == pytest.approx(0.09164 * (10.0 ** 1.0568), rel=1e-4)

    # Higher frequency produces higher rain attenuation for same rain rate
    res_14 = compute_rf_rain_attenuation(rain_rate_mm_h=10.0, frequency_ghz=14.0, elevation_deg=45.0)
    res_30 = compute_rf_rain_attenuation(rain_rate_mm_h=10.0, frequency_ghz=30.0, elevation_deg=45.0)
    assert res_14 is not None and res_30 is not None
    assert res_30.attenuation_db > res_14.attenuation_db

    with pytest.raises(ValueError):
        compute_rf_rain_attenuation(rain_rate_mm_h=-1.0, frequency_ghz=20.0, elevation_deg=45.0)


def test_era5_pilot_loader_and_out_of_range() -> None:
    pilot = load_era5_pilot_hourly("2025-06-01", "2025-06-07")
    assert pilot.provenance == DataProvenance.REANALYSIS
    assert pilot.record_count == 168
    assert pilot.records[0].cloud_liquid_water_kg_m2 is not None

    with pytest.raises(WeatherSourceError):
        load_era5_pilot_hourly("2024-01-01", "2024-01-07")


def test_weather_simulator_all_eight_scenarios() -> None:
    paths = {route.path for route in app.routes}
    assert "/api/v2/weather/sources" in paths
    assert "/api/v2/weather/hourly" in paths
    assert "/api/v2/weather/simulate-hour" in paths
    assert len(list_weather_sources()) == 3

    # 1. Clear conditions (0 rain, 0.001 LWP -> FSO favoured)
    clear = simulate_weather_hour(
        WeatherSimRequest(timestamp_utc="2025-06-01T00:00:00Z", precipitation_mm_h=0.0, cloud_liquid_water_kg_m2=0.001)
    )
    assert clear.hybrid.selected_link == "FSO"

    # 2. Cloudy conditions (0 rain, 0.1 LWP -> FSO heavily attenuated, RF favoured)
    cloudy = simulate_weather_hour(
        WeatherSimRequest(timestamp_utc="2025-06-01T12:00:00Z", precipitation_mm_h=0.0, cloud_liquid_water_kg_m2=0.1)
    )
    assert cloudy.attenuation.fso_multiple_scattering_regime is True
    assert cloudy.hybrid.selected_link == "RF"

    # 3. Rainy conditions (heavy rain 25 mm/h at 30 GHz, low LWP -> RF attenuated, FSO favoured)
    rainy = simulate_weather_hour(
        WeatherSimRequest(
            timestamp_utc="2025-06-01T15:00:00Z",
            precipitation_mm_h=25.0,
            cloud_liquid_water_kg_m2=0.002,
            rf_frequency_ghz=30.0,
            elevation_deg=30.0,
        )
    )
    assert rainy.attenuation.rf_rain_attenuation_db is not None
    assert rainy.attenuation.rf_rain_attenuation_db > 15.0
    assert rainy.hybrid.selected_link == "FSO"

    # 4. Missing cloud LWP without fallback -> FSO marked unavailable (never silently 0 dB)
    missing_lwp = simulate_weather_hour(
        WeatherSimRequest(timestamp_utc="2025-06-01T00:00:00Z", precipitation_mm_h=0.0, cloud_liquid_water_kg_m2=None)
    )
    assert missing_lwp.attenuation.fso_cloud_attenuation_db is None
    assert missing_lwp.fso_only.selected_link == "NONE"
    assert missing_lwp.hybrid.selected_link == "RF"

    # 5. Missing precipitation without fallback -> RF marked unavailable (never silently 0 dB)
    missing_precip = simulate_weather_hour(
        WeatherSimRequest(timestamp_utc="2025-06-01T00:00:00Z", precipitation_mm_h=None, cloud_liquid_water_kg_m2=0.001)
    )
    assert missing_precip.attenuation.rf_rain_attenuation_db is None
    assert missing_precip.rf_only.selected_link == "NONE"
    assert missing_precip.hybrid.selected_link == "FSO"

    # 6. Both links unavailable -> outage (NONE)
    both_down = simulate_weather_hour(
        WeatherSimRequest(
            timestamp_utc="2025-06-01T00:00:00Z",
            precipitation_mm_h=None,
            cloud_liquid_water_kg_m2=None,
        )
    )
    assert both_down.hybrid.selected_link == "NONE"

    # 7. Explicit user-provided fallback when weather fields are missing
    explicit_fallback = simulate_weather_hour(
        WeatherSimRequest(
            timestamp_utc="2025-06-01T00:00:00Z",
            precipitation_mm_h=None,
            cloud_liquid_water_kg_m2=None,
            rf_fallback_attenuation_db=2.0,
            fso_fallback_cloud_attenuation_db=5.0,
        )
    )
    assert explicit_fallback.attenuation.rf_rain_attenuation_db is None
    assert explicit_fallback.attenuation.fso_cloud_attenuation_db is None
    assert explicit_fallback.rf_only.rf.total_loss_db == pytest.approx(2.0)
    assert explicit_fallback.fso_only.fso.total_loss_db == pytest.approx(7.0)  # 2.0 clear-sky + 5.0 fallback
    assert explicit_fallback.hybrid.selected_link == "FSO"
@pytest.mark.parametrize(
    "effective_radius_m",
    [0.0, -1e-6, math.nan, math.inf, -math.inf],
)
def test_optical_cloud_rejects_invalid_effective_radius(
    effective_radius_m: float,
) -> None:
    with pytest.raises(ValueError, match="effective_radius_m"):
        compute_liquid_cloud_attenuation(
            lwp_kg_m2=0.05,
            elevation_deg=45.0,
            effective_radius_m=effective_radius_m,
        )
@pytest.mark.parametrize(
    "elevation_deg",
    [0.0, -1.0, 90.001, math.nan, math.inf, -math.inf],
)
def test_optical_cloud_rejects_invalid_elevation(
    elevation_deg: float,
) -> None:
    with pytest.raises(ValueError, match="elevation_deg"):
        compute_liquid_cloud_attenuation(
            lwp_kg_m2=0.05,
            elevation_deg=elevation_deg,
        )

