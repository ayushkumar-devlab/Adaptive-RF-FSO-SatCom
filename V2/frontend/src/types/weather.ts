import type { SimulatorResponse } from "./simulator";

export type WeatherSourceId = "nasa_power" | "era5_pilot";
export type ProvenanceLabel =
  | "Observed"
  | "Reanalysis"
  | "Satellite-derived"
  | "Modelled"
  | "Simulated"
  | "Forecast";

export interface WeatherSourceInfo {
  id: WeatherSourceId | "nasa_modis";
  name: string;
  provenance: ProvenanceLabel;
  status: "connected_live" | "local_pilot_only" | "assessed_not_connected";
  temporal_resolution: string;
  spatial_resolution: string;
  available_variables: string[];
  access_requirements: string;
  limitations: string[];
}

export interface HourlyWeatherRecord {
  timestamp_utc: string;
  temperature_c: number | null;
  relative_humidity_pct: number | null;
  precipitation_mm_h: number | null;
  wind_speed_m_s: number | null;
  surface_pressure_pa: number | null;
  solar_irradiance_wh_m2: number | null;
  cloud_cover_fraction: number | null;
  cloud_liquid_water_kg_m2: number | null;
  cloud_ice_water_kg_m2: number | null;
  water_vapour_kg_m2: number | null;
}

export interface WeatherQueryResponse {
  source: WeatherSourceId;
  provenance: ProvenanceLabel;
  variable_provenance: Record<string, ProvenanceLabel>;
  latitude_deg: number;
  longitude_deg: number;
  start_date: string;
  end_date: string;
  record_count: number;
  missing_value_count: number;
  cached: boolean;
  variables_units: Record<string, string>;
  records: HourlyWeatherRecord[];
  notes: string[];
}

export interface ModelledAttenuationSummary {
  provenance: ProvenanceLabel;
  rf_rain_attenuation_db: number | null;
  rf_specific_attenuation_db_km: number | null;
  rf_effective_path_km: number | null;
  rf_oxygen_attenuation_db: number | null;
  rf_water_vapour_attenuation_db: number | null;
  rf_gaseous_attenuation_db: number | null;
  rf_gaseous_method: string | null;
  rf_total_atmospheric_attenuation_db: number | null;
  rf_atmospheric_complete: boolean;
  p618_statistical_status: string;
  rf_model_note: string;
  fso_cloud_attenuation_db: number | null;
  fso_cloud_optical_depth: number | null;
  fso_multiple_scattering_regime: boolean;
  fso_model_note: string;
}

export interface WeatherSimResponse {
  weather_provenance: ProvenanceLabel;
  attenuation: ModelledAttenuationSummary;
  rf_only: SimulatorResponse;
  fso_only: SimulatorResponse;
  hybrid: SimulatorResponse;
}
