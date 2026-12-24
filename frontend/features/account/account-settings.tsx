"use client";

import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CircleAlert } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { LoadingRegion, Skeleton } from "@/components/ui/skeleton";
import { ErrorState } from "@/components/ui/states";
import { useToast } from "@/components/ui/toast";
import { WorkspaceHeader } from "@/components/layout/workspace-header";
import { ApiError, describeError } from "@/lib/api/client";
import { changePassword, getAccount, revokeOtherSessions, updateProfile } from "@/lib/api/auth";
import { PASSWORD_MAX, PASSWORD_MIN } from "@/features/auth/auth-forms";
import { PasswordField } from "@/features/auth/password-field";
import { formatDateTime } from "@/features/projects/format";
import { signInHref } from "@/lib/navigation/safe-next";
import { useAccount, useSignOut, useStartSession, userKey } from "@/features/session/session";

// Stored role keys are internal; show a plain label.
const ROLE_LABELS: Record<string, string> = { client: "Member", agent: "Reviewer" };

function Alert({ message }: { message: string | null }) {
  return (
    <div role="alert">
      {message ? (
        <p className="type-small text-danger border-danger flex items-start gap-2 border-l-2 py-1 pl-3">
          <CircleAlert aria-hidden="true" className="mt-0.5 size-4 shrink-0" strokeWidth={1.5} />
          {message}
        </p>
      ) : null}
    </div>
  );
}

function Section({
  id,
  title,
  description,
  children,
}: {
  id: string;
  title: string;
  description?: string;
  children: React.ReactNode;
}) {
  return (
    <section
      aria-labelledby={id}
      className="border-rule grid gap-6 border-t pt-8 lg:grid-cols-[minmax(0,1fr)_minmax(0,2fr)]"
    >
      <div className="flex flex-col gap-2">
        <h2 id={id} className="type-h3">
          {title}
        </h2>
        {description ? <p className="type-small text-ink-2 max-w-prose">{description}</p> : null}
      </div>
      <div className="flex max-w-xl flex-col gap-5">{children}</div>
    </section>
  );
}

export function AccountSettings() {
  const account = useAccount();
  const detail = useQuery({
    queryKey: userKey(account.id, "account"),
    queryFn: ({ signal }) => getAccount(signal),
  });

  return (
    <>
      <WorkspaceHeader
        crumbs={[{ label: "Workspace" }, { label: "Account" }]}
        title="Account settings"
      />
      {detail.isPending ? (
        <LoadingRegion label="Loading your account">
          <div className="flex flex-col gap-4">
            <Skeleton className="h-6 w-60" />
            <Skeleton className="h-24 w-full" />
          </div>
        </LoadingRegion>
      ) : detail.isError ? (
        <ErrorState
          title="Your account could not be loaded"
          description={describeError(detail.error)}
          onRetry={() => void detail.refetch()}
          retrying={detail.isFetching}
        />
      ) : (
        <div className="flex flex-col gap-10">
          <ProfileSection displayName={detail.data.display_name} />
          <Section
            id="sign-in-heading"
            title="Sign-in email"
            description="Changing it, verifying it and resetting a forgotten password all need an email service, which this installation does not have."
          >
            <dl className="grid grid-cols-[7rem_1fr] gap-x-4 gap-y-3">
              <dt className="type-small text-muted">Email</dt>
              <dd className="type-body break-all">
                {detail.data.email ?? "None (legacy username account)"}
              </dd>
              <dt className="type-small text-muted">Role</dt>
              <dd className="type-body">{ROLE_LABELS[detail.data.role] ?? "Member"}</dd>
              {detail.data.created_at ? (
                <>
                  <dt className="type-small text-muted">Member since</dt>
                  <dd className="type-body">{formatDateTime(detail.data.created_at)}</dd>
                </>
              ) : null}
            </dl>
          </Section>
          <PasswordSection />
          <SessionsSection activeSessions={detail.data.active_sessions} />
        </div>
      )}
    </>
  );
}

function ProfileSection({ displayName }: { displayName: string }) {
  const toast = useToast();
  const client = useQueryClient();
  const account = useAccount();
  const [error, setError] = useState<string | undefined>();
  const save = useMutation({
    mutationFn: updateProfile,
    onSuccess: (updated) => {
      // The header and greeting read the session's copy of the account.
      client.setQueryData(["session"], (session: unknown) =>
        session && typeof session === "object" ? { ...session, user: updated } : session,
      );
      void client.invalidateQueries({ queryKey: userKey(account.id, "account") });
      toast({ tone: "success", title: "Name updated" });
    },
  });

  return (
    <Section id="profile-heading" title="Profile" description="How your name appears in NovaFlow.">
      <form
        noValidate
        className="flex flex-col gap-5"
        onSubmit={(event) => {
          event.preventDefault();
          if (save.isPending) return;
          const name = String(new FormData(event.currentTarget).get("display_name") ?? "").trim();
          if (!name || name.length > 80) {
            setError(name ? "Use 80 characters or fewer." : "Enter a name.");
            return;
          }
          setError(undefined);
          save.mutate({ display_name: name });
        }}
      >
        <Input
          label="Name"
          name="display_name"
          defaultValue={displayName}
          autoComplete="name"
          maxLength={160}
          error={error}
        />
        <Alert message={save.isError ? describeError(save.error) : null} />
        <div>
          <Button type="submit" loading={save.isPending}>
            Save name
          </Button>
        </div>
      </form>
    </Section>
  );
}

