import { useEffect, useState } from "react";
import { AlertTriangle, Calendar, Database, Info, Loader2 } from "lucide-react";
import { HistoricalEra5Chart, type HistoricalChartPoint } from "../components/HistoricalEra5Chart";
import type { Era5HistoricalResponse } from "../types/weather";

type MetricKey =
  | "cloud_cover"
  | "precipitation"
  | "liquid_water"
  | "ice_water"
  | "temperature"
  | "water_vapour";

const METRIC_CONFIG: Record<
  MetricKey,
  { label: string; unit: string; color: string; mode: "bar" | "line"; summary: string }
> = {
  cloud_cover: {
    label: "Total Cloud Cover",
    unit: "fraction (0–1)",
    color: "#38BDF8",
    mode: "line",
    summary: "Fractional sky cloud cover affecting optical line-of-sight availability.",
  },
  precipitation: {
    label: "Total Precipitation",
    unit: "mm",
    color: "#60A5FA",
    mode: "bar",
    summary: "Monthly total (or hourly mm/h) precipitation driving RF rain fade.",
  },
  liquid_water: {
    label: "Total Column Cloud Liquid Water",
    unit: "kg/m²",
    color: "#22D3EE",
    mode: "line",
    summary: "Liquid water path (LWP) used to model 1550 nm FSO cloud attenuation.",
  },
  ice_water: {
    label: "Total Column Cloud Ice Water",
    unit: "kg/m²",
    color: "#A78BFA",
    mode: "line",
    summary: "Ice water column mass (reported directly; not included in liquid-only FSO model).",
  },
  temperature: {
    label: "2 m Temperature",
    unit: "°C",
    color: "#F59E0B",
    mode: "line",
    summary: "Near-surface air temperature influencing saturation vapour pressure and gaseous loss.",
  },
  water_vapour: {
    label: "Total Column Water Vapour",
    unit: "kg/m²",
    color: "#34D399",
    mode: "line",
    summary: "Integrated atmospheric water vapour column (distinct from surface rho_v).",
  },
};

