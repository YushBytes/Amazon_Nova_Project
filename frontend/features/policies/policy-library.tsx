"use client";

import { useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Plus } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogClose, DialogContent } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { LoadingRegion, Skeleton } from "@/components/ui/skeleton";
import { EmptyState, ErrorState } from "@/components/ui/states";
import { StatusIndicator } from "@/components/ui/status-indicator";
import { Tabs, TabsContent, TabsList } from "@/components/ui/tabs";
import { Textarea } from "@/components/ui/textarea";
import { useToast } from "@/components/ui/toast";
import { WorkspaceHeader } from "@/components/layout/workspace-header";
import { describeError } from "@/lib/api/client";
import { POLICY_LIMITS } from "@/lib/api/policies";
import { formatDateTime } from "@/features/projects/format";
import { InlineError } from "@/features/projects/project-dialogs";
import { useCreatePolicy, usePolicyList } from "./queries";

function CreatePolicyDialog({
  open,
  onOpenChange,
  returnFocus,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  returnFocus: React.RefObject<HTMLElement | null>;
}) {
  const router = useRouter();
  const toast = useToast();
  const create = useCreatePolicy();
  const [error, setError] = useState<string | undefined>();

  function onSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (create.isPending) return;
    const data = new FormData(event.currentTarget);
    const name = String(data.get("name") ?? "").trim();
    const description = String(data.get("description") ?? "").trim();
    if (!name) {
      setError("Give the policy a name.");
      return;
    }
    setError(undefined);
    create.mutate(
      { name, description },
      {
        onSuccess: (policy) => {
          onOpenChange(false);
          toast({ tone: "success", title: "Policy created", description: policy.name });
          router.push(`/policies/${policy.policy_id}`);
        },
      },
    );
  }

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (!next) {
          create.reset();
          setError(undefined);
        }
        onOpenChange(next);
      }}
    >
      <DialogContent
        title="New brand policy"
        description="Starts as an empty draft. Nothing is checked against it until you publish a version and assign it to a project."
        returnFocus={returnFocus}
      >
        <form noValidate onSubmit={onSubmit} className="mt-4 flex flex-col gap-5">
          <Input
            label="Name"
            name="name"
            maxLength={POLICY_LIMITS.name}
            autoComplete="off"
            error={error}
          />
          <Textarea
            label="Description"
            name="description"
            rows={3}
            maxLength={POLICY_LIMITS.description}
            help="Optional. Which brand or campaign this policy is for."
          />
          <InlineError message={create.isError ? describeError(create.error) : null} />
          <div className="flex justify-end gap-3">
            <DialogClose asChild>
              <Button variant="secondary">Cancel</Button>
            </DialogClose>
            <Button type="submit" loading={create.isPending}>
              Create policy
            </Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  );
}

function PolicyRows({ lifecycle }: { lifecycle: "active" | "archived" }) {
  const list = usePolicyList(lifecycle);
  if (list.isPending) {
    return (
      <LoadingRegion label="Loading policies">
        <div className="flex flex-col gap-3 pt-4">
          {[0, 1, 2].map((row) => (
            <Skeleton key={row} className="h-16 w-full" />
          ))}
        </div>
      </LoadingRegion>
    );
  }
  if (list.isError) {
    return (
      <ErrorState
        title="Policies could not be loaded"
        description={describeError(list.error)}
        onRetry={() => void list.refetch()}
        retrying={list.isFetching}
      />
    );
  }
  if (list.data.items.length === 0) {
    return lifecycle === "active" ? (
      <EmptyState
        title="No brand policies yet"
        description="A policy holds your own rules: what must not appear, what must appear, exact wording and file requirements. Until a project has one, its videos get a general check for third-party branding, unsafe content, offensive text and prohibited activity."
      />
    ) : (
      <EmptyState title="No archived policies" description="Archived policies appear here." />
    );
  }
  return (
    <ul
      aria-label={`${lifecycle === "active" ? "Active" : "Archived"} policies`}
      className="border-ink mt-4 border-t"
    >
      {list.data.items.map((policy) => (
        <li
          key={policy.policy_id}
          className="border-rule grid gap-x-6 gap-y-2 border-b py-5 md:grid-cols-[minmax(0,1fr)_9rem_8rem_10rem] md:items-center"
        >
          <div className="flex min-w-0 flex-col gap-1">
            <Link
              href={`/policies/${policy.policy_id}`}
              className="type-h4 hover:text-accent truncate underline-offset-4 hover:underline"
            >
              {policy.name}
            </Link>
            <p className="type-small text-ink-2 line-clamp-2">
              {policy.description || "No description"}
            </p>
          </div>
          {policy.latest_version > 0 ? (
            <StatusIndicator tone="info" label={`Version ${policy.latest_version}`} />
          ) : (
            <StatusIndicator tone="warning" label="Not published" />
          )}
          <span className="type-data text-ink-2">
            {policy.rule_count} {policy.rule_count === 1 ? "rule" : "rules"} in draft
          </span>
          <span className="type-small text-muted">Updated {formatDateTime(policy.updated_at)}</span>
        </li>
      ))}
    </ul>
  );
}

export function PolicyLibrary() {
  const [creating, setCreating] = useState(false);
  const createButton = useRef<HTMLButtonElement>(null);
  return (
    <>
      <WorkspaceHeader
        crumbs={[{ label: "Workspace" }, { label: "Brand policies" }]}
        title="Brand policies"
        description="Rules your videos are checked against. Each published version is fixed: a result always names the exact version it was checked against."
        actions={
          <Button ref={createButton} onClick={() => setCreating(true)}>
            <Plus aria-hidden="true" className="size-4" strokeWidth={1.5} />
            New policy
          </Button>
        }
      />
      <Tabs defaultValue="active">
        <TabsList
          label="Policy state"
          tabs={[
            { value: "active", label: "Active" },
            { value: "archived", label: "Archived" },
          ]}
        />
        <TabsContent value="active">
          <PolicyRows lifecycle="active" />
        </TabsContent>
        <TabsContent value="archived">
          <PolicyRows lifecycle="archived" />
        </TabsContent>
      </Tabs>
      <CreatePolicyDialog open={creating} onOpenChange={setCreating} returnFocus={createButton} />
    </>
  );
}
