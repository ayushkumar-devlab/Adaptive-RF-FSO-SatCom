import { useState } from "react";

export type HistoricalChartPoint = {
  label: string;
  value: number | null;
  secondaryMin?: number | null;
  secondaryMax?: number | null;
};

export function HistoricalEra5Chart({
  title,
  unit,
  color,
  mode,
  points,
}: {
  title: string;
  unit: string;
  color: string;
  mode: "bar" | "line";
  points: HistoricalChartPoint[];
}) {
  const [hoveredIdx, setHoveredIdx] = useState<number | null>(null);

  const validValues = points
    .flatMap((p) => [p.value, p.secondaryMin ?? null, p.secondaryMax ?? null])
    .filter((v): v is number => v !== null && Number.isFinite(v));

  if (points.length === 0 || validValues.length === 0) {
    return (
      <div className="rounded-xl border border-slate-800 bg-[#0B1120]/80 p-5 text-sm text-slate-400">
        No valid points to display for {title}.
      </div>
    );
  }

  const width = 760;
  const height = 250;
  const padL = 62;
  const padR = 24;
  const padT = 20;
  const padB = 36;
  const plotW = width - padL - padR;
  const plotH = height - padT - padB;

  const rawMin = Math.min(...validValues);
  const rawMax = Math.max(...validValues);
  const yMin = mode === "bar" ? Math.min(0, rawMin) : rawMin - (rawMax - rawMin || 1) * 0.1;
  const yMax = rawMax + (rawMax - yMin || 1) * 0.12;
  const span = Math.max(1e-9, yMax - yMin);

  const xPos = (i: number) =>
    points.length === 1 ? padL + plotW / 2 : padL + (i / (points.length - 1)) * plotW;
  const yPos = (v: number) => padT + ((yMax - v) / span) * plotH;

  const formatNum = (v: number) => {
    if (Math.abs(v) > 0 && Math.abs(v) < 0.01) return v.toFixed(4);
    if (Math.abs(v) < 1) return v.toFixed(3);
    return v.toFixed(1);
  };

  const linePath = points
    .map((p, i) => (p.value !== null ? `${i === 0 ? "M" : "L"}${xPos(i).toFixed(1)},${yPos(p.value).toFixed(1)}` : ""))
    .filter(Boolean)
    .join(" ");

  const barW = Math.max(2, Math.min(36, (plotW / Math.max(1, points.length)) * 0.62));
  const activePoint = hoveredIdx !== null ? points[hoveredIdx] : points[points.length - 1];

  const labelStep = Math.max(1, Math.ceil(points.length / 7));

  return (
    <div className="rounded-xl border border-slate-800 bg-[#0B1120]/80 p-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="text-sm font-semibold text-white">{title}</h3>
          <p className="text-xs text-slate-400">Unit: {unit}</p>
        </div>
        {activePoint && (
          <div className="rounded-lg border border-slate-800 bg-[#060911] px-3 py-1.5 font-mono text-xs text-slate-200">
            <span className="text-slate-400">{activePoint.label}: </span>
            <span className="text-cyan-300">
              {activePoint.value !== null ? `${formatNum(activePoint.value)} ${unit}` : "Missing"}
            </span>
          </div>
        )}
      </div>

      <svg
        viewBox={`0 0 ${width} ${height}`}
        className="mt-3 h-auto w-full"
        role="img"
        aria-label={`${title} chart`}
        onMouseLeave={() => setHoveredIdx(null)}
      >
        {[0, 0.25, 0.5, 0.75, 1].map((frac) => {
          const y = padT + frac * plotH;
          const val = yMax - frac * span;
          return (
            <g key={frac}>
              <line x1={padL} y1={y} x2={width - padR} y2={y} stroke="#1E293B" strokeWidth="1" />
              <text x={padL - 8} y={y + 3} textAnchor="end" fill="#64748B" fontSize="10" fontFamily="monospace">
                {formatNum(val)}
              </text>
            </g>
          );
        })}

        {mode === "bar" ? (
          points.map((p, i) => {
            if (p.value === null) return null;
            const yVal = yPos(p.value);
            const yZero = yPos(Math.max(0, yMin));
            const h = Math.max(1, Math.abs(yZero - yVal));
            return (
              <rect
                key={`${p.label}-${i}`}
                x={xPos(i) - barW / 2}
                y={Math.min(yVal, yZero)}
                width={barW}
                height={h}
                rx={2}
                fill={color}
                fillOpacity={hoveredIdx === i ? 0.95 : 0.7}
                onMouseEnter={() => setHoveredIdx(i)}
              />
            );
          })
        ) : (
          <>
            {linePath && <path d={linePath} fill="none" stroke={color} strokeWidth="2" />}
            {points.map((p, i) => {
              if (p.value === null) return null;
              const showDot = points.length <= 48 || hoveredIdx === i;
              return (
                <g key={`${p.label}-${i}`}>
                  {showDot && (
                    <circle
                      cx={xPos(i)}
                      cy={yPos(p.value)}
                      r={hoveredIdx === i ? 4.5 : 3}
                      fill={color}
                    />
                  )}
                  <rect
                    x={xPos(i) - Math.max(3, plotW / points.length / 2)}
                    y={padT}
                    width={Math.max(6, plotW / points.length)}
                    height={plotH}
                    fill="transparent"
                    onMouseEnter={() => setHoveredIdx(i)}
                  />
                </g>
              );
            })}
          </>
        )}

        {points.map((p, i) => {
          if (i % labelStep !== 0 && i !== points.length - 1) return null;
          return (
            <text
              key={`lbl-${p.label}-${i}`}
              x={xPos(i)}
              y={height - 10}
              textAnchor="middle"
              fill="#64748B"
              fontSize="10"
              fontFamily="monospace"
            >
              {p.label.length > 10 ? p.label.slice(5, 13) : p.label}
            </text>
          );
        })}
      </svg>
    </div>
  );
}
