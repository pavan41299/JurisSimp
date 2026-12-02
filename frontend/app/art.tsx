// Original illustrations, drawn for this app. They are decorative, so screen
// readers skip them. They do not copy any court's building, emblem or branding.

const ICONS = {
  spark: "M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9zM19 16v5M16.5 18.5h5",
  book: "M4 19.5V5a2 2 0 0 1 2-2h14v14H6.5A2.5 2.5 0 0 0 4 19.5zM4 19.5A2.5 2.5 0 0 0 6.5 22H20v-5",
  folder: "M3 5h6l2 3h10v11H3z",
  scales: "M12 3v17M7 20h10M5 7h14M5 7l-3 7h6zM19 7l-3 7h6z",
  check: "M9 3h6v4H9zM9 5H5v16h14V5h-4M9 14l2 2 4-5",
  file: "M6 3h8l4 4v14H6zM14 3v4h4M9 12h6M9 16h6",
  question: "M4 4h16v13h-9l-5 4v-4H4zM10 8.6a2 2 0 1 1 2.7 1.9c-.5.2-.7.5-.7 1.2M12 14v.1",
  bulb: "M9 18h6M10 21h4M9 18c0-1.4-.4-2.2-1.3-3.1a6 6 0 1 1 8.6 0C15.4 15.8 15 16.6 15 18",
  gavel: "M11 4l7 7-4 4-7-7zM9.500 12.500L3 19M13 21h8",
  alert: "M12 3l10 18H2zM12 10v5M12 18v.1",
} as const;
export type IconName = keyof typeof ICONS;

export function Icon({ name, className = "size-5" }: { name: IconName; className?: string }) {
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true" className={`shrink-0 ${className}`} fill="none"
      stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <path d={ICONS[name]} />
    </svg>
  );
}

/** A marigold and mango-leaf garland, like those hung over a doorway. */
export function Toran() {
  return (
    <svg aria-hidden="true" width="100%" height="62" className="block">
      <defs>
        <pattern id="toran" width="120" height="62" patternUnits="userSpaceOnUse">
          <rect width="120" height="7" fill="#c2185b" />
          <path d="M0 7Q60 44 120 7" fill="none" stroke="#15753b" strokeWidth="3" />
          {[[18, 15], [39, 23], [60, 26], [81, 23], [102, 15]].map(([x, y], i) => (
            <g key={x}>
              <circle cx={x} cy={y} r="10" fill={i % 2 ? "#ff7a1a" : "#ffc22e"} />
              <circle cx={x} cy={y} r="5.5" fill={i % 2 ? "#ffc22e" : "#ff7a1a"} />
            </g>
          ))}
          {[0, 120].map((x) => (
            <g key={x}>
              <path d={`M${x} 6Q${x - 10} 28 ${x} 52Q${x + 10} 28 ${x} 6`} fill="#2e9e4f" />
              <path d={`M${x} 10V46`} stroke="#0c4d26" strokeWidth="1.5" />
              <circle cx={x} cy="54" r="6" fill="#e5398b" />
            </g>
          ))}
        </pattern>
      </defs>
      <rect width="100%" height="62" fill="url(#toran)" />
    </svg>
  );
}

function ScalesShape() {
  const pan = (x: number, side: string) => (
    <g className="scale-pan" style={{ transformOrigin: `${x}px 48px` }}>
      <path d={`M${x} 48L${x - 24} 108M${x} 48L${x + 24} 108`} stroke="#231557" strokeWidth="3" />
      <path d={`M${x - 28} 108H${x + 28}Q${x + 22} 132 ${x} 132Q${x - 22} 132 ${x - 28} 108Z`}
        fill={side === "left" ? "#e5398b" : "#0b8f8f"} stroke="#231557" strokeWidth="4" />
    </g>
  );
  return (
    <>
      <path d="M100 44V172" stroke="#231557" strokeWidth="13" strokeLinecap="round" />
      <path d="M100 44V172" stroke="#ffc22e" strokeWidth="6" strokeLinecap="round" />
      <path d="M56 188Q62 166 100 166T144 188Z" fill="#ff7a1a" stroke="#231557" strokeWidth="4" />
      <g className="scale-beam" style={{ transformOrigin: "100px 48px" }}>
        <path d="M34 48H166" stroke="#231557" strokeWidth="13" strokeLinecap="round" />
        <path d="M34 48H166" stroke="#ffc22e" strokeWidth="6" strokeLinecap="round" />
        {pan(34, "left")}
        {pan(166, "right")}
      </g>
      <circle cx="100" cy="40" r="13" fill="#c2185b" stroke="#231557" strokeWidth="4" />
    </>
  );
}

