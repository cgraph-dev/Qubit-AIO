import "@/styles/rail-light.css";

// One path per bevel. Normalize the perimeter so all layers turn together.
// The halo reaches the corner first, then the narrow core and its short echo.
export function RailLight({ track, corner }: { track: string; corner: string }) {
  return (
    <g className="qm-rail-light" aria-hidden="true" fill="none" strokeLinecap="round">
      <path d={track} pathLength="100" className="qm-rail-light__halo" />
      <path d={track} pathLength="100" className="qm-rail-light__bloom" />
      <path d={track} pathLength="100" className="qm-rail-light__core" />
      <path d={track} pathLength="100" className="qm-rail-light__echo" />
      <g transform={corner}>
        <g className="qm-rail-light__flare">
          <path fill="#ff70d9" d="M-44 0L-4 -3L-9 -10L0 -4L10 -16L4 -2L31 0L4 2L8 9L0 4L-11 17L-4 2Z" />
          <path fill="white" d="M-42 0L-3 -1.6L8 -13L2 -1L28 0L2 1L-9 14L-2 1Z" />
          <circle r="2.6" fill="#ffffec" />
        </g>
      </g>
    </g>
  );
}
