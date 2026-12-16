"""Versioned FastAPI routes for TARVYOM V2 Weather Intelligence."""

from __future__ import annotations

from typing import Literal
from fastapi import APIRouter, HTTPException, Query

from app.propagation.optical import compute_liquid_cloud_attenuation
from app.propagation.rf_gaseous_p676 import compute_gaseous_attenuation_p676
from app.propagation.rf_itu import compute_rf_rain_attenuation
from app.propagation.rf_p618_readiness import (
    P618ReadinessResponse,
    P618StatisticalRainRequest,
    evaluate_p618_readiness,
)
from app.schemas import DataProvenance
from app.simulator import simulate_link
from app.simulator_schemas import SimulationMode, SimulatorRequest
from app.weather.era5_comparative_analysis import analyze_era5_comparative_performance
from app.weather.era5_dataset_loader import Era5DatasetError, query_era5_historical
from app.weather.era5_link_analysis import analyze_era5_historical_links
from app.weather.era5_local import load_era5_pilot_hourly
from app.weather.modis_info import get_all_weather_sources
from app.weather.nasa_power import WeatherSourceError, fetch_nasa_power_hourly
from app.weather.schemas import (
    Era5ComparativeAnalysisResponse,
    Era5HistoricalResponse,
    Era5LinkAnalysisResponse,
    ModelledAttenuationSummary,
    WeatherQueryResponse,
    WeatherSimRequest,
    WeatherSimResponse,
    WeatherSourceId,
    WeatherSourceInfo,
)

router = APIRouter(prefix="/api/v2/weather", tags=["Weather Intelligence"])


@router.get("/sources", response_model=list[WeatherSourceInfo])
def list_weather_sources() -> list[WeatherSourceInfo]:
    """Return metadata, provenance, and limitations for all weather sources."""
    return get_all_weather_sources()


@router.get("/p618-readiness", response_model=P618ReadinessResponse)
def get_p618_readiness() -> P618ReadinessResponse:
    """Return ITU-R P.618-14 statistical rain attenuation readiness and required inputs."""
    return evaluate_p618_readiness(None)


@router.post("/p618-check", response_model=P618ReadinessResponse)
def check_p618_readiness(payload: P618StatisticalRainRequest) -> P618ReadinessResponse:
    """Validate whether all climatological inputs required for ITU-R P.618-14 are provided."""
    return evaluate_p618_readiness(payload)


@router.get("/hourly", response_model=WeatherQueryResponse)
def get_hourly_weather(
    source: WeatherSourceId = Query(default=WeatherSourceId.NASA_POWER),
    latitude: float = Query(default=12.97, ge=-90.0, le=90.0),
    longitude: float = Query(default=77.59, ge=-180.0, le=180.0),
    start_date: str = Query(default="2025-06-01", pattern=r"^\d{4}-\d{2}-\d{2}$"),
    end_date: str = Query(default="2025-06-03", pattern=r"^\d{4}-\d{2}-\d{2}$"),
) -> WeatherQueryResponse:
    """Fetch hourly meteorological data from NASA POWER (live) or ERA5 Bengaluru pilot (local)."""
    if start_date > end_date:
        raise HTTPException(status_code=422, detail="start_date must be <= end_date.")

    try:
        if source == WeatherSourceId.NASA_POWER:
            return fetch_nasa_power_hourly(latitude, longitude, start_date, end_date)
        return load_era5_pilot_hourly(start_date, end_date)
    except WeatherSourceError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("/era5/history", response_model=Era5HistoricalResponse)
