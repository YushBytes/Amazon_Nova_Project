import { RequireSession } from "@/features/session/require-session";

// Pages here need a signed-in session. The guard only decides what to SHOW;
// the API authorizes every request on its own.
export default function WorkspaceLayout({ children }: { children: React.ReactNode }) {
  return <RequireSession>{children}</RequireSession>;
}