export function HistoricalWeatherPage({ apiBaseUrl }: { apiBaseUrl: string }) {
  const [startDate, setStartDate] = useState("2024-01-01");
  const [endDate, setEndDate] = useState("2024-07-31");
  const [granularity, setGranularity] = useState<"monthly" | "hourly">("monthly");
  const [metric, setMetric] = useState<MetricKey>("cloud_cover");

  const [data, setData] = useState<Era5HistoricalResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const fetchHistorical = async (
    s = startDate,
    e = endDate,
    g: "monthly" | "hourly" = granularity,
  ) => {
    setLoading(true);
    setError(null);
    try {
      const params = new URLSearchParams({
        start_date: s,
        end_date: e,
        granularity: g,
      });
      const res = await fetch(`${apiBaseUrl}/api/v2/weather/era5/history?${params.toString()}`);
      if (!res.ok) {
        const errBody = (await res.json().catch(() => ({}))) as { detail?: string };
        throw new Error(errBody.detail || `Request failed with HTTP ${res.status}`);
      }
      const json = (await res.json()) as Era5HistoricalResponse;
      setData(json);
    } catch (err) {
      setData(null);
      setError(err instanceof Error ? err.message : "Unable to load historical ERA5 data.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void fetchHistorical("2024-01-01", "2024-07-31", "monthly");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [apiBaseUrl]);

  const applyPreset = (s: string, e: string, g: "monthly" | "hourly") => {
    setStartDate(s);
    setEndDate(e);
    setGranularity(g);
    void fetchHistorical(s, e, g);
  };

  const chartPoints: HistoricalChartPoint[] = (() => {
    if (!data) return [];
    if (data.granularity === "monthly") {
      return data.monthly_aggregates.map((m) => {
        switch (metric) {
          case "cloud_cover":
            return { label: m.month, value: m.cloud_cover_fraction_mean };
          case "precipitation":
            return { label: m.month, value: m.precipitation_mm_total };
          case "liquid_water":
            return { label: m.month, value: m.cloud_liquid_water_kg_m2_mean };
          case "ice_water":
            return { label: m.month, value: m.cloud_ice_water_kg_m2_mean };
          case "temperature":
            return {
              label: m.month,
              value: m.temperature_c_mean,
              secondaryMin: m.temperature_c_min,
              secondaryMax: m.temperature_c_max,
            };
          case "water_vapour":
            return { label: m.month, value: m.water_vapour_kg_m2_mean };
        }
      });
    }

    return data.hourly_records.map((r) => {
      switch (metric) {
        case "cloud_cover":
          return { label: r.timestamp_utc, value: r.cloud_cover_fraction };
        case "precipitation":
          return { label: r.timestamp_utc, value: r.precipitation_mm_h };
        case "liquid_water":
          return { label: r.timestamp_utc, value: r.cloud_liquid_water_kg_m2 };
        case "ice_water":
          return { label: r.timestamp_utc, value: r.cloud_ice_water_kg_m2 };
        case "temperature":
          return { label: r.timestamp_utc, value: r.temperature_c };
        case "water_vapour":
          return { label: r.timestamp_utc, value: r.water_vapour_kg_m2 };
      }
    });
  })();

  const activeMetric = METRIC_CONFIG[metric];
  const chartUnit =
    metric === "precipitation" && granularity === "hourly" ? "mm/h" : activeMetric.unit;

  return (
    <main className="mx-auto max-w-6xl space-y-6 px-6 py-8">
      {/* Header & Provenance */}
      <div className="rounded-xl border border-slate-800 bg-[#0B1120]/80 p-6">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <div className="inline-flex items-center gap-2 rounded-full border border-cyan-500/30 bg-cyan-500/10 px-3 py-1 text-xs font-medium text-cyan-300">
              <Database className="h-3.5 w-3.5" />
              ERA5 Reanalysis · Bengaluru Grid Point 13.0°N, 77.5°E
            </div>
            <h1 className="mt-3 text-2xl font-semibold text-white">
              Historical Weather Explorer
            </h1>
            <p className="mt-1 text-sm text-slate-400">
              Validated coverage: <span className="font-medium text-slate-200">January–July 2024</span>{" "}
              (7 months, 5,112 hourly records). Explore monthly aggregates or hourly ERA5 series.
            </p>
          </div>
        </div>

        <div className="mt-4 flex items-start gap-2.5 rounded-lg border border-slate-800 bg-[#060911] px-4 py-3 text-xs text-slate-300">
          <Info className="mt-0.5 h-4 w-4 shrink-0 text-cyan-300" />
          <span>
            <strong>Provenance:</strong> ERA5 Reanalysis (ECMWF{" "}
            <code>reanalysis-era5-single-levels</code>) — gridded atmospheric reanalysis, not
            direct satellite observations or measured link attenuation. Missing months are never
            filled with fabricated or synthetic values.
          </span>
        </div>
      </div>

      {/* Controls */}
      <div className="rounded-xl border border-slate-800 bg-[#0B1120]/80 p-5">
        <div className="grid gap-4 md:grid-cols-4">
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
            Granularity
            <select
              value={granularity}
              onChange={(e) => setGranularity(e.target.value as "monthly" | "hourly")}
              className="mt-1.5 w-full rounded-lg border border-slate-700 bg-[#060911] px-3 py-2 text-sm text-slate-100"
            >
              <option value="monthly">Monthly Aggregation</option>
              <option value="hourly">Hourly Data</option>
            </select>
          </label>
          <div className="flex items-end">
            <button
              type="button"
              onClick={() => void fetchHistorical()}
              disabled={loading}
              className="flex w-full items-center justify-center gap-2 rounded-lg bg-cyan-500 px-4 py-2 text-sm font-medium text-slate-950 transition hover:bg-cyan-400 disabled:opacity-50"
            >
              {loading ? <Loader2 className="h-4 w-4 animate-spin" /> : <Calendar className="h-4 w-4" />}
              Load ERA5 Range
            </button>
          </div>
        </div>

        {/* Presets & Metric selector */}
        <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-slate-800/80 pt-4">
          <span className="text-xs text-slate-400">Presets:</span>
          <button
            type="button"
            onClick={() => applyPreset("2024-01-01", "2024-07-31", "monthly")}
            className="rounded-md border border-slate-700 bg-[#060911] px-2.5 py-1 text-xs text-slate-300 hover:border-cyan-500/50 hover:text-white"
          >
            Jan–Jul 2024 (Monthly)
          </button>
          <button
            type="button"
            onClick={() => applyPreset("2024-01-01", "2024-02-29", "hourly")}
            className="rounded-md border border-slate-700 bg-[#060911] px-2.5 py-1 text-xs text-slate-300 hover:border-cyan-500/50 hover:text-white"
          >
            Jan–Feb 2024 (Hourly)
          </button>
          <button
            type="button"
            onClick={() => applyPreset("2024-06-01", "2024-07-31", "hourly")}
            className="rounded-md border border-slate-700 bg-[#060911] px-2.5 py-1 text-xs text-slate-300 hover:border-cyan-500/50 hover:text-white"
          >
            Jun–Jul 2024 Monsoon (Hourly)
          </button>
        </div>

        <div className="mt-3 flex flex-wrap gap-2">
          {(Object.keys(METRIC_CONFIG) as MetricKey[]).map((key) => (
            <button
              key={key}
              type="button"
              onClick={() => setMetric(key)}
              className={`rounded-lg border px-3 py-1.5 text-xs font-medium transition ${
                metric === key
                  ? "border-cyan-400 bg-cyan-500/15 text-cyan-200"
                  : "border-slate-800 bg-[#060911] text-slate-400 hover:text-slate-200"
              }`}
            >
              {METRIC_CONFIG[key].label}
            </button>
          ))}
        </div>
      </div>

      {/* Loading / Error states */}
      {loading && (
        <div className="flex items-center gap-3 rounded-xl border border-slate-800 bg-[#0B1120]/80 p-6 text-sm text-slate-300">
          <Loader2 className="h-5 w-5 animate-spin text-cyan-300" />
          Loading validated ERA5 reanalysis records...
        </div>
      )}

      {error && !loading && (
        <div className="flex items-start gap-3 rounded-xl border border-amber-500/40 bg-amber-500/10 p-5 text-sm text-amber-200">
          <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-amber-400" />
          <div>
            <div className="font-medium">Requested Period Unavailable</div>
            <p className="mt-1 text-xs text-amber-200/90">{error}</p>
            <p className="mt-1 text-xs text-slate-300">
              Currently validated local ERA5 coverage: <strong>2024-01-01 to 2024-07-31</strong>.
            </p>
          </div>
        </div>
      )}

      {/* Results */}
      {data && !loading && (
        <>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <div className="rounded-xl border border-slate-800 bg-[#0B1120]/80 p-4">
              <div className="text-xs text-slate-400">Provenance</div>
              <div className="mt-1 text-base font-semibold text-cyan-300">{data.provenance}</div>
              <div className="mt-0.5 text-xs text-slate-400">
                {data.station_name} ({data.grid_latitude_deg}°N, {data.grid_longitude_deg}°E)
              </div>
            </div>
            <div className="rounded-xl border border-slate-800 bg-[#0B1120]/80 p-4">
              <div className="text-xs text-slate-400">Loaded Months</div>
              <div className="mt-1 text-base font-semibold text-white">
                {data.loaded_months.length} months
              </div>
              <div className="mt-0.5 truncate text-xs text-slate-400">
                {data.loaded_months[0]} → {data.loaded_months[data.loaded_months.length - 1]}
              </div>
            </div>
            <div className="rounded-xl border border-slate-800 bg-[#0B1120]/80 p-4">
              <div className="text-xs text-slate-400">Hourly Records Evaluated</div>
              <div className="mt-1 text-base font-semibold text-white">
                {data.record_count.toLocaleString()}
              </div>
              <div className="mt-0.5 text-xs text-slate-400">
                Missing values: {data.total_missing_values}
              </div>
            </div>
            <div className="rounded-xl border border-slate-800 bg-[#0B1120]/80 p-4">
              <div className="text-xs text-slate-400">Active Metric</div>
              <div className="mt-1 text-base font-semibold text-white">{activeMetric.label}</div>
              <div className="mt-0.5 text-xs text-slate-400">{activeMetric.summary}</div>
            </div>
          </div>

          <HistoricalEra5Chart
            title={`${activeMetric.label} (${granularity === "monthly" ? "Monthly" : "Hourly"})`}
            unit={chartUnit}
            color={activeMetric.color}
            mode={activeMetric.mode}
            points={chartPoints}
          />

          {/* Monthly summary table */}
          <div className="overflow-x-auto rounded-xl border border-slate-800 bg-[#0B1120]/80 p-5">
            <h3 className="text-sm font-semibold text-white">
              Monthly ERA5 Reanalysis Summary ({data.start_date} to {data.end_date})
            </h3>
            <table className="mt-3 w-full text-left font-mono text-xs text-slate-300">
              <thead className="border-b border-slate-800 text-slate-400">
                <tr>
                  <th className="py-2 pr-4">Month</th>
                  <th className="py-2 pr-4">Hours</th>
                  <th className="py-2 pr-4">Cloud Cover</th>
                  <th className="py-2 pr-4">Precip (mm)</th>
                  <th className="py-2 pr-4">LWP (kg/m²)</th>
                  <th className="py-2 pr-4">IWP (kg/m²)</th>
                  <th className="py-2 pr-4">Temp (°C)</th>
                  <th className="py-2">WV (kg/m²)</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60">
                {data.monthly_aggregates.map((m) => (
                  <tr key={m.month} className="hover:bg-slate-800/30">
                    <td className="py-2 pr-4 text-cyan-300">{m.month}</td>
                    <td className="py-2 pr-4">{m.record_count}</td>
                    <td className="py-2 pr-4">{m.cloud_cover_fraction_mean?.toFixed(3) ?? "—"}</td>
                    <td className="py-2 pr-4">{m.precipitation_mm_total?.toFixed(2) ?? "—"}</td>
                    <td className="py-2 pr-4">{m.cloud_liquid_water_kg_m2_mean?.toFixed(4) ?? "—"}</td>
                    <td className="py-2 pr-4">{m.cloud_ice_water_kg_m2_mean?.toFixed(4) ?? "—"}</td>
                    <td className="py-2 pr-4">{m.temperature_c_mean?.toFixed(1) ?? "—"}</td>
                    <td className="py-2">{m.water_vapour_kg_m2_mean?.toFixed(1) ?? "—"}</td>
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
