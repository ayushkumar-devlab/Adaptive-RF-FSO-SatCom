import { useEffect, useState } from "react";
import { AlertTriangle, BarChart3, Database, Download, Info, Lightbulb, Loader2 } from "lucide-react";
import type { Era5ComparativeAnalysisResponse } from "../types/weather";
import {
  buildCorrelationsCsv,
  buildMonthlyCsv,
  buildRegimesCsv,
  buildSeasonalCsv,
  generateResearchObservations,
} from "../utils/researchInsights";

function downloadCsv(filename: string, content: string): void {
  const blob = new Blob([content], { type: "text/csv;charset=utf-8;" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.style.display = "none";
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function GroupedBarSvg({
  title,
  subtitle,
  unit,
  categories,
}: {
  title: string;
  subtitle: string;
  unit: string;
  categories: { label: string; rf: number | null; fso: number | null; hybrid: number | null; tag?: string }[];
}) {
  const vals = categories
    .flatMap((c) => [c.rf, c.fso, c.hybrid])
    .filter((v): v is number => v !== null && Number.isFinite(v));

  if (categories.length === 0 || vals.length === 0) {
    return (
      <div className="rounded-xl border border-slate-800 bg-[#0B1120]/80 p-5 text-sm text-slate-400">
        No valid values for {title}.
      </div>
    );
  }

  const width = 680;
  const height = 225;
  const padL = 50;
  const padR = 16;
  const padT = 20;
  const padB = 34;
  const plotW = width - padL - padR;
  const plotH = height - padT - padB;

  const yMin = Math.min(0, Math.floor(Math.min(...vals)));
  const yMax = Math.max(0, Math.ceil(Math.max(...vals) * 1.12));
  const span = Math.max(1e-6, yMax - yMin);
  const yPos = (v: number) => padT + ((yMax - v) / span) * plotH;
  const yZero = yPos(0);

  const groupW = plotW / categories.length;
  const barW = Math.max(5, Math.min(18, (groupW * 0.72) / 3));

  return (
    <div className="rounded-xl border border-slate-800 bg-[#0B1120]/80 p-5">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h3 className="text-sm font-semibold text-white">{title}</h3>
          <p className="text-xs text-slate-400">{subtitle} ({unit})</p>
        </div>
        <div className="flex items-center gap-3 text-xs text-slate-300">
          <span className="inline-flex items-center gap-1"><span className="h-2.5 w-2.5 rounded-sm bg-blue-400" /> RF</span>
          <span className="inline-flex items-center gap-1"><span className="h-2.5 w-2.5 rounded-sm bg-cyan-400" /> FSO</span>
          <span className="inline-flex items-center gap-1"><span className="h-2.5 w-2.5 rounded-sm bg-emerald-400" /> Hybrid</span>
        </div>
      </div>

      <svg viewBox={`0 0 ${width} ${height}`} className="mt-3 h-auto w-full" role="img" aria-label={title}>
        {[0, 0.25, 0.5, 0.75, 1].map((frac) => {
          const y = padT + frac * plotH;
          const val = yMax - frac * span;
          return (
            <g key={frac}>
              <line x1={padL} y1={y} x2={width - padR} y2={y} stroke="#1E293B" strokeWidth="1" />
              <text x={padL - 8} y={y + 3} textAnchor="end" fill="#64748B" fontSize="10" fontFamily="monospace">
                {val.toFixed(0)}
              </text>
            </g>
          );
        })}

        {categories.map((c, idx) => {
          const cx = padL + (idx + 0.5) * groupW;
          const items = [
            { val: c.rf, color: "#60A5FA", dx: -barW * 1.15 },
            { val: c.fso, color: "#22D3EE", dx: 0 },
            { val: c.hybrid, color: "#34D399", dx: barW * 1.15 },
          ];
          return (
            <g key={c.label}>
              {items.map((it, j) => {
                if (it.val === null) return null;
                const yv = yPos(it.val);
                return (
                  <rect
                    key={j}
                    x={cx + it.dx - barW / 2}
                    y={Math.min(yv, yZero)}
                    width={barW}
                    height={Math.max(1.5, Math.abs(yZero - yv))}
                    rx={2}
                    fill={it.color}
                    fillOpacity={0.85}
                  />
                );
              })}
              <text
                x={cx}
                y={height - 10}
                textAnchor="middle"
                fill="#94A3B8"
                fontSize="10"
                fontFamily="monospace"
              >
                {c.tag ? `${c.label} (${c.tag})` : c.label}
              </text>
            </g>
          );
        })}
      </svg>
    </div>
  );
}

export function ComparativeAnalysisPage({ apiBaseUrl }: { apiBaseUrl: string }) {
  const [frequencyGhz, setFrequencyGhz] = useState(20);
  const [elevationDeg, setElevationDeg] = useState(45);
  const [rfClearSkySnrDb, setRfClearSkySnrDb] = useState(18);
  const [fsoClearSkySnrDb, setFsoClearSkySnrDb] = useState(26);
  const [outageThresholdDb, setOutageThresholdDb] = useState(10);

  const [data, setData] = useState<Era5ComparativeAnalysisResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const runComparison = async () => {
    setLoading(true);
    setError(null);
    try {
      const params = new URLSearchParams({
        frequency_ghz: String(frequencyGhz),
        elevation_deg: String(elevationDeg),
        rf_clear_sky_snr_db: String(rfClearSkySnrDb),
        fso_clear_sky_snr_db: String(fsoClearSkySnrDb),
        outage_threshold_db: String(outageThresholdDb),
      });
      const res = await fetch(`${apiBaseUrl}/api/v2/weather/era5/comparative-analysis?${params.toString()}`);
      if (!res.ok) {
        const errBody = (await res.json().catch(() => ({}))) as { detail?: string };
        throw new Error(errBody.detail || `Request failed with HTTP ${res.status}`);
      }
      const json = (await res.json()) as Era5ComparativeAnalysisResponse;
      setData(json);
    } catch (err) {
      setData(null);
      setError(err instanceof Error ? err.message : "Unable to load comparative analysis.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void runComparison();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [apiBaseUrl]);

  const cov = data?.available_coverage;
  const coverageText =
    cov && cov.validated_months > 0 && cov.start_month && cov.end_month
      ? `${cov.start_month} to ${cov.end_month} (${cov.validated_months} validated months · ${cov.first_timestamp_utc ?? ""} → ${cov.last_timestamp_utc ?? ""})`
      : "Validated coverage reported dynamically by API";

  return (
    <main className="mx-auto max-w-6xl space-y-6 px-6 py-8">
      {/* Header & Provenance */}
      <div className="rounded-xl border border-slate-800 bg-[#0B1120]/80 p-6">
        <div className="inline-flex items-center gap-2 rounded-full border border-cyan-500/30 bg-cyan-500/10 px-3 py-1 text-xs font-medium text-cyan-300">
          <Database className="h-3.5 w-3.5" />
          ERA5 Reanalysis · {data ? `${data.station_name} ${data.grid_latitude_deg}°N, ${data.grid_longitude_deg}°E` : "Bengaluru Grid"} · {coverageText}
        </div>
        <h1 className="mt-3 text-2xl font-semibold text-white">
          Monthly &amp; Seasonal RF–FSO Comparative Analysis
        </h1>
        <p className="mt-1 text-sm text-slate-400">
          Compares modelled RF, 1550 nm FSO, and Hybrid link performance across validated months,
          Indian meteorological seasons (Winter, Pre-monsoon, Southwest monsoon, Post-monsoon), and
          ERA5 weather regimes.
        </p>

        <div className="mt-4 flex items-start gap-2.5 rounded-lg border border-slate-800 bg-[#060911] px-4 py-3 text-xs text-slate-300">
          <Info className="mt-0.5 h-4 w-4 shrink-0 text-cyan-300" />
          <span>
            <strong>Provenance &amp; Scope:</strong> ERA5 inputs are <strong>Reanalysis</strong>;
            attenuation and SNR are <strong>Modelled</strong>; BER is theoretical uncoded coherent
            BPSK/AWGN; correlation does not establish causation. Partial seasons are explicitly
            labelled and must not be treated as complete climatology.
          </span>
        </div>
      </div>

      {/* Controls */}
      <div className="rounded-xl border border-slate-800 bg-[#0B1120]/80 p-5">
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-6">
          <label className="block text-xs text-slate-400">
            RF Frequency (GHz)
            <input
              type="number"
              min={1}
              max={50}
              step={0.5}
              value={frequencyGhz}
              onChange={(e) => setFrequencyGhz(Number(e.target.value))}
              className="mt-1.5 w-full rounded-lg border border-slate-700 bg-[#060911] px-3 py-2 text-sm text-slate-100"
            />
          </label>
          <label className="block text-xs text-slate-400">
            Elevation (°)
            <input
              type="number"
              min={5}
              max={90}
              step={1}
              value={elevationDeg}
              onChange={(e) => setElevationDeg(Number(e.target.value))}
              className="mt-1.5 w-full rounded-lg border border-slate-700 bg-[#060911] px-3 py-2 text-sm text-slate-100"
            />
          </label>
          <label className="block text-xs text-slate-400">
            RF Clear-Sky SNR (dB)
            <input
              type="number"
              min={-10}
              max={45}
              step={0.5}
              value={rfClearSkySnrDb}
              onChange={(e) => setRfClearSkySnrDb(Number(e.target.value))}
              className="mt-1.5 w-full rounded-lg border border-slate-700 bg-[#060911] px-3 py-2 text-sm text-slate-100"
            />
          </label>
          <label className="block text-xs text-slate-400">
            FSO Clear-Sky SNR (dB)
            <input
              type="number"
              min={-10}
              max={60}
              step={0.5}
              value={fsoClearSkySnrDb}
              onChange={(e) => setFsoClearSkySnrDb(Number(e.target.value))}
              className="mt-1.5 w-full rounded-lg border border-slate-700 bg-[#060911] px-3 py-2 text-sm text-slate-100"
            />
          </label>
          <label className="block text-xs text-slate-400">
            Outage Threshold (dB)
            <input
              type="number"
              min={-5}
              max={35}
              step={0.5}
              value={outageThresholdDb}
              onChange={(e) => setOutageThresholdDb(Number(e.target.value))}
              className="mt-1.5 w-full rounded-lg border border-slate-700 bg-[#060911] px-3 py-2 text-sm text-slate-100"
            />
          </label>
          <div className="flex items-end">
            <button
              type="button"
              onClick={() => void runComparison()}
              disabled={loading}
              className="flex w-full items-center justify-center gap-2 rounded-lg bg-cyan-500 px-4 py-2 text-sm font-medium text-slate-950 transition hover:bg-cyan-400 disabled:opacity-50"
            >
              {loading ? <Loader2 className="h-4 w-4 animate-spin" /> : <BarChart3 className="h-4 w-4" />}
              Update Analysis
            </button>
          </div>
        </div>
      </div>

      {loading && (
        <div className="flex items-center gap-3 rounded-xl border border-slate-800 bg-[#0B1120]/80 p-6 text-sm text-slate-300">
          <Loader2 className="h-5 w-5 animate-spin text-cyan-300" />
          Computing monthly, seasonal, and weather-conditioned comparisons...
        </div>
      )}

      {error && !loading && (
        <div className="flex items-start gap-3 rounded-xl border border-amber-500/40 bg-amber-500/10 p-5 text-sm text-amber-200">
          <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-amber-400" />
          <div>
            <div className="font-medium">Comparative Analysis Unavailable</div>
            <p className="mt-1 text-xs text-amber-200/90">{error}</p>
          </div>
        </div>
      )}

      {data && !loading && (
        <>
          {/* 1. Research Overview & CSV Export */}
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <div className="rounded-xl border border-slate-800 bg-[#0B1120]/80 p-4">
              <div className="text-xs text-slate-400">Selected &amp; Validated Range</div>
              <div className="mt-1 text-sm font-semibold text-white">
                {data.start_date} → {data.end_date}
              </div>
              <div className="mt-0.5 text-xs text-slate-400">
                {data.loaded_months.length} months ({data.record_count.toLocaleString()} hours)
              </div>
            </div>
            <div className="rounded-xl border border-slate-800 bg-[#0B1120]/80 p-4">
              <div className="text-xs text-slate-400">Data Provenance</div>
              <div className="mt-1 text-sm font-semibold text-cyan-300">
                {data.weather_provenance} / {data.attenuation_provenance}
              </div>
              <div className="mt-0.5 text-xs text-slate-400">
                BER: {data.ber_provenance} (BPSK/AWGN)
              </div>
            </div>
            <div className="rounded-xl border border-slate-800 bg-[#0B1120]/80 p-4">
              <div className="text-xs text-slate-400">Link Configuration</div>
              <div className="mt-1 text-sm font-semibold text-white">
                {data.frequency_ghz} GHz · {data.elevation_deg}° Elev
              </div>
              <div className="mt-0.5 text-xs text-slate-400">
                Baseline RF {data.rf_clear_sky_snr_db} dB · FSO {data.fso_clear_sky_snr_db} dB
              </div>
            </div>
            <div className="rounded-xl border border-slate-800 bg-[#0B1120]/80 p-4">
              <div className="text-xs text-slate-400">Export Research Tables (CSV)</div>
              <div className="mt-2 flex flex-wrap gap-1.5">
                <button
                  type="button"
                  onClick={() => downloadCsv(`tarvyom_monthly_${data.start_date}_${data.end_date}.csv`, buildMonthlyCsv(data))}
                  className="inline-flex items-center gap-1 rounded border border-slate-700 bg-[#060911] px-2 py-1 text-[11px] text-slate-200 hover:border-cyan-500/50"
                >
                  <Download className="h-3 w-3" /> Monthly
                </button>
                <button
                  type="button"
                  onClick={() => downloadCsv(`tarvyom_seasonal_${data.start_date}_${data.end_date}.csv`, buildSeasonalCsv(data))}
                  className="inline-flex items-center gap-1 rounded border border-slate-700 bg-[#060911] px-2 py-1 text-[11px] text-slate-200 hover:border-cyan-500/50"
                >
                  <Download className="h-3 w-3" /> Seasonal
                </button>
                <button
                  type="button"
                  onClick={() => downloadCsv(`tarvyom_correlations_${data.start_date}_${data.end_date}.csv`, buildCorrelationsCsv(data))}
                  className="inline-flex items-center gap-1 rounded border border-slate-700 bg-[#060911] px-2 py-1 text-[11px] text-slate-200 hover:border-cyan-500/50"
                >
                  <Download className="h-3 w-3" /> Corr
                </button>
                <button
                  type="button"
                  onClick={() => downloadCsv(`tarvyom_regimes_${data.start_date}_${data.end_date}.csv`, buildRegimesCsv(data))}
                  className="inline-flex items-center gap-1 rounded border border-slate-700 bg-[#060911] px-2 py-1 text-[11px] text-slate-200 hover:border-cyan-500/50"
                >
                  <Download className="h-3 w-3" /> Regimes
                </button>
              </div>
            </div>
          </div>

          {/* 6. Deterministic Research Interpretation */}
          <div className="rounded-xl border border-slate-800 bg-[#0B1120]/80 p-5">
            <div className="flex items-center gap-2 text-sm font-semibold text-white">
              <Lightbulb className="h-4 w-4 text-cyan-300" />
              Research Interpretation (Derived Strictly from API Outputs)
            </div>
            <ul className="mt-3 space-y-2 text-xs text-slate-300">
              {generateResearchObservations(data).map((obs) => (
                <li key={obs.id} className="flex items-start gap-2 rounded-lg border border-slate-800/80 bg-[#060911] px-3 py-2">
                  <span className="shrink-0 rounded bg-slate-800 px-1.5 py-0.5 font-mono text-[10px] text-cyan-300">
                    {obs.category}
                  </span>
                  <span>{obs.text}</span>
                </li>
              ))}
            </ul>
          </div>

          {/* 2. Monthly Comparative Charts (all 4 metrics) */}
          <div className="grid gap-5 lg:grid-cols-2">
            <GroupedBarSvg
              title="Monthly Mean Modelled Attenuation"
              subtitle="Valid evaluated hours only"
              unit="dB"
              categories={data.monthly_summaries.map((m) => ({
                label: m.month,
                rf: m.rf_attenuation_mean_db,
                fso: m.fso_cloud_attenuation_mean_db,
                hybrid: null,
              }))}
            />
            <GroupedBarSvg
              title="Monthly Mean Effective SNR"
              subtitle="Valid evaluated hours only"
              unit="dB"
              categories={data.monthly_summaries.map((m) => ({
                label: m.month,
                rf: m.rf_effective_snr_mean_db,
                fso: m.fso_effective_snr_mean_db,
                hybrid: m.hybrid_effective_snr_mean_db,
              }))}
            />
            <GroupedBarSvg
              title="Monthly Outage Percentage"
              subtitle="Confirmed outage hours / valid evaluated hours"
              unit="%"
              categories={data.monthly_summaries.map((m) => ({
                label: m.month,
                rf: m.rf_outage_pct,
                fso: m.fso_outage_pct,
                hybrid: m.hybrid_outage_pct,
              }))}
            />
            <GroupedBarSvg
              title="Monthly Arithmetic-Mean BER (log10)"
              subtitle="log10(mean BER) via log-sum-exp over valid hours"
              unit="log10(BER)"
              categories={data.monthly_summaries.map((m) => ({
                label: m.month,
                rf: m.rf_arithmetic_mean_log10_ber,
                fso: m.fso_arithmetic_mean_log10_ber,
                hybrid: m.hybrid_arithmetic_mean_log10_ber,
              }))}
            />
          </div>

          {/* 2. Seasonal Comparison */}
          <div className="space-y-4 rounded-xl border border-slate-800 bg-[#0B1120]/80 p-5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h2 className="text-base font-semibold text-white">
                  Seasonal Comparison (Indian Meteorological Periods)
                </h2>
                <p className="text-xs text-slate-400">{data.assumptions.partial_season_note}</p>
              </div>
              {data.unavailable_seasons.length > 0 && (
                <span className="rounded-md border border-slate-700 bg-[#060911] px-2.5 py-1 text-xs text-slate-400">
                  Unavailable: {data.unavailable_seasons.join(", ")}
                </span>
              )}
            </div>

            <div className="grid gap-5 lg:grid-cols-2">
              <GroupedBarSvg
                title="Seasonal Mean Effective SNR"
                subtitle="Partial periods labelled explicitly"
                unit="dB"
                categories={data.seasonal_summaries.map((s) => ({
                  label: s.season_name,
                  tag: s.is_partial ? "Partial" : "Complete",
                  rf: s.rf_effective_snr_mean_db,
                  fso: s.fso_effective_snr_mean_db,
                  hybrid: s.hybrid_effective_snr_mean_db,
                }))}
              />
              <GroupedBarSvg
                title="Seasonal Outage Percentage"
                subtitle="Valid evaluated hours denominator"
                unit="%"
                categories={data.seasonal_summaries.map((s) => ({
                  label: s.season_name,
                  tag: s.is_partial ? "Partial" : "Complete",
                  rf: s.rf_outage_pct,
                  fso: s.fso_outage_pct,
                  hybrid: s.hybrid_outage_pct,
                }))}
              />
            </div>

            <div className="grid gap-4 md:grid-cols-4">
              {data.seasonal_summaries.map((s) => (
                <div
                  key={s.season}
                  className="rounded-lg border border-slate-800 bg-[#060911] p-4 text-xs"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-sm font-semibold text-white">{s.season}</span>
                    <span
                      className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${
                        s.is_partial
                          ? "border border-amber-500/40 bg-amber-500/10 text-amber-300"
                          : "border border-emerald-500/40 bg-emerald-500/10 text-emerald-300"
                      }`}
                    >
                      {s.is_partial ? "Partial Coverage" : "Complete"}
                    </span>
                  </div>
                  <p className="mt-1 text-slate-400">{s.coverage_label}</p>
                  <div className="mt-3 space-y-1 font-mono text-slate-300">
                    <div>Hours: {s.record_count} (RF miss {s.rf_missing_hours}h · FSO miss {s.fso_missing_hours}h)</div>
                    <div>Mean SNR: RF {s.rf_effective_snr_mean_db?.toFixed(2) ?? "—"} · FSO {s.fso_effective_snr_mean_db?.toFixed(2) ?? "—"} · Hyb {s.hybrid_effective_snr_mean_db?.toFixed(2) ?? "—"} dB</div>
                    <div>Outage: RF {s.rf_outage_pct ?? "—"}% · FSO {s.fso_outage_pct ?? "—"}% · Hyb {s.hybrid_outage_pct ?? "—"}%</div>
                    <div>log10(mean BER): RF {s.rf_arithmetic_mean_log10_ber ?? "—"} · FSO {s.fso_arithmetic_mean_log10_ber ?? "—"} · Hyb {s.hybrid_arithmetic_mean_log10_ber ?? "—"}</div>
                  </div>
                </div>
              ))}
              {data.unavailable_seasons.map((unavail) => (
                <div
                  key={unavail}
                  className="rounded-lg border border-dashed border-slate-700 bg-[#060911]/60 p-4 text-xs text-slate-400"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-sm font-semibold text-slate-300">{unavail}</span>
                    <span className="rounded-full border border-slate-700 bg-slate-800/80 px-2 py-0.5 text-[11px] text-slate-300">
                      Unavailable
                    </span>
                  </div>
                  <p className="mt-2">
                    No validated ERA5 months available for this season. Unavailable seasons are never
                    rendered as zero performance.
                  </p>
                </div>
              ))}
            </div>
          </div>

          {/* 3. Weather-Conditioned Analysis */}
          <div className="grid gap-5 lg:grid-cols-2">
            <div className="overflow-x-auto rounded-xl border border-slate-800 bg-[#0B1120]/80 p-5">
              <h3 className="text-sm font-semibold text-white">
                Weather vs. Modelled Link Correlations (Pearson r)
              </h3>
              <p className="mt-1 text-xs text-slate-400">{data.assumptions.correlation_note}</p>
              <div className="mt-3 space-y-2">
                {data.weather_correlations.map((c) => {
                  const r = c.pearson_r;
                  const pct = r !== null ? Math.min(100, Math.abs(r) * 100) : 0;
                  return (
                    <div key={`bar-${c.weather_variable}-${c.link_metric}`} className="text-[11px]">
                      <div className="flex justify-between font-mono text-slate-300">
                        <span>{c.weather_label} → {c.link_metric_label}</span>
                        <span className="text-cyan-300">
                          {r !== null ? `r=${r.toFixed(3)} (n=${c.valid_pairs})` : "N/A"}
                        </span>
                      </div>
                      <div className="mt-1 h-1.5 w-full overflow-hidden rounded bg-[#060911]">
                        <div
                          style={{ width: `${pct}%` }}
                          className={r !== null && r >= 0 ? "h-full bg-cyan-400/80" : "h-full bg-amber-400/80"}
                        />
                      </div>
                    </div>
                  );
                })}
              </div>
              <table className="mt-4 w-full text-left font-mono text-xs text-slate-300">
                <thead className="border-b border-slate-800 text-slate-400">
                  <tr>
                    <th className="py-2 pr-3">ERA5 Variable</th>
                    <th className="py-2 pr-3">Link Metric</th>
                    <th className="py-2 pr-3">Valid Pairs</th>
                    <th className="py-2">r</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/60">
                  {data.weather_correlations.map((c) => (
                    <tr key={`${c.weather_variable}-${c.link_metric}`}>
                      <td className="py-2 pr-3 text-slate-200">{c.weather_label}</td>
                      <td className="py-2 pr-3">{c.link_metric_label}</td>
                      <td className="py-2 pr-3">{c.valid_pairs}</td>
                      <td className="py-2 text-cyan-300">{c.pearson_r !== null ? c.pearson_r.toFixed(3) : "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div className="overflow-x-auto rounded-xl border border-slate-800 bg-[#0B1120]/80 p-5">
              <h3 className="text-sm font-semibold text-white">
                Weather-Regime Insights (Exploratory Bins)
              </h3>
              <p className="mt-1 text-xs text-slate-400">
                Exploratory precipitation &amp; LWP thresholds (not universal meteorological standards); FSO uses LWP only.
              </p>
              <div className="mt-3">
                <GroupedBarSvg
                  title="Outage % by Exploratory Weather Regime"
                  subtitle="Valid evaluated hours per bin"
                  unit="%"
                  categories={data.weather_regimes.map((r) => ({
                    label: r.regime_label.split(" ")[0],
                    rf: r.rf_outage_pct,
                    fso: r.fso_outage_pct,
                    hybrid: r.hybrid_outage_pct,
                  }))}
                />
              </div>
              <table className="mt-4 w-full text-left font-mono text-xs text-slate-300">
                <thead className="border-b border-slate-800 text-slate-400">
                  <tr>
                    <th className="py-2 pr-3">Regime</th>
                    <th className="py-2 pr-3">Hours</th>
                    <th className="py-2 pr-3">RF Out%</th>
                    <th className="py-2 pr-3">FSO Out%</th>
                    <th className="py-2">Hyb Out%</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/60">
                  {data.weather_regimes.map((r) => (
                    <tr key={r.regime_label}>
                      <td className="py-2 pr-3 text-slate-200">{r.regime_label}</td>
                      <td className="py-2 pr-3">{r.hour_count}</td>
                      <td className="py-2 pr-3 text-blue-300">{r.rf_outage_pct ?? "—"}%</td>
                      <td className="py-2 pr-3 text-cyan-300">{r.fso_outage_pct ?? "—"}%</td>
                      <td className="py-2 text-emerald-300">{r.hybrid_outage_pct ?? "—"}%</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          {/* 4. Full Monthly Table */}
          <div className="overflow-x-auto rounded-xl border border-slate-800 bg-[#0B1120]/80 p-5">
            <h3 className="text-sm font-semibold text-white">
              Monthly RF / FSO / Hybrid Summary Table
            </h3>
            <table className="mt-3 w-full text-left font-mono text-xs text-slate-300">
              <thead className="border-b border-slate-800 text-slate-400">
                <tr>
                  <th className="py-2 pr-3">Month</th>
                  <th className="py-2 pr-3">Valid/Miss</th>
                  <th className="py-2 pr-3">Mean Atten (RF/FSO)</th>
                  <th className="py-2 pr-3">Mean SNR (RF/FSO/Hyb)</th>
                  <th className="py-2 pr-3">Outage % (RF/FSO/Hyb)</th>
                  <th className="py-2">log10(mean BER) (RF/FSO/Hyb)</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60">
                {data.monthly_summaries.map((m) => (
                  <tr key={m.month} className="hover:bg-slate-800/30">
                    <td className="py-2 pr-3 text-cyan-300">{m.month}</td>
                    <td className="py-2 pr-3">{m.hybrid_valid_hours}h / {m.hybrid_missing_hours}h</td>
                    <td className="py-2 pr-3">
                      {m.rf_attenuation_mean_db?.toFixed(2) ?? "—"} / {m.fso_cloud_attenuation_mean_db?.toFixed(2) ?? "—"} dB
                    </td>
                    <td className="py-2 pr-3">
                      {m.rf_effective_snr_mean_db?.toFixed(1) ?? "—"} / {m.fso_effective_snr_mean_db?.toFixed(1) ?? "—"} / {m.hybrid_effective_snr_mean_db?.toFixed(1) ?? "—"} dB
                    </td>
                    <td className="py-2 pr-3">
                      {m.rf_outage_pct ?? "—"}% / {m.fso_outage_pct ?? "—"}% / {m.hybrid_outage_pct ?? "—"}%
                    </td>
                    <td className="py-2">
                      {m.rf_arithmetic_mean_log10_ber ?? "—"} / {m.fso_arithmetic_mean_log10_ber ?? "—"} / {m.hybrid_arithmetic_mean_log10_ber ?? "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </main>
  );
}
