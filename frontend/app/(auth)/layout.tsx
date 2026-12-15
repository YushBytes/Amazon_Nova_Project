import Link from "next/link";
import { ArrowLeft } from "lucide-react";
import { Wordmark } from "@/components/shared/wordmark";
import { ViewerIllustration } from "@/components/marketing/viewer-illustration";
import { AppProviders } from "@/features/session/session";

/**
 * Sign-in and sign-up: an editorial split. The left column says what NovaFlow
 * is and what works today; the right column is the form. The left column is
 * hidden below lg, where the form is the whole page.
 */
export default function AuthLayout({ children }: { children: React.ReactNode }) {
  return (
    <AppProviders>
      <div className="grid min-h-dvh lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
        <aside className="border-ink bg-canvas hidden flex-col justify-between gap-10 border-r px-10 py-8 lg:flex">
          <Wordmark />
          <div className="flex flex-col gap-6">
            <p className="type-h2 max-w-[22ch] font-serif">
              Every frame examined. Every finding placed. Every correction approved by a person.
            </p>
            <ViewerIllustration />
          </div>
          <dl className="type-small text-ink-2 grid grid-cols-[auto_1fr] gap-x-4 gap-y-2">
            <dt className="type-caption text-success">Available</dt>
            <dd>Accounts and private project workspaces.</dd>
            <dt className="type-caption text-muted">Planned</dt>
            <dd>Video upload and analysis (Phase 3), brand policies (Phase 4).</dd>
          </dl>
        </aside>
        <main
          id="main"
          tabIndex={-1}
          className="flex flex-col px-5 py-6 outline-none md:px-10 lg:px-16"
        >
          <div className="flex items-center justify-between gap-4">
            <span className="lg:hidden">
              <Wordmark />
            </span>
            <Link
              href="/"
              className="type-label text-ink-2 hover:text-ink ml-auto inline-flex items-center gap-1.5 underline-offset-4 hover:underline"
            >
              <ArrowLeft aria-hidden="true" className="size-4" strokeWidth={1.5} />
              Home
            </Link>
          </div>
          <div className="mx-auto flex w-full max-w-[26rem] flex-1 flex-col justify-center py-12">
            {children}
          </div>
        </main>
      </div>
    </AppProviders>
  );
}
