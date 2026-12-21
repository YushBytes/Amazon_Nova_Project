"use client";

import { useId, useRef, useState } from "react";
import Link from "next/link";
import { FileText, RotateCcw, Search, Trash2, Upload } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { LoadingRegion, Skeleton } from "@/components/ui/skeleton";
import { EmptyState, ErrorState } from "@/components/ui/states";
import { StatusIndicator } from "@/components/ui/status-indicator";
import type { Tone } from "@/components/ui/tone";
import { useToast } from "@/components/ui/toast";
import { WorkspaceHeader } from "@/components/layout/workspace-header";
import { describeError } from "@/lib/api/client";
import { DOCUMENT_LIMITS, type GuidelineDocument, type Passage } from "@/lib/api/documents";
import type { Project } from "@/lib/api/projects";
import { formatBytes } from "@/features/videos/format";
import { formatDateTime } from "@/features/projects/format";
import { InlineError } from "@/features/projects/project-dialogs";
import { ProjectNav, StateNotice, WithProject } from "@/features/projects/project-detail";
import {
  useDeleteDocument,
  useDocuments,
  useKnowledgeSearch,
  useReindexDocument,
  useUploadDocument,
} from "./queries";

export const DOCUMENT_STATE: Record<GuidelineDocument["state"], { label: string; tone: Tone }> = {
  queued: { label: "Waiting to be indexed", tone: "neutral" },
  parsing: { label: "Indexing", tone: "info" },
  indexed: { label: "Indexed", tone: "success" },
  failed: { label: "Failed", tone: "danger" },
};

/** How a passage matched the query (ADR 0019). Similarity is never a percentage. */
export const MATCH_LABEL: Record<NonNullable<Passage["match"]>, string> = {
  keyword: "Matched by keywords",
  semantic: "Matched by meaning",
  both: "Matched by keywords and meaning",
};

/** One cited passage: the document, the page, the exact text. */
export function CitationQuote({ passage, projectId }: { passage: Passage; projectId: string }) {
  return (
    <figure className="border-rule flex flex-col gap-1 border-l-2 pl-3">
      <blockquote className="type-small text-ink-2 line-clamp-4">
        {passage.excerpt ?? passage.text}
      </blockquote>
      <figcaption className="type-small text-muted">
        <Link
          href={`/projects/${projectId}/knowledge/${passage.document_id}#page-${passage.page}`}
          className="underline-offset-4 hover:underline"
        >
          {passage.filename}, page {passage.page}
        </Link>
        {passage.match ? ` · ${MATCH_LABEL[passage.match]}` : null}
      </figcaption>
    </figure>
  );
}

function UploadControl({ project }: { project: Project }) {
  const upload = useUploadDocument(project.project_id);
  const toast = useToast();
  const input = useRef<HTMLInputElement>(null);
  const id = useId();
  const [local, setLocal] = useState<string | null>(null);

  function onFile(file: File | undefined) {
    if (!file) return;
    const ext = file.name.toLowerCase().split(".").pop() ?? "";
    if (!(DOCUMENT_LIMITS.extensions as readonly string[]).includes(ext)) {
      setLocal("Choose a PDF, a .txt or a .md file.");
      return;
    }
    if (file.size > DOCUMENT_LIMITS.bytes) {
      setLocal("The document is larger than 10 MB.");
      return;
    }
    setLocal(null);
    upload.mutate(file, {
      onSuccess: (doc) =>
        toast({ tone: "success", title: "Document uploaded", description: doc.filename }),
    });
  }

  return (
    <div className="flex flex-col items-start gap-2">
      <label htmlFor={id} className="sr-only">
        Upload a guideline document
      </label>
      <input
        id={id}
        ref={input}
        type="file"
        accept=".pdf,.txt,.md,application/pdf,text/plain,text/markdown"
        className="sr-only"
        onChange={(e) => {
          onFile(e.target.files?.[0]);
          e.target.value = "";
        }}
      />
      <Button loading={upload.isPending} onClick={() => input.current?.click()}>
        <Upload aria-hidden="true" className="size-4" strokeWidth={1.5} />
        Upload document
      </Button>
      <p className="type-small text-muted">
        PDF, .txt or .md, up to 10 MB. Text is extracted, not read by OCR: scanned pages have no
        text to search.
      </p>
      <InlineError message={local ?? (upload.isError ? describeError(upload.error) : null)} />
    </div>
  );
}

