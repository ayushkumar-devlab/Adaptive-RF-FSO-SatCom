import { useEffect, useState } from "react";
import {
  AlertTriangle,
  CloudRain,
  Database,
  Globe,
  RefreshCw,
  Thermometer,
  Wind,
} from "lucide-react";
import { WeatherTrendChart } from "../components/WeatherTrendChart";
import type {
  WeatherQueryResponse,
  WeatherSimResponse,
  WeatherSourceId,
  WeatherSourceInfo,
} from "../types/weather";

const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL?.replace(/\/$/, "") || "http://127.0.0.1:8001";

const PRESET_LOCATIONS = [
  { name: "Bengaluru, India", lat: 12.97, lon: 77.59 },
  { name: "New Delhi, India", lat: 28.61, lon: 77.21 },
  { name: "Mumbai, India", lat: 19.08, lon: 72.88 },
  { name: "London, UK", lat: 51.51, lon: -0.13 },
] as const;

export function WeatherPage() {
  const [source, setSource] = useState<WeatherSourceId>("nasa_power");
  const [latitude, setLatitude] = useState(12.97);
  const [longitude, setLongitude] = useState(77.59);
  const [startDate, setStartDate] = useState("2025-06-01");
  const [endDate, setEndDate] = useState("2025-06-03");

  const [weather, setWeather] = useState<WeatherQueryResponse | null>(null);
  const [sources, setSources] = useState<WeatherSourceInfo[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [selectedHourIdx, setSelectedHourIdx] = useState(0);
  const [rfFreqGhz, setRfFreqGhz] = useState(20.0);
  const [elevationDeg, setElevationDeg] = useState(45.0);
  const [manualFsoFallbackDb, setManualFsoFallbackDb] = useState<string>("");
  const [simResult, setSimResult] = useState<WeatherSimResponse | null>(null);
  const [simLoading, setSimLoading] = useState(false);

  useEffect(() => {
    fetch(`${API_BASE_URL}/api/v2/weather/sources`)
      .then((r) => (r.ok ? r.json() : []))
      .then((data: WeatherSourceInfo[]) => setSources(data))
      .catch(() => {});
  }, []);

  const loadWeather = () => {
    setLoading(true);
    setError(null);
    setSimResult(null);
    const params = new URLSearchParams({
      source,
      latitude: String(latitude),
      longitude: String(longitude),
      start_date: startDate,
      end_date: endDate,
    });
    fetch(`${API_BASE_URL}/api/v2/weather/hourly?${params.toString()}`)
      .then(async (res) => {
        if (!res.ok) {
          const payload = await res.json().catch(() => ({}));
          throw new Error(payload.detail ?? `HTTP ${res.status}`);
        }
        return (await res.json()) as WeatherQueryResponse;
      })
      .then((data) => {
        setWeather(data);
        setSelectedHourIdx(0);
        setLoading(false);
      })
      .catch((err) => {
        setWeather(null);
        setLoading(false);
        setError(err instanceof Error ? err.message : "Failed to load weather data.");
      });
  };

  useEffect(() => {
    loadWeather();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [source]);

  const selectedRecord = weather?.records[selectedHourIdx] ?? null;

  useEffect(() => {
    if (!selectedRecord || !weather) return;
    const controller = new AbortController();
    setSimLoading(true);
    const parsedFallback =
      manualFsoFallbackDb.trim() === "" ? null : Math.max(0, Number(manualFsoFallbackDb));
    fetch(`${API_BASE_URL}/api/v2/weather/simulate-hour`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      signal: controller.signal,
      body: JSON.stringify({
        source: weather.source,
        timestamp_utc: selectedRecord.timestamp_utc,
        precipitation_mm_h: selectedRecord.precipitation_mm_h,
        temperature_c: selectedRecord.temperature_c,
        surface_pressure_pa: selectedRecord.surface_pressure_pa,
        relative_humidity_pct: selectedRecord.relative_humidity_pct,
        cloud_liquid_water_kg_m2: selectedRecord.cloud_liquid_water_kg_m2,
        latitude_deg: weather.latitude_deg,
        elevation_deg: elevationDeg,
        rf_frequency_ghz: rfFreqGhz,
        fso_fallback_cloud_attenuation_db: Number.isFinite(parsedFallback) ? parsedFallback : null,
      }),
    })
      .then(async (res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        return (await res.json()) as WeatherSimResponse;
      })
      .then((data) => {
        setSimResult(data);
        setSimLoading(false);
      })
      .catch(() => {
        if (!controller.signal.aborted) setSimLoading(false);
      });
    return () => controller.abort();
  }, [selectedRecord, weather, rfFreqGhz, elevationDeg, manualFsoFallbackDb]);

  return (
    <div className="mx-auto max-w-6xl space-y-8 px-6 py-10">
      {/* Page Header */}
      <div className="border-b border-slate-800 pb-6">
        <div className="inline-flex items-center gap-2 text-xs font-medium text-cyan-300">
          <Globe className="h-3.5 w-3.5" />
          TARVYOM V2 · Milestone 4
        </div>
        <h1 className="mt-1 text-2xl font-semibold text-white sm:text-3xl">
          Real Weather Intelligence
        </h1>
        <p className="mt-1 max-w-3xl text-sm text-slate-400">
          Connect historical meteorological reanalysis (NASA POWER live API and local ERA5 Bengaluru pilot)
          to separated ITU-R P.838-3 RF rain attenuation and 1550 nm optical cloud attenuation models.
        </p>
      </div>

      {/* Query Controls */}
      <div className="grid gap-4 rounded-xl border border-slate-800 bg-[#0B1120]/80 p-5 md:grid-cols-12">
        <div className="md:col-span-3">
          <label className="block text-xs font-medium text-slate-300">Data Source</label>
          <select
            value={source}
            onChange={(e) => {
              const next = e.target.value as WeatherSourceId;
              setSource(next);
              if (next === "era5_pilot") {
                setLatitude(12.97);
                setLongitude(77.59);
                setStartDate("2025-06-01");
                setEndDate("2025-06-07");
              }
            }}
            className="mt-1.5 w-full rounded-lg border border-slate-700 bg-[#060911] px-3 py-2 text-xs text-slate-100"
          >
            <option value="nasa_power">NASA POWER Hourly (Live)</option>
            <option value="era5_pilot">ERA5 Bengaluru Pilot (Jun 1–7, 2025)</option>
          </select>
        </div>

        <div className="md:col-span-3">
          <label className="block text-xs font-medium text-slate-300">Station Preset</label>
          <select
            disabled={source === "era5_pilot"}
            value={`${latitude},${longitude}`}
            onChange={(e) => {
              const [lat, lon] = e.target.value.split(",").map(Number);
              setLatitude(lat);
              setLongitude(lon);
            }}
            className="mt-1.5 w-full rounded-lg border border-slate-700 bg-[#060911] px-3 py-2 text-xs text-slate-100 disabled:opacity-50"
          >
            {PRESET_LOCATIONS.map((loc) => (
              <option key={loc.name} value={`${loc.lat},${loc.lon}`}>
                {loc.name} ({loc.lat}°, {loc.lon}°)
              </option>
            ))}
          </select>
        </div>

        <div className="md:col-span-2">
          <label className="block text-xs font-medium text-slate-300">Start Date (UTC)</label>
          <input
            type="date"
            value={startDate}
            onChange={(e) => setStartDate(e.target.value)}
            className="mt-1.5 w-full rounded-lg border border-slate-700 bg-[#060911] px-2.5 py-2 text-xs text-slate-100"
          />
        </div>

        <div className="md:col-span-2">
          <label className="block text-xs font-medium text-slate-300">End Date (UTC)</label>
          <input
            type="date"
            value={endDate}
            onChange={(e) => setEndDate(e.target.value)}
            className="mt-1.5 w-full rounded-lg border border-slate-700 bg-[#060911] px-2.5 py-2 text-xs text-slate-100"
          />
        </div>

        <div className="flex items-end md:col-span-2">
          <button
            type="button"
            onClick={loadWeather}
            disabled={loading}
            className="inline-flex w-full items-center justify-center gap-2 rounded-lg bg-cyan-500 px-3 py-2 text-xs font-semibold text-slate-950 transition hover:bg-cyan-400 disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            {loading ? "Loading…" : "Fetch Weather"}
          </button>
        </div>
      </div>

      {/* Error / Unavailable State */}
      {error && (
        <div className="flex items-start gap-3 rounded-xl border border-amber-500/40 bg-amber-500/10 p-4 text-sm text-amber-200">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" />
          <div>
            <p className="font-medium">Weather data unavailable</p>
            <p className="mt-0.5 text-xs text-amber-200/80">{error}</p>
          </div>
        </div>
      )}

      {/* Weather Summary & Trend */}
      {weather && selectedRecord && (
        <>
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-400">
            <div className="flex items-center gap-2">
              <span className="rounded border border-blue-500/30 bg-blue-500/10 px-2 py-0.5 font-mono text-cyan-300">
                Provenance: {weather.provenance}
              </span>
              <span>
                {weather.record_count} hourly records · {weather.missing_value_count} missing fields ·{" "}
                {weather.cached ? "Cached" : "Live fetch"}
              </span>
            </div>
            <span className="font-mono text-slate-300">
              Selected: {selectedRecord.timestamp_utc}
            </span>
          </div>

          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <div className="rounded-xl border border-slate-800 bg-[#0B1120]/70 p-4">
              <div className="flex items-center gap-2 text-xs text-slate-400">
                <Thermometer className="h-3.5 w-3.5 text-cyan-400" /> Temperature
              </div>
              <div className="mt-1 font-mono text-xl font-semibold text-white">
                {selectedRecord.temperature_c !== null
                  ? `${selectedRecord.temperature_c.toFixed(1)} °C`
                  : "N/A"}
              </div>
              <div className="mt-1 text-[11px] text-slate-500">
                RH:{" "}
                {selectedRecord.relative_humidity_pct !== null
                  ? `${selectedRecord.relative_humidity_pct.toFixed(0)}%`
                  : "N/A"}
              </div>
            </div>

            <div className="rounded-xl border border-slate-800 bg-[#0B1120]/70 p-4">
              <div className="flex items-center gap-2 text-xs text-slate-400">
                <CloudRain className="h-3.5 w-3.5 text-blue-400" /> Precipitation
              </div>
              <div className="mt-1 font-mono text-xl font-semibold text-white">
                {selectedRecord.precipitation_mm_h !== null
                  ? `${selectedRecord.precipitation_mm_h.toFixed(2)} mm/h`
                  : "N/A"}
              </div>
              <div className="mt-1 text-[11px] text-slate-500">
                Hourly reanalysis accumulation
              </div>
            </div>

            <div className="rounded-xl border border-slate-800 bg-[#0B1120]/70 p-4">
              <div className="flex items-center gap-2 text-xs text-slate-400">
                <Wind className="h-3.5 w-3.5 text-cyan-400" /> Wind / Pressure
              </div>
              <div className="mt-1 font-mono text-xl font-semibold text-white">
                {selectedRecord.wind_speed_m_s !== null
                  ? `${selectedRecord.wind_speed_m_s.toFixed(1)} m/s`
                  : selectedRecord.surface_pressure_pa !== null
                    ? `${(selectedRecord.surface_pressure_pa / 100).toFixed(0)} hPa`
                    : "N/A"}
              </div>
              <div className="mt-1 text-[11px] text-slate-500">
                {selectedRecord.surface_pressure_pa !== null
                  ? `${(selectedRecord.surface_pressure_pa / 100).toFixed(1)} hPa`
                  : ""}
              </div>
            </div>

            <div className="rounded-xl border border-slate-800 bg-[#0B1120]/70 p-4">
              <div className="flex items-center justify-between text-xs text-slate-400">
                <span className="flex items-center gap-2">
                  <Database className="h-3.5 w-3.5 text-blue-400" />
                  {weather.source === "era5_pilot" ? "Cloud LWP (ERA5)" : "Solar Irrad. (CERES)"}
                </span>
                <span className="font-mono text-[10px] text-cyan-300">
                  {weather.source === "era5_pilot"
                    ? weather.variable_provenance.cloud_liquid_water_kg_m2
                    : weather.variable_provenance.solar_irradiance_wh_m2}
                </span>
              </div>
              <div className="mt-1 font-mono text-xl font-semibold text-white">
                {selectedRecord.cloud_liquid_water_kg_m2 !== null
                  ? `${selectedRecord.cloud_liquid_water_kg_m2.toFixed(4)} kg/m²`
                  : selectedRecord.solar_irradiance_wh_m2 !== null
                    ? `${selectedRecord.solar_irradiance_wh_m2.toFixed(1)} Wh/m²`
                    : "Unavailable"}
              </div>
              <div className="mt-1 text-[11px] text-slate-500">
                {selectedRecord.cloud_cover_fraction !== null
                  ? `Cloud cover: ${(selectedRecord.cloud_cover_fraction * 100).toFixed(0)}%`
                  : "LWP not provided by NASA POWER"}
              </div>
            </div>
          </div>

          <WeatherTrendChart
            records={weather.records}
            selectedIndex={selectedHourIdx}
            onSelectIndex={setSelectedHourIdx}
          />

          {/* Weather-Assisted Simulator Integration */}
          <div className="rounded-xl border border-slate-800 bg-[#0B1120]/90 p-6">
            <div className="flex flex-col justify-between gap-4 border-b border-slate-800 pb-4 md:flex-row md:items-center">
              <div>
                <h2 className="text-lg font-semibold text-white">
                  Weather-Assisted RF–FSO Link Simulation
                </h2>
                <p className="text-xs text-slate-400">
                  Evaluates RF-only, FSO-only, and Hybrid switching for{" "}
                  <span className="font-mono text-cyan-300">{selectedRecord.timestamp_utc}</span>
                </p>
              </div>

              <div className="flex flex-wrap gap-3 text-xs">
                <label className="flex items-center gap-2 text-slate-300">
                  RF Band:
                  <select
                    value={rfFreqGhz}
                    onChange={(e) => setRfFreqGhz(Number(e.target.value))}
                    className="rounded border border-slate-700 bg-[#060911] px-2 py-1 text-slate-100"
                  >
                    <option value={14}>Ku-band (14 GHz)</option>
                    <option value={20}>Ka-band (20 GHz)</option>
                    <option value={30}>Ka-band (30 GHz)</option>
                  </select>
                </label>

                <label className="flex items-center gap-2 text-slate-300">
                  Elevation:
                  <select
                    value={elevationDeg}
                    onChange={(e) => setElevationDeg(Number(e.target.value))}
                    className="rounded border border-slate-700 bg-[#060911] px-2 py-1 text-slate-100"
                  >
                    <option value={30}>30°</option>
                    <option value={45}>45°</option>
                    <option value={60}>60°</option>
                    <option value={90}>90° (Zenith)</option>
                  </select>
                </label>

                {selectedRecord.cloud_liquid_water_kg_m2 === null && (
                  <label className="flex items-center gap-2 text-slate-300">
                    FSO Cloud Fallback (dB):
                    <input
                      type="number"
                      min={0}
                      max={100}
                      step={0.5}
                      placeholder="None (unavailable)"
                      value={manualFsoFallbackDb}
                      onChange={(e) => setManualFsoFallbackDb(e.target.value)}
                      className="w-24 rounded border border-slate-700 bg-[#060911] px-2 py-1 font-mono text-slate-100"
                    />
                  </label>
                )}
              </div>
            </div>

            {simLoading && <p className="mt-4 text-xs text-slate-400">Simulating…</p>}

            {simResult && (
              <div className="mt-5 space-y-5">
                {/* Modelled Attenuation */}
                <div className="grid gap-4 md:grid-cols-2">
                  <div className="rounded-lg border border-slate-800 bg-[#060911]/70 p-4">
                    <div className="flex items-center justify-between text-xs">
                      <span className="font-semibold text-blue-300">
                        RF Atmospheric Attenuation Breakdown
                      </span>
                      <span className="rounded border border-slate-700 px-1.5 py-0.5 font-mono text-[10px] text-cyan-300">
                        {simResult.attenuation.provenance}
                      </span>
                    </div>
                    <div className="mt-2 font-mono text-lg text-white">
                      {simResult.attenuation.rf_total_atmospheric_attenuation_db !== null
                        ? `${simResult.attenuation.rf_total_atmospheric_attenuation_db.toFixed(3)} dB total`
                        : simResult.attenuation.rf_rain_attenuation_db !== null
                          ? `${simResult.attenuation.rf_rain_attenuation_db.toFixed(3)} dB (incomplete)`
                          : "Unavailable"}
                    </div>
                    <div className="mt-2 grid grid-cols-2 gap-x-3 gap-y-1 text-[11px] text-slate-300">
                      <span>Rain (P.838-3):</span>
                      <span className="text-right font-mono">
                        {simResult.attenuation.rf_rain_attenuation_db !== null
                          ? `${simResult.attenuation.rf_rain_attenuation_db.toFixed(3)} dB`
                          : "Unavailable"}
                      </span>
                      <span>Gaseous O₂ (P.676-13):</span>
                      <span className="text-right font-mono">
                        {simResult.attenuation.rf_oxygen_attenuation_db !== null
                          ? `${simResult.attenuation.rf_oxygen_attenuation_db.toFixed(4)} dB`
                          : "Unavailable"}
                      </span>
                      <span>Gaseous H₂O (P.676-13):</span>
                      <span className="text-right font-mono">
                        {simResult.attenuation.rf_water_vapour_attenuation_db !== null
                          ? `${simResult.attenuation.rf_water_vapour_attenuation_db.toFixed(4)} dB`
                          : "Unavailable"}
                      </span>
                      <span>P.618-14 Statistical:</span>
                      <span className="text-right font-mono text-amber-300">Unavailable (no R0.01)</span>
                    </div>
                    <p className="mt-2 text-[11px] text-slate-400">
                      {simResult.attenuation.rf_model_note}
                    </p>
                  </div>

                  <div className="rounded-lg border border-slate-800 bg-[#060911]/70 p-4">
                    <div className="flex items-center justify-between text-xs">
                      <span className="font-semibold text-cyan-300">
                        FSO 1550 nm Cloud Attenuation
                      </span>
                      <span className="rounded border border-slate-700 px-1.5 py-0.5 font-mono text-[10px] text-cyan-300">
                        {simResult.attenuation.provenance}
                      </span>
                    </div>
                    <div className="mt-2 font-mono text-lg text-white">
                      {simResult.attenuation.fso_cloud_attenuation_db !== null
                        ? `${simResult.attenuation.fso_cloud_attenuation_db.toFixed(2)} dB`
                        : "LWP unavailable"}
                    </div>
                    <p className="mt-1 text-[11px] text-slate-400">
                      {simResult.attenuation.fso_model_note}
                    </p>
                    {simResult.attenuation.fso_multiple_scattering_regime && (
                      <p className="mt-1.5 text-[11px] text-amber-300">
                        Optical depth τ &gt; 5: single-scattering Beer-Lambert may overestimate loss due to multiple forward scattering.
                      </p>
                    )}
                  </div>
                </div>

                {/* RF-only vs FSO-only vs Hybrid */}
                <div className="grid gap-4 md:grid-cols-3">
                  {[
                    { title: "RF Only", data: simResult.rf_only },
                    { title: "FSO Only", data: simResult.fso_only },
                    { title: "Adaptive Hybrid", data: simResult.hybrid },
                  ].map(({ title, data }) => (
                    <div
                      key={title}
                      className="rounded-lg border border-slate-800 bg-[#060911]/70 p-4"
                    >
                      <div className="flex items-center justify-between">
                        <span className="text-xs font-semibold text-white">{title}</span>
                        <span className="rounded bg-cyan-500/15 px-2 py-0.5 font-mono text-xs text-cyan-300">
                          {data.selected_link}
                        </span>
                      </div>
                      <div className="mt-2 font-mono text-sm text-slate-200">
                        SNR:{" "}
                        {data.selected_effective_snr_db !== null
                          ? `${data.selected_effective_snr_db.toFixed(2)} dB`
                          : "Unavailable"}
                      </div>
                      <p className="mt-1.5 text-[11px] leading-snug text-slate-400">
                        {data.decision_reason}
                      </p>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        </>
      )}

      {/* Data Sources & MODIS Assessment */}
      {sources.length > 0 && (
        <div className="space-y-4 border-t border-slate-800 pt-8">
          <h2 className="text-lg font-semibold text-white">
            Connected Sources &amp; MODIS Assessment
          </h2>
          <div className="grid gap-4 md:grid-cols-3">
            {sources.map((src) => (
              <div
                key={src.id}
                className="rounded-xl border border-slate-800 bg-[#0B1120]/60 p-5 text-xs"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-semibold text-white">{src.name}</span>
                  <span className="rounded border border-blue-500/30 bg-blue-500/10 px-1.5 py-0.5 font-mono text-[10px] text-cyan-300">
                    {src.provenance}
                  </span>
                </div>
                <p className="mt-2 text-slate-400">
                  {src.temporal_resolution} · {src.spatial_resolution}
                </p>
                <p className="mt-2 text-slate-300">{src.access_requirements}</p>
                <ul className="mt-2 list-disc space-y-1 pl-4 text-slate-400">
                  {src.limitations.map((lim) => (
                    <li key={lim}>{lim}</li>
                  ))}
                </ul>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
