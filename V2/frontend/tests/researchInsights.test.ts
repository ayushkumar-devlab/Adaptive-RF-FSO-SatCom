import assert from "node:assert/strict";
import test from "node:test";
import type { Era5ComparativeAnalysisResponse } from "../src/types/weather.ts";
import {
  buildCorrelationsCsv,
  buildMonthlyCsv,
  buildRegimesCsv,
  buildSeasonalCsv,
  csvCell,
  generateResearchObservations,
} from "../src/utils/researchInsights.ts";

function makeFixture(): Era5ComparativeAnalysisResponse {
  return {
    weather_provenance: "Reanalysis",
    attenuation_provenance: "Modelled",
    ber_provenance: "Modelled",
    source_name: "ECMWF ERA5 Single Levels (reanalysis-era5-single-levels)",
    station_name: "Bengaluru",
    grid_latitude_deg: 13.0,
    grid_longitude_deg: 77.5,
    start_date: "2024-01-01",
    end_date: "2024-07-31",
    frequency_ghz: 20,
    elevation_deg: 45,
    rf_clear_sky_snr_db: 18,
    fso_clear_sky_snr_db: 26,
    outage_threshold_db: 10,
    available_coverage: {
      start_month: "2024-01",
      end_month: "2024-07",
      first_timestamp_utc: "2024-01-01T00:00:00Z",
      last_timestamp_utc: "2024-07-31T23:00:00Z",
      validated_months: 7,
      available_hourly_records: 5112,
    },
    loaded_months: ["2024-01", "2024-06"],
    record_count: 1464,
    rf_missing_input_hours: 0,
    fso_missing_input_hours: 2,
    unavailable_seasons: ["Post-monsoon 2024 (October–December)"],
    assumptions: {
      ber_model: "Coherent BPSK",
      channel_model: "AWGN",
      ber_label: "Theoretical coherent BPSK/AWGN BER",
      precipitation_proxy_note: "Proxy",
      p618_statistical_status: "Unavailable",
      excluded_effects: ["Turbulence"],
      correlation_note: "Correlation does not establish causation.",
      partial_season_note: "Partial seasons are incomplete.",
    },
    monthly_summaries: [
      {
        month: "2024-01",
        record_count: 744,
        rf_valid_hours: 744,
        rf_missing_hours: 0,
        fso_valid_hours: 744,
        fso_missing_hours: 0,
        hybrid_valid_hours: 744,
        hybrid_missing_hours: 0,
        rf_attenuation_mean_db: 0.4,
        rf_attenuation_max_db: 1.2,
        fso_cloud_attenuation_mean_db: 1.5,
        fso_cloud_attenuation_max_db: 8.0,
        rf_effective_snr_mean_db: 17.6,
        fso_effective_snr_mean_db: 24.5,
        hybrid_effective_snr_mean_db: 24.5,
        rf_arithmetic_mean_log10_ber: -12.1,
        fso_arithmetic_mean_log10_ber: -15.2,
        hybrid_arithmetic_mean_log10_ber: -15.2,
        rf_outage_hours: 2,
        fso_outage_hours: 10,
        hybrid_outage_hours: 1,
        rf_outage_pct: 0.27,
        fso_outage_pct: 1.34,
        hybrid_outage_pct: 0.13,
        rf_selected_hours: 20,
        fso_selected_hours: 724,
        none_selected_hours: 0,
        hybrid_switches: 4,
      },
      {
        month: "2024-06",
        record_count: 720,
        rf_valid_hours: 720,
        rf_missing_hours: 0,
        fso_valid_hours: 718,
        fso_missing_hours: 2,
        hybrid_valid_hours: 720,
        hybrid_missing_hours: 0,
        rf_attenuation_mean_db: null,
        rf_attenuation_max_db: null,
        fso_cloud_attenuation_mean_db: 12.0,
        fso_cloud_attenuation_max_db: 30.0,
        rf_effective_snr_mean_db: 16.5,
        fso_effective_snr_mean_db: 14.0,
        hybrid_effective_snr_mean_db: 17.1,
        rf_arithmetic_mean_log10_ber: -10.5,
        fso_arithmetic_mean_log10_ber: -3.2,
        hybrid_arithmetic_mean_log10_ber: -10.8,
        rf_outage_hours: 5,
        fso_outage_hours: 120,
        hybrid_outage_hours: 2,
        rf_outage_pct: 0.69,
        fso_outage_pct: 16.71,
        hybrid_outage_pct: 0.28,
        rf_selected_hours: 300,
        fso_selected_hours: 420,
        none_selected_hours: 0,
        hybrid_switches: 12,
      },
    ],
    seasonal_summaries: [
      {
        season: "Southwest monsoon 2024",
        season_name: "Southwest monsoon",
        season_months_definition: "June–September",
        year: 2024,
        expected_months: ["2024-06", "2024-07", "2024-08", "2024-09"],
        included_months: ["2024-06"],
        missing_months: ["2024-07", "2024-08", "2024-09"],
        is_partial: true,
        coverage_label: "Partial (1/4 months: 2024-06; missing 2024-07, 2024-08, 2024-09)",
        record_count: 720,
        rf_valid_hours: 720,
        rf_missing_hours: 0,
        fso_valid_hours: 718,
        fso_missing_hours: 2,
        hybrid_valid_hours: 720,
        hybrid_missing_hours: 0,
        rf_attenuation_mean_db: 1.5,
        rf_attenuation_max_db: 4.0,
        fso_cloud_attenuation_mean_db: 12.0,
        fso_cloud_attenuation_max_db: 30.0,
        rf_effective_snr_mean_db: 16.5,
        fso_effective_snr_mean_db: 14.0,
        hybrid_effective_snr_mean_db: 17.1,
        rf_arithmetic_mean_log10_ber: -10.5,
        fso_arithmetic_mean_log10_ber: -3.2,
        hybrid_arithmetic_mean_log10_ber: -10.8,
        rf_outage_hours: 5,
        fso_outage_hours: 120,
        hybrid_outage_hours: 2,
        rf_outage_pct: 0.69,
        fso_outage_pct: 16.71,
        hybrid_outage_pct: 0.28,
        rf_selected_hours: 300,
        fso_selected_hours: 420,
        none_selected_hours: 0,
        hybrid_switches: 12,
      },
    ],
    weather_correlations: [
      {
        weather_variable: "era5_total_column_cloud_liquid_water_kg_m2",
        weather_label: "Cloud Liquid Water (kg/m²)",
        link_metric: "fso_atten",
        link_metric_label: "FSO Cloud Attenuation (dB)",
        valid_pairs: 1462,
        excluded_pairs: 2,
        pearson_r: 0.985,
      },
      {
        weather_variable: "era5_temperature_2m_degC",
        weather_label: "2m Temperature (°C)",
        link_metric: "rf_atten",
        link_metric_label: "RF Total Attenuation (dB)",
        valid_pairs: 2,
        excluded_pairs: 1462,
        pearson_r: null,
      },
    ],
    weather_regimes: [
      {
        regime_group: "Cloud Liquid Water",
        regime_label: "Thick LWP (>0.05 kg/m²)",
        hour_count: 150,
        rf_valid_hours: 150,
        fso_valid_hours: 148,
        hybrid_valid_hours: 150,
        rf_effective_snr_mean_db: 16.2,
        fso_effective_snr_mean_db: 4.5,
        hybrid_effective_snr_mean_db: 16.2,
        rf_outage_pct: 1.3,
        fso_outage_pct: 82.0,
        hybrid_outage_pct: 1.3,
      },
    ],
  };
}

