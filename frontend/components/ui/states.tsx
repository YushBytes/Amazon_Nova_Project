import { CircleAlert, Clock } from "lucide-react";
import { Button } from "./button";

// Three different components on purpose (DESIGN.md §6): "nothing here yet",
// "something went wrong" and "this is not built" must never look alike.

export function EmptyState({
  title,
  description,
  action,
}: {
  title: string;
  description: string;
  action?: React.ReactNode;
}) {
  return (
    <div className="flex flex-col items-start gap-3 py-8">
      <p className="type-h3">{title}</p>
      <p className="type-body text-ink-2 max-w-prose">{description}</p>
      {action}
    </div>
  );
}

interface ErrorStateProps {
  title: string;
  /** Plain words. Never raw exception text. */
  description: string;
  /** Only pass where retrying is safe (an idempotent read). */
  onRetry?: () => void;
  retrying?: boolean;
}

export function ErrorState({ title, description, onRetry, retrying = false }: ErrorStateProps) {
  return (
    <div
      role="alert"
      className="border-danger flex flex-col items-start gap-3 border-l-2 py-2 pl-4"
    >
      <p className="type-h4 text-danger flex items-center gap-2">
        <CircleAlert aria-hidden="true" className="size-5" strokeWidth={1.5} />
        {title}
      </p>
      <p className="type-body text-ink-2 max-w-prose">{description}</p>
      {onRetry ? (
        <Button variant="secondary" size="sm" onClick={onRetry} loading={retrying}>
          Retry
        </Button>
      ) : null}
    </div>
  );
}

export function UnavailableState({
  title,
  phase,
  description,
}: {
  title: string;
  phase: string;
  description: string;
}) {
  return (
    <div className="border-control flex flex-col items-start gap-3 border border-dashed p-6">
      <p className="type-caption text-muted flex items-center gap-2">
        <Clock aria-hidden="true" className="size-4" strokeWidth={1.5} />
        Not built yet · {phase}
      </p>
      <p className="type-h3">{title}</p>
      <p className="type-body text-ink-2 max-w-prose">{description}</p>
    </div>
  );
}
