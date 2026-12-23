export function Logo() {
  return (
    <span className="flex items-center gap-2.5 text-lg font-semibold tracking-tight">
      <svg viewBox="0 0 32 32" className="size-7" aria-hidden>
        <rect width="32" height="32" rx="8" className="fill-accent" />
        <path
          d="M10 8h5a8 8 0 0 1 0 16h-5z"
          fill="none"
          strokeWidth="3"
          strokeLinejoin="round"
          className="stroke-on-accent"
        />
        <circle cx="15" cy="16" r="2" className="fill-on-accent" />
      </svg>
      Dephus
    </span>
  );
}
