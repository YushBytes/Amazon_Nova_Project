import type { Metadata } from "next";
import { ProjectKnowledge } from "@/features/knowledge/knowledge";

export const metadata: Metadata = { title: "Knowledge" };

export default async function KnowledgePage({
  params,
}: {
  params: Promise<{ projectId: string }>;
}) {
  const { projectId } = await params;
  return <ProjectKnowledge projectId={projectId} />;
}
