import type { Metadata } from "next";
import { DocumentReader } from "@/features/knowledge/document-reader";

export const metadata: Metadata = { title: "Guideline document" };

export default async function DocumentPage({
  params,
}: {
  params: Promise<{ projectId: string; documentId: string }>;
}) {
  const { projectId, documentId } = await params;
  return <DocumentReader projectId={projectId} documentId={documentId} />;
}