test("generateResearchObservations produces deterministic, non-causal observations", () => {
  const obs = generateResearchObservations(makeFixture());
  assert.ok(
    obs.some(
      (o) =>
        o.id === "lowest-outage" &&
        o.text.includes("Hybrid") &&
        o.text.includes("Evaluated-hour populations differ"),
    ),
  );
  assert.ok(obs.some((o) => o.id === "seasonal-coverage" && o.text.includes("Partial")));
  assert.ok(
    obs.some(
      (o) =>
        o.id === "strongest-corr" &&
        o.text.includes("0.985") &&
        o.text.includes("does not establish causation"),
    ),
  );
  assert.ok(
    obs.some(
      (o) =>
        o.id === "highest-regime-outage" &&
        o.text.includes("82.0%") &&
        o.text.includes("148 valid FSO hours out of 150 total bin hours"),
    ),
  );
  assert.ok(obs.some((o) => o.id === "data-quality" && o.text.includes("2h missing FSO")));
});

test("generateResearchObservations enforces minimum correlation sample threshold", () => {
  const fx = makeFixture();
  fx.weather_correlations = [
    {
      weather_variable: "era5_temperature_2m_degC",
      weather_label: "2m Temperature (°C)",
      link_metric: "rf_atten",
      link_metric_label: "RF Total Attenuation (dB)",
      valid_pairs: 10,
      excluded_pairs: 1454,
      pearson_r: 0.99,
    },
  ];
  const obs = generateResearchObservations(fx);
  const corrObs = obs.find((o) => o.id === "strongest-corr");
  assert.ok(corrObs !== undefined && corrObs.text.includes("minimum 24-pair threshold"));
});

test("csvCell and CSV builders preserve null as empty cells and include unavailable seasons", () => {
  assert.equal(csvCell(null), "");
  assert.equal(csvCell(undefined), "");
  assert.equal(csvCell(Number.NaN), "");
  assert.equal(csvCell("a,b"), '"a,b"');
  assert.equal(csvCell("line1\r\nline2"), '"line1\r\nline2"');

  const data = makeFixture();
  const monthly = buildMonthlyCsv(data);
  assert.ok(monthly.includes("# Weather Provenance: Reanalysis"));
  assert.ok(monthly.includes("rf_mean_attenuation_dB"));
  const junRow = monthly.split("\n").find((l) => l.startsWith("2024-06,"));
  assert.ok(junRow !== undefined && junRow.includes(",720,0,,"));

  const seasonal = buildSeasonalCsv(data);
  assert.ok(seasonal.includes("Southwest monsoon 2024"));
  const unavailRow = seasonal.split("\n").find((l) => l.startsWith("Post-monsoon 2024,"));
  assert.ok(
    unavailRow !== undefined &&
      unavailRow.includes("October–December,unavailable,,Unavailable (0 validated months)"),
  );
  // Unavailable season performance metrics must be blank, never 0
  assert.ok(unavailRow !== undefined && unavailRow.endsWith(",,,,,,,,,,,,,,,,"));

  const corr = buildCorrelationsCsv(data);
  assert.ok(corr.includes("Weather Correlations (Non-Causal)"));
  assert.ok(corr.includes(",2,1462,"));

  const regimes = buildRegimesCsv(data);
  assert.ok(regimes.includes("rf_valid_hours,fso_valid_hours,hybrid_valid_hours"));
  assert.ok(regimes.includes(",150,150,148,150,"));
});
