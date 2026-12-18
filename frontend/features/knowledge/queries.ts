"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  deleteDocument,
  getDocument,
  getPassages,
  listDocuments,
  reindexDocument,
  searchKnowledge,
  uploadDocument,
  type GuidelineDocument,
} from "@/lib/api/documents";
import { useAccount, userKey } from "@/features/session/session";

function useKeys(projectId: string) {
  const { id } = useAccount();
  return {
    all: userKey(id, "documents", projectId),
    list: userKey(id, "documents", projectId, "list"),
    detail: (documentId: string) => userKey(id, "documents", projectId, "detail", documentId),
    passages: (documentId: string, version: number) =>
      userKey(id, "documents", projectId, "passages", documentId, version),
    search: (q: string) => userKey(id, "documents", projectId, "search", q),
  };
}

const busy = (doc: GuidelineDocument) => doc.state === "queued" || doc.state === "parsing";

/** Refreshes every 2 s while any document is still being indexed, then stops. */
export function useDocuments(projectId: string) {
  const keys = useKeys(projectId);
  return useQuery({
    queryKey: keys.list,
    queryFn: ({ signal }) => listDocuments(projectId, signal),
    refetchInterval: (query) => (query.state.data?.items.some(busy) ? 2000 : false),
  });
}

export function useDocument(projectId: string, documentId: string) {
  const keys = useKeys(projectId);
  return useQuery({
    queryKey: keys.detail(documentId),
    queryFn: ({ signal }) => getDocument(projectId, documentId, signal),
    refetchInterval: (query) => (query.state.data && busy(query.state.data) ? 2000 : false),
  });
}

export function usePassages(projectId: string, documentId: string, version: number) {
  const keys = useKeys(projectId);
  return useQuery({
    queryKey: keys.passages(documentId, version),
    queryFn: ({ signal }) => getPassages(projectId, documentId, signal),
    enabled: version > 0,
    staleTime: Infinity,
  });
}

export function useKnowledgeSearch(projectId: string, q: string) {
  const keys = useKeys(projectId);
  return useQuery({
    queryKey: keys.search(q),
    queryFn: ({ signal }) => searchKnowledge(projectId, q, signal),
    enabled: q.trim().length >= 2,
  });
}

function useRefresh(projectId: string) {
  const client = useQueryClient();
  const keys = useKeys(projectId);
  return () => client.invalidateQueries({ queryKey: keys.all, refetchType: "active" });
}

export function useUploadDocument(projectId: string) {
  const refresh = useRefresh(projectId);
  return useMutation({
    mutationFn: (file: File) => uploadDocument(projectId, file),
    onSuccess: () => void refresh(),
  });
}

export function useReindexDocument(projectId: string) {
  const refresh = useRefresh(projectId);
  return useMutation({
    mutationFn: (documentId: string) => reindexDocument(projectId, documentId),
    onSuccess: () => void refresh(),
  });
}

export function useDeleteDocument(projectId: string) {
  const refresh = useRefresh(projectId);
  return useMutation({
    mutationFn: (documentId: string) => deleteDocument(projectId, documentId),
    onSuccess: () => void refresh(),
  });
}
