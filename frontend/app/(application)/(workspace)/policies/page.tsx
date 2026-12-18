import type { Metadata } from "next";
import { PolicyLibrary } from "@/features/policies/policy-library";

export const metadata: Metadata = { title: "Brand policies" };

export default function PoliciesPage() {
  return <PolicyLibrary />;
}
