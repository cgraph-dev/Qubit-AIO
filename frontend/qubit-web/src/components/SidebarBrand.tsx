import { RailLight } from "./RailLight";
/** One shared orbital mark for the expanded masthead and compact rail. */
export function OrbitAtom({ className = "" }: { className?: string }) {
  return (
    <i className={`qm-orbit ${className}`} aria-hidden="true">
      <i className="qm-orbit__rings"><i /><i /><i /></i>
    </i>
  );
}

export function SidebarBrand() {
  return (
    <span className="qm-visor" aria-hidden="true">
      <OrbitAtom />
      <svg className="qm-visor-trim" viewBox="0 0 742 351" focusable="false">
        <RailLight track="M103 89L139 54H644L694 105V272L663 302H136L102 274V263" corner="translate(646 55) scale(2.2)" />
      </svg>
      <svg viewBox="0 0 742 351" className="qm-blink">
        <path className="qm-blink__lid" fill="#fbe1e6" d="M317 228 Q370 154 489 132 Q370 154 317 228Z" />
        <path className="qm-blink__lash" fill="none" stroke="#1b081e" strokeWidth="9" strokeLinecap="round" d="M317 228 Q370 154 489 132" />
      </svg>
      <i className="qm-lens" />
    </span>
  );
}
