"use client";

import { useState } from "react";
import Link from "next/link";
import { Plus } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Select } from "@/components/ui/select";
import { LoadingRegion, Skeleton } from "@/components/ui/skeleton";
import { EmptyState, ErrorState } from "@/components/ui/states";
import { StatusIndicator } from "@/components/ui/status-indicator";
import { useToast } from "@/components/ui/toast";
import { WorkspaceHeader } from "@/components/layout/workspace-header";
import { ApiError, describeError } from "@/lib/api/client";
import type { GuidelineDocument } from "@/lib/api/documents";
import type { DraftRule } from "@/lib/api/policies";
import type { Project } from "@/lib/api/projects";
import { InlineError } from "@/features/projects/project-dialogs";
import { ProjectNav, WithProject } from "@/features/projects/project-detail";
import { usePolicy, usePolicyList, useSavePolicy } from "@/features/policies/queries";
import { DOCUMENT_STATE } from "./knowledge";
import { useDocument, usePassages } from "./queries";

type Suggestion = NonNullable<GuidelineDocument["suggestions"]>[number];

/** A suggestion as a draft rule: one line, within the rule limits, no characters the API refuses. */
export function suggestionToRule(s: Suggestion, filename: string): DraftRule {
  const text = s.text
    .replace(/[`<>{}]/g, "")
    .replace(/\s+/g, " ")
    .trim();
  const title = text.length <= 120 ? text : `${text.slice(0, 117).replace(/\s+\S*$/, "")}…`;
  return {
    kind: s.kind,
    title,
    description: `${text} (from ${filename.replace(/[`<>{}]/g, "")}, page ${s.page})`.slice(0, 400),
    category: "guideline",
    severity: "medium",
    check: null,
    value: null,
  };
}

function AddToPolicy({ suggestion, filename }: { suggestion: Suggestion; filename: string }) {
  const toast = useToast();
  const policies = usePolicyList("active");
  const [policyId, setPolicyId] = useState<string | null>(null);
  const policy = usePolicy(policyId ?? "");
  const save = useSavePolicy(policyId ?? "");
  if (policies.isPending) return <Skeleton className="h-10 w-full max-w-sm" />;
  if (policies.isError || policies.data.items.length === 0) {
    return (
      <p className="type-small text-muted">
        <Link href="/policies" className="underline underline-offset-4">
          Create a brand policy
        </Link>{" "}
        to add this suggestion to its draft.
      </p>
    );
  }
  const conflict = save.error instanceof ApiError && save.error.code === "revision_conflict";
  return (
    <div className="flex flex-wrap items-end gap-3">
      <div className="w-64 max-w-full">
        <Select
          label="Add to the draft of"
          value={policyId ?? undefined}
          onValueChange={setPolicyId}
          placeholder="Choose a policy"
          options={policies.data.items.map((p) => ({ value: p.policy_id, label: p.name }))}
        />
      </div>
      <Button
        variant="secondary"
        size="sm"
        disabled={!policy.data || policy.data.draft_rules.length >= 30}
        loading={save.isPending}
        onClick={() => {
          if (!policy.data) return;
          save.mutate(
            {
              revision: policy.data.revision,
              rules: [...policy.data.draft_rules, suggestionToRule(suggestion, filename)],
            },
            {
              onSuccess: (next) =>
                toast({
                  tone: "success",
                  title: "Added to the draft",
                  description: `${next.name}: review and publish it there.`,
                }),
            },
          );
        }}
      >
        <Plus aria-hidden="true" className="size-4" strokeWidth={1.5} />
        Add as draft rule
      </Button>
      <InlineError
        message={
          save.isError
            ? conflict
              ? "The policy changed elsewhere. Choose it again to load the latest draft."
              : describeError(save.error)
            : null
        }
      />
    </div>
  );
}

function Suggestions({ doc }: { doc: GuidelineDocument }) {
  const items = doc.suggestions ?? [];
  return (
    <section aria-labelledby="suggestions-heading" className="flex flex-col gap-3">
      <h2 id="suggestions-heading" className="type-h3">
        Suggested rules
      </h2>
      <p className="type-small text-ink-2 max-w-prose">
        Sentences that read like rules (“must not”, “never”, “must appear”…), found by pattern, not
        by a model. Nothing is applied until you add one to a policy draft, review it and publish a
        version.
      </p>
      {items.length === 0 ? (
        <p className="type-body text-muted">No rule-like sentences were found in this document.</p>
      ) : (
        <ol className="border-ink border-t">
          {items.map((s) => (
            <li
              key={`${s.page}:${s.text}`}
              className="border-rule flex flex-col gap-3 border-b py-4"
            >
              <div className="flex flex-wrap items-center gap-3">
                <Badge tone="neutral">
                  {s.kind === "prohibited_visual" ? "Must not appear" : "Must appear"}
                </Badge>
                <a
                  href={`#page-${s.page}`}
                  className="type-small text-muted underline-offset-4 hover:underline"
                >
                  Page {s.page}
                </a>
              </div>
              <p className="type-body">{s.text}</p>
              <AddToPolicy suggestion={s} filename={doc.filename} />
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}

function Reader({ project, doc }: { project: Project; doc: GuidelineDocument }) {
  const passages = usePassages(project.project_id, doc.document_id, doc.version);
  if (doc.version === 0) {
    return (
      <p className="type-body text-ink-2">
        {doc.state === "failed" ? doc.error : "The text appears here once indexing finishes."}
      </p>
    );
  }
  if (passages.isPending) return <Skeleton className="h-64 w-full" />;
  if (passages.isError)
    return (
      <ErrorState
        title="The text could not be loaded"
        description={describeError(passages.error)}
        onRetry={() => void passages.refetch()}
        retrying={passages.isFetching}
      />
    );
  const pages = new Map<number, string[]>();
  for (const p of passages.data.items) {
    // Chunks overlap; show each page once, from its non-overlapping pieces.
    const list = pages.get(p.page) ?? [];
    list.push(p.text);
    pages.set(p.page, list);
  }
  return (
    <section aria-labelledby="text-heading" className="flex flex-col gap-4">
      <h2 id="text-heading" className="type-h3">
        Extracted text
      </h2>
      {doc.pages_without_text ? (
        <p className="type-small border-warning text-ink-2 border-l-2 pl-3">
          {doc.pages_without_text} page(s) had no text layer (scans). NovaFlow does not run OCR, so
          they cannot be searched or cited.
        </p>
      ) : null}
      {[...pages.entries()].map(([page, texts]) => (
        <article
          key={page}
          id={`page-${page}`}
          aria-label={`Page ${page}`}
          className="border-rule scroll-mt-24 border-t pt-4"
        >
          <h3 className="type-caption text-muted mb-2">Page {page}</h3>
          <p className="type-body max-w-prose whitespace-pre-line">{texts[0]}</p>
          {texts.length > 1 ? (
            <p className="type-small text-muted mt-2">
              Long page: showing the first of {texts.length} indexed sections.
            </p>
          ) : null}
        </article>
      ))}
    </section>
  );
}

export function DocumentReader({
  projectId,
  documentId,
}: {
  projectId: string;
  documentId: string;
}) {
  return (
    <WithProject projectId={projectId}>
      {(project) => <ReaderBody project={project} documentId={documentId} />}
    </WithProject>
  );
}

function ReaderBody({ project, documentId }: { project: Project; documentId: string }) {
  const query = useDocument(project.project_id, documentId);
  const crumbs = [
    { label: "Projects", href: "/projects" },
    { label: project.name, href: `/projects/${project.project_id}` },
    { label: "Knowledge", href: `/projects/${project.project_id}/knowledge` },
  ];
  if (query.isError) {
    const missing = query.error instanceof ApiError && query.error.status === 404;
    return (
      <>
        <WorkspaceHeader
          crumbs={[...crumbs, { label: "Not available" }]}
          title="Document not found"
        />
        {missing ? (
          <EmptyState
            title="There is no document at this address that you can open."
            description="It may have been removed, or it belongs to another account."
          />
        ) : (
          <ErrorState
            title="The document could not be loaded"
            description={describeError(query.error)}
            onRetry={() => void query.refetch()}
            retrying={query.isFetching}
          />
        )}
      </>
    );
  }
  if (!query.data) {
    return (
      <LoadingRegion label="Loading document">
        <Skeleton className="h-10 w-80 max-w-full" />
      </LoadingRegion>
    );
  }
  const doc = query.data;
  const state = DOCUMENT_STATE[doc.state];
  return (
    <>
      <title>{`${doc.filename} · Knowledge · NovaFlow`}</title>
      <WorkspaceHeader
        crumbs={[...crumbs, { label: doc.filename }]}
        title={doc.filename}
        actions={<StatusIndicator tone={state.tone} label={state.label} size="large" />}
      />
      <ProjectNav project={project} current="knowledge" />
      <div className="grid gap-12 lg:grid-cols-[minmax(0,1.5fr)_minmax(18rem,1fr)]">
        <Reader project={project} doc={doc} />
        {doc.state === "indexed" ? <Suggestions doc={doc} /> : null}
      </div>
    </>
  );
}
