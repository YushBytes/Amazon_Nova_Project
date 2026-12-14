import { cn } from "@/lib/utils/cn";

/** Inline progress indicator for an explicit action. Decorative unless labelled. */
export function Spinner({ label, className }: { label?: string; className?: string }) {
  return (
    <span
      role={label ? "status" : undefined}
      className={cn("inline-flex items-center gap-2", className)}
    >
      <svg
        aria-hidden="true"
        viewBox="0 0 16 16"
        className="size-4 animate-spin motion-reduce:animate-none"
        fill="none"
      >
        <circle
          cx="8"
          cy="8"
          r="6.5"
          stroke="currentColor"
          strokeOpacity="0.25"
          strokeWidth="1.5"
        />
        <path d="M14.5 8A6.5 6.5 0 0 0 8 1.5" stroke="currentColor" strokeWidth="1.5" />
      </svg>
      {label ? <span className="type-small">{label}</span> : null}
    </span>
  );
}
