import * as z from "@/lib/zod";
import type * as Api from "./schema";
import type { Equals, Expect } from "./contract";
import { request, requestNoContent } from "./client";

// Contracts for /projects/{id}/documents and /knowledge/search
// (backend/document_routes.py).

const opt = <T extends z.ZodMiniType>(schema: T) => z.optional(z.nullable(schema));
const count = z.int().check(z.nonnegative());

export const documentSchema = z.object({
  document_id: z.string(),
  project_id: z.string(),
  filename: z.string(),
  size_bytes: count,
  state: z.enum(["queued", "parsing", "indexed", "failed"]),
  version: count,
  error: opt(z.string()),
  pages: opt(count),
  pages_without_text: opt(count),
  chunk_count: opt(count),
  embedding_model: opt(z.string()),
  suggestions: z.optional(
    z.array(
      z.object({
        kind: z.enum(["prohibited_visual", "required_visual"]),
        text: z.string(),
        page: z.int(),
      }),
    ),
  ),
  created_at: z.string(),
  updated_at: z.string(),
  indexed_at: opt(z.string()),
});

export const documentListSchema = z.object({
  items: z.array(documentSchema),
  max_documents: count,
});

export const passageSchema = z.object({
  document_id: z.string(),
  filename: z.string(),
  version: count,
  page: z.int(),
  start: count,
  end: count,
  text: z.string(),
  score: opt(z.number()),
  excerpt: opt(z.string()),
  similarity: opt(z.number()),
  match: opt(z.enum(["keyword", "semantic", "both"])),
});

export const passagePageSchema = z.object({
  document_id: z.string(),
  version: count,
  items: z.array(passageSchema),
});

export const searchResultSchema = z.object({
  query: z.string(),
  abstained: z.boolean(),
  items: z.array(passageSchema),
  min_score: z.number(),
  retrieval: z.enum(["hybrid", "keyword"]),
  min_similarity: opt(z.number()),
});

export type GuidelineDocument = z.infer<typeof documentSchema>;
export type DocumentList = z.infer<typeof documentListSchema>;
export type Passage = z.infer<typeof passageSchema>;
export type PassagePage = z.infer<typeof passagePageSchema>;
export type SearchResult = z.infer<typeof searchResultSchema>;

export type _Checks = [
  Expect<Equals<DocumentList, Api.DocumentList>>,
  Expect<Equals<PassagePage, Api.PassagePage>>,
  Expect<Equals<SearchResult, Api.SearchResult>>,
];

/** Mirrors backend/documents.py; the server enforces the real limits. */
export const DOCUMENT_LIMITS = {
  bytes: 10 * 1024 * 1024,
  extensions: ["pdf", "txt", "md"],
} as const;

const enc = encodeURIComponent;
const base = (projectId: string) => `/projects/${enc(projectId)}/documents`;

export const listDocuments = (projectId: string, signal?: AbortSignal) =>
  request(base(projectId), { schema: documentListSchema, signal }).then((r) => r.data);

export const getDocument = (projectId: string, documentId: string, signal?: AbortSignal) =>
  request(`${base(projectId)}/${enc(documentId)}`, { schema: documentSchema, signal }).then(
    (r) => r.data,
  );

export const getPassages = (projectId: string, documentId: string, signal?: AbortSignal) =>
  request(`${base(projectId)}/${enc(documentId)}/passages`, {
    schema: passagePageSchema,
    signal,
  }).then((r) => r.data);

export function uploadDocument(projectId: string, file: File) {
  const form = new FormData();
  form.append("file", file);
  return request(base(projectId), {
    schema: documentSchema,
    method: "POST",
    body: form,
    timeoutMs: 60_000,
  }).then((r) => r.data);
}

export const reindexDocument = (projectId: string, documentId: string) =>
  request(`${base(projectId)}/${enc(documentId)}/reindex`, {
    schema: documentSchema,
    method: "POST",
  }).then((r) => r.data);

export const deleteDocument = (projectId: string, documentId: string) =>
  requestNoContent(`${base(projectId)}/${enc(documentId)}`, { method: "DELETE" });

export const searchKnowledge = (projectId: string, q: string, signal?: AbortSignal) =>
  request(`/projects/${enc(projectId)}/knowledge/search?${new URLSearchParams({ q, k: "5" })}`, {
    schema: searchResultSchema,
    signal,
  }).then((r) => r.data);
