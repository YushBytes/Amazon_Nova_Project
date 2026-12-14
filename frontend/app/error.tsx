"use client";

import { ErrorState } from "@/components/ui/states";

/** Route-level error boundary. Never shows the error's message: it may carry internals. */
export default function RouteError({
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  return (
    <main
      id="main"
      tabIndex={-1}
      className="mx-auto max-w-(--container-prose) px-5 py-24 outline-none"
    >
      <ErrorState
        title="This page failed to load"
        description="Something went wrong while rendering it. Trying again is safe; nothing was changed."
        onRetry={reset}
      />
    </main>
  );
}
