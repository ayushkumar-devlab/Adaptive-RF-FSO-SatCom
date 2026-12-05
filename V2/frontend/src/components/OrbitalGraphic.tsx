export function OrbitalGraphic() {
  return (
    <div className="relative flex items-center justify-center rounded-2xl border border-slate-800/80 bg-[#0B1120]/70 p-6">
      <svg
        viewBox="0 0 420 280"
        className="h-auto w-full max-w-[420px]"
        role="img"
        aria-label="Schematic of LEO satellite RF and optical link geometry over Earth"
      >
        <defs>
          <radialGradient id="earthGlow" cx="50%" cy="100%" r="70%">
            <stop offset="0%" stopColor="#1E3A8A" stopOpacity="0.45" />
            <stop offset="65%" stopColor="#0F172A" stopOpacity="0.9" />
            <stop offset="100%" stopColor="#060911" stopOpacity="1" />
          </radialGradient>
        </defs>

        {/* Orbital tracks */}
        <ellipse
          cx="210"
          cy="240"
          rx="188"
          ry="136"
          fill="none"
          stroke="#1E293B"
          strokeWidth="1.25"
          strokeDasharray="4 4"
        />
        <ellipse
          cx="210"
          cy="240"
          rx="156"
          ry="108"
          fill="none"
          stroke="#1D4ED8"
          strokeOpacity="0.35"
          strokeWidth="1"
        />

        {/* Earth limb */}
        <path
          d="M 48 250 A 210 210 0 0 1 372 250 Z"
          fill="url(#earthGlow)"
          stroke="#334155"
          strokeWidth="1.25"
        />

        {/* Atmospheric boundary arc */}
        <path
          d="M 62 232 A 225 225 0 0 1 358 232"
          fill="none"
          stroke="#38BDF8"
          strokeOpacity="0.28"
          strokeWidth="1.25"
          strokeDasharray="2 5"
        />

        {/* RF link beam */}
        <line
          x1="286"
          y1="82"
          x2="196"
          y2="210"
          stroke="#3B82F6"
          strokeOpacity="0.7"
          strokeWidth="2"
          strokeDasharray="5 4"
        />

        {/* FSO optical link beam */}
        <line
          x1="292"
          y1="86"
          x2="202"
          y2="210"
          stroke="#22D3EE"
          strokeOpacity="0.9"
          strokeWidth="1.5"
        />

        {/* Ground station node */}
        <circle cx="199" cy="212" r="4.5" fill="#E2E8F0" />
        <circle cx="199" cy="212" r="9" fill="none" stroke="#38BDF8" strokeOpacity="0.45" strokeWidth="1" />
        <text x="199" y="232" textAnchor="middle" fill="#94A3B8" fontSize="10" fontFamily="monospace">
          GROUND STATION
        </text>

        {/* Satellite node */}
        <g transform="translate(289, 82)">
          <rect x="-14" y="-3" width="9" height="6" rx="1" fill="#1D4ED8" stroke="#60A5FA" strokeWidth="0.8" />
          <rect x="5" y="-3" width="9" height="6" rx="1" fill="#1D4ED8" stroke="#60A5FA" strokeWidth="0.8" />
          <rect x="-4" y="-5" width="8" height="10" rx="1.5" fill="#E2E8F0" />
        </g>
        <text x="289" y="64" textAnchor="middle" fill="#CBD5E1" fontSize="10" fontFamily="monospace">
          LEO NODE
        </text>

        {/* Legend labels */}
        <g transform="translate(22, 24)">
          <line x1="0" y1="0" x2="18" y2="0" stroke="#22D3EE" strokeWidth="1.75" />
          <text x="24" y="3.5" fill="#94A3B8" fontSize="10">
            1550 nm FSO Optical
          </text>
          <line x1="0" y1="16" x2="18" y2="16" stroke="#3B82F6" strokeWidth="1.75" strokeDasharray="4 3" />
          <text x="24" y="19.5" fill="#94A3B8" fontSize="10">
            RF Ka/Ku Fallback
          </text>
        </g>
      </svg>
    </div>
  );
}
