import type { Metadata } from "next";
import { WorkspaceHeader } from "@/components/layout/workspace-header";
import { StatusPanel } from "@/features/system-status/status-panel";

export const metadata: Metadata = { title: "System status" };

export default function StatusPage() {
  return (
    <>
      <WorkspaceHeader
        crumbs={[{ label: "NovaFlow", href: "/" }, { label: "System" }, { label: "Status" }]}
        title="System status"
        description="Whether NovaFlow is up and processing jobs right now."
      />
      <StatusPanel />
    </>
  );
}
