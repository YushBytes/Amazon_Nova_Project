"use client";

import { useState } from "react";
import { Menu } from "lucide-react";
import { Dialog, DialogContent, DialogTrigger } from "@/components/ui/dialog";
import { Wordmark } from "@/components/shared/wordmark";
import { Badge } from "@/components/ui/badge";
import { AccountMenu } from "@/features/session/account-menu";
import { AppNav } from "./app-nav";

export function AppShell({ children }: { children: React.ReactNode }) {
  const [drawerOpen, setDrawerOpen] = useState(false);

  return (
    <div className="flex min-h-dvh flex-col">
      <header className="border-ink bg-canvas sticky top-0 z-30 flex h-14 items-center justify-between gap-4 border-b px-5 lg:px-8">
        <div className="flex items-center gap-3">
          <Dialog open={drawerOpen} onOpenChange={setDrawerOpen}>
            <DialogTrigger
              aria-label="Open navigation"
              className="hover:bg-sunken -ml-2 inline-flex size-10 items-center justify-center lg:hidden"
            >
              <Menu aria-hidden="true" className="size-5" strokeWidth={1.5} />
            </DialogTrigger>
            <DialogContent title="Navigation" placement="drawer">
              <AppNav onNavigate={() => setDrawerOpen(false)} />
            </DialogContent>
          </Dialog>
          <Wordmark />
        </div>
        <div className="flex items-center gap-3">
          {/* Visibility on a wrapper: Badge's own inline-flex would override hidden. */}
          <span className="hidden sm:block">
            <Badge tone="warning">In development</Badge>
          </span>
          <AccountMenu />
        </div>
      </header>
      <div className="flex flex-1">
        <aside className="border-rule bg-canvas hidden w-60 shrink-0 border-r px-2 py-6 lg:block">
          <AppNav />
        </aside>
        <main id="main" tabIndex={-1} className="min-w-0 flex-1 px-5 py-8 outline-none lg:px-8">
          <div className="mx-auto max-w-(--container-app)">{children}</div>
        </main>
      </div>
    </div>
  );
}