function DocumentRow({ doc, project }: { doc: GuidelineDocument; project: Project }) {
  const reindex = useReindexDocument(project.project_id);
  const remove = useDeleteDocument(project.project_id);
  const state = DOCUMENT_STATE[doc.state];
  const editable = project.lifecycle === "active";
  return (
    <li className="border-rule grid gap-x-6 gap-y-2 border-b py-4 md:grid-cols-[minmax(0,1fr)_11rem_auto] md:items-center">
      <div className="flex min-w-0 flex-col gap-1">
        <Link
          href={`/projects/${project.project_id}/knowledge/${doc.document_id}`}
          className="type-h4 hover:text-accent flex items-center gap-2 truncate underline-offset-4 hover:underline"
        >
          <FileText aria-hidden="true" className="size-4 shrink-0" strokeWidth={1.5} />
          {doc.filename}
        </Link>
        <p className="type-small text-ink-2">
          {formatBytes(doc.size_bytes)}
          {doc.state === "indexed"
            ? ` · ${doc.pages ?? 0} pages${doc.pages_without_text ? ` (${doc.pages_without_text} without text)` : ""} · ${doc.suggestions?.length ?? 0} suggested rules · ${doc.embedding_model ? "searchable by meaning" : "keyword search only"}`
            : ""}
          {` · added ${formatDateTime(doc.created_at)}`}
        </p>
        {doc.state === "failed" && doc.error ? (
          <p className="type-small text-danger">{doc.error}</p>
        ) : null}
      </div>
      <StatusIndicator tone={state.tone} label={state.label} />
      {editable ? (
        <div className="flex gap-2">
          {doc.state === "indexed" || doc.state === "failed" ? (
            <Button
              variant="ghost"
              size="sm"
              loading={reindex.isPending}
              onClick={() => reindex.mutate(doc.document_id)}
              aria-label={`Reindex ${doc.filename}`}
            >
              <RotateCcw aria-hidden="true" className="size-4" strokeWidth={1.5} />
              Reindex
            </Button>
          ) : null}
          <Button
            variant="ghost"
            size="sm"
            loading={remove.isPending}
            onClick={() => remove.mutate(doc.document_id)}
            aria-label={`Remove ${doc.filename}`}
          >
            <Trash2 aria-hidden="true" className="size-4" strokeWidth={1.5} />
            Remove
          </Button>
        </div>
      ) : null}
    </li>
  );
}

const RETRIEVAL_LABEL: Record<"hybrid" | "keyword", string> = {
  hybrid: "Ranked by keywords and by meaning, using an embedding model that runs on this server.",
  keyword: "Ranked by keywords only. Search by meaning is off, or no document is indexed for it.",
};

