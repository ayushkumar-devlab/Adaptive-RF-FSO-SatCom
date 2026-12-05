import { useEffect, useState } from "react";
import {
  AlertTriangle,
  Compass,
  FlaskConical,
  Radio,
  RotateCcw,
  ShieldCheck,
} from "lucide-react";
import { SimulatorCharts } from "../components/SimulatorCharts";
import {
  DEFAULT_SIMULATOR_REQUEST,
  type SimulationMode,
  type SimulatorRequest,
  type SimulatorResponse,
} from "../types/simulator";

const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL?.replace(/\/$/, "") || "http://127.0.0.1:8001";

type ExperienceLevel = "explorer" | "research";

function SliderControl({
  label,
  value,
  min,
  max,
  step = 0.5,
  unit,
  help,
  onChange,
}: {
  label: string;
  value: number;
  min: number;
  max: number;
  step?: number;
  unit: string;
  help: string;
  onChange: (val: number) => void;
}) {
  return (
    <div className="space-y-1.5">
      <div className="flex items-center justify-between text-xs">
        <label className="font-medium text-slate-200">{label}</label>
        <span className="font-mono text-cyan-300">
          {value.toFixed(1)} {unit}
        </span>
      </div>
      <input
        type="range"
        min={min}
        max={max}
        step={step}
        value={value}
        onChange={(e) => onChange(Number(e.target.value))}
        className="h-1.5 w-full cursor-pointer appearance-none rounded-lg bg-slate-800 accent-cyan-400"
      />
      <p className="text-[11px] leading-snug text-slate-400">{help}</p>
    </div>
  );
}