/** Rocks only while something is loading or being processed. */
export function ScalesArt({ busy = false, className = "" }: { busy?: boolean; className?: string }) {
  return (
    <svg viewBox="0 0 200 196" aria-hidden="true" fill="none"
      className={`${busy ? "scales-busy" : ""} ${className}`}>
      <ScalesShape />
    </svg>
  );
}

function Kite({ x, y, a, b, tilt }: { x: number; y: number; a: string; b: string; tilt: number }) {
  return (
    <g transform={`translate(${x} ${y}) rotate(${tilt})`}>
      <path d="M0 26Q14 46 2 62T10 96" stroke="#231557" strokeWidth="1.5" fill="none" />
      <path d="M0-28L24 0 0 28-24 0Z" fill={a} />
      <path d="M0-28L24 0H0ZM0 28L-24 0H0Z" fill={b} />
      <path d="M-7 36L0 27 7 36Z" fill={b} />
    </g>
  );
}

export function CourtScene({ className = "" }: { className?: string }) {
  return (
    <svg viewBox="0 0 560 370" aria-hidden="true" fill="none" className={`hero-scales ${className}`}>
      <circle cx="446" cy="82" r="50" fill="#ffc22e" />
      <g stroke="#ffc22e" strokeWidth="8" strokeLinecap="round">
        {Array.from({ length: 12 }, (_, i) => (
          <path key={i} d="M446 18V6" transform={`rotate(${i * 30} 446 82)`} />
        ))}
      </g>
      <g fill="#fff">
        <path d="M44 138a20 20 0 0 1 22-28a28 28 0 0 1 52 4a18 18 0 0 1 8 34H50z" />
        <path d="M372 152a15 15 0 0 1 16-21a21 21 0 0 1 39 3a14 14 0 0 1 6 26h-56z" />
      </g>
      <Kite x={172} y={66} a="#e5398b" b="#ffc22e" tilt={-14} />
      <Kite x={352} y={58} a="#15753b" b="#ff7a1a" tilt={16} />
      <path d="M0 370Q70 318 280 318T560 370Z" fill="#2e9e4f" />
      {[[54, 250], [502, 246]].map(([x, y]) => (
        <g key={x}>
          <path d={`M${x} ${y}V338`} stroke="#8a4b2a" strokeWidth="12" strokeLinecap="round" />
          <circle cx={x} cy={y - 20} r="38" fill="#15753b" />
          <circle cx={x - 24} cy={y + 8} r="25" fill="#2e9e4f" />
          <circle cx={x + 23} cy={y + 6} r="26" fill="#1f8a45" />
        </g>
      ))}

      <rect x="128" y="198" width="304" height="124" fill="#f2784b" />
      <rect x="114" y="184" width="332" height="20" rx="4" fill="#ffe3b0" />
      <rect x="226" y="148" width="108" height="38" fill="#ffe3b0" />
      {[240, 264, 288, 312].map((x) => (
        <rect key={x} x={x} y="158" width="9" height="22" rx="4.5" fill="#f2784b" />
      ))}
      <rect x="216" y="142" width="128" height="10" rx="4" fill="#c2185b" />
      <path d="M222 142C214 92 258 86 280 56C302 86 346 92 338 142Z" fill="#0b8f8f" />
      <path d="M280 56C268 88 262 108 262 142H298C298 108 292 88 280 56Z" fill="#37b7b0" />
      <path d="M280 58V34" stroke="#231557" strokeWidth="4" strokeLinecap="round" />
      <circle cx="280" cy="32" r="7" fill="#ffc22e" />
      {[160, 400].map((x) => (
        <g key={x}>
          <path d={`M${x - 18} 184V158M${x + 18} 184V158M${x} 184V158`} stroke="#ffe3b0" strokeWidth="7" />
          <rect x={x - 28} y="150" width="56" height="9" rx="4" fill="#c2185b" />
          <path d={`M${x - 22} 150Q${x - 22} 126 ${x} 114Q${x + 22} 126 ${x + 22} 150Z`} fill="#ff7a1a" />
          <circle cx={x} cy="112" r="5" fill="#ffc22e" />
        </g>
      ))}
      {[145, 187, 355, 397].map((x) => (
        <g key={x} fill="#ffe3b0">
          <rect x={x} y="212" width="18" height="102" />
          <rect x={x - 4} y="204" width="26" height="9" rx="3" />
          <rect x={x - 4} y="311" width="26" height="9" rx="3" />
        </g>
      ))}
      <path d="M234 322V258Q234 226 280 210Q326 226 326 258V322Z" fill="#ffe3b0" />
      <path d="M245 322V262Q245 236 280 223Q315 236 315 262V322Z" fill="#231557" />
      <path d="M280 224V322" stroke="#6d28b5" strokeWidth="3" />
      <rect x="110" y="320" width="340" height="12" fill="#ffe3b0" />
      <rect x="92" y="332" width="376" height="12" fill="#ffd089" />
      <rect x="74" y="344" width="412" height="13" fill="#f6b25e" />

      <svg x="378" y="196" width="170" height="166" viewBox="0 0 200 196"><ScalesShape /></svg>
      <g transform="translate(92 318) rotate(-28)">
        <rect x="-8" y="-6" width="92" height="12" rx="6" fill="#8a4b2a" stroke="#231557" strokeWidth="3" />
        <rect x="-38" y="-32" width="38" height="64" rx="8" fill="#b45a2c" stroke="#231557" strokeWidth="4" />
        <path d="M-38-16H0M-38 16H0" stroke="#ffc22e" strokeWidth="6" />
      </g>
      <rect x="18" y="350" width="104" height="14" rx="7" fill="#8a4b2a" stroke="#231557" strokeWidth="3" />
    </svg>
  );
}

