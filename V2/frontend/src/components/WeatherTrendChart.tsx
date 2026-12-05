import type { HourlyWeatherRecord } from "../types/weather";

export function WeatherTrendChart({
  records,
  selectedIndex,
  onSelectIndex,
}: {
  records: HourlyWeatherRecord[];
  selectedIndex: number;
  onSelectIndex: (idx: number) => void;
}) {
  if (records.length === 0) return null;

  const width = 680;
  const height = 210;
  const padL = 44;
  const padR = 44;
  const padT = 18;
  const padB = 30;
  const plotW = width - padL - padR;
  const plotH = height - padT - padB;

  const temps = records.map((r) => r.temperature_c).filter((v): v is number => v !== null);
  const tMin = temps.length ? Math.floor(Math.min(...temps) - 2) : 0;
  const tMax = temps.length ? Math.ceil(Math.max(...temps) + 2) : 40;

  const rains = records.map((r) => r.precipitation_mm_h ?? 0);
  const rMax = Math.max(2, Math.ceil(Math.max(...rains) * 1.2));

  const xPos = (idx: number) =>
    records.length === 1 ? padL + plotW / 2 : padL + (idx / (records.length - 1)) * plotW;
  const yTemp = (val: number) =>
    padT + ((tMax - val) / Math.max(1, tMax - tMin)) * plotH;
  const yRain = (val: number) =>
    padT + ((rMax - val) / Math.max(0.1, rMax)) * plotH;

  const tempPath = records
    .map((r, i) => (r.temperature_c !== null ? `${i === 0 ? "M" : "L"}${xPos(i).toFixed(1)},${yTemp(r.temperature_c).toFixed(1)}` : ""))
    .filter(Boolean)
    .join(" ");

  const barW = Math.max(2, Math.min(10, plotW / Math.max(1, records.length) - 1));
  const selX = xPos(Math.min(selectedIndex, records.length - 1));

  return (
    <div className="rounded-xl border border-slate-800 bg-[#0B1120]/80 p-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-sm font-semibold text-white">
          Hourly Temperature &amp; Precipitation Trend
        </h3>
        <span className="text-xs text-slate-400">
          Click any point or use the hour selector below to simulate that hour
        </span>
      </div>

      <svg viewBox={`0 0 ${width} ${height}`} className="mt-3 h-auto w-full" role="img" aria-label="Hourly temperature and precipitation trend">
        {[0, 0.5, 1].map((frac) => {
          const y = padT + frac * plotH;
          const tempLabel = (tMax - frac * (tMax - tMin)).toFixed(0);
          const rainLabel = (rMax - frac * rMax).toFixed(1);
          return (
            <g key={frac}>
              <line x1={padL} y1={y} x2={width - padR} y2={y} stroke="#1E293B" strokeWidth="1" />
              <text x={padL - 8} y={y + 3} textAnchor="end" fill="#64748B" fontSize="10" fontFamily="monospace">
                {tempLabel}°C
              </text>
              <text x={width - padR + 8} y={y + 3} textAnchor="start" fill="#38BDF8" fontSize="10" fontFamily="monospace">
                {rainLabel}mm
              </text>
            </g>
          );
        })}

        {/* Selected hour marker */}
        <line x1={selX} y1={padT} x2={selX} y2={height - padB} stroke="#22D3EE" strokeOpacity="0.45" strokeDasharray="3 3" />

        {/* Precipitation bars */}
        {records.map((r, i) => {
          const rain = r.precipitation_mm_h ?? 0;
          const barH = Math.max(0, height - padB - yRain(rain));
          return (
            <rect
              key={r.timestamp_utc}
              x={xPos(i) - barW / 2}
              y={yRain(rain)}
              width={barW}
              height={barH}
              fill={i === selectedIndex ? "#22D3EE" : "#3B82F6"}
              fillOpacity={i === selectedIndex ? 0.85 : 0.45}
              className="cursor-pointer"
              onClick={() => onSelectIndex(i)}
            />
          );
        })}

        {/* Temperature line */}
        {tempPath && <path d={tempPath} fill="none" stroke="#E2E8F0" strokeWidth="1.75" />}

        {/* Clickable hit targets */}
        {records.map((r, i) => (
          <circle
            key={`hit-${r.timestamp_utc}`}
            cx={xPos(i)}
            cy={r.temperature_c !== null ? yTemp(r.temperature_c) : height - padB}
            r={i === selectedIndex ? 4 : 3}
            fill={i === selectedIndex ? "#22D3EE" : "transparent"}
            className="cursor-pointer"
            onClick={() => onSelectIndex(i)}
          />
        ))}

        {/* Start & end labels */}
        <text x={padL} y={height - 8} textAnchor="start" fill="#64748B" fontSize="10" fontFamily="monospace">
          {records[0].timestamp_utc.slice(0, 13)}Z
        </text>
        <text x={width - padR} y={height - 8} textAnchor="end" fill="#64748B" fontSize="10" fontFamily="monospace">
          {records[records.length - 1].timestamp_utc.slice(0, 13)}Z
        </text>
      </svg>

      <div className="mt-2 flex flex-wrap gap-5 text-[11px] text-slate-400">
        <span className="inline-flex items-center gap-1.5">
          <span className="h-0.5 w-3 bg-slate-200" /> Temperature (°C)
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-xs bg-blue-500/60" /> Precipitation (mm/h)
        </span>
      </div>
    </div>
  );
}
