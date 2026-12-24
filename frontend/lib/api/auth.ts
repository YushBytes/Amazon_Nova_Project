import * as z from "@/lib/zod";
import type * as Api from "./schema";
import type { Equals, Expect } from "./contract";
import { request, requestNoContent } from "./client";

// Contracts for /auth/* (backend/auth.py). Shapes are generated into
// schema.d.ts; these runtime schemas must match them exactly (see contract.ts).

export const accountSchema = z.object({
  id: z.string(),
  email: z.nullable(z.string()),
  display_name: z.string(),
  role: z.string(),
  created_at: z.nullable(z.string()),
});

export const accountDetailSchema = z.object({
  ...accountSchema.shape,
  active_sessions: z.int().check(z.nonnegative()),
});

export const sessionSchema = z.object({
  user: accountSchema,
  csrf_token: z.string().check(z.minLength(1)),
  expires_at: z.string(),
});

export type Account = z.infer<typeof accountSchema>;
export type AccountDetail = z.infer<typeof accountDetailSchema>;
export type Session = z.infer<typeof sessionSchema>;

// Compile-time drift checks against the backend's models.
export type _Checks = [
  Expect<Equals<Account, Api.AccountResponse>>,
  Expect<Equals<AccountDetail, Api.AccountDetailResponse>>,
  Expect<Equals<Session, Api.SessionResponse>>,
];

export const getSession = (signal?: AbortSignal) =>
  request("/auth/session", { schema: sessionSchema, signal }).then((r) => r.data);

export const signUp = (body: Api.SignupRequest) =>
  request("/auth/signup", { schema: sessionSchema, method: "POST", body }).then((r) => r.data);

export const signIn = (body: Api.LoginRequest) =>
  request("/auth/login", { schema: sessionSchema, method: "POST", body }).then((r) => r.data);

/** Sets a new password with a link the operator issued, and signs in. */
export const recoverPassword = (body: Api.PasswordRecovery) =>
  request("/auth/recover", { schema: sessionSchema, method: "POST", body }).then((r) => r.data);

export const signOut = () => requestNoContent("/auth/logout", { method: "POST" });

export const getAccount = (signal?: AbortSignal) =>
  request("/auth/me", { schema: accountDetailSchema, signal }).then((r) => r.data);

export const updateProfile = (body: Api.ProfileUpdate) =>
  request("/auth/me", { schema: accountSchema, method: "PATCH", body }).then((r) => r.data);

export const changePassword = (body: Api.PasswordChange) =>
  request("/auth/password", { schema: sessionSchema, method: "POST", body }).then((r) => r.data);

export const revokeOtherSessions = () =>
  request("/auth/sessions/revoke-others", { schema: sessionSchema, method: "POST" }).then(
    (r) => r.data,
  );