const O = { stroke: "#231557", strokeWidth: 3.5, strokeLinejoin: "round" as const };

const SCENES = {
  books: (
    <>
      <path d="M8 138H218" stroke="#8a4b2a" strokeWidth="12" strokeLinecap="round" />
      {([[22, 46, 26, "#c2185b"], [50, 30, 30, "#ffc22e"], [82, 54, 22, "#0b8f8f"],
        [106, 22, 32, "#6d28b5"]] as const).map(([x, y, w, c]) => (
          <g key={x}>
            <rect x={x} y={y} width={w} height={132 - y} rx="4" fill={c} {...O} />
            <path d={`M${x + 5} ${y + 15}H${x + w - 5}M${x + 5} 116H${x + w - 5}`}
              stroke="#fff" strokeWidth="4" />
          </g>
        ))}
      <rect x="148" y="40" width="26" height="92" rx="4" fill="#ff7a1a" {...O} />
      <path d="M153 56H169M153 114H169" stroke="#fff" strokeWidth="4" />
      <circle cx="200" cy="118" r="14" fill="#2e9e4f" {...O} />
      <path d="M200 104Q202 94 212 94" {...O} />
    </>
  ),
  folders: (
    <>
      <path d="M26 48H82L94 62H196V130H26Z" fill="#0b8f8f" {...O} />
      <path d="M50 14H168V98H50Z" fill="#fff" {...O} />
      <path d="M66 32H150M66 48H138" stroke="#e5398b" strokeWidth="6" strokeLinecap="round" />
      <path d="M14 72H208L194 140H28Z" fill="#ffc22e" {...O} />
      <path d="M72 92H150V118H72Z" fill="#fff" {...O} />
      <path d="M84 105H138" stroke="#0b8f8f" strokeWidth="5" strokeLinecap="round" />
      <path d="M180 72V140" stroke="#c2185b" strokeWidth="8" />
      <circle cx="180" cy="106" r="9" fill="#e5398b" {...O} />
    </>
  ),
  lawbook: (
    <>
      <path d="M112 46Q68 22 16 38V130Q68 114 112 138Q156 114 208 130V38Q156 22 112 46Z"
        fill="#c2185b" {...O} />
      <path d="M112 42Q72 20 28 32V118Q72 106 112 128Z" fill="#fff" {...O} />
      <path d="M112 42Q152 20 196 32V118Q152 106 112 128Z" fill="#fff6d8" {...O} />
      <path d="M44 52Q70 48 96 60M44 70Q70 66 96 78M44 88Q70 84 96 96"
        stroke="#0b8f8f" strokeWidth="5" strokeLinecap="round" />
      <svg x="124" y="38" width="62" height="66" viewBox="0 0 200 196"><ScalesShape /></svg>
    </>
  ),
  inspect: (
    <>
      <path d="M34 10H120L148 38V142H34Z" fill="#fff" {...O} />
      <path d="M120 10V38H148Z" fill="#ffc22e" {...O} />
      <path d="M52 52H126M52 70H100M52 88H92M52 106H92"
        stroke="#0b8f8f" strokeWidth="6" strokeLinecap="round" />
      <path d="M168 124L196 142" stroke="#231557" strokeWidth="17" strokeLinecap="round" />
      <path d="M168 124L196 142" stroke="#e5398b" strokeWidth="10" strokeLinecap="round" />
      <circle cx="142" cy="98" r="35" fill="#bff0ff" stroke="#231557" strokeWidth="6" />
      <path d="M126 88H158M126 100H158M126 112H148" stroke="#15753b" strokeWidth="6" strokeLinecap="round" />
    </>
  ),
};
export type SceneName = keyof typeof SCENES;

export function Scene({ name, className = "" }: { name: SceneName; className?: string }) {
  return (
    <svg viewBox="0 0 226 152" aria-hidden="true" fill="none" className={className}>
      {SCENES[name]}
    </svg>
  );
}
