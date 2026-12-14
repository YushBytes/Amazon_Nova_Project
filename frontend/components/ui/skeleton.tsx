import { cn } from "@/lib/utils/cn";

/** A placeholder block. Wrap a group of them in <LoadingRegion>. */
export function Skeleton({ className }: { className?: string }) {
  return (
    <div
      aria-hidden="true"
      className={cn("bg-sunken animate-pulse motion-reduce:animate-none", className)}
    />
  );
}

/** Marks a region as loading for assistive technology. */
export function LoadingRegion({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div aria-busy="true" role="status">
      <span className="sr-only">{label}</span>
      {children}
    </div>
  );
}
