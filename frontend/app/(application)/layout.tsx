import { AppShell } from "@/components/layout/app-shell";

// Toast and Tooltip providers are added here when an application page first
// uses them; the status page uses neither, and each provider ships JavaScript.
export default function ApplicationLayout({ children }: { children: React.ReactNode }) {
  return <AppShell>{children}</AppShell>;
}
