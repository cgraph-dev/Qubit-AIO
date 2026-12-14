import { useId } from "react";
import "@/styles/rail-light.css";

function Star() {
  return (
    <g className="qm-cut-star">
      <path fill="#f453c2" d="M-48 0L-6 -3L-12 -12L-1 -5L9 -21L5 -3L42 0L6 3L12 12L1 5L-9 21L-5 3Z" />
      <path fill="#fffeda" d="M-45 0L-3 -1.5L8 -19L2 -1L36 0L3 1L-8 19L-2 1Z" />
      <circle r="3" fill="white" />
    </g>
  );
}

// The crest and all seven plates share a clock. Keep the slash behind the
// live text, and send the return stroke back along the shorter lower rail.
export function RailLight({ masthead = false, panel = false }: { masthead?: boolean; panel?: boolean }) {
  const id = useId();
  const outline = panel ? "M1 63V1H319V63Z" : masthead
    ? "M101 90L138 54H643L693 104V272L662 302H137L102 272"
    : "M5 59V6H312L271 55H227L223 59H5";
  return (
    <g className="qm-rail-light" aria-hidden="true">
      <defs>
        <clipPath id={id}>
          <path d={panel ? outline : masthead
            ? "M130 53H643L693 104V272L662 302H135L107 272L205 185L185 105L105 90Z"
            : "M6 7H310L270 55H225L223 58H6Z"} />
        </clipPath>
        <radialGradient id={id + "-heat"}>
          <stop stopColor="white" />
          <stop offset=".25" stopColor="#fff49c" />
          <stop offset=".6" stopColor="#ff8500" stopOpacity=".76" />
          <stop offset="1" stopColor="#ff2764" stopOpacity="0" />
        </radialGradient>
      </defs>
      {masthead && <>
        <g transform="translate(121 174)">
          <g className="qm-charge">
            <circle r="102" fill={`url(#${id}-heat)`} />
            <path fill="#fff9cc" d="M-116 1L-12 -6L-51 -53L-5 -14L10 -97L9 -11L73 -56L18 -4L162 0L14 5L52 51L6 10L-7 91L-10 10L-71 46L-20 4Z" />
          </g>
          <circle className="qm-shock" r="77" fill="none" stroke="#fff4af" strokeWidth="5" strokeDasharray="99 8 22 4" />
        </g>
        <g transform="translate(402 176)">
          <g className="qm-eye-cut">
            <path fill="#15aeff" d="M-170 24L-16 -5L-36 -30L0 -12L30 -58L13 -12L224 -32L22 4L33 23L6 10L-25 53L-11 12Z" />
            <path fill="white" d="M-157 23L-6 -4L25 -51L7 -7L207 -30L7 5L-23 48L-5 7Z" />
          </g>
        </g>
      </>}
      <g clipPath={`url(#${id})`}>
        <g transform={masthead ? "scale(2.32 5.48)" : undefined}>
          <g className="qm-speed-cut">
            <path fill="#fa1879" opacity=".58" d="M-33 0H43L-14 64H-90Z" />
            <path fill="#ffe4fd" opacity=".42" d="M-6 0H24L-32 64H-62ZM31 0H37L-20 64H-26Z" />
            <path fill="white" d="M18 0H25L-29 64H-32ZM-98 9L54 6L23 10ZM-115 53L-18 51L16 54ZM-84 16L12 13L4 16ZM-99 44L-34 43L-39 45Z" />
            <path fill="#fff090" d="M-137 4H43L9 6ZM-123 58L-32 55L-5 59Z" />
          </g>
        </g>
      </g>
      <path d={outline} pathLength="100" fill="none" stroke="#fff5c3" className="qm-edge-cut" />
      <g transform={masthead ? "translate(643 55) scale(2.2)" : "translate(286 18)"}>
        <Star />
        <path className="qm-shards" fill="#ffef82" d="M-50 -7L-25 -5L-37 -2ZM-28 23L-12 9L-17 17ZM20 -11L9 -4L14 -10ZM13 7L31 17L22 16ZM-36 13L-31 17L-41 18Z" />
      </g>
    </g>
  );
}
