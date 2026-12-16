import { useEffect, useState } from "react";
import {
  Activity,
  Compass,
  Database,
  FlaskConical,
  Layers,
  Radio,
  Satellite,
  ShieldCheck,
} from "lucide-react";
import { OrbitalGraphic } from "./components/OrbitalGraphic";
import { ComparativeAnalysisPage } from "./pages/ComparativeAnalysisPage";
import { HistoricalLinkPerformancePage } from "./pages/HistoricalLinkPerformancePage";
import { HistoricalWeatherPage } from "./pages/HistoricalWeatherPage";
import { SimulatorPage } from "./pages/SimulatorPage";
import { WeatherPage } from "./pages/WeatherPage";

type ExperienceMode = "explorer" | "research";
type ActivePage = "overview" | "simulator" | "weather" | "explorer" | "link-performance" | "comparative";

type HealthState = {
  status: "checking" | "online" | "offline";
  detail: string;
};

const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL?.replace(/\/$/, "") || "http://127.0.0.1:8001";

const PROVENANCE_TAGS = [
  { label: "Observed", desc: "Ground-station & instrument measurements" },
  { label: "Reanalysis", desc: "ERA5 gridded historical meteorology" },
  { label: "Satellite-derived", desc: "NASA MODIS cloud & atmospheric products" },
  { label: "Modelled", desc: "ITU-R & physical propagation models" },
  { label: "Simulated", desc: "Controlled Monte Carlo link sweeps" },
  { label: "Forecast", desc: "Evaluated against persistence baselines" },
] as const;

const MODE_CONTENT: Record<
  ExperienceMode,
  {
    title: string;
    subtitle: string;
    audience: string;
    features: string[];
  }
> = {
  explorer: {
    title: "Explorer Mode",
    subtitle: "Intuitive atmospheric & link-switching exploration",
    audience: "Built for students, educators, and general users",
    features: [
      "Location-based weather and cloud-cover exploration",
      "Side-by-side RF vs. 1550 nm FSO link comparison",
      "Clear explanations of rain fade, cloud optical depth, and elevation angle",
      "Interactive pass geometry without overwhelming equations",
    ],
  },
  research: {
    title: "Research Mode",
    subtitle: "Rigorous link-budget, propagation & switching workbench",
    audience: "Built for ECE engineers and satellite communication researchers",
    features: [
      "Full RF/FSO link-budget and channel parameter controls",
      "ITU-R propagation and atmospheric attenuation modelling",
      "Adaptive switching policies benchmarked against persistence",
      "BER/SNR sweep analysis and exportable experiment runs",
    ],
  },
};

