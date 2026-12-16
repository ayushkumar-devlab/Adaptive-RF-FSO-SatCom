import type { Era5ComparativeAnalysisResponse } from "../types/weather";

export const MIN_CORRELATION_OBSERVATION_PAIRS = 24;

export type ResearchObservation = {
  id: string;
  category: "Link Comparison" | "Seasonal Coverage" | "Weather Correlation" | "Regime Behavior" | "Data Quality";
  text: string;
};

function fmtNum(val: number | null | undefined, digits = 2): string {
  if (val === null || val === undefined || !Number.isFinite(val)) return "";
  return val.toFixed(digits);
}

export function csvCell(val: string | number | boolean | null | undefined): string {
  if (val === null || val === undefined) return "";
  if (typeof val === "number" && !Number.isFinite(val)) return "";
  const s = String(val);
  if (s.includes(",") || s.includes('"') || s.includes("\n") || s.includes("\r")) {
    return `"${s.replace(/"/g, '""')}"`;
  }
  return s;
}

function buildProvenanceHeader(data: Era5ComparativeAnalysisResponse, tableName: string): string[] {
  return [
    `# TARVYOM V2 Research Insights Export - ${tableName}`,
    `# Weather Provenance: ${data.weather_provenance} (${data.source_name})`,
    `# Attenuation & BER Provenance: ${data.attenuation_provenance} / ${data.ber_provenance} (Theoretical uncoded coherent BPSK/AWGN; not measured hardware performance)`,
    `# Station: ${data.station_name} (${data.grid_latitude_deg}N, ${data.grid_longitude_deg}E) | Range: ${data.start_date} to ${data.end_date} | Freq: ${data.frequency_ghz} GHz | Elev: ${data.elevation_deg} deg | Outage Threshold: ${data.outage_threshold_db} dB`,
  ];
}

export function buildMonthlyCsv(data: Era5ComparativeAnalysisResponse): string {
  const header = [
    "month",
    "record_count_hours",
    "rf_valid_hours",
    "rf_missing_hours",
    "fso_valid_hours",
    "fso_missing_hours",
    "hybrid_valid_hours",
    "hybrid_missing_hours",
    "rf_mean_attenuation_dB",
    "rf_max_attenuation_dB",
    "fso_mean_cloud_attenuation_dB",
    "fso_max_cloud_attenuation_dB",
    "rf_mean_effective_snr_dB",
    "fso_mean_effective_snr_dB",
    "hybrid_mean_effective_snr_dB",
    "rf_arithmetic_mean_log10_ber",
    "fso_arithmetic_mean_log10_ber",
    "hybrid_arithmetic_mean_log10_ber",
    "rf_outage_hours",
    "fso_outage_hours",
    "hybrid_outage_hours",
    "rf_outage_pct",
    "fso_outage_pct",
    "hybrid_outage_pct",
    "rf_selected_hours",
    "fso_selected_hours",
    "none_selected_hours",
    "hybrid_switches",
  ];
  const rows = data.monthly_summaries.map((m) =>
    [
      m.month,
      m.record_count,
      m.rf_valid_hours,
      m.rf_missing_hours,
      m.fso_valid_hours,
      m.fso_missing_hours,
      m.hybrid_valid_hours,
      m.hybrid_missing_hours,
      m.rf_attenuation_mean_db,
      m.rf_attenuation_max_db,
      m.fso_cloud_attenuation_mean_db,
      m.fso_cloud_attenuation_max_db,
      m.rf_effective_snr_mean_db,
      m.fso_effective_snr_mean_db,
      m.hybrid_effective_snr_mean_db,
      m.rf_arithmetic_mean_log10_ber,
      m.fso_arithmetic_mean_log10_ber,
      m.hybrid_arithmetic_mean_log10_ber,
      m.rf_outage_hours,
      m.fso_outage_hours,
      m.hybrid_outage_hours,
      m.rf_outage_pct,
      m.fso_outage_pct,
      m.hybrid_outage_pct,
      m.rf_selected_hours,
      m.fso_selected_hours,
      m.none_selected_hours,
      m.hybrid_switches,
    ]
      .map(csvCell)
      .join(","),
  );
  return [...buildProvenanceHeader(data, "Monthly Summaries"), header.join(","), ...rows].join("\n");
}

