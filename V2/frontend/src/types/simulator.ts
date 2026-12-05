export type SimulationMode = "RF_ONLY" | "FSO_ONLY" | "HYBRID";
export type LinkChoice = "RF" | "FSO" | "NONE";
export type ActiveLink = "RF" | "FSO";

export interface SimulatorRequest {
  mode: SimulationMode;
  rf_snr_db: number;
  rf_attenuation_db: number;
  rf_available: boolean;
  fso_snr_db: number;
  fso_atmospheric_loss_db: number;
  fso_cloud_attenuation_db: number;
  fso_available: boolean;
  switching_threshold_db: number;
  hysteresis_margin_db: number;
  min_hold_time_s: number;
  current_link: ActiveLink | null;
  hold_elapsed_s: number;
}

export interface LinkMetrics {
  available: boolean;
  nominal_snr_db: number;
  total_loss_db: number;
  effective_snr_db: number;
  eb_n0_db: number;
  theoretical_ber: number;
  theoretical_log10_ber: number;
  ber_underflowed: boolean;
}

export interface SweepPoint {
  cloud_attenuation_db: number;
  rf_effective_snr_db: number;
  fso_effective_snr_db: number;
  rf_log10_ber: number;
  fso_log10_ber: number;
  selected_link: LinkChoice;
}

export interface SimulatorAssumptions {
  modulation: string;
  channel_model: string;
  snr_to_ebn0_assumption: string;
  limitations: string[];
}

export interface SimulatorResponse {
  provenance: "Simulated" | "Modelled";
  mode: SimulationMode;
  selected_link: LinkChoice;
  switched: boolean;
  decision_reason: string;
  rf: LinkMetrics;
  fso: LinkMetrics;
  selected_effective_snr_db: number | null;
  selected_theoretical_ber: number | null;
  selected_theoretical_log10_ber: number | null;
  sweep: SweepPoint[];
  assumptions: SimulatorAssumptions;
}

export const DEFAULT_SIMULATOR_REQUEST: SimulatorRequest = {
  mode: "HYBRID",
  rf_snr_db: 14.0,
  rf_attenuation_db: 2.0,
  rf_available: true,
  fso_snr_db: 26.0,
  fso_atmospheric_loss_db: 4.0,
  fso_cloud_attenuation_db: 3.0,
  fso_available: true,
  switching_threshold_db: 10.0,
  hysteresis_margin_db: 1.5,
  min_hold_time_s: 5.0,
  current_link: "RF",
  hold_elapsed_s: 5.0,
};
