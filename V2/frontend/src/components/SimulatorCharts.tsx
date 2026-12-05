import type { SimulatorResponse } from "../types/simulator";

export function SimulatorCharts({
  result,
  thresholdDb,
  currentCloudDb,
}: {
  result: SimulatorResponse;
  thresholdDb: number;
  currentCloudDb: number;
}) {
  const snrMin = -10;
  const snrMax = 40;
  const toPercent = (val: number) =>
    Math.max(0, Math.min(100, ((val - snrMin) / (snrMax - snrMin)) * 100));

  // Cloud sweep SVG geometry
  const width = 520;
  const height = 220;
  const padL = 46;
  const padR = 16;
  const padT = 16;
  const padB = 34;
  const plotW = width - padL - padR;
  const plotH = height - padT - padB;

  const yMin = -15;
  const yMax = 35;
  const xPos = (cloud: number) => padL + (cloud / 25) * plotW;
  const yPos = (snr: number) =>
    padT + ((yMax - Math.max(yMin, Math.min(yMax, snr))) / (yMax - yMin)) * plotH;

  const rfLine = result.sweep
    .map((pt, i) => `${i === 0 ? "M" : "L"}${xPos(pt.cloud_attenuation_db).toFixed(1)},${yPos(pt.rf_effective_snr_db).toFixed(1)}`)
    .join(" ");

  const fsoLine = result.sweep
    .map((pt, i) => `${i === 0 ? "M" : "L"}${xPos(pt.cloud_attenuation_db).toFixed(1)},${yPos(pt.fso_effective_snr_db).toFixed(1)}`)
    .join(" ");

  const clampedCloud = Math.max(0, Math.min(25, currentCloudDb));
  const fsoDotY = yPos(result.fso.effective_snr_db);

  // BER bar helpers (log10 BER from -15 to 0)
  const berWidthPct = (log10Ber: number | null) => {
    if (log10Ber === null) return 0;
    const clamped = Math.max(-15, Math.min(0, log10Ber));
    // More negative = better (longer bar representing quality, or show error magnitude)
    return Math.max(4, ((15 + clamped) / 15) * 100);
  };

  return (
    <div className="grid gap-6 lg:grid-cols-2">
      {/* Effective SNR Comparison */}
      <div className="rounded-xl border border-slate-800 bg-[#0B1120]/80 p-5">
        <div className="flex items-center justify-between">
          <h3 className="text-sm font-semibold text-white">
            Effective Link Quality (SNR)
          </h3>
          <span className="font-mono text-[11px] text-slate-400">
            Threshold: {thresholdDb.toFixed(1)} dB
          </span>
        </div>

        <div className="mt-5 space-y-4">
          {/* RF Bar */}
          <div>
            <div className="mb-1.5 flex justify-between text-xs">
              <span className="text-blue-300">
                RF Effective SNR {!result.rf.available && "(Unavailable)"}
              </span>
              <span className="font-mono text-slate-200">
                {result.rf.effective_snr_db.toFixed(2)} dB
              </span>
            </div>
            <div className="relative h-3 w-full overflow-hidden rounded-full bg-slate-900">
              <div
                className={`h-full rounded-full transition-all ${
                  result.rf.available ? "bg-blue-500" : "bg-slate-700"
                }`}
                style={{ width: `${toPercent(result.rf.effective_snr_db)}%` }}
              />
              <div
                className="absolute top-0 bottom-0 w-0.5 bg-amber-400"
                style={{ left: `${toPercent(thresholdDb)}%` }}
                title={`Switching threshold (${thresholdDb} dB)`}
              />
            </div>
          </div>

          {/* FSO Bar */}
          <div>
            <div className="mb-1.5 flex justify-between text-xs">
              <span className="text-cyan-300">
                FSO Effective SNR {!result.fso.available && "(Unavailable)"}
              </span>
              <span className="font-mono text-slate-200">
                {result.fso.effective_snr_db.toFixed(2)} dB
              </span>
            </div>
            <div className="relative h-3 w-full overflow-hidden rounded-full bg-slate-900">
              <div
                className={`h-full rounded-full transition-all ${
                  result.fso.available ? "bg-cyan-400" : "bg-slate-700"
                }`}
                style={{ width: `${toPercent(result.fso.effective_snr_db)}%` }}
              />
              <div
                className="absolute top-0 bottom-0 w-0.5 bg-amber-400"
                style={{ left: `${toPercent(thresholdDb)}%` }}
                title={`Switching threshold (${thresholdDb} dB)`}
              />
            </div>
          </div>
        </div>

        {/* Theoretical BER Comparison */}
        <div className="mt-6 border-t border-slate-800 pt-4">
          <h4 className="text-xs font-semibold text-slate-300">
            Theoretical Coherent BPSK / AWGN BER (log10 scale)
          </h4>
          <div className="mt-3 space-y-2.5 text-xs">
            <div className="flex items-center gap-3">
              <span className="w-16 text-blue-300">RF</span>
              <div className="h-2 flex-1 rounded-full bg-slate-900">
                <div
                  className="h-full rounded-full bg-blue-500/80"
                  style={{ width: `${berWidthPct(result.rf.theoretical_log10_ber)}%` }}
                />
              </div>
              <span className="w-28 text-right font-mono text-slate-300">
                {result.rf.ber_underflowed
                  ? `10^(${result.rf.theoretical_log10_ber.toFixed(1)})`
                  : result.rf.theoretical_ber.toExponential(2)}
              </span>
            </div>

            <div className="flex items-center gap-3">
              <span className="w-16 text-cyan-300">FSO</span>
              <div className="h-2 flex-1 rounded-full bg-slate-900">
                <div
                  className="h-full rounded-full bg-cyan-400/80"
                  style={{ width: `${berWidthPct(result.fso.theoretical_log10_ber)}%` }}
                />
              </div>
              <span className="w-28 text-right font-mono text-slate-300">
                {result.fso.ber_underflowed
                  ? `10^(${result.fso.theoretical_log10_ber.toFixed(1)})`
                  : result.fso.theoretical_ber.toExponential(2)}
              </span>
            </div>
          </div>
        </div>
      </div>

      {/* Cloud Attenuation Sweep Chart */}
      <div className="rounded-xl border border-slate-800 bg-[#0B1120]/80 p-5">
        <div className="flex items-center justify-between">
          <h3 className="text-sm font-semibold text-white">
            Cloud Attenuation Sensitivity (0–25 dB)
          </h3>
          <span className="font-mono text-[11px] text-cyan-300">
            Current: {currentCloudDb.toFixed(1)} dB
          </span>
        </div>

        <svg
          viewBox={`0 0 ${width} ${height}`}
          className="mt-3 h-auto w-full"
          role="img"
          aria-label="Effective SNR versus cloud attenuation sweep"
        >
          {/* Grid lines */}
          {[-10, 0, 10, 20, 30].map((tick) => (
            <g key={tick}>
              <line
                x1={padL}
                y1={yPos(tick)}
                x2={width - padR}
                y2={yPos(tick)}
                stroke="#1E293B"
                strokeWidth="1"
              />
              <text
                x={padL - 8}
                y={yPos(tick) + 3}
                textAnchor="end"
                fill="#64748B"
                fontSize="10"
                fontFamily="monospace"
              >
                {tick}
              </text>
            </g>
          ))}

          {/* Threshold line */}
          <line
            x1={padL}
            y1={yPos(thresholdDb)}
            x2={width - padR}
            y2={yPos(thresholdDb)}
            stroke="#F59E0B"
            strokeOpacity="0.6"
            strokeDasharray="4 4"
            strokeWidth="1"
          />

          {/* RF & FSO curves */}
          <path d={rfLine} fill="none" stroke="#3B82F6" strokeWidth="2" />
          <path d={fsoLine} fill="none" stroke="#22D3EE" strokeWidth="2" />

          {/* Current cloud operating marker */}
          <line
            x1={xPos(clampedCloud)}
            y1={padT}
            x2={xPos(clampedCloud)}
            y2={height - padB}
            stroke="#94A3B8"
            strokeOpacity="0.35"
            strokeDasharray="3 3"
          />
          <circle
            cx={xPos(clampedCloud)}
            cy={fsoDotY}
            r="4.5"
            fill="#22D3EE"
            stroke="#060911"
            strokeWidth="1.5"
          />

          {/* X-axis labels */}
          {[0, 5, 10, 15, 20, 25].map((tick) => (
            <text
              key={tick}
              x={xPos(tick)}
              y={height - 10}
              textAnchor="middle"
              fill="#64748B"
              fontSize="10"
              fontFamily="monospace"
            >
              {tick} dB
            </text>
          ))}
        </svg>

        <div className="mt-2 flex flex-wrap gap-4 text-[11px] text-slate-400">
          <span className="inline-flex items-center gap-1.5">
            <span className="h-0.5 w-3 bg-cyan-400" /> FSO Effective SNR
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-0.5 w-3 bg-blue-500" /> RF Effective SNR
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-0.5 w-3 border-t border-dashed border-amber-400" /> Switching Threshold
          </span>
        </div>
      </div>
    </div>
  );
}
