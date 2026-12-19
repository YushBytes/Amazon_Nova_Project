import type { Metadata } from "next";
import { EvaluationDashboard } from "@/features/evaluation/evaluation-dashboard";

export const metadata: Metadata = { title: "Evaluation" };

export default function EvaluationPage() {
  return <EvaluationDashboard />;
}
