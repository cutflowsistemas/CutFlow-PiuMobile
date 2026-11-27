/** Marca do CutFlow (simbolo #i-mark do index.html), nas cores do tema. */
export function MarcaCutflow() {
  return (
    <svg viewBox="0 0 48 48" aria-hidden="true">
      <rect width="48" height="48" rx="12" fill="var(--cf-sf2)" />
      <path d="M32 16 40 24 32 32 24 24Z" fill="var(--cf-ac)" />
      <path d="M24 8 40 24 24 40 8 24ZM16 16 32 32M32 16 16 32" fill="none" stroke="var(--cf-tx)" strokeWidth="2.5" strokeLinejoin="round" />
      <g fill="var(--cf-tx)">
        <circle cx="16" cy="16" r="2.4" /><circle cx="32" cy="16" r="2.4" /><circle cx="16" cy="32" r="2.4" /><circle cx="32" cy="32" r="2.4" /><circle cx="24" cy="24" r="2.4" />
      </g>
    </svg>
  );
}
