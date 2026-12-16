import { useEffect, useState } from "react";
import { Activity, AlertTriangle, Database, Info, Loader2 } from "lucide-react";
import { LinkAnalysisCharts } from "../components/LinkAnalysisCharts";
import type { Era5LinkAnalysisResponse } from "../types/weather";

export function HistoricalLinkPerformancePage({ apiBaseUrl }: { apiBaseUrl: string }) {
  const [startDate, setStartDate] = useState("2024-01-01");
  const [endDate, setEndDate] = useState("2024-07-31");
  const [frequencyGhz, setFrequencyGhz] = useState(20);
  const [elevationDeg, setElevationDeg] = useState(45);
  const [rfClearSkySnrDb, setRfClearSkySnrDb] = useState(18);
  const [fsoClearSkySnrDb, setFsoClearSkySnrDb] = useState(26);
  const [outageThresholdDb, setOutageThresholdDb] = useState(10);
  const [granularity, setGranularity] = useState<"monthly" | "hourly">("monthly");

  const [data, setData] = useState<Era5LinkAnalysisResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const runAnalysis = async (g: "monthly" | "hourly" = granularity) => {
    setLoading(true);
    setError(null);
    try {
      const params = new URLSearchParams({
        start_date: startDate,
        end_date: endDate,
        frequency_ghz: String(frequencyGhz),
        elevation_deg: String(elevationDeg),
        rf_clear_sky_snr_db: String(rfClearSkySnrDb),
        fso_clear_sky_snr_db: String(fsoClearSkySnrDb),
        outage_threshold_db: String(outageThresholdDb),
        granularity: g,
      });
      const res = await fetch(`${apiBaseUrl}/api/v2/weather/era5/link-analysis?${params.toString()}`);
      if (!res.ok) {
        const errBody = (await res.json().catch(() => ({}))) as { detail?: string };
        throw new Error(errBody.detail || `Request failed with HTTP ${res.status}`);
      }
      const json = (await res.json()) as Era5LinkAnalysisResponse;
      setData(json);
    } catch (err) {
      setData(null);
      setError(err instanceof Error ? err.message : "Unable to run historical link analysis.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void runAnalysis("monthly");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [apiBaseUrl]);

  const totalOutages = data
    ? {
        rf: data.monthly_summaries.reduce((a, m) => a + m.rf_outage_hours, 0),
        fso: data.monthly_summaries.reduce((a, m) => a + m.fso_outage_hours, 0),
        hybrid: data.monthly_summaries.reduce((a, m) => a + m.hybrid_outage_hours, 0),
      }
    : { rf: 0, fso: 0, hybrid: 0 };

  const coverageLabel = (() => {
    const cov = data?.available_coverage;
    if (!cov || cov.validated_months === 0 || !cov.start_month || !cov.end_month) {
      return "Validated coverage reported dynamically by API";
    }
    return `${cov.start_month} to ${cov.end_month} (${cov.validated_months} validated months)`;
  })();

  const coverageTimestampRange = (() => {
    const cov = data?.available_coverage;
    if (!cov || !cov.first_timestamp_utc || !cov.last_timestamp_utc) {
      return "Unavailable until validated ERA5 manifest data is loaded";
    }
    return `${cov.first_timestamp_utc} → ${cov.last_timestamp_utc}`;
  })();

  return (
    <main className="mx-auto max-w-6xl space-y-6 px-6 py-8">
      {/* Header & Provenance */}
      <div className="rounded-xl border border-slate-800 bg-[#0B1120]/80 p-6">
        <div className="inline-flex items-center gap-2 rounded-full border border-cyan-500/30 bg-cyan-500/10 px-3 py-1 text-xs font-medium text-cyan-300">
          <Database className="h-3.5 w-3.5" />
          ERA5 Reanalysis · {data ? `${data.station_name} ${data.grid_latitude_deg}°N, ${data.grid_longitude_deg}°E` : "Bengaluru Grid"} · {coverageLabel}
        </div>
        <h1 className="mt-3 text-2xl font-semibold text-white">
          Historical Link Performance Explorer
        </h1>
        <p className="mt-1 text-sm text-slate-400">
          Modelled RF (ITU-R P.838-3 + P.676-13), 1550 nm FSO (LWP cloud attenuation), and Hybrid
          switching evaluated over locally validated ERA5 hours ({coverageTimestampRange}).
        </p>

        <div className="mt-4 flex items-start gap-2.5 rounded-lg border border-slate-800 bg-[#060911] px-4 py-3 text-xs text-slate-300">
          <Info className="mt-0.5 h-4 w-4 shrink-0 text-cyan-300" />
          <span>
            <strong>Scientific Distinction:</strong> Meteorological inputs are{" "}
            <strong>ERA5 Reanalysis</strong> (hourly precipitation is a rate proxy, not measured
            rainfall intensity). Attenuation, effective SNR, and BPSK/AWGN BER are{" "}
            <strong>Modelled</strong> outputs — not measured satellite link performance.
          </span>
        </div>
      </div>

      {/* Controls */}
      <div className="rounded-xl border border-slate-800 bg-[#0B1120]/80 p-5">
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <label className="block text-xs text-slate-400">
            Start Date (UTC)
            <input
              type="date"
              value={startDate}
              onChange={(e) => setStartDate(e.target.value)}
              className="mt-1.5 w-full rounded-lg border border-slate-700 bg-[#060911] px-3 py-2 text-sm text-slate-100"
            />
          </label>
          <label className="block text-xs text-slate-400">
            End Date (UTC)
            <input
              type="date"
              value={endDate}
              onChange={(e) => setEndDate(e.target.value)}
              className="mt-1.5 w-full rounded-lg border border-slate-700 bg-[#060911] px-3 py-2 text-sm text-slate-100"
            />
          </label>
          <label className="block text-xs text-slate-400">
            RF Frequency (1–50 GHz)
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
            Elevation Angle (5–90°)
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
          <label className="block text-xs text-slate-400">
            Granularity
            <select
              value={granularity}
              onChange={(e) => setGranularity(e.target.value as "monthly" | "hourly")}
              className="mt-1.5 w-full rounded-lg border border-slate-700 bg-[#060911] px-3 py-2 text-sm text-slate-100"
            >
              <option value="monthly">Monthly Summary</option>
              <option value="hourly">Hourly Series</option>
            </select>
          </label>
        </div>

        <div className="mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-slate-800/80 pt-4">
          <div className="text-xs text-slate-400">
            Available validated coverage:{" "}
            <strong className="text-slate-200">{coverageLabel}</strong> (unavailable months return
            an explicit error).
          </div>
          <button
            type="button"
            onClick={() => void runAnalysis()}
            disabled={loading}
            className="inline-flex items-center gap-2 rounded-lg bg-cyan-500 px-4 py-2 text-sm font-medium text-slate-950 transition hover:bg-cyan-400 disabled:opacity-50"
          >
            {loading ? <Loader2 className="h-4 w-4 animate-spin" /> : <Activity className="h-4 w-4" />}
            Run Link Analysis
          </button>
        </div>
      </div>

      {/* Loading / Error */}
      {loading && (
        <div className="flex items-center gap-3 rounded-xl border border-slate-800 bg-[#0B1120]/80 p-6 text-sm text-slate-300">
          <Loader2 className="h-5 w-5 animate-spin text-cyan-300" />
          Evaluating RF, FSO, and Hybrid link budgets over ERA5 records...
        </div>
      )}

      {error && !loading && (
        <div className="flex items-start gap-3 rounded-xl border border-amber-500/40 bg-amber-500/10 p-5 text-sm text-amber-200">
          <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-amber-400" />
          <div>
            <div className="font-medium">Analysis Unavailable</div>
            <p className="mt-1 text-xs text-amber-200/90">{error}</p>
          </div>
        </div>
      )}

      {/* Results */}
      {data && !loading && (
        <>
          {/* 6. Missing-input & coverage indicators + outage totals */}
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <div className="rounded-xl border border-slate-800 bg-[#0B1120]/80 p-4">
              <div className="text-xs text-slate-400">Coverage &amp; Missing Inputs</div>
              <div className="mt-1 text-base font-semibold text-white">
                {data.record_count.toLocaleString()} hours ({data.loaded_months.length} mo)
              </div>
              <div className="mt-0.5 text-xs text-slate-400">
                RF missing: {data.rf_missing_input_hours}h · FSO missing: {data.fso_missing_input_hours}h
              </div>
            </div>
            <div className="rounded-xl border border-slate-800 bg-[#0B1120]/80 p-4">
              <div className="text-xs text-slate-400">RF Outage Hours (&lt; {data.outage_threshold_db} dB)</div>
              <div className="mt-1 text-base font-semibold text-blue-300">{totalOutages.rf} h</div>
              <div className="mt-0.5 text-xs text-slate-400">P.838-3 + P.676-13 (Modelled)</div>
            </div>
            <div className="rounded-xl border border-slate-800 bg-[#0B1120]/80 p-4">
              <div className="text-xs text-slate-400">FSO Outage Hours (&lt; {data.outage_threshold_db} dB)</div>
              <div className="mt-1 text-base font-semibold text-cyan-300">{totalOutages.fso} h</div>
              <div className="mt-0.5 text-xs text-slate-400">1550 nm LWP Cloud Model</div>
            </div>
            <div className="rounded-xl border border-slate-800 bg-[#0B1120]/80 p-4">
              <div className="text-xs text-slate-400">Hybrid Outage Hours</div>
              <div className="mt-1 text-base font-semibold text-emerald-300">{totalOutages.hybrid} h</div>
              <div className="mt-0.5 text-xs text-slate-400">
                Total switches: {data.total_hybrid_switches}
              </div>
            </div>
          </div>

          <LinkAnalysisCharts
            granularity={data.granularity}
            monthlySummaries={data.monthly_summaries}
            hourlyPoints={data.hourly_points}
            outageThresholdDb={data.outage_threshold_db}
          />

          {/* 5. Monthly outage-hour summary table */}
          <div className="overflow-x-auto rounded-xl border border-slate-800 bg-[#0B1120]/80 p-5">
            <h3 className="text-sm font-semibold text-white">
              5. Monthly Outage-Hour &amp; Link Comparison Summary (Threshold: {data.outage_threshold_db} dB)
            </h3>
            <table className="mt-3 w-full text-left font-mono text-xs text-slate-300">
              <thead className="border-b border-slate-800 text-slate-400">
                <tr>
                  <th className="py-2 pr-4">Month</th>
                  <th className="py-2 pr-4">Hours</th>
                  <th className="py-2 pr-4">RF Outage</th>
                  <th className="py-2 pr-4">FSO Outage</th>
                  <th className="py-2 pr-4">Hybrid Outage</th>
                  <th className="py-2 pr-4">RF Mean SNR</th>
                  <th className="py-2 pr-4">FSO Mean SNR</th>
                  <th className="py-2 pr-4">Hybrid Mean SNR</th>
                  <th className="py-2">Switches</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60">
                {data.monthly_summaries.map((m) => (
                  <tr key={m.month} className="hover:bg-slate-800/30">
                    <td className="py-2 pr-4 text-cyan-300">{m.month}</td>
                    <td className="py-2 pr-4">{m.record_count}</td>
                    <td className="py-2 pr-4 text-blue-300">
                      {m.rf_outage_hours}h{m.rf_outage_pct !== null ? ` (${m.rf_outage_pct.toFixed(1)}%)` : ""}
                      {m.rf_missing_hours > 0 ? ` · ${m.rf_missing_hours}h miss` : ""}
                    </td>
                    <td className="py-2 pr-4 text-cyan-300">
                      {m.fso_outage_hours}h{m.fso_outage_pct !== null ? ` (${m.fso_outage_pct.toFixed(1)}%)` : ""}
                      {m.fso_missing_hours > 0 ? ` · ${m.fso_missing_hours}h miss` : ""}
                    </td>
                    <td className="py-2 pr-4 text-emerald-300">
                      {m.hybrid_outage_hours}h{m.hybrid_outage_pct !== null ? ` (${m.hybrid_outage_pct.toFixed(1)}%)` : ""}
                      {m.hybrid_missing_hours > 0 ? ` · ${m.hybrid_missing_hours}h miss` : ""}
                    </td>
                    <td className="py-2 pr-4">{m.rf_effective_snr_mean_db?.toFixed(2) ?? "—"} dB</td>
                    <td className="py-2 pr-4">{m.fso_effective_snr_mean_db?.toFixed(2) ?? "—"} dB</td>
                    <td className="py-2 pr-4">{m.hybrid_effective_snr_mean_db?.toFixed(2) ?? "—"} dB</td>
                    <td className="py-2">{m.hybrid_switches}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {/* Assumptions & Excluded Effects */}
          <div className="rounded-xl border border-slate-800 bg-[#0B1120]/80 p-5 text-xs text-slate-300">
            <h3 className="text-sm font-semibold text-white">Model Assumptions &amp; Excluded Effects</h3>
            <p className="mt-2">{data.assumptions.ber_label}</p>
            <p className="mt-1 text-slate-400">{data.assumptions.precipitation_proxy_note}</p>
            <p className="mt-1 text-slate-400">{data.assumptions.p618_statistical_status}</p>
            <ul className="mt-2 list-disc space-y-0.5 pl-5 text-slate-400">
              {data.assumptions.excluded_effects.map((eff) => (
                <li key={eff}>{eff}</li>
              ))}
            </ul>
          </div>
        </>
      )}
    </main>
  );
}