export default function App() {
  const [page, setPage] = useState<ActivePage>("overview");
  const [mode, setMode] = useState<ExperienceMode>("explorer");
  const [health, setHealth] = useState<HealthState>({
    status: "checking",
    detail: "Checking V2 API",
  });

  useEffect(() => {
    const controller = new AbortController();
    fetch(`${API_BASE_URL}/health`, { signal: controller.signal })
      .then(async (res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const data = (await res.json()) as { service?: string; version?: string };
        setHealth({
          status: "online",
          detail: `${data.service ?? "tarvyom-v2-api"} (${data.version ?? "v2"})`,
        });
      })
      .catch(() => {
        if (!controller.signal.aborted) {
          setHealth({
            status: "offline",
            detail: "API offline (start V2 backend on :8001)",
          });
        }
      });
    return () => controller.abort();
  }, []);

  const activeMode = MODE_CONTENT[mode];

  return (
    <div className="min-h-screen bg-[#060911] text-slate-100">
      {/* Top Navigation */}
      <header className="sticky top-0 z-30 border-b border-slate-800/80 bg-[#060911]/85 backdrop-blur-md">
        <div className="mx-auto flex max-w-6xl items-center justify-between px-6 py-4">
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg border border-cyan-500/30 bg-cyan-500/10 text-cyan-300">
              <Satellite className="h-5 w-5" />
            </div>
            <div>
              <span className="text-base font-semibold tracking-wider text-white">
                TARVYOM
              </span>
              <span className="ml-2 rounded border border-slate-700 bg-slate-900 px-1.5 py-0.5 font-mono text-[11px] text-cyan-300">
                V2
              </span>
            </div>
          </div>

          <nav className="flex items-center gap-5 text-sm text-slate-400">
            <button
              type="button"
              onClick={() => setPage("overview")}
              className={`transition hover:text-white ${
                page === "overview" ? "font-medium text-cyan-300" : ""
              }`}
            >
              Overview
            </button>
            <button
              type="button"
              onClick={() => setPage("simulator")}
              className={`transition hover:text-white ${
                page === "simulator" ? "font-medium text-cyan-300" : ""
              }`}
            >
              Simulator
            </button>
            <button
              type="button"
              onClick={() => setPage("weather")}
              className={`transition hover:text-white ${
                page === "weather" ? "font-medium text-cyan-300" : ""
              }`}
            >
              Weather
            </button>
            <button
              type="button"
              onClick={() => setPage("explorer")}
              className={`transition hover:text-white ${
                page === "explorer" ? "font-medium text-cyan-300" : ""
              }`}
            >
              Historical Explorer
            </button>
            <button
              type="button"
              onClick={() => setPage("link-performance")}
              className={`transition hover:text-white ${
                page === "link-performance" ? "font-medium text-cyan-300" : ""
              }`}
            >
              Link Performance
            </button>
            <button
              type="button"
              onClick={() => setPage("comparative")}
              className={`transition hover:text-white ${
                page === "comparative" ? "font-medium text-cyan-300" : ""
              }`}
            >
              Comparative
            </button>
            {page === "overview" && (
              <>
                <a href="#modes" className="hidden transition hover:text-white md:inline">
                  Modes
                </a>
                <a href="#integrity" className="hidden transition hover:text-white md:inline">
                  Data &amp; Integrity
                </a>
              </>
            )}
          </nav>

          <div
            className="flex items-center gap-2 rounded-full border border-slate-800 bg-[#0B1120] px-3 py-1.5 text-xs"
            title={health.detail}
          >
            <span
              className={`h-2 w-2 rounded-full ${
                health.status === "online"
                  ? "bg-cyan-400"
                  : health.status === "checking"
                    ? "bg-amber-400"
                    : "bg-slate-500"
              }`}
            />
            <span className="text-slate-300">
              {health.status === "online"
                ? "V2 API Connected"
                : health.status === "checking"
                  ? "Checking API"
                  : "Standalone Mode"}
            </span>
          </div>
        </div>
      </header>

      {page === "simulator" ? (
        <main>
          <SimulatorPage />
        </main>
      ) : page === "weather" ? (
        <main>
          <WeatherPage />
        </main>
      ) : page === "explorer" ? (
        <HistoricalWeatherPage apiBaseUrl={API_BASE_URL} />
      ) : page === "link-performance" ? (
        <HistoricalLinkPerformancePage apiBaseUrl={API_BASE_URL} />
      ) : page === "comparative" ? (
        <ComparativeAnalysisPage apiBaseUrl={API_BASE_URL} />
      ) : (
        <main className="mx-auto max-w-6xl px-6">
          {/* Hero */}
          <section className="grid items-center gap-12 py-16 lg:grid-cols-12 lg:py-24">
            <div className="space-y-6 lg:col-span-7">
              <div className="inline-flex items-center gap-2 rounded-full border border-cyan-500/25 bg-cyan-500/5 px-3.5 py-1 text-xs font-medium text-cyan-300">
                <Radio className="h-3.5 w-3.5" />
                Independent Version 2 Foundation
              </div>

              <h1 className="text-4xl font-semibold tracking-tight text-white sm:text-5xl">
                TARVYOM
              </h1>
              <p className="text-xl font-normal text-cyan-200/90 sm:text-2xl">
                Intelligent Links. Beyond Limits.
              </p>
              <p className="max-w-xl text-base leading-relaxed text-slate-400">
                A modular RF–FSO hybrid satellite communication platform designed for
                transparent atmospheric modelling, real meteorological data integration,
                and rigorous link-switching research.
              </p>

              <div className="flex flex-wrap gap-3 pt-2">
                <button
                  type="button"
                  onClick={() => setPage("simulator")}
                  className="inline-flex items-center gap-2 rounded-lg bg-cyan-500 px-4 py-2.5 text-sm font-medium text-slate-950 transition hover:bg-cyan-400"
                >
                  <Radio className="h-4 w-4" />
                  Launch Simulator
                </button>
                <a
                  href="#modes"
                  className="inline-flex items-center gap-2 rounded-lg border border-slate-700 bg-slate-900/70 px-4 py-2.5 text-sm font-medium text-slate-200 transition hover:border-slate-600 hover:bg-slate-900"
                >
                  <Compass className="h-4 w-4 text-cyan-400" />
                  Explore Modes
                </a>
                <a
                  href="#integrity"
                  className="inline-flex items-center gap-2 rounded-lg border border-slate-700 bg-slate-900/70 px-4 py-2.5 text-sm font-medium text-slate-200 transition hover:border-slate-600 hover:bg-slate-900"
                >
                  <ShieldCheck className="h-4 w-4 text-cyan-400" />
                  Scientific Integrity
                </a>
              </div>
            </div>

          <div className="lg:col-span-5">
            <OrbitalGraphic />
          </div>
        </section>

        {/* Explorer vs Research Mode */}
        <section id="modes" className="border-t border-slate-800/80 py-16">
          <div className="flex flex-col justify-between gap-6 sm:flex-row sm:items-end">
            <div>
              <h2 className="text-2xl font-semibold text-white">
                Two Purpose-Built Experiences
              </h2>
              <p className="mt-2 text-sm text-slate-400">
                Switch between intuitive exploration and full research link-budget control.
              </p>
            </div>

            <div
              className="inline-flex rounded-lg border border-slate-800 bg-[#0B1120] p-1"
              role="tablist"
              aria-label="Platform modes"
            >
              <button
                type="button"
                role="tab"
                aria-selected={mode === "explorer"}
                onClick={() => setMode("explorer")}
                className={`inline-flex items-center gap-2 rounded-md px-3.5 py-2 text-sm font-medium transition ${
                  mode === "explorer"
                    ? "bg-blue-600/20 text-cyan-300 border border-cyan-500/30"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                <Compass className="h-4 w-4" />
                Explorer Mode
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={mode === "research"}
                onClick={() => setMode("research")}
                className={`inline-flex items-center gap-2 rounded-md px-3.5 py-2 text-sm font-medium transition ${
                  mode === "research"
                    ? "bg-blue-600/20 text-cyan-300 border border-cyan-500/30"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                <FlaskConical className="h-4 w-4" />
                Research Mode
              </button>
            </div>
          </div>

          <div className="mt-8 rounded-2xl border border-slate-800 bg-[#0B1120]/80 p-8">
            <div className="flex flex-col gap-2 border-b border-slate-800 pb-6 sm:flex-row sm:items-center sm:justify-between">
              <div>
                <h3 className="text-xl font-semibold text-white">{activeMode.title}</h3>
                <p className="mt-1 text-sm text-cyan-300/90">{activeMode.subtitle}</p>
              </div>
              <span className="text-xs font-medium text-slate-400">
                {activeMode.audience}
              </span>
            </div>

            <ul className="mt-6 grid gap-4 sm:grid-cols-2">
              {activeMode.features.map((item) => (
                <li
                  key={item}
                  className="flex items-start gap-3 rounded-xl border border-slate-800/80 bg-[#060911]/60 p-4 text-sm text-slate-300"
                >
                  <Activity className="mt-0.5 h-4 w-4 shrink-0 text-cyan-400" />
                  <span>{item}</span>
                </li>
              ))}
            </ul>
          </div>
        </section>

        {/* Scientific Integrity */}
        <section id="integrity" className="border-t border-slate-800/80 py-16">
          <div className="max-w-2xl">
            <h2 className="text-2xl font-semibold text-white">
              Scientific Integrity &amp; Provenance
            </h2>
            <p className="mt-2 text-sm leading-relaxed text-slate-400">
              Every dataset and channel output in TARVYOM V2 is explicitly labelled by
              origin. Modelled or simulated values are never presented as measured
              satellite link performance.
            </p>
          </div>

          <div className="mt-8 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {PROVENANCE_TAGS.map((tag) => (
              <div
                key={tag.label}
                className="rounded-xl border border-slate-800 bg-[#0B1120]/60 p-5"
              >
                <span className="inline-block rounded border border-blue-500/30 bg-blue-500/10 px-2 py-0.5 font-mono text-xs text-cyan-300">
                  {tag.label}
                </span>
                <p className="mt-3 text-sm text-slate-300">{tag.desc}</p>
              </div>
            ))}
          </div>
        </section>

        {/* Architecture */}
        <section id="architecture" className="border-t border-slate-800/80 py-16">
          <div className="grid gap-6 md:grid-cols-2">
            <div className="rounded-xl border border-slate-800 bg-[#0B1120]/60 p-6">
              <div className="flex items-center gap-2.5 text-sm font-semibold text-white">
                <Layers className="h-4 w-4 text-cyan-400" />
                Independent V2 Stack
              </div>
              <p className="mt-3 text-sm leading-relaxed text-slate-400">
                Isolated under <code className="text-cyan-300">V2/</code> with its own
                React + TypeScript + Vite + Tailwind frontend and FastAPI + NumPy +
                SciPy backend, leaving Version 1 completely untouched.
              </p>
            </div>
            <div className="rounded-xl border border-slate-800 bg-[#0B1120]/60 p-6">
              <div className="flex items-center gap-2.5 text-sm font-semibold text-white">
                <Database className="h-4 w-4 text-blue-400" />
                Planned Data &amp; Propagation Integrations
              </div>
              <p className="mt-3 text-sm leading-relaxed text-slate-400">
                Designed for ERA5 reanalysis, NASA POWER meteorological feeds, NASA
                MODIS cloud products, and established ITU-R propagation models.
              </p>
            </div>
          </div>
        </section>
      </main>
      )}

      <footer className="border-t border-slate-800/80 py-8 text-center text-xs text-slate-500">
        TARVYOM V2 Foundation · Independent from V1 deployment
      </footer>
    </div>
  );
}
