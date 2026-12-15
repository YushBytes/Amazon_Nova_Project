import type { Metadata } from "next";
import { ProjectOverview } from "@/features/projects/project-detail";

// Static on purpose: the server never renders a project's name, so nothing
// about a project reaches anyone the API has not authorized. The browser sets
// the real title after the API returns the project.
export const metadata: Metadata = { title: "Project" };

export default async function ProjectPage({ params }: { params: Promise<{ projectId: string }> }) {
  const { projectId } = await params;
  return <ProjectOverview projectId={projectId} />;
}
