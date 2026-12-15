import { AppShell } from "@/components/layout/app-shell";
import { ToastProvider } from "@/components/ui/toast";
import { AppProviders } from "@/features/session/session";

// Server state (TanStack Query), the session and toasts for every application
// page. The status page is public; the workspace pages add a session guard.
export default function ApplicationLayout({ children }: { children: React.ReactNode }) {
  return (
    <AppProviders>
      <ToastProvider>
        <AppShell>{children}</AppShell>
      </ToastProvider>
    </AppProviders>
  );
}
