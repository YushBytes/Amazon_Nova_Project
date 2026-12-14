"use client";

import "./globals.css";

/** Last-resort boundary for errors in the root layout itself. */
export default function GlobalError({
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  return (
    <html lang="en">
      <body>
        <main className="mx-auto max-w-(--container-prose) px-5 py-24">
          <h1 className="type-h2">NovaFlow failed to load</h1>
          <p className="type-body text-ink-2 mt-4">Something went wrong. Trying again is safe.</p>
          <button
            type="button"
            onClick={reset}
            className="type-label bg-ink text-raised mt-6 h-10 px-4"
          >
            Try again
          </button>
        </main>
      </body>
    </html>
  );
}
