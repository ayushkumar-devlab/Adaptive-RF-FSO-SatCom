import type { Era5LinkHourlyPoint, Era5LinkMonthlySummary } from "../types/weather";

type SeriesItem = {
  name: string;
  color: string;
  values: (number | null)[];
};

function MultiLineSvgChart({
  title,
  subtitle,
  unit,
  labels,
  series,
  referenceLine,
}: {
  title: string;
  subtitle: string;
  unit: string;
  labels: string[];
  series: SeriesItem[];
  referenceLine?: { value: number; label: string };
}) {
  const allVals = series
    .flatMap((s) => s.values)
    .filter((v): v is number => v !== null && Number.isFinite(v));
  if (referenceLine) allVals.push(referenceLine.value);

  if (labels.length === 0 || allVals.length === 0) {
    return (
      <div className="rounded-xl border border-slate-800 bg-[#0B1120]/80 p-5 text-sm text-slate-400">
        No valid points for {title}.
      </div>
    );
  }

  const width = 680;
  const height = 220;
  const padL = 54;
  const padR = 18;
  const padT = 18;
  const padB = 30;
  const plotW = width - padL - padR;
  const plotH = height - padT - padB;

  const rawMin = Math.min(...allVals);
  const rawMax = Math.max(...allVals);
  const pad = Math.max(0.5, (rawMax - rawMin) * 0.12);
  const yMin = rawMin - pad;
  const yMax = rawMax + pad;
  const span = Math.max(1e-6, yMax - yMin);

  const xPos = (i: number) =>
    labels.length === 1 ? padL + plotW / 2 : padL + (i / (labels.length - 1)) * plotW;
  const yPos = (v: number) => padT + ((yMax - v) / span) * plotH;
  const step = Math.max(1, Math.ceil(labels.length / 6));

  return (
    <div className="rounded-xl border border-slate-800 bg-[#0B1120]/80 p-5">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h3 className="text-sm font-semibold text-white">{title}</h3>
          <p className="text-xs text-slate-400">{subtitle} ({unit})</p>
        </div>
        <div className="flex flex-wrap items-center gap-3 text-xs">
          {series.map((s) => (
            <span key={s.name} className="inline-flex items-center gap-1.5 text-slate-300">
              <span className="h-2 w-2 rounded-full" style={{ backgroundColor: s.color }} />
              {s.name}
            </span>
          ))}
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
                {val.toFixed(1)}
              </text>
            </g>
          );
        })}

        {referenceLine && (
          <g>
            <line
              x1={padL}
              y1={yPos(referenceLine.value)}
              x2={width - padR}
              y2={yPos(referenceLine.value)}
              stroke="#F59E0B"
              strokeWidth="1.2"
              strokeDasharray="4 4"
            />
            <text
              x={width - padR - 4}
              y={yPos(referenceLine.value) - 4}
              textAnchor="end"
              fill="#F59E0B"
              fontSize="9.5"
              fontFamily="monospace"
            >
              {referenceLine.label}
            </text>
          </g>
        )}

        {series.map((s) => {
          const d = s.values
            .map((v, i) => (v !== null ? `${i === 0 ? "M" : "L"}${xPos(i).toFixed(1)},${yPos(v).toFixed(1)}` : ""))
            .filter(Boolean)
            .join(" ");
          return d ? <path key={s.name} d={d} fill="none" stroke={s.color} strokeWidth="1.8" /> : null;
        })}

        {labels.map((lbl, i) => {
          if (i % step !== 0 && i !== labels.length - 1) return null;
          return (
            <text
              key={`${lbl}-${i}`}
              x={xPos(i)}
              y={height - 8}
              textAnchor="middle"
              fill="#64748B"
              fontSize="10"
              fontFamily="monospace"
            >
              {lbl.length > 10 ? lbl.slice(5, 13) : lbl}
            </text>
          );
        })}
      </svg>
    </div>
  );
}

