import type { Metadata } from "next";
import { ReportView } from "@/features/reports/report-view";

export const metadata: Metadata = { title: "Report" };

export default async function ReportPage({
  params,
}: {
  params: Promise<{ projectId: string; reportId: string }>;
}) {
  const { projectId, reportId } = await params;
  return <ReportView projectId={projectId} reportId={reportId} />;
}
