"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useMutation } from "@tanstack/react-query";
import { CircleAlert } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { ApiError, describeError } from "@/lib/api/client";
import { recoverPassword, signIn, signUp } from "@/lib/api/auth";
import { DEFAULT_AFTER_SIGN_IN, safeNext } from "@/lib/navigation/safe-next";
import { useSession, useStartSession } from "@/features/session/session";
import { PasswordField } from "./password-field";

// Mirrors the server's rules (backend/auth.py) so most mistakes are caught
// before a request; the server still decides.
const EMAIL_RE =
  /^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]{1,64}@(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,63}$/;
export const PASSWORD_MIN = 12;
export const PASSWORD_MAX = 256;

type Errors = Partial<Record<"login" | "email" | "password" | "display_name", string>>;

function useFocusFirstError(errors: Errors) {
  const form = useRef<HTMLFormElement>(null);
  useEffect(() => {
    form.current?.querySelector<HTMLElement>("[aria-invalid='true']")?.focus();
  }, [errors]);
  return form;
}

function FormError({ message }: { message: string | null }) {
  // Always mounted, so screen readers announce the text when it appears.
  return (
    <div role="alert" aria-live="assertive">
      {message ? (
        <p className="type-small text-danger border-danger flex items-start gap-2 border-l-2 py-1 pl-3">
          <CircleAlert aria-hidden="true" className="mt-0.5 size-4 shrink-0" strokeWidth={1.5} />
          {message}
        </p>
      ) : null}
    </div>
  );
}

/**
 * A single-use token from the link's fragment (`#invite=…`). Browsers never
 * send a fragment to a server, so it stays out of logs; it is read only when
 * the form is submitted and never stored.
 */
function tokenFromLink(name: string): string | null {
  return new URLSearchParams(window.location.hash.slice(1)).get(name);
}

/** A signed-in visitor on /sign-in or /sign-up goes straight on. */
function useLeaveIfSignedIn(destination: string) {
  const state = useSession();
  const router = useRouter();
  useEffect(() => {
    if (state.status === "signed-in") router.replace(destination);
  }, [state.status, destination, router]);
}

export function SignInForm() {
  const params = useSearchParams();
  const next = safeNext(params.get("next"));
  const reason = params.get("reason");
  const router = useRouter();
  const startSession = useStartSession();
  const [errors, setErrors] = useState<Errors>({});
  const [formError, setFormError] = useState<string | null>(null);
  const form = useFocusFirstError(errors);
  useLeaveIfSignedIn(next);

  const mutation = useMutation({
    mutationFn: signIn,
    onSuccess: (session) => {
      startSession(session);
      router.replace(next);
    },
    onError: (error) => {
      setFormError(
        error instanceof ApiError && error.code === "invalid_credentials"
          ? "That email and password do not match an account."
          : describeError(error, "Signing in failed. Try again."),
      );
    },
  });

  function onSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (mutation.isPending) return;
    const data = new FormData(event.currentTarget);
    const login = String(data.get("login") ?? "");
    const password = String(data.get("password") ?? "");
    const found: Errors = {};
    if (!login.trim()) found.login = "Enter your email address.";
    if (!password) found.password = "Enter your password.";
    setErrors(found);
    setFormError(null);
    if (Object.keys(found).length === 0) mutation.mutate({ login: login.trim(), password });
  }

  return (
    <div className="flex flex-col gap-8">
      <header className="flex flex-col gap-3">
        <p className="type-caption text-muted">§ Sign in</p>
        <h1 className="type-h1">Welcome back.</h1>
        <p className="type-body text-ink-2">Sign in to open your projects.</p>
      </header>
      <div role="status" aria-live="polite">
        {reason === "expired" ? (
          <p className="type-small border-warning text-ink-2 border-l-2 pl-3">
            Your session ended. Sign in again to continue where you were.
          </p>
        ) : reason === "signed-out" ? (
          <p className="type-small border-success text-ink-2 border-l-2 pl-3">
            You have signed out.
          </p>
        ) : null}
      </div>
      <form ref={form} noValidate onSubmit={onSubmit} className="flex flex-col gap-5">
        <Input
          label="Email"
          name="login"
          type="text"
          inputMode="email"
          autoComplete="username"
          autoCapitalize="none"
          spellCheck={false}
          help="Accounts created before email sign-in use their original username."
          error={errors.login}
          maxLength={254}
        />
        <PasswordField
          label="Password"
          name="password"
          autoComplete="current-password"
          error={errors.password}
          maxLength={1024}
        />
        <FormError message={formError} />
        <Button type="submit" size="lg" loading={mutation.isPending} className="w-full">
          {mutation.isPending ? "Signing in…" : "Sign in"}
        </Button>
      </form>
      <div className="type-small text-ink-2 flex flex-col gap-2">
        <p>
          New to NovaFlow?{" "}
          <Link
            href={
              next === DEFAULT_AFTER_SIGN_IN
                ? "/sign-up"
                : `/sign-up?next=${encodeURIComponent(next)}`
            }
            className="text-ink underline underline-offset-4"
          >
            Create an account
          </Link>
        </p>
        <p className="text-muted">
          Forgot your password? NovaFlow does not send email. Ask the person who runs this
          installation for a recovery link.
        </p>
      </div>
    </div>
  );
}