function parseUnavailableSeasonLabel(label: string): { season: string; monthsDef: string } {
  const match = /^(.*?)\s+\(([^)]+)\)$/.exec(label.trim());
  if (match) {
    return { season: match[1], monthsDef: match[2] };
  }
  return { season: label.trim(), monthsDef: "" };
}

export function buildSeasonalCsv(data: Era5ComparativeAnalysisResponse): string {
  const header = [
    "season",
    "season_months_definition",
    "availability_status",
    "is_partial",
    "coverage_label",
    "included_months",
    "missing_months",
    "record_count_hours",
    "rf_valid_hours",
    "rf_missing_hours",
    "fso_valid_hours",
    "fso_missing_hours",
    "hybrid_valid_hours",
    "hybrid_missing_hours",
    "rf_mean_attenuation_dB",
    "fso_mean_cloud_attenuation_dB",
    "rf_mean_effective_snr_dB",
    "fso_mean_effective_snr_dB",
    "hybrid_mean_effective_snr_dB",
    "rf_arithmetic_mean_log10_ber",
    "fso_arithmetic_mean_log10_ber",
    "hybrid_arithmetic_mean_log10_ber",
    "rf_outage_pct",
    "fso_outage_pct",
    "hybrid_outage_pct",
    "hybrid_switches",
  ];
  const availableRows = data.seasonal_summaries.map((s) =>
    [
      s.season,
      s.season_months_definition,
      s.is_partial ? "partial" : "complete",
      s.is_partial,
      s.coverage_label,
      s.included_months.join(";"),
      s.missing_months.join(";"),
      s.record_count,
      s.rf_valid_hours,
      s.rf_missing_hours,
      s.fso_valid_hours,
      s.fso_missing_hours,
      s.hybrid_valid_hours,
      s.hybrid_missing_hours,
      s.rf_attenuation_mean_db,
      s.fso_cloud_attenuation_mean_db,
      s.rf_effective_snr_mean_db,
      s.fso_effective_snr_mean_db,
      s.hybrid_effective_snr_mean_db,
      s.rf_arithmetic_mean_log10_ber,
      s.fso_arithmetic_mean_log10_ber,
      s.hybrid_arithmetic_mean_log10_ber,
      s.rf_outage_pct,
      s.fso_outage_pct,
      s.hybrid_outage_pct,
      s.hybrid_switches,
    ]
      .map(csvCell)
      .join(","),
  );
  const unavailableRows = data.unavailable_seasons.map((label) => {
    const { season, monthsDef } = parseUnavailableSeasonLabel(label);
    return [
      season,
      monthsDef,
      "unavailable",
      "",
      "Unavailable (0 validated months)",
      "",
      "",
      "",
      "",
      "",
      "",
      "",
      "",
      "",
      "",
      "",
      "",
      "",
      "",
      "",
      "",
      "",
      "",
      "",
      "",
      "",
    ]
      .map(csvCell)
      .join(",");
  });
  return [...buildProvenanceHeader(data, "Seasonal Summaries"), header.join(","), ...availableRows, ...unavailableRows].join("\n");
}

export function buildCorrelationsCsv(data: Era5ComparativeAnalysisResponse): string {
  const header = [
    "weather_variable",
    "weather_label",
    "link_metric",
    "link_metric_label",
    "valid_pairs",
    "excluded_pairs",
    "pearson_r",
  ];
  const rows = data.weather_correlations.map((c) =>
    [
      c.weather_variable,
      c.weather_label,
      c.link_metric,
      c.link_metric_label,
      c.valid_pairs,
      c.excluded_pairs,
      c.pearson_r,
    ]
      .map(csvCell)
      .join(","),
  );
  return [...buildProvenanceHeader(data, "Weather Correlations (Non-Causal)"), header.join(","), ...rows].join("\n");
}