export function SimulatorPage() {
  const [params, setParams] = useState<SimulatorRequest>(DEFAULT_SIMULATOR_REQUEST);
  const [experience, setExperience] = useState<ExperienceLevel>("explorer");
  const [result, setResult] = useState<SimulatorResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      setLoading(true);
      setError(null);
      fetch(`${API_BASE_URL}/api/v2/simulator/simulate`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(params),
        signal: controller.signal,
      })
        .then(async (res) => {
          if (!res.ok) {
            const text = await res.text();
            throw new Error(`API error (${res.status}): ${text}`);
          }
          return (await res.json()) as SimulatorResponse;
        })
        .then((data) => {
          setResult(data);
          setLoading(false);
        })
        .catch((err) => {
          if (controller.signal.aborted) return;
          setLoading(false);
          setError(
            err instanceof Error
              ? err.message
              : "Unable to reach V2 simulator API.",
          );
        });
    }, 80);

    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [params]);

  const update = <K extends keyof SimulatorRequest>(key: K, value: SimulatorRequest[K]) => {
    setParams((prev) => ({ ...prev, [key]: value }));
  };

  return (
    <div className="mx-auto max-w-6xl px-6 py-10">
      {/* Header & Experience Toggle */}
      <div className="flex flex-col justify-between gap-4 border-b border-slate-800 pb-6 md:flex-row md:items-end">
        <div>
          <div className="inline-flex items-center gap-2 text-xs font-medium text-cyan-300">
            <Radio className="h-3.5 w-3.5" />
            TARVYOM V2 · Interactive Link Workbench
          </div>
          <h1 className="mt-1 text-2xl font-semibold text-white sm:text-3xl">
            RF–FSO Hybrid Link Simulator
          </h1>
          <p className="mt-1 text-sm text-slate-400">
            Evaluate effective SNR, theoretical coherent BPSK/AWGN BER, and adaptive switching with hysteresis.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <div className="inline-flex rounded-lg border border-slate-800 bg-[#0B1120] p-1">
            <button
              type="button"
              onClick={() => setExperience("explorer")}
              className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-medium transition ${
                experience === "explorer"
                  ? "border border-cyan-500/30 bg-blue-600/20 text-cyan-300"
                  : "text-slate-400 hover:text-slate-200"
              }`}
            >
              <Compass className="h-3.5 w-3.5" />
              Explorer
            </button>
            <button
              type="button"
              onClick={() => setExperience("research")}
              className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-medium transition ${
                experience === "research"
                  ? "border border-cyan-500/30 bg-blue-600/20 text-cyan-300"
                  : "text-slate-400 hover:text-slate-200"
              }`}
            >
              <FlaskConical className="h-3.5 w-3.5" />
              Research
            </button>
          </div>

          <button
            type="button"
            onClick={() => setParams(DEFAULT_SIMULATOR_REQUEST)}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs font-medium text-slate-200 transition hover:border-slate-600 hover:bg-slate-800"
          >
            <RotateCcw className="h-3.5 w-3.5" />
            Reset Defaults
          </button>
        </div>
      </div>

      {/* Main Grid */}
      <div className="mt-8 grid gap-8 lg:grid-cols-12">
        {/* Controls Column */}
        <aside className="space-y-6 lg:col-span-4">
          {/* Mode Selector */}
          <div className="rounded-xl border border-slate-800 bg-[#0B1120]/80 p-5">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
              Communication Mode
            </h2>
            <div className="mt-3 grid grid-cols-3 gap-2">
              {(
                [
                  ["RF_ONLY", "RF Only"],
                  ["FSO_ONLY", "FSO Only"],
                  ["HYBRID", "Hybrid"],
                ] as [SimulationMode, string][]
              ).map(([value, label]) => (
                <button
                  key={value}
                  type="button"
                  onClick={() => update("mode", value)}
                  className={`rounded-lg border px-2 py-2 text-xs font-medium transition ${
                    params.mode === value
                      ? "border-cyan-500/50 bg-cyan-500/15 text-cyan-200"
                      : "border-slate-800 bg-[#060911] text-slate-400 hover:text-slate-200"
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>
          </div>

          {/* RF Parameters */}
          <div className="space-y-4 rounded-xl border border-slate-800 bg-[#0B1120]/80 p-5">
            <div className="flex items-center justify-between">
              <h2 className="text-xs font-semibold uppercase tracking-wider text-blue-300">
                RF Channel Parameters
              </h2>
              <label className="inline-flex cursor-pointer items-center gap-2 text-xs text-slate-300">
                <input
                  type="checkbox"
                  checked={params.rf_available}
                  onChange={(e) => update("rf_available", e.target.checked)}
                  className="accent-blue-500"
                />
                Available
              </label>
            </div>

            <SliderControl
              label="RF Nominal SNR"
              value={params.rf_snr_db}
              min={-5}
              max={35}
              unit="dB"
              help="Baseline RF link signal-to-noise ratio before rain/path fade."
              onChange={(v) => update("rf_snr_db", v)}
            />

            {experience === "research" && (
              <SliderControl
                label="RF Attenuation"
                value={params.rf_attenuation_db}
                min={0}
                max={25}
                unit="dB"
                help="Additional RF rain fade or atmospheric attenuation subtracted from nominal SNR."
                onChange={(v) => update("rf_attenuation_db", v)}
              />
            )}
          </div>

          {/* FSO Parameters */}
          <div className="space-y-4 rounded-xl border border-slate-800 bg-[#0B1120]/80 p-5">
            <div className="flex items-center justify-between">
              <h2 className="text-xs font-semibold uppercase tracking-wider text-cyan-300">
                FSO Optical Parameters
              </h2>
              <label className="inline-flex cursor-pointer items-center gap-2 text-xs text-slate-300">
                <input
                  type="checkbox"
                  checked={params.fso_available}
                  onChange={(e) => update("fso_available", e.target.checked)}
                  className="accent-cyan-400"
                />
                Available
              </label>
            </div>

            <SliderControl
              label="FSO Clear-Sky SNR"
              value={params.fso_snr_db}
              min={0}
              max={50}
              unit="dB"
              help="Nominal optical receiver SNR under clear-sky conditions."
              onChange={(v) => update("fso_snr_db", v)}
            />

            <SliderControl
              label="Cloud Attenuation"
              value={params.fso_cloud_attenuation_db}
              min={0}
              max={30}
              unit="dB"
              help="Modelled optical attenuation caused by liquid-water cloud cover."
              onChange={(v) => update("fso_cloud_attenuation_db", v)}
            />

            {experience === "research" && (
              <SliderControl
                label="Atmospheric Loss"
                value={params.fso_atmospheric_loss_db}
                min={0}
                max={25}
                unit="dB"
                help="Aerosol, molecular scattering, and background atmospheric loss."
                onChange={(v) => update("fso_atmospheric_loss_db", v)}
              />
            )}
          </div>

          {/* Adaptive Switching (Research Mode) */}
          {experience === "research" && (
            <div className="space-y-4 rounded-xl border border-slate-800 bg-[#0B1120]/80 p-5">
              <h2 className="text-xs font-semibold uppercase tracking-wider text-amber-300">
                Adaptive Switching Policy
              </h2>

              <SliderControl
                label="FSO Switching Threshold"
                value={params.switching_threshold_db}
                min={0}
                max={25}
                unit="dB"
                help="Minimum FSO effective SNR required to select FSO."
                onChange={(v) => update("switching_threshold_db", v)}
              />

              <SliderControl
                label="Hysteresis Margin"
                value={params.hysteresis_margin_db}
                min={0}
                max={8}
                step={0.5}
                unit="dB"
                help="Deadband margin to prevent rapid ping-pong switching."
                onChange={(v) => update("hysteresis_margin_db", v)}
              />

              <SliderControl
                label="Min Link Hold Time"
                value={params.min_hold_time_s}
                min={0}
                max={30}
                step={1}
                unit="s"
                help="Minimum dwell duration before a switch is permitted."
                onChange={(v) => update("min_hold_time_s", v)}
              />

              <div className="grid grid-cols-2 gap-3 pt-1">
                <div>
                  <label className="block text-[11px] text-slate-400">Prior Link</label>
                  <select
                    value={params.current_link ?? "NONE"}
                    onChange={(e) =>
                      update(
                        "current_link",
                        e.target.value === "NONE" ? null : (e.target.value as "RF" | "FSO"),
                      )
                    }
                    className="mt-1 w-full rounded-lg border border-slate-700 bg-[#060911] px-2.5 py-1.5 text-xs text-slate-200"
                  >
                    <option value="RF">RF</option>
                    <option value="FSO">FSO</option>
                    <option value="NONE">None</option>
                  </select>
                </div>
                <div>
                  <label className="block text-[11px] text-slate-400">Hold Elapsed (s)</label>
                  <input
                    type="number"
                    min={0}
                    max={3600}
                    value={params.hold_elapsed_s}
                    onChange={(e) => update("hold_elapsed_s", Math.max(0, Number(e.target.value)))}
                    className="mt-1 w-full rounded-lg border border-slate-700 bg-[#060911] px-2.5 py-1.5 text-xs text-slate-200"
                  />
                </div>
              </div>
            </div>
          )}
        </aside>

        {/* Results Column */}
        <section className="space-y-6 lg:col-span-8">
          {error && (
            <div className="flex items-start gap-3 rounded-xl border border-amber-500/40 bg-amber-500/10 p-4 text-sm text-amber-200">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" />
              <div>
                <p className="font-medium">Simulator API unavailable</p>
                <p className="mt-0.5 text-xs text-amber-200/80">{error}</p>
              </div>
            </div>
          )}

          {result && (
            <>
              {/* Decision Summary Card */}
              <div className="rounded-xl border border-slate-800 bg-[#0B1120]/90 p-6">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div className="flex items-center gap-3">
                    <span className="text-xs font-medium uppercase tracking-wider text-slate-400">
                      Selected Link
                    </span>
                    <span
                      className={`rounded-full px-3 py-1 font-mono text-sm font-semibold ${
                        result.selected_link === "FSO"
                          ? "border border-cyan-400/40 bg-cyan-400/15 text-cyan-300"
                          : result.selected_link === "RF"
                            ? "border border-blue-400/40 bg-blue-500/15 text-blue-300"
                            : "border border-rose-400/40 bg-rose-500/15 text-rose-300"
                      }`}
                    >
                      {result.selected_link}
                    </span>
                    {loading && (
                      <span className="text-xs text-slate-500">Updating…</span>
                    )}
                  </div>

                  <span className="rounded border border-cyan-500/30 bg-cyan-500/10 px-2 py-0.5 font-mono text-[11px] text-cyan-300">
                    Provenance: {result.provenance}
                  </span>
                </div>

                <p className="mt-3 text-sm leading-relaxed text-slate-200">
                  {result.decision_reason}
                </p>

                <div className="mt-5 grid gap-4 border-t border-slate-800 pt-4 sm:grid-cols-3">
                  <div>
                    <div className="text-[11px] text-slate-400">Active Effective SNR</div>
                    <div className="mt-0.5 font-mono text-lg font-semibold text-white">
                      {result.selected_effective_snr_db !== null
                        ? `${result.selected_effective_snr_db.toFixed(2)} dB`
                        : "Outage"}
                    </div>
                  </div>
                  <div>
                    <div className="text-[11px] text-slate-400">
                      Theoretical BPSK BER
                    </div>
                    <div className="mt-0.5 font-mono text-lg font-semibold text-white">
                      {result.selected_theoretical_ber !== null
                        ? result.selected_theoretical_ber === 0 &&
                          result.selected_theoretical_log10_ber !== null
                          ? `10^(${result.selected_theoretical_log10_ber.toFixed(1)})`
                          : result.selected_theoretical_ber.toExponential(3)
                        : "—"}
                    </div>
                  </div>
                  <div>
                    <div className="text-[11px] text-slate-400">Switch Event</div>
                    <div className="mt-0.5 font-mono text-lg font-semibold text-white">
                      {result.switched ? "Switched" : "Held / Steady"}
                    </div>
                  </div>
                </div>
              </div>

              {/* Interactive Charts */}
              <SimulatorCharts
                result={result}
                thresholdDb={params.switching_threshold_db}
                currentCloudDb={params.fso_cloud_attenuation_db}
              />

              {/* Scientific Assumptions & Limitations */}
              <div className="rounded-xl border border-slate-800 bg-[#0B1120]/60 p-5">
                <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-slate-300">
                  <ShieldCheck className="h-4 w-4 text-cyan-400" />
                  Model Assumptions &amp; Limitations
                </div>
                <div className="mt-3 grid gap-2 text-xs text-slate-400 sm:grid-cols-2">
                  <div>
                    <span className="text-slate-300">Modulation: </span>
                    {result.assumptions.modulation}
                  </div>
                  <div>
                    <span className="text-slate-300">Channel: </span>
                    {result.assumptions.channel_model}
                  </div>
                </div>
                <p className="mt-2 text-xs text-slate-400">
                  <span className="text-slate-300">SNR → Eb/N0: </span>
                  {result.assumptions.snr_to_ebn0_assumption}
                </p>
                <ul className="mt-3 list-disc space-y-1 pl-4 text-xs text-slate-400">
                  {result.assumptions.limitations.map((item) => (
                    <li key={item}>{item}</li>
                  ))}
                </ul>
              </div>
            </>
          )}
        </section>
      </div>
    </div>
  );
}