export function LinkAnalysisCharts({
  granularity,
  monthlySummaries,
  hourlyPoints,
  outageThresholdDb,
}: {
  granularity: "hourly" | "monthly";
  monthlySummaries: Era5LinkMonthlySummary[];
  hourlyPoints: Era5LinkHourlyPoint[];
  outageThresholdDb: number;
}) {
  const isHourly = granularity === "hourly" && hourlyPoints.length > 0;
  const labels = isHourly
    ? hourlyPoints.map((p) => p.timestamp_utc)
    : monthlySummaries.map((m) => m.month);

  return (
    <div className="grid gap-5 lg:grid-cols-2">
      {/* 1. RF and FSO attenuation */}
      <MultiLineSvgChart
        title="1. Modelled RF & FSO Attenuation"
        subtitle={isHourly ? "Hourly total RF (rain+gas) vs 1550 nm FSO cloud loss" : "Monthly mean attenuation"}
        unit="dB"
        labels={labels}
        series={[
          {
            name: "RF Total",
            color: "#60A5FA",
            values: isHourly
              ? hourlyPoints.map((p) => p.rf_total_attenuation_db)
              : monthlySummaries.map((m) => m.rf_attenuation_mean_db),
          },
          {
            name: "FSO Cloud",
            color: "#22D3EE",
            values: isHourly
              ? hourlyPoints.map((p) => p.fso_cloud_attenuation_db)
              : monthlySummaries.map((m) => m.fso_cloud_attenuation_mean_db),
          },
        ]}
      />

      {/* 2. Effective SNR */}
      <MultiLineSvgChart
        title="2. Modelled Effective SNR Comparison"
        subtitle="Clear-sky baseline minus modelled atmospheric attenuation"
        unit="dB"
        labels={labels}
        referenceLine={{ value: outageThresholdDb, label: `Outage ${outageThresholdDb} dB` }}
        series={[
          {
            name: "RF SNR",
            color: "#60A5FA",
            values: isHourly
              ? hourlyPoints.map((p) => p.rf_effective_snr_db)
              : monthlySummaries.map((m) => m.rf_effective_snr_mean_db),
          },
          {
            name: "FSO SNR",
            color: "#22D3EE",
            values: isHourly
              ? hourlyPoints.map((p) => p.fso_effective_snr_db)
              : monthlySummaries.map((m) => m.fso_effective_snr_mean_db),
          },
          {
            name: "Hybrid SNR",
            color: "#34D399",
            values: isHourly
              ? hourlyPoints.map((p) => p.hybrid_effective_snr_db)
              : monthlySummaries.map((m) => m.hybrid_effective_snr_mean_db),
          },
        ]}
      />

      {/* 3. Theoretical BER (log10 scale) */}
      <MultiLineSvgChart
        title="3. Theoretical Coherent BPSK/AWGN BER (Log Scale)"
        subtitle={
          isHourly
            ? "Hourly uncoded log10(BER); lower is better"
            : "Monthly log10(arithmetic mean BER) over valid hours; lower is better"
        }
        unit="log10(BER)"
        labels={labels}
        series={[
          {
            name: "RF log10(BER)",
            color: "#60A5FA",
            values: isHourly
              ? hourlyPoints.map((p) => p.rf_theoretical_log10_ber)
              : monthlySummaries.map((m) => m.rf_arithmetic_mean_log10_ber),
          },
          {
            name: "FSO log10(BER)",
            color: "#22D3EE",
            values: isHourly
              ? hourlyPoints.map((p) => p.fso_theoretical_log10_ber)
              : monthlySummaries.map((m) => m.fso_arithmetic_mean_log10_ber),
          },
          {
            name: "Hybrid log10(BER)",
            color: "#34D399",
            values: isHourly
              ? hourlyPoints.map((p) => p.hybrid_theoretical_log10_ber)
              : monthlySummaries.map((m) => m.hybrid_arithmetic_mean_log10_ber),
          },
        ]}
      />

      {/* 4. Hybrid Link-Selection Timeline */}
      <div className="rounded-xl border border-slate-800 bg-[#0B1120]/80 p-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="text-sm font-semibold text-white">4. Hybrid Link-Selection Timeline</h3>
            <p className="text-xs text-slate-400">
              {isHourly ? "Selected link per hour (FSO / RF / NONE)" : "Selected hours per month"}
            </p>
          </div>
          <div className="flex items-center gap-3 text-xs text-slate-300">
            <span className="inline-flex items-center gap-1"><span className="h-2.5 w-2.5 rounded-sm bg-cyan-400" /> FSO</span>
            <span className="inline-flex items-center gap-1"><span className="h-2.5 w-2.5 rounded-sm bg-blue-500" /> RF</span>
            <span className="inline-flex items-center gap-1"><span className="h-2.5 w-2.5 rounded-sm bg-rose-500" /> NONE</span>
          </div>
        </div>

        {isHourly ? (
          <div className="mt-4">
            <div className="flex h-10 w-full overflow-hidden rounded-lg border border-slate-800 bg-[#060911]">
              {hourlyPoints.map((p) => (
                <div
                  key={p.timestamp_utc}
                  title={`${p.timestamp_utc}: ${p.selected_link} (${p.decision_reason})`}
                  style={{ width: `${100 / hourlyPoints.length}%` }}
                  className={
                    p.selected_link === "FSO"
                      ? "bg-cyan-400/80"
                      : p.selected_link === "RF"
                        ? "bg-blue-500/80"
                        : "bg-rose-500/80"
                  }
                />
              ))}
            </div>
            <div className="mt-2 flex justify-between font-mono text-[11px] text-slate-400">
              <span>{hourlyPoints[0].timestamp_utc}</span>
              <span>{hourlyPoints[hourlyPoints.length - 1].timestamp_utc}</span>
            </div>
          </div>
        ) : (
          <div className="mt-4 space-y-2.5">
            {monthlySummaries.map((m) => {
              const total = Math.max(1, m.record_count);
              const fsoPct = (m.fso_selected_hours / total) * 100;
              const rfPct = (m.rf_selected_hours / total) * 100;
              const nonePct = (m.none_selected_hours / total) * 100;
              return (
                <div key={m.month} className="space-y-1">
                  <div className="flex justify-between font-mono text-xs text-slate-300">
                    <span>{m.month}</span>
                    <span>
                      FSO {m.fso_selected_hours}h · RF {m.rf_selected_hours}h · Switches {m.hybrid_switches}
                    </span>
                  </div>
                  <div className="flex h-3 w-full overflow-hidden rounded bg-[#060911]">
                    <div style={{ width: `${fsoPct}%` }} className="bg-cyan-400/85" />
                    <div style={{ width: `${rfPct}%` }} className="bg-blue-500/85" />
                    <div style={{ width: `${nonePct}%` }} className="bg-rose-500/85" />
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}
