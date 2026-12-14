import { cn } from "@/lib/utils/cn";

/** `strong` is a structural ink rule; the default is a decorative hairline. */
export function Separator({ strong = false, className }: { strong?: boolean; className?: string }) {
  return strong ? (
    <hr className={cn("border-ink border-t", className)} />
  ) : (
    <hr aria-hidden="true" className={cn("border-rule border-t", className)} />
  );
}
