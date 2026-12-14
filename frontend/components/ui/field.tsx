"use client";

import { useId } from "react";
import { CircleAlert } from "lucide-react";
import { cn } from "@/lib/utils/cn";

export const controlClasses = cn(
  "type-body w-full rounded-sm border border-control bg-raised px-3 text-ink",
  "placeholder:text-muted transition-colors duration-(--duration-micro)",
  "disabled:cursor-not-allowed disabled:opacity-45",
  "aria-invalid:border-danger",
);

interface FieldProps {
  label: string;
  help?: string;
  error?: string;
  /** Receives the ids the control must reference. */
  children: (ids: {
    id: string;
    describedBy: string | undefined;
    invalid: boolean;
  }) => React.ReactNode;
}

/** Label above, help or error below, all wired to the control (DESIGN.md §6). */
export function Field({ label, help, error, children }: FieldProps) {
  const id = useId();
  const helpId = help ? `${id}-help` : undefined;
  const errorId = error ? `${id}-error` : undefined;
  const describedBy = [errorId, helpId].filter(Boolean).join(" ") || undefined;
  return (
    <div className="flex flex-col gap-1.5">
      <label htmlFor={id} className="type-label text-ink">
        {label}
      </label>
      {children({ id, describedBy, invalid: Boolean(error) })}
      {error ? (
        <p id={errorId} className="type-small text-danger flex items-center gap-1.5">
          <CircleAlert aria-hidden="true" className="size-4 shrink-0" strokeWidth={1.5} />
          {error}
        </p>
      ) : null}
      {help ? (
        <p id={helpId} className="type-small text-muted">
          {help}
        </p>
      ) : null}
    </div>
  );
}
