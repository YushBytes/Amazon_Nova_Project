import type { Metadata } from "next";
import { ProjectReports } from "@/features/reports/project-reports";

export const metadata: Metadata = { title: "Reports" };

export default async function ReportsPage({ params }: { params: Promise<{ projectId: string }> }) {
  const { projectId } = await params;
  return <ProjectReports projectId={projectId} />;
}
