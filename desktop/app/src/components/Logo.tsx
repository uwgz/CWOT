// CountWell One's animated logo (the website's _logo_anim.html): the check flies in, spins into the C, rests.
export default function Logo({ size = 40, label = "CountWell One", onClick }: { size?: number; label?: string; onClick?: () => void }) {
  return (
    <button type="button" className="cw-anim" style={{ width: size, height: size }} aria-label={label} title={label} onClick={onClick}>
      <svg viewBox="0 0 32 32" role="img" aria-hidden="true">
        <defs>
          <linearGradient id="cwAnimBg" x1="0" y1="0" x2="1" y2="1">
            <stop offset="0" stopColor="#17606b" />
            <stop offset="1" stopColor="#0a2a31" />
          </linearGradient>
          <clipPath id="cwAnimTile">
            <rect width="32" height="32" rx="8" />
          </clipPath>
        </defs>
        <rect className="cw-tile" width="32" height="32" rx="8" fill="url(#cwAnimBg)" />
        <g clipPath="url(#cwAnimTile)">
          <circle className="cw-glow" cx="16" cy="16" r="10" fill="#ffffff" />
          <g fill="none" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round">
            <path className="cw-c" d="M21.54 8.91A9 9 0 1 0 21.54 23.09" stroke="#ffffff" />
            <g className="cw-check">
              <path d="M10.6 16.6l3.6 3.6 9.6-9" stroke="#f5b229" />
            </g>
          </g>
        </g>
      </svg>
    </button>
  );
}
