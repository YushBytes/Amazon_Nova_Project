"use client";

import { useState } from "react";
import Link from "next/link";
import { Button } from "@/components/ui/button";
import { Select } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { ErrorState } from "@/components/ui/states";
import { useToast } from "@/components/ui/toast";
import { describeError } from "@/lib/api/client";
import type { Project } from "@/lib/api/projects";
import { InlineError, projectErrorMessage } from "@/features/projects/project-dialogs";
import { usePolicy, useAssignPolicy, usePolicyList } from "./queries";

const BASELINE = "baseline";

/** One line for the project overview: which rules new analyses use. */
export function ProjectPolicySummary({ project }: { project: Project }) {
  return project.policy ? (
    <span>
      <Link
        href={`/policies/${project.policy.policy_id}`}
        className="underline-offset-4 hover:underline"
      >
        {project.policy.name}
      </Link>{" "}
      <span className="type-data text-muted">v{project.policy.version}</span>
    </span>
  ) : (
    <span className="text-ink-2">Baseline (four fixed categories)</span>
  );
}

function VersionSelect({
  policyId,
  value,
  onChange,
}: {
  policyId: string;
  value: number | null;
  onChange: (version: number) => void;
}) {
  const policy = usePolicy(policyId);
  if (policy.isPending) return <Skeleton className="h-10 w-full" />;
  if (policy.isError) return <InlineError message={describeError(policy.error)} />;
  const versions = policy.data.versions;
  if (versions.length === 0)
    return (
      <p className="type-small text-ink-2">
        This policy has no published version yet.{" "}
        <Link href={`/policies/${policyId}`} className="underline underline-offset-4">
          Publish one
        </Link>{" "}
        first.
      </p>
    );
  return (
    <Select
      label="Version"
      value={value ? String(value) : undefined}
      onValueChange={(v) => onChange(Number(v))}
      placeholder="Choose a version"
      options={versions.map((v) => ({
        value: String(v.version),
        label: `Version ${v.version} · ${v.rule_count} rules${v.version === policy.data.latest_version ? " (latest)" : ""}`,
      }))}
    />
  );
}

/** Settings: pin the project to one published version, or to the baseline. */
export function ProjectPolicySettings({ project }: { project: Project }) {
  const toast = useToast();
  const list = usePolicyList("active");
  const assign = useAssignPolicy(project);
  const [policyId, setPolicyId] = useState<string>(project.policy?.policy_id ?? BASELINE);
  const [version, setVersion] = useState<number | null>(project.policy?.version ?? null);
  const editable = project.access === "owner" && project.lifecycle === "active";
  const unchanged =
    (policyId === BASELINE && !project.policy) ||
    (project.policy?.policy_id === policyId && project.policy?.version === version);
  const ready = policyId === BASELINE || version !== null;

  return (
    <section
      aria-labelledby="policy-heading"
      className="border-rule flex flex-col gap-4 border-t pt-8"
    >
      <h2 id="policy-heading" className="type-h3">
        Brand policy
      </h2>
      <p className="type-body text-ink-2 max-w-prose">
        New analyses in this project are checked against this exact version. Analyses already queued
        or finished keep the version they started with.
      </p>
      <p className="type-small">
        Current: <ProjectPolicySummary project={project} />
      </p>
      {!editable ? (
        <p className="type-small text-ink-2">
          {project.access === "owner"
            ? "Restore this project to change its policy."
            : "Only the project's owner can change its policy."}
        </p>
      ) : list.isError ? (
        <ErrorState
          title="Policies could not be loaded"
          description={describeError(list.error)}
          onRetry={() => void list.refetch()}
          retrying={list.isFetching}
        />
      ) : list.isPending ? (
        <Skeleton className="h-10 w-full max-w-md" />
      ) : (
        <form
          className="flex max-w-md flex-col gap-4"
          onSubmit={(event) => {
            event.preventDefault();
            if (!ready || assign.isPending) return;
            assign.mutate(
              policyId === BASELINE ? null : { policy_id: policyId, version: version as number },
              {
                onSuccess: (updated) =>
                  toast({
                    tone: "success",
                    title: "Policy updated",
                    description: updated.policy
                      ? `${updated.policy.name} v${updated.policy.version}`
                      : "Baseline policy",
                  }),
              },
            );
          }}
        >
          <Select
            label="Policy"
            value={policyId}
            onValueChange={(next) => {
              setPolicyId(next);
              setVersion(next === project.policy?.policy_id ? project.policy.version : null);
            }}
            options={[
              { value: BASELINE, label: "Baseline (four fixed categories)" },
              ...list.data.items.map((p) => ({
                value: p.policy_id,
                label: p.latest_version ? p.name : `${p.name} (not published)`,
                disabled: p.latest_version === 0,
              })),
            ]}
          />
          {policyId !== BASELINE ? (
            <VersionSelect policyId={policyId} value={version} onChange={setVersion} />
          ) : null}
          <InlineError message={assign.isError ? projectErrorMessage(assign.error) : null} />
          <Button
            type="submit"
            className="self-start"
            disabled={unchanged || !ready}
            loading={assign.isPending}
          >
            Save policy
          </Button>
        </form>
      )}
    </section>
  );
}