def get_era5_historical_weather(
    start_date: str = Query(default="2024-01-01", pattern=r"^\d{4}-\d{2}-\d{2}$"),
    end_date: str = Query(default="2024-07-31", pattern=r"^\d{4}-\d{2}-\d{2}$"),
    granularity: Literal["hourly", "monthly"] = Query(default="monthly"),
) -> Era5HistoricalResponse:
    """Retrieve validated local ERA5 reanalysis data by date range (monthly or hourly)."""
    try:
        payload = query_era5_historical(
            start_date=start_date,
            end_date=end_date,
            granularity=granularity,
        )
        return Era5HistoricalResponse(**payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Era5DatasetError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/era5/comparative-analysis", response_model=Era5ComparativeAnalysisResponse)
def get_era5_comparative_analysis(
    start_date: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$"),
    end_date: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$"),
    frequency_ghz: float = Query(default=20.0, ge=1.0, le=50.0),
    elevation_deg: float = Query(default=45.0, ge=5.0, le=90.0),
    rf_clear_sky_snr_db: float = Query(default=18.0, ge=-10.0, le=45.0),
    fso_clear_sky_snr_db: float = Query(default=26.0, ge=-10.0, le=60.0),
    outage_threshold_db: float = Query(default=10.0, ge=-5.0, le=35.0),
) -> Era5ComparativeAnalysisResponse:
    """Monthly, Indian-meteorological-season, and weather-conditioned ERA5 comparison."""
    try:
        payload = analyze_era5_comparative_performance(
            start_date=start_date,
            end_date=end_date,
            frequency_ghz=frequency_ghz,
            elevation_deg=elevation_deg,
            rf_clear_sky_snr_db=rf_clear_sky_snr_db,
            fso_clear_sky_snr_db=fso_clear_sky_snr_db,
            outage_threshold_db=outage_threshold_db,
        )
        return Era5ComparativeAnalysisResponse(**payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Era5DatasetError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/era5/link-analysis", response_model=Era5LinkAnalysisResponse)
def get_era5_historical_link_analysis(
    start_date: str = Query(default="2024-01-01", pattern=r"^\d{4}-\d{2}-\d{2}$"),
    end_date: str = Query(default="2024-07-31", pattern=r"^\d{4}-\d{2}-\d{2}$"),
    frequency_ghz: float = Query(default=20.0, ge=1.0, le=50.0),
    elevation_deg: float = Query(default=45.0, ge=5.0, le=90.0),
    rf_clear_sky_snr_db: float = Query(default=18.0, ge=-10.0, le=45.0),
    fso_clear_sky_snr_db: float = Query(default=26.0, ge=-10.0, le=60.0),
    outage_threshold_db: float = Query(default=10.0, ge=-5.0, le=35.0),
    granularity: Literal["hourly", "monthly"] = Query(default="monthly"),
) -> Era5LinkAnalysisResponse:
    """Analyse RF, FSO, and Hybrid link performance over validated local ERA5 reanalysis."""
    try:
        payload = analyze_era5_historical_links(
            start_date=start_date,
            end_date=end_date,
            frequency_ghz=frequency_ghz,
            elevation_deg=elevation_deg,
            rf_clear_sky_snr_db=rf_clear_sky_snr_db,
            fso_clear_sky_snr_db=fso_clear_sky_snr_db,
            outage_threshold_db=outage_threshold_db,
            granularity=granularity,
        )
        return Era5LinkAnalysisResponse(**payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Era5DatasetError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/era5/comparative-analysis", response_model=Era5ComparativeAnalysisResponse)
def get_era5_comparative_analysis(
    start_date: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$"),
    end_date: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$"),
    frequency_ghz: float = Query(default=20.0, ge=1.0, le=50.0),
    elevation_deg: float = Query(default=45.0, ge=5.0, le=90.0),
    rf_clear_sky_snr_db: float = Query(default=18.0, ge=-10.0, le=45.0),
    fso_clear_sky_snr_db: float = Query(default=26.0, ge=-10.0, le=60.0),
    outage_threshold_db: float = Query(default=10.0, ge=-5.0, le=35.0),
) -> Era5ComparativeAnalysisResponse:
    """Monthly, Indian-meteorological-season, and weather-conditioned ERA5 comparison."""
    try:
        payload = analyze_era5_comparative_performance(
            start_date=start_date,
            end_date=end_date,
            frequency_ghz=frequency_ghz,
            elevation_deg=elevation_deg,
            rf_clear_sky_snr_db=rf_clear_sky_snr_db,
            fso_clear_sky_snr_db=fso_clear_sky_snr_db,
            outage_threshold_db=outage_threshold_db,
        )
        return Era5ComparativeAnalysisResponse(**payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Era5DatasetError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/simulate-hour", response_model=WeatherSimResponse)
def simulate_weather_hour(payload: WeatherSimRequest) -> WeatherSimResponse:
    """Compute modelled RF (P.838-3 rain + P.676-13 gaseous) and FSO attenuation and compare links."""
    rf_rain_res = compute_rf_rain_attenuation(
        rain_rate_mm_h=payload.precipitation_mm_h,
        frequency_ghz=payload.rf_frequency_ghz,
        elevation_deg=payload.elevation_deg,
        latitude_deg=payload.latitude_deg,
        polarization=payload.rf_polarization,
    )
    gas_res = compute_gaseous_attenuation_p676(
        frequency_ghz=payload.rf_frequency_ghz,
        elevation_deg=payload.elevation_deg,
        temperature_c=payload.temperature_c,
        surface_pressure_pa=payload.surface_pressure_pa,
        relative_humidity_pct=payload.relative_humidity_pct,
    )

    if gas_res is not None:
        rf_o2_db = gas_res.oxygen_attenuation_db
        rf_h2o_db = gas_res.water_vapour_attenuation_db
        rf_gas_db = gas_res.total_gaseous_attenuation_db
        rf_gas_method = gas_res.method
    else:
        rf_o2_db = None
        rf_h2o_db = None
        rf_gas_db = None
        rf_gas_method = None

    if rf_rain_res is not None:
        rf_rain_db = rf_rain_res.attenuation_db
        rf_spec = rf_rain_res.specific_attenuation_db_km
        rf_path = rf_rain_res.slant_path_km
        rf_link_available = payload.rf_available
        rf_sim_atten = round(rf_rain_db + (rf_gas_db if rf_gas_db is not None else 0.0), 4)
        rf_complete = rf_gas_db is not None
        rf_total_atm_db = rf_sim_atten if rf_complete else None
        rf_note = (
            f"P.838-3 instantaneous rain ({rf_rain_db:.3f} dB) + "
            + (
                f"P.676-13 Annex 2 gaseous ({rf_gas_db:.3f} dB)"
                if rf_gas_db is not None
                else "gaseous attenuation unavailable (missing T, P, or RH; total marked incomplete)"
            )
            + f" at {payload.rf_frequency_ghz:.1f} GHz, {payload.elevation_deg:.0f} deg."
        )
    elif payload.rf_fallback_attenuation_db is not None:
        rf_rain_db = None
        rf_spec = None
        rf_path = None
        rf_link_available = payload.rf_available
        rf_sim_atten = round(payload.rf_fallback_attenuation_db + (rf_gas_db if rf_gas_db is not None else 0.0), 4)
        rf_complete = rf_gas_db is not None
        rf_total_atm_db = rf_sim_atten if rf_complete else None
        rf_note = (
            f"Precipitation missing; using explicit RF fallback ({payload.rf_fallback_attenuation_db:.1f} dB)"
            + (f" + P.676-13 gaseous ({rf_gas_db:.3f} dB)." if rf_gas_db is not None else " (gaseous unavailable).")
        )
    else:
        rf_rain_db = None
        rf_spec = None
        rf_path = None
        rf_link_available = False
        rf_sim_atten = 0.0
        rf_complete = False
        rf_total_atm_db = None
        rf_note = "Precipitation missing and no RF fallback supplied; RF link marked unavailable (never silently assumed 0 dB)."

    if payload.cloud_liquid_water_kg_m2 is not None:
        opt_res = compute_liquid_cloud_attenuation(
            lwp_kg_m2=payload.cloud_liquid_water_kg_m2,
            elevation_deg=payload.elevation_deg,
        )
        fso_cloud_db = opt_res.slant_attenuation_db
        fso_tau = opt_res.optical_depth
        fso_multi_scatter = opt_res.multiple_scattering_regime
        fso_link_available = payload.fso_available
        fso_sim_cloud = fso_cloud_db
        fso_note = (
            f"Modelled 1550 nm liquid-cloud attenuation from ERA5 LWP ({payload.cloud_liquid_water_kg_m2:.4f} kg/m^2) "
            f"at {payload.elevation_deg:.0f} deg elevation; not measured optical loss."
        )
    elif payload.fso_fallback_cloud_attenuation_db is not None:
        fso_cloud_db = None
        fso_tau = None
        fso_multi_scatter = False
        fso_link_available = payload.fso_available
        fso_sim_cloud = payload.fso_fallback_cloud_attenuation_db
        fso_note = (
            "Cloud LWP unavailable from this weather source; using explicit user-supplied "
            f"cloud attenuation ({payload.fso_fallback_cloud_attenuation_db:.1f} dB)."
        )
    else:
        fso_cloud_db = None
        fso_tau = None
        fso_multi_scatter = False
        fso_link_available = False
        fso_sim_cloud = 0.0
        fso_note = "Cloud LWP unavailable and no FSO fallback attenuation supplied; FSO link marked unavailable (never silently assumed 0 dB)."

    sim_base = dict(
        rf_snr_db=payload.rf_nominal_snr_db,
        rf_attenuation_db=rf_sim_atten,
        rf_available=rf_link_available,
        fso_snr_db=payload.fso_nominal_snr_db,
        fso_atmospheric_loss_db=payload.fso_clear_sky_atm_loss_db,
        fso_cloud_attenuation_db=fso_sim_cloud,
        fso_available=fso_link_available,
        switching_threshold_db=payload.switching_threshold_db,
        hysteresis_margin_db=payload.hysteresis_margin_db,
        current_link="RF",
        hold_elapsed_s=5.0,
        min_hold_time_s=5.0,
    )

    rf_only = simulate_link(SimulatorRequest(mode=SimulationMode.RF_ONLY, **sim_base))
    fso_only = simulate_link(SimulatorRequest(mode=SimulationMode.FSO_ONLY, **sim_base))
    hybrid = simulate_link(SimulatorRequest(mode=SimulationMode.HYBRID, **sim_base))

    return WeatherSimResponse(
        weather_provenance=DataProvenance.REANALYSIS,
        attenuation=ModelledAttenuationSummary(
            provenance=DataProvenance.MODELLED,
            rf_rain_attenuation_db=rf_rain_db,
            rf_specific_attenuation_db_km=rf_spec,
            rf_effective_path_km=rf_path,
            rf_oxygen_attenuation_db=rf_o2_db,
            rf_water_vapour_attenuation_db=rf_h2o_db,
            rf_gaseous_attenuation_db=rf_gas_db,
            rf_gaseous_method=rf_gas_method,
            rf_total_atmospheric_attenuation_db=rf_total_atm_db,
            rf_atmospheric_complete=rf_complete,
            p618_statistical_status="Unavailable (requires climatological R0.01 and exceedance %)",
            rf_model_note=rf_note,
            fso_cloud_attenuation_db=fso_cloud_db,
            fso_cloud_optical_depth=fso_tau,
            fso_multiple_scattering_regime=fso_multi_scatter,
            fso_model_note=fso_note,
        ),
        rf_only=rf_only,
        fso_only=fso_only,
        hybrid=hybrid,
    )
