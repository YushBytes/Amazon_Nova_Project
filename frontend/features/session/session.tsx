"use client";

import { createContext, useCallback, useContext, useMemo, useState } from "react";
import {
  MutationCache,
  QueryCache,
  QueryClient,
  QueryClientProvider,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { ApiError } from "@/lib/api/client";
import { getSession, signOut, type Session } from "@/lib/api/auth";
import { setCsrfToken } from "@/lib/api/csrf";

/*
 * Server state for the signed-in app.
 *
 * Cache isolation: every query that holds account data is keyed under
 * ["user", <account id>, ...] (see `userKey`). Ending a session cancels those
 * queries (aborting their requests) and removes them; starting one clears the
 * whole cache first. A response that arrives late from the previous session
 * is either aborted or lands under the previous account's key, which nothing
 * reads any more - it can never appear for the next account.
 *
 * Any 401 from an account query or mutation means the server no longer
 * accepts the session (expired, revoked, signed out elsewhere): the session
 * is ended here, once, and the guard sends the person to sign in.
 */

const SESSION_KEY = ["session"] as const;

export type EndReason = "expired" | "signed-out";

export function userKey(userId: string, ...parts: ReadonlyArray<unknown>) {
  return ["user", userId, ...parts] as const;
}

/** The server no longer accepts this browser's session. A wrong password at
 * sign-in is also a 401, but with code "invalid_credentials": not this. */
export function isUnauthorized(error: unknown): boolean {
  return (
    error instanceof ApiError &&
    error.status === 401 &&
    (error.code === undefined || error.code === "not_authenticated")
  );
}

function retryReads(failureCount: number, error: unknown): boolean {
  // Only transient failures are worth repeating, and only for reads.
  if (!(error instanceof ApiError)) return false;
  const transient = error.kind === "network" || error.kind === "timeout" || error.status === 503;
  return transient && failureCount < 2;
}

const EndReasonContext = createContext<{
  reason: EndReason | null;
  setReason: (reason: EndReason | null) => void;
} | null>(null);

function endSession(client: QueryClient, reason: EndReason, setReason: (r: EndReason) => void) {
  setCsrfToken(null);
  void client.cancelQueries({ queryKey: ["user"] });
  client.removeQueries({ queryKey: ["user"] });
  client.setQueryData(SESSION_KEY, null);
  setReason(reason);
}

export function AppProviders({ children }: { children: React.ReactNode }) {
  const [reason, setReason] = useState<EndReason | null>(null);
  const [client] = useState(() => {
    const onUnauthorized = (error: unknown) => {
      if (isUnauthorized(error)) endSession(client, "expired", setReason);
    };
    const client: QueryClient = new QueryClient({
      queryCache: new QueryCache({
        onError: (error, query) => {
          if (query.queryKey[0] === "user") onUnauthorized(error);
        },
      }),
      mutationCache: new MutationCache({ onError: onUnauthorized }),
      defaultOptions: {
        queries: { retry: retryReads, staleTime: 30_000, refetchOnWindowFocus: false },
        // Never retried automatically: creating or changing data twice is not
        // the same as once.
        mutations: { retry: false },
      },
    });
    return client;
  });
  const value = useMemo(() => ({ reason, setReason }), [reason]);
  return (
    <QueryClientProvider client={client}>
      <EndReasonContext.Provider value={value}>{children}</EndReasonContext.Provider>
    </QueryClientProvider>
  );
}

export type SessionState =
  | { status: "loading" }
  | { status: "signed-out"; reason: EndReason | null }
  | { status: "unavailable"; error: unknown; retry: () => void; retrying: boolean }
  | { status: "signed-in"; session: Session };

function useEndReason() {
  const context = useContext(EndReasonContext);
  if (!context) throw new Error("useSession must be used inside AppProviders");
  return context;
}

export function useSession(): SessionState {
  const { reason, setReason } = useEndReason();
  const client = useQueryClient();
  const query = useQuery({
    queryKey: SESSION_KEY,
    queryFn: async ({ signal }) => {
      try {
        const session = await getSession(signal);
        setCsrfToken(session.csrf_token);
        return session;
      } catch (error) {
        if (isUnauthorized(error)) {
          setCsrfToken(null);
          // Signed in a moment ago and refused now: the session ended
          // (revoked elsewhere, expired), which the sign-in page explains.
          if (client.getQueryData(SESSION_KEY)) {
            void client.cancelQueries({ queryKey: ["user"] });
            client.removeQueries({ queryKey: ["user"] });
            setReason("expired");
          }
          return null;
        }
        throw error;
      }
    },
    staleTime: Infinity,
    // A signed-in session is re-checked whenever the person returns to the
    // tab ("always": staleTime is Infinity, so plain `true` would never fire),
    // which is how a session revoked elsewhere is noticed. Anonymous visitors
    // are not re-asked: their answer cannot change until they sign in, and
    // each check would be another expected 401.
    refetchOnWindowFocus: (q) => (q.state.data != null ? "always" : false),
  });
  if (query.data) return { status: "signed-in", session: query.data };
  if (query.data === null) return { status: "signed-out", reason };
  if (query.isError) {
    return {
      status: "unavailable",
      error: query.error,
      retry: () => void query.refetch(),
      retrying: query.isFetching,
    };
  }
  return { status: "loading" };
}

/** The signed-in account; only call below a RequireSession guard. */
export function useAccount() {
  const state = useSession();
  if (state.status !== "signed-in") throw new Error("useAccount needs a signed-in session");
  return state.session.user;
}

/** Install a session returned by sign-in, sign-up or a password change. */
export function useStartSession() {
  const client = useQueryClient();
  const { setReason } = useEndReason();
  return useCallback(
    (session: Session, { sameAccount = false }: { sameAccount?: boolean } = {}) => {
      if (!sameAccount) {
        // A different account may be signing in on this browser: nothing of
        // the previous one may survive.
        // Everything except the session entry itself, which is replaced just
        // below (removing it would make its observer refetch for no reason).
        const notSession = {
          predicate: (q: { queryKey: readonly unknown[] }) => q.queryKey[0] !== "session",
        };
        void client.cancelQueries(notSession);
        client.removeQueries(notSession);
        client.getMutationCache().clear();
      }
      setReason(null);
      setCsrfToken(session.csrf_token);
      client.setQueryData(SESSION_KEY, session);
    },
    [client, setReason],
  );
}

export function useSignOut() {
  const client = useQueryClient();
  const { setReason } = useEndReason();
  return useMutation({
    mutationFn: async () => {
      try {
        await signOut();
      } catch (error) {
        // Already signed out on the server: the outcome the person wanted.
        if (!isUnauthorized(error)) throw error;
      }
    },
    // Only on success: if the server could not be told, the session is still
    // live there, and pretending otherwise would be a false sense of safety.
    onSuccess: () => endSession(client, "signed-out", setReason),
  });
}