function PasswordSection() {
  const account = useAccount();
  const toast = useToast();
  const startSession = useStartSession();
  const form = useRef<HTMLFormElement>(null);
  const [errors, setErrors] = useState<{ current?: string; next?: string; confirm?: string }>({});
  useEffect(() => {
    form.current?.querySelector<HTMLElement>("[aria-invalid='true']")?.focus();
  }, [errors]);
  const change = useMutation({
    mutationFn: changePassword,
    onSuccess: (session) => {
      startSession(session, { sameAccount: true });
      form.current?.reset();
      toast({
        tone: "success",
        title: "Password changed",
        description: "Every other session has been signed out.",
      });
    },
    onError: (error) => {
      if (error instanceof ApiError && error.code === "invalid_current_password")
        setErrors({ current: "This is not your current password." });
      else if (error instanceof ApiError && error.code === "password_unchanged")
        setErrors({ next: "Choose a password different from your current one." });
    },
  });
  const formError =
    change.isError &&
    !(
      change.error instanceof ApiError &&
      ["invalid_current_password", "password_unchanged"].includes(change.error.code ?? "")
    )
      ? describeError(change.error, "The password could not be changed.")
      : null;

  return (
    <Section
      id="password-heading"
      title="Password"
      description="Changing it signs out every other browser and device. This one stays signed in."
    >
      <form
        ref={form}
        noValidate
        className="flex flex-col gap-5"
        onSubmit={(event) => {
          event.preventDefault();
          if (change.isPending) return;
          const data = new FormData(event.currentTarget);
          const current = String(data.get("current_password") ?? "");
          const next = String(data.get("new_password") ?? "");
          const confirm = String(data.get("confirm_password") ?? "");
          const found: typeof errors = {};
          if (!current) found.current = "Enter your current password.";
          if (next.length < PASSWORD_MIN) found.next = `Use at least ${PASSWORD_MIN} characters.`;
          else if (next.length > PASSWORD_MAX)
            found.next = `Use ${PASSWORD_MAX} characters or fewer.`;
          if (confirm !== next) found.confirm = "The two new passwords do not match.";
          setErrors(found);
          if (Object.keys(found).length === 0)
            change.mutate({ current_password: current, new_password: next });
        }}
      >
        {/* Lets a password manager associate the new password with the account. */}
        <input
          type="text"
          name="username"
          autoComplete="username"
          hidden
          readOnly
          value={account.email ?? account.id}
        />
        <PasswordField
          label="Current password"
          name="current_password"
          autoComplete="current-password"
          error={errors.current}
          maxLength={1024}
        />
        <PasswordField
          label="New password"
          name="new_password"
          autoComplete="new-password"
          help={`At least ${PASSWORD_MIN} characters.`}
          error={errors.next}
          maxLength={PASSWORD_MAX}
        />
        <PasswordField
          label="Repeat new password"
          name="confirm_password"
          autoComplete="new-password"
          error={errors.confirm}
          maxLength={PASSWORD_MAX}
        />
        <Alert message={formError} />
        <div>
          <Button type="submit" loading={change.isPending}>
            Change password
          </Button>
        </div>
      </form>
    </Section>
  );
}

function SessionsSection({ activeSessions }: { activeSessions: number }) {
  const toast = useToast();
  const router = useRouter();
  const client = useQueryClient();
  const account = useAccount();
  const startSession = useStartSession();
  const signOut = useSignOut();
  const revoke = useMutation({
    mutationFn: revokeOtherSessions,
    onSuccess: (session) => {
      startSession(session, { sameAccount: true });
      void client.invalidateQueries({ queryKey: userKey(account.id, "account") });
      toast({ tone: "success", title: "Signed out everywhere else" });
    },
  });
  const others = Math.max(0, activeSessions - 1);

  return (
    <Section
      id="sessions-heading"
      title="Sessions"
      description="A session lasts 7 days at most, and ends after 24 hours without activity."
    >
      <p className="type-body">
        {others === 0
          ? "You are signed in on this browser only."
          : `You are signed in on this browser and ${others} other ${others === 1 ? "session" : "sessions"}.`}
      </p>
      <Alert
        message={
          revoke.isError
            ? describeError(revoke.error)
            : signOut.isError
              ? describeError(signOut.error, "Signing out failed. You are still signed in.")
              : null
        }
      />
      <div className="flex flex-wrap gap-3">
        <Button
          variant="secondary"
          disabled={others === 0}
          loading={revoke.isPending}
          onClick={() => revoke.mutate()}
        >
          Sign out other sessions
        </Button>
        <Button
          variant="secondary"
          loading={signOut.isPending}
          onClick={() =>
            signOut.mutate(undefined, {
              onSuccess: () => router.replace(signInHref("/account", "signed-out")),
            })
          }
        >
          Sign out
        </Button>
      </div>
    </Section>
  );
}
