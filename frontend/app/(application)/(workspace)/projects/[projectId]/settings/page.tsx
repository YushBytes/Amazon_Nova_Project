import type { Metadata } from "next";
import { ProjectSettings } from "@/features/projects/project-detail";

export const metadata: Metadata = { title: "Project settings" };

export default async function ProjectSettingsPage({
  params,
}: {
  params: Promise<{ projectId: string }>;
}) {
  const { projectId } = await params;
  return <ProjectSettings projectId={projectId} />;
}
