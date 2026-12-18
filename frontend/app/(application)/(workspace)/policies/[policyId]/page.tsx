import type { Metadata } from "next";
import { PolicyDetail } from "@/features/policies/policy-editor";

export const metadata: Metadata = { title: "Brand policy" };

export default async function PolicyPage({ params }: { params: Promise<{ policyId: string }> }) {
  const { policyId } = await params;
  return <PolicyDetail policyId={policyId} />;
}
