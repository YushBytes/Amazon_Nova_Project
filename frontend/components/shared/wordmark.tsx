import Link from "next/link";
import { cn } from "@/lib/utils/cn";

/** DESIGN.md §1: the red square plus "NovaFlow" in the display serif. */
export function Wordmark({ className, href = "/" }: { className?: string; href?: string }) {
  return (
    <Link
      href={href}
      className={cn(
        "inline-flex items-center gap-2.5 font-serif text-[1.375rem] leading-none font-medium",
        className,
      )}
    >
      <span aria-hidden="true" className="bg-accent size-[0.6em]" />
      NovaFlow
    </Link>
  );
}
