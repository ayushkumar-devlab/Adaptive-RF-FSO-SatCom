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

export interface Era5AvailableCoverage {
  start_month: string | null;
  end_month: string | null;
  first_timestamp_utc: string | null;
  last_timestamp_utc: string | null;
  validated_months: number;
  available_hourly_records: number | null;
}

export interface Era5MonthlyAggregate {
  month: string;
  record_count: number;
  cloud_cover_fraction_mean: number | null;
  precipitation_mm_total: number | null;
  precipitation_mm_h_mean: number | null;
  precipitation_mm_h_max: number | null;
  cloud_liquid_water_kg_m2_mean: number | null;
  cloud_liquid_water_kg_m2_max: number | null;
  cloud_ice_water_kg_m2_mean: number | null;
  cloud_ice_water_kg_m2_max: number | null;
  temperature_c_mean: number | null;
  temperature_c_min: number | null;
  temperature_c_max: number | null;
  water_vapour_kg_m2_mean: number | null;
}

export interface Era5HistoricalHourlyRecord {
  timestamp_utc: string;
  cloud_cover_fraction: number | null;
  precipitation_mm_h: number | null;
  cloud_liquid_water_kg_m2: number | null;
  cloud_ice_water_kg_m2: number | null;
  temperature_c: number | null;
  water_vapour_kg_m2: number | null;
}

export interface Era5HistoricalResponse {
  provenance: ProvenanceLabel;
  source_name: string;
  source_note: string;
  station_name: string;
  grid_latitude_deg: number;
  grid_longitude_deg: number;
  start_date: string;
  end_date: string;
  granularity: "hourly" | "monthly";
  available_coverage: Era5AvailableCoverage;
  loaded_months: string[];
  record_count: number;
  total_missing_values: number;
  variables_units: Record<string, string>;
  monthly_aggregates: Era5MonthlyAggregate[];
  hourly_records: Era5HistoricalHourlyRecord[];
}

export interface Era5LinkAnalysisAssumptions {
  ber_model: string;
  channel_model: string;
  ber_label: string;
  precipitation_proxy_note: string;
  p618_statistical_status: string;
  excluded_effects: string[];
}

export interface Era5LinkHourlyPoint {
  timestamp_utc: string;
  rf_rain_attenuation_db: number | null;
  rf_gaseous_attenuation_db: number | null;
  rf_total_attenuation_db: number | null;
  fso_cloud_attenuation_db: number | null;
  fso_multiple_scattering_regime: boolean;
  rf_effective_snr_db: number | null;
  fso_effective_snr_db: number | null;
  hybrid_effective_snr_db: number | null;
  rf_theoretical_ber: number | null;
  rf_theoretical_log10_ber: number | null;
  fso_theoretical_ber: number | null;
  fso_theoretical_log10_ber: number | null;
  hybrid_theoretical_ber: number | null;
  hybrid_theoretical_log10_ber: number | null;
  selected_link: "RF" | "FSO" | "NONE";
  switched: boolean;
  decision_reason: string;
  rf_outage: boolean;
  fso_outage: boolean;
  hybrid_outage: boolean;
  rf_inputs_available: boolean;
  fso_inputs_available: boolean;
}

export interface Era5LinkMonthlySummary {
  month: string;
  record_count: number;
  rf_valid_hours: number;
  rf_missing_hours: number;
  fso_valid_hours: number;
  fso_missing_hours: number;
  hybrid_valid_hours: number;
  hybrid_missing_hours: number;
  rf_attenuation_mean_db: number | null;
  rf_attenuation_max_db: number | null;
  fso_cloud_attenuation_mean_db: number | null;
  fso_cloud_attenuation_max_db: number | null;
  rf_effective_snr_mean_db: number | null;
  fso_effective_snr_mean_db: number | null;
  hybrid_effective_snr_mean_db: number | null;
  rf_arithmetic_mean_log10_ber: number | null;
  fso_arithmetic_mean_log10_ber: number | null;
  hybrid_arithmetic_mean_log10_ber: number | null;
  rf_outage_hours: number;
  fso_outage_hours: number;
  hybrid_outage_hours: number;
  rf_outage_pct: number | null;
  fso_outage_pct: number | null;
  hybrid_outage_pct: number | null;
  rf_selected_hours: number;
  fso_selected_hours: number;
  none_selected_hours: number;
  hybrid_switches: number;
}

export interface Era5LinkAnalysisResponse {
  weather_provenance: ProvenanceLabel;
  attenuation_provenance: ProvenanceLabel;
  ber_provenance: ProvenanceLabel;
  source_name: string;
  station_name: string;
  grid_latitude_deg: number;
  grid_longitude_deg: number;
  start_date: string;
  end_date: string;
  granularity: "hourly" | "monthly";
  frequency_ghz: number;
  elevation_deg: number;
  rf_clear_sky_snr_db: number;
  fso_clear_sky_snr_db: number;
  outage_threshold_db: number;
  hysteresis_margin_db: number;
  available_coverage: Era5AvailableCoverage;
  loaded_months: string[];
  record_count: number;
  rf_missing_input_hours: number;
  fso_missing_input_hours: number;
  total_hybrid_switches: number;
  assumptions: Era5LinkAnalysisAssumptions;
  monthly_summaries: Era5LinkMonthlySummary[];
  hourly_points: Era5LinkHourlyPoint[];
}

export interface Era5SeasonalSummary extends Era5LinkMonthlySummary {
  season: string;
  season_name: string;
  season_months_definition: string;
  year: number;
  expected_months: string[];
  included_months: string[];
  missing_months: string[];
  is_partial: boolean;
  coverage_label: string;
}

export interface Era5WeatherCorrelation {
  weather_variable: string;
  weather_label: string;
  link_metric: string;
  link_metric_label: string;
  valid_pairs: number;
  excluded_pairs: number;
  pearson_r: number | null;
}

export interface Era5WeatherRegimeSummary {
  regime_group: string;
  regime_label: string;
  hour_count: number;
  rf_valid_hours: number;
  fso_valid_hours: number;
  hybrid_valid_hours: number;
  rf_effective_snr_mean_db: number | null;
  fso_effective_snr_mean_db: number | null;
  hybrid_effective_snr_mean_db: number | null;
  rf_outage_pct: number | null;
  fso_outage_pct: number | null;
  hybrid_outage_pct: number | null;
}

export interface Era5ComparativeAssumptions extends Era5LinkAnalysisAssumptions {
  correlation_note: string;
  partial_season_note: string;
}

export interface Era5ComparativeAnalysisResponse {
  weather_provenance: ProvenanceLabel;
  attenuation_provenance: ProvenanceLabel;
  ber_provenance: ProvenanceLabel;
  source_name: string;
  station_name: string;
  grid_latitude_deg: number;
  grid_longitude_deg: number;
  start_date: string;
  end_date: string;
  frequency_ghz: number;
  elevation_deg: number;
  rf_clear_sky_snr_db: number;
  fso_clear_sky_snr_db: number;
  outage_threshold_db: number;
  available_coverage: Era5AvailableCoverage;
  loaded_months: string[];
  record_count: number;
  rf_missing_input_hours: number;
  fso_missing_input_hours: number;
  unavailable_seasons: string[];
  assumptions: Era5ComparativeAssumptions;
  monthly_summaries: Era5LinkMonthlySummary[];
  seasonal_summaries: Era5SeasonalSummary[];
  weather_correlations: Era5WeatherCorrelation[];
  weather_regimes: Era5WeatherRegimeSummary[];
}
