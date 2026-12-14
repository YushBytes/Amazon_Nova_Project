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
        description="Live answers from the NovaFlow backend's health endpoints. This is the only workspace area available in Phase 1; the others appear as their phases are built."
      />
      <StatusPanel />
    </>
  );
}