export function buildRegimesCsv(data: Era5ComparativeAnalysisResponse): string {
  const header = [
    "regime_group",
    "regime_label_exploratory",
    "total_regime_hours",
    "rf_valid_hours",
    "fso_valid_hours",
    "hybrid_valid_hours",
    "rf_mean_effective_snr_dB",
    "fso_mean_effective_snr_dB",
    "hybrid_mean_effective_snr_dB",
    "rf_outage_pct",
    "fso_outage_pct",
    "hybrid_outage_pct",
  ];
  const rows = data.weather_regimes.map((r) =>
    [
      r.regime_group,
      r.regime_label,
      r.hour_count,
      r.rf_valid_hours,
      r.fso_valid_hours,
      r.hybrid_valid_hours,
      r.rf_effective_snr_mean_db,
      r.fso_effective_snr_mean_db,
      r.hybrid_effective_snr_mean_db,
      r.rf_outage_pct,
      r.fso_outage_pct,
      r.hybrid_outage_pct,
    ]
      .map(csvCell)
      .join(","),
  );
  return [...buildProvenanceHeader(data, "Exploratory Weather Regimes"), header.join(","), ...rows].join("\n");
}

export function generateResearchObservations(
  data: Era5ComparativeAnalysisResponse,
): ResearchObservation[] {
  const out: ResearchObservation[] = [];

  // 1. Lowest modelled outage % over the evaluated monthly summaries (valid-hour weighted)
  const rfValidSum = data.monthly_summaries.reduce((a, m) => a + m.rf_valid_hours, 0);
  const fsoValidSum = data.monthly_summaries.reduce((a, m) => a + m.fso_valid_hours, 0);
  const hybValidSum = data.monthly_summaries.reduce((a, m) => a + m.hybrid_valid_hours, 0);
  const rfOutSum = data.monthly_summaries.reduce((a, m) => a + m.rf_outage_hours, 0);
  const fsoOutSum = data.monthly_summaries.reduce((a, m) => a + m.fso_outage_hours, 0);
  const hybOutSum = data.monthly_summaries.reduce((a, m) => a + m.hybrid_outage_hours, 0);

  const linkRates: { name: string; pct: number; valid: number }[] = [];
  if (rfValidSum > 0) linkRates.push({ name: "RF", pct: (rfOutSum / rfValidSum) * 100, valid: rfValidSum });
  if (fsoValidSum > 0) linkRates.push({ name: "FSO", pct: (fsoOutSum / fsoValidSum) * 100, valid: fsoValidSum });
  if (hybValidSum > 0) linkRates.push({ name: "Hybrid", pct: (hybOutSum / hybValidSum) * 100, valid: hybValidSum });

  if (linkRates.length > 0) {
    linkRates.sort((a, b) => a.pct - b.pct);
    const best = linkRates[0];
    const summaryParts = linkRates.map((l) => `${l.name} ${fmtNum(l.pct, 2)}% (${l.valid}h valid)`).join(", ");
    const unequalPop = new Set(linkRates.map((l) => l.valid)).size > 1;
    const fairnessNote = unequalPop
      ? " Evaluated-hour populations differ across links due to missing weather inputs; comparisons are not over identical hour sets."
      : " Evaluated over each link's respective valid hours.";
    out.push({
      id: "lowest-outage",
      category: "Link Comparison",
      text: `Across ${data.start_date} to ${data.end_date}, ${best.name} has the lowest modelled outage rate below ${data.outage_threshold_db} dB (${summaryParts}).${fairnessNote}`,
    });
  }

  // 2. Partial and unavailable seasonal coverage warning
  const partialSeasons = data.seasonal_summaries.filter((s) => s.is_partial);
  if (partialSeasons.length > 0 || data.unavailable_seasons.length > 0) {
    const partialDesc = partialSeasons.map((s) => `${s.season}: ${s.coverage_label}`).join("; ");
    const unavailDesc =
      data.unavailable_seasons.length > 0
        ? ` Unavailable seasons with no validated data: ${data.unavailable_seasons.join(", ")}.`
        : "";
    out.push({
      id: "seasonal-coverage",
      category: "Seasonal Coverage",
      text: `Seasonal coverage is incomplete${partialDesc ? ` (${partialDesc})` : ""}.${unavailDesc} Partial seasons must not be compared as equal temporal coverage or complete climatology.`,
    });
  }

  // 3. Strongest absolute Pearson correlation (enforcing minimum sample threshold)
  const validCorrs = data.weather_correlations.filter(
    (c) =>
      c.pearson_r !== null &&
      Number.isFinite(c.pearson_r) &&
      c.valid_pairs >= MIN_CORRELATION_OBSERVATION_PAIRS,
  );
  if (validCorrs.length > 0) {
    const strongest = [...validCorrs].sort(
      (a, b) => Math.abs(b.pearson_r as number) - Math.abs(a.pearson_r as number),
    )[0];
    out.push({
      id: "strongest-corr",
      category: "Weather Correlation",
      text: `Exploratory linear association (non-causal, >= ${MIN_CORRELATION_OBSERVATION_PAIRS} valid pairs): ${strongest.weather_label} vs. ${strongest.link_metric_label} (r = ${fmtNum(strongest.pearson_r, 3)}, n = ${strongest.valid_pairs} valid pairs); correlation does not establish causation.`,
    });
  } else if (data.weather_correlations.length > 0) {
    out.push({
      id: "strongest-corr",
      category: "Weather Correlation",
      text: `No weather-link correlation met the minimum ${MIN_CORRELATION_OBSERVATION_PAIRS}-pair threshold for automated summary; all pairs remain visible in the correlation table.`,
    });
  }

  // 4. Highest valid-hour outage % exploratory regime using link-specific valid hours
  const regimeCandidates: { label: string; link: string; pct: number; validHours: number; totalHours: number }[] = [];
  for (const r of data.weather_regimes) {
    if (r.rf_outage_pct !== null && r.rf_valid_hours > 0) {
      regimeCandidates.push({
        label: r.regime_label,
        link: "RF",
        pct: r.rf_outage_pct,
        validHours: r.rf_valid_hours,
        totalHours: r.hour_count,
      });
    }
    if (r.fso_outage_pct !== null && r.fso_valid_hours > 0) {
      regimeCandidates.push({
        label: r.regime_label,
        link: "FSO",
        pct: r.fso_outage_pct,
        validHours: r.fso_valid_hours,
        totalHours: r.hour_count,
      });
    }
    if (r.hybrid_outage_pct !== null && r.hybrid_valid_hours > 0) {
      regimeCandidates.push({
        label: r.regime_label,
        link: "Hybrid",
        pct: r.hybrid_outage_pct,
        validHours: r.hybrid_valid_hours,
        totalHours: r.hour_count,
      });
    }
  }
  if (regimeCandidates.length > 0) {
    regimeCandidates.sort((a, b) => b.pct - a.pct);
    const top = regimeCandidates[0];
    out.push({
      id: "highest-regime-outage",
      category: "Regime Behavior",
      text: `Highest modelled outage percentage among exploratory weather bins occurs in "${top.label}" for ${top.link} (${fmtNum(top.pct, 1)}% across ${top.validHours} valid ${top.link} hours out of ${top.totalHours} total bin hours).`,
    });
  }

  // 5. Missing-input / sample-size note
  out.push({
    id: "data-quality",
    category: "Data Quality",
    text: `Evaluated ${data.record_count.toLocaleString()} ERA5 reanalysis hours (${data.rf_missing_input_hours}h missing RF inputs, ${data.fso_missing_input_hours}h missing FSO LWP inputs). Results are modelled estimates, not measured hardware link performance.`,
  });

  return out;
}
