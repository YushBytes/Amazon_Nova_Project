"use client";

import { useEffect } from "react";
import { usePathname, useRouter } from "next/navigation";
import { ErrorState } from "@/components/ui/states";
import { LoadingRegion, Skeleton } from "@/components/ui/skeleton";
import { describeError } from "@/lib/api/client";
import { signInHref } from "@/lib/navigation/safe-next";
import { useSession } from "./session";

/**
 * Shows its children only to a signed-in account. This is presentation, not
 * security: every API call is authorized by the server on its own, and this
 * guard never renders account data it has not received from that server.
 */
export function RequireSession({ children }: { children: React.ReactNode }) {
  const state = useSession();
  const router = useRouter();
  const pathname = usePathname();

  const signedOut = state.status === "signed-out";
  const reason = signedOut ? state.reason : null;
  useEffect(() => {
    if (signedOut) {
      const next = `${pathname}${window.location.search}`;
      router.replace(signInHref(next, reason ?? undefined));
    }
  }, [signedOut, reason, pathname, router]);

  if (state.status === "signed-in") return <>{children}</>;
  if (state.status === "unavailable") {
    return (
      <ErrorState
        title="Your session could not be checked"
        description={describeError(state.error, "Try again in a moment.")}
        onRetry={state.retry}
        retrying={state.retrying}
      />
    );
  }
  if (signedOut) {
    return (
      <p role="status" className="type-body text-ink-2">
        Redirecting to sign in…
      </p>
    );
  }
  return (
    <LoadingRegion label="Checking your session">
      <div className="flex flex-col gap-4">
        <Skeleton className="h-4 w-40" />
        <Skeleton className="h-10 w-72" />
        <Skeleton className="h-32 w-full" />
      </div>
    </LoadingRegion>
  );
}