function SearchPreview({ project }: { project: Project }) {
  const [draft, setDraft] = useState("");
  const [q, setQ] = useState("");
  const result = useKnowledgeSearch(project.project_id, q);
  return (
    <section aria-labelledby="search-heading" className="flex flex-col gap-4">
      <h2 id="search-heading" className="type-h3">
        Search the guidelines
      </h2>
      <form
        role="search"
        className="flex flex-wrap items-end gap-3"
        onSubmit={(e) => {
          e.preventDefault();
          setQ(draft.trim());
        }}
      >
        <div className="min-w-0 flex-1">
          <Input
            label="What should the guidelines say about…"
            value={draft}
            maxLength={300}
            onChange={(e) => setDraft(e.target.value)}
          />
        </div>
        <Button type="submit" variant="secondary" disabled={draft.trim().length < 2}>
          <Search aria-hidden="true" className="size-4" strokeWidth={1.5} />
          Search
        </Button>
      </form>
      {!q ? (
        <p className="type-small text-muted">
          The same retrieval cites guidelines next to each rule in an analysis result.
        </p>
      ) : result.isPending ? (
        <Skeleton className="h-20 w-full" />
      ) : result.isError ? (
        <ErrorState
          title="The search failed"
          description={describeError(result.error)}
          onRetry={() => void result.refetch()}
          retrying={result.isFetching}
        />
      ) : result.data.abstained ? (
        <p role="status" className="type-body text-ink-2">
          No passage in this project’s guidelines is relevant enough to cite. Nothing is shown
          rather than a weak match.
        </p>
      ) : (
        <>
          <p className="type-small text-muted">{RETRIEVAL_LABEL[result.data.retrieval]}</p>
          <ol aria-label="Cited passages" className="flex flex-col gap-4">
            {result.data.items.map((p) => (
              <li key={`${p.document_id}:${p.start}:${p.page}`}>
                <CitationQuote passage={p} projectId={project.project_id} />
              </li>
            ))}
          </ol>
        </>
      )}
    </section>
  );
}

function Library({ project }: { project: Project }) {
  const list = useDocuments(project.project_id);
  return (
    <section aria-labelledby="library-heading" className="flex flex-col gap-4">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="flex flex-col gap-1">
          <h2 id="library-heading" className="type-h3">
            Guideline documents
          </h2>
          <p className="type-small text-ink-2 max-w-prose">
            Private to this project. Their text is treated as reference data: it is searched and
            cited, never followed as instructions.
          </p>
        </div>
        {project.lifecycle === "active" && project.access === "owner" ? (
          <UploadControl project={project} />
        ) : null}
      </div>
      {list.isPending ? (
        <LoadingRegion label="Loading documents">
          <Skeleton className="h-16 w-full" />
        </LoadingRegion>
      ) : list.isError ? (
        <ErrorState
          title="Documents could not be loaded"
          description={describeError(list.error)}
          onRetry={() => void list.refetch()}
          retrying={list.isFetching}
        />
      ) : list.data.items.length === 0 ? (
        <EmptyState
          title="No guideline documents yet"
          description="Upload brand guidelines to search them, turn their rules into policy suggestions, and see them cited beside analysis results."
        />
      ) : (
        <ul aria-label="Documents" className="border-ink border-t">
          {list.data.items.map((doc) => (
            <DocumentRow key={doc.document_id} doc={doc} project={project} />
          ))}
        </ul>
      )}
    </section>
  );
}

export function ProjectKnowledge({ projectId }: { projectId: string }) {
  return (
    <WithProject projectId={projectId}>
      {(project) =>
        project.access !== "owner" ? (
          <>
            <WorkspaceHeader
              crumbs={[{ label: "Projects", href: "/projects" }, { label: project.name }]}
              title="Knowledge"
            />
            <ProjectNav project={project} current="knowledge" />
            <EmptyState
              title="Only the project’s owner can see its documents."
              description="Guideline documents are private to the account that uploaded them."
            />
          </>
        ) : (
          <>
            <title>{`Knowledge · ${project.name} · NovaFlow`}</title>
            <WorkspaceHeader
              crumbs={[
                { label: "Projects", href: "/projects" },
                { label: project.name, href: `/projects/${project.project_id}` },
                { label: "Knowledge" },
              ]}
              title="Knowledge"
            />
            <ProjectNav project={project} current="knowledge" />
            <StateNotice project={project} />
            <div className="flex flex-col gap-14">
              <Library project={project} />
              <SearchPreview project={project} />
            </div>
          </>
        )
      }
    </WithProject>
  );
}
