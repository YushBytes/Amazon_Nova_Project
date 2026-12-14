import { cn } from "@/lib/utils/cn";
import { toneBorder, toneText, type Tone } from "./tone";

export function Badge({
  tone = "neutral",
  children,
  className,
}: {
  tone?: Tone;
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <span
      className={cn(
        "type-caption inline-flex items-center rounded-sm border px-1.5 py-0.5",
        toneBorder[tone],
        toneText[tone],
        className,
      )}
    >
      {children}
    </span>
  );
}
