"""Pydantic schemas for TARVYOM V2 Weather Intelligence."""

from __future__ import annotations

from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas import DataProvenance
from app.simulator_schemas import SimulatorResponse


class WeatherSourceId(str, Enum):
    NASA_POWER = "nasa_power"
    ERA5_PILOT = "era5_pilot"


class WeatherSourceInfo(BaseModel):
    id: WeatherSourceId | Literal["nasa_modis"]
    name: str
    provenance: DataProvenance
    status: Literal["connected_live", "local_pilot_only", "assessed_not_connected"]
    temporal_resolution: str
    spatial_resolution: str
    available_variables: list[str]
    access_requirements: str
    limitations: list[str]


class HourlyWeatherRecord(BaseModel):
    timestamp_utc: str
    temperature_c: float | None = None
    relative_humidity_pct: float | None = None
    precipitation_mm_h: float | None = None
    wind_speed_m_s: float | None = None
    surface_pressure_pa: float | None = None
    solar_irradiance_wh_m2: float | None = None
    cloud_cover_fraction: float | None = None
    cloud_liquid_water_kg_m2: float | None = None
    cloud_ice_water_kg_m2: float | None = None
    water_vapour_kg_m2: float | None = None


class WeatherQueryResponse(BaseModel):
    source: WeatherSourceId
    provenance: DataProvenance
    variable_provenance: dict[str, DataProvenance]
    latitude_deg: float
    longitude_deg: float
    start_date: str
    end_date: str
    record_count: int
    missing_value_count: int
    cached: bool
    variables_units: dict[str, str]
    records: list[HourlyWeatherRecord]
    notes: list[str]


class WeatherSimRequest(BaseModel):
    source: WeatherSourceId = WeatherSourceId.NASA_POWER
    timestamp_utc: str
    precipitation_mm_h: float | None = Field(default=None, ge=0.0)
    temperature_c: float | None = Field(default=None, ge=-80.0, le=60.0)
    surface_pressure_pa: float | None = Field(default=None, gt=0.0)
    relative_humidity_pct: float | None = Field(default=None, ge=0.0, le=100.0)
    cloud_liquid_water_kg_m2: float | None = Field(default=None, ge=0.0)
    rf_available: bool = True
    fso_available: bool = True
    latitude_deg: float = Field(default=12.97, ge=-90.0, le=90.0)
    elevation_deg: float = Field(default=45.0, ge=5.0, le=90.0)
    rf_frequency_ghz: float = Field(default=20.0, ge=1.0, le=50.0)
    rf_polarization: Literal["H", "V", "C"] = "C"
    rf_nominal_snr_db: float = Field(default=14.0, ge=-10.0, le=45.0)
    rf_fallback_attenuation_db: float | None = Field(default=None, ge=0.0, le=100.0)
    fso_nominal_snr_db: float = Field(default=26.0, ge=-10.0, le=60.0)
    fso_clear_sky_atm_loss_db: float = Field(default=2.0, ge=0.0, le=30.0)
    fso_fallback_cloud_attenuation_db: float | None = Field(default=None, ge=0.0, le=500.0)
    switching_threshold_db: float = Field(default=10.0, ge=-5.0, le=35.0)
    hysteresis_margin_db: float = Field(default=1.5, ge=0.0, le=15.0)


class ModelledAttenuationSummary(BaseModel):
    provenance: DataProvenance = DataProvenance.MODELLED
    rf_rain_attenuation_db: float | None
    rf_specific_attenuation_db_km: float | None
    rf_effective_path_km: float | None
    rf_oxygen_attenuation_db: float | None = None
    rf_water_vapour_attenuation_db: float | None = None
    rf_gaseous_attenuation_db: float | None = None
    rf_gaseous_method: str | None = None
    rf_total_atmospheric_attenuation_db: float | None = None
    rf_atmospheric_complete: bool = False
    p618_statistical_status: str = "Unavailable (requires climatological R0.01 and exceedance %)"
    rf_model_note: str
    fso_cloud_attenuation_db: float | None
    fso_cloud_optical_depth: float | None
    fso_multiple_scattering_regime: bool
    fso_model_note: str


class WeatherSimResponse(BaseModel):
    weather_provenance: DataProvenance
    attenuation: ModelledAttenuationSummary
    rf_only: SimulatorResponse
    fso_only: SimulatorResponse
    hybrid: SimulatorResponse
