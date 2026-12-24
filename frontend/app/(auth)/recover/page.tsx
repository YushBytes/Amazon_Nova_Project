import type { Metadata } from "next";
import { RecoverForm } from "@/features/auth/auth-forms";

export const metadata: Metadata = { title: "Recover access" };

export default function RecoverPage() {
  return <RecoverForm />;
}