export function SignUpForm() {
  const params = useSearchParams();
  const next = safeNext(params.get("next"));
  const router = useRouter();
  const startSession = useStartSession();
  const [errors, setErrors] = useState<Errors>({});
  const [formError, setFormError] = useState<string | null>(null);
  const form = useFocusFirstError(errors);
  useLeaveIfSignedIn(next);

  const mutation = useMutation({
    mutationFn: signUp,
    onSuccess: (session) => {
      startSession(session);
      router.replace(next);
    },
    onError: (error) => {
      if (error instanceof ApiError && error.code === "email_taken") {
        setErrors({ email: "An account with this email already exists. Sign in instead." });
        return;
      }
      setFormError(describeError(error, "The account could not be created. Try again."));
    },
  });

  function onSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (mutation.isPending) return;
    const data = new FormData(event.currentTarget);
    const displayName = String(data.get("display_name") ?? "").trim();
    const email = String(data.get("email") ?? "").trim();
    const password = String(data.get("password") ?? "");
    const found: Errors = {};
    if (!displayName) found.display_name = "Enter the name to show in NovaFlow.";
    else if (displayName.length > 80) found.display_name = "Use 80 characters or fewer.";
    if (!EMAIL_RE.test(email) || email.length > 254) found.email = "Enter a valid email address.";
    if (password.length < PASSWORD_MIN) found.password = `Use at least ${PASSWORD_MIN} characters.`;
    else if (password.length > PASSWORD_MAX)
      found.password = `Use ${PASSWORD_MAX} characters or fewer.`;
    setErrors(found);
    setFormError(null);
    const invite = tokenFromLink("invite");
    if (Object.keys(found).length === 0)
      mutation.mutate({
        ...(invite ? { invite } : {}),
        display_name: displayName,
        email,
        password,
      });
  }

  return (
    <div className="flex flex-col gap-8">
      <header className="flex flex-col gap-3">
        <p className="type-caption text-muted">§ Create an account</p>
        <h1 className="type-h1">Start a workspace.</h1>
        <p className="type-body text-ink-2">
          Create private projects, check videos against your brand policies and review every finding
          before anything changes.
        </p>
      </header>
      <form ref={form} noValidate onSubmit={onSubmit} className="flex flex-col gap-5">
        <Input
          label="Name"
          name="display_name"
          autoComplete="name"
          error={errors.display_name}
          maxLength={160}
        />
        <Input
          label="Email"
          name="email"
          type="email"
          autoComplete="email"
          autoCapitalize="none"
          spellCheck={false}
          help="Used to sign in. Not verified: NovaFlow does not send email yet."
          error={errors.email}
          maxLength={254}
        />
        <PasswordField
          label="Password"
          name="password"
          autoComplete="new-password"
          help={`At least ${PASSWORD_MIN} characters. A long phrase is easiest to remember.`}
          error={errors.password}
          maxLength={PASSWORD_MAX}
        />
        <FormError message={formError} />
        <Button type="submit" size="lg" loading={mutation.isPending} className="w-full">
          {mutation.isPending ? "Creating account…" : "Create account"}
        </Button>
      </form>
      <p className="type-small text-ink-2">
        Already have an account?{" "}
        <Link href="/sign-in" className="text-ink underline underline-offset-4">
          Sign in
        </Link>
      </p>
    </div>
  );
}

export function RecoverForm() {
  const router = useRouter();
  const startSession = useStartSession();
  const [errors, setErrors] = useState<Errors>({});
  const [formError, setFormError] = useState<string | null>(null);
  const form = useFocusFirstError(errors);

  const mutation = useMutation({
    mutationFn: recoverPassword,
    onSuccess: (session) => {
      startSession(session);
      router.replace(DEFAULT_AFTER_SIGN_IN);
    },
    onError: (error) =>
      setFormError(describeError(error, "The password could not be changed. Try again.")),
  });

  function onSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (mutation.isPending) return;
    const password = String(new FormData(event.currentTarget).get("password") ?? "");
    const token = tokenFromLink("token");
    setErrors(
      password.length < PASSWORD_MIN
        ? { password: `Use at least ${PASSWORD_MIN} characters.` }
        : {},
    );
    setFormError(
      token ? null : "This page needs a recovery link. Open the complete link you were given.",
    );
    if (token && password.length >= PASSWORD_MIN)
      mutation.mutate({ token, new_password: password });
  }

  return (
    <div className="flex flex-col gap-8">
      <header className="flex flex-col gap-3">
        <p className="type-caption text-muted">§ Recover access</p>
        <h1 className="type-h1">Choose a new password.</h1>
        <p className="type-body text-ink-2">
          Your recovery link works once and for a short time. Every other device is signed out.
        </p>
      </header>
      <form ref={form} noValidate onSubmit={onSubmit} className="flex flex-col gap-5">
        <PasswordField
          label="New password"
          name="password"
          autoComplete="new-password"
          help={`At least ${PASSWORD_MIN} characters. A long phrase is easiest to remember.`}
          error={errors.password}
          maxLength={PASSWORD_MAX}
        />
        <FormError message={formError} />
        <Button type="submit" size="lg" loading={mutation.isPending} className="w-full">
          {mutation.isPending ? "Saving…" : "Save and sign in"}
        </Button>
      </form>
      <p className="type-small text-ink-2">
        <Link href="/sign-in" className="text-ink underline underline-offset-4">
          Back to sign in
        </Link>
      </p>
    </div>
  );
}
