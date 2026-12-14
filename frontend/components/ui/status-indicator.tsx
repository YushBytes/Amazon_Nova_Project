import { cn } from "@/lib/utils/cn";
import { toneFill, toneText, type Tone } from "./tone";

/** A square in the tone colour PLUS a word: colour is never the only signal. */
export function StatusIndicator({
  tone,
  label,
  size = "default",
  className,
}: {
  tone: Tone;
  label: string;
  /** `large` is for a summary line; `default` for table cells and lists. */
  size?: "default" | "large";
  className?: string;
}) {
  return (
    <span
      className={cn(
        "inline-flex items-center",
        size === "large" ? "type-h4 gap-2.5" : "type-data gap-2",
        toneText[tone],
        className,
      )}
    >
      <span
        aria-hidden="true"
        className={cn("shrink-0", size === "large" ? "size-2.5" : "size-2", toneFill[tone])}
      />
      {label}
    </span>
  );
}
