import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { Showcase } from "./showcase";

export const metadata: Metadata = {
  title: "Component showcase (development only)",
  robots: { index: false },
};

/** Development-only design-system review page. A production build serves 404. */
export default function ComponentShowcasePage() {
  if (process.env.NODE_ENV === "production") notFound();
  return <Showcase />;
}
