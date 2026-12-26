"use client";

import { useState } from "react";
import Link from "next/link";
import { Menu } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogTrigger } from "@/components/ui/dialog";
import { Wordmark } from "@/components/shared/wordmark";
import { REPOSITORY_URL } from "@/lib/site";

const LINKS = [
  { label: "Try me", href: "/#try" },
  { label: "Method", href: "/#method" },
  { label: "Evidence", href: "/#evidence" },
  { label: "Architecture", href: "/#architecture" },
  { label: "Source", href: REPOSITORY_URL, external: true },
] as const;

function NavLinks({
  onNavigate,
  vertical = false,
}: {
  onNavigate?: () => void;
  vertical?: boolean;
}) {
  return (
    <ul className={vertical ? "flex flex-col" : "flex items-center gap-8"}>
      {LINKS.map((link) => (
        <li key={link.label}>
          <Link
            href={link.href}
            onClick={onNavigate}
            {...("external" in link ? { target: "_blank", rel: "noopener noreferrer" } : {})}
            className={
              vertical
                ? "type-h3 border-rule flex h-14 items-center border-b"
                : "type-label text-ink-2 hover:text-ink underline-offset-4 hover:underline"
            }
          >
            {link.label}
            {"external" in link ? (
              <span className="sr-only"> (opens GitHub in a new tab)</span>
            ) : null}
          </Link>
        </li>
      ))}
    </ul>
  );
}

export function SiteHeader() {
  const [open, setOpen] = useState(false);
  return (
    <header className="mx-auto max-w-(--container-marketing) px-5 md:px-6 lg:px-10">
      <div className="border-ink flex h-[72px] items-center justify-between gap-6 border-b">
        <Wordmark />
        <nav aria-label="Primary" className="hidden md:block">
          <NavLinks />
        </nav>
        <div className="flex items-center gap-2">
          {/* Visibility on a wrapper: Button's own inline-flex would override `hidden`. */}
          <div className="hidden items-center gap-2 md:flex">
            <Button asChild variant="ghost">
              <Link href="/sign-in">Sign in</Link>
            </Button>
            <Button asChild>
              <Link href="/sign-up">Get started</Link>
            </Button>
          </div>
          <Dialog open={open} onOpenChange={setOpen}>
            <DialogTrigger asChild>
              <Button variant="secondary" className="md:hidden" aria-label="Open menu">
                <Menu aria-hidden="true" className="size-5" strokeWidth={1.5} />
                Menu
              </Button>
            </DialogTrigger>
            <DialogContent title="Menu" placement="drawer">
              <nav aria-label="Primary">
                <NavLinks vertical onNavigate={() => setOpen(false)} />
              </nav>
              <div className="mt-6 flex flex-col gap-3">
                <Button asChild className="w-full">
                  <Link href="/sign-up" onClick={() => setOpen(false)}>
                    Get started
                  </Link>
                </Button>
                <Button asChild variant="secondary" className="w-full">
                  <Link href="/sign-in" onClick={() => setOpen(false)}>
                    Sign in
                  </Link>
                </Button>
                <Link
                  href="/status"
                  onClick={() => setOpen(false)}
                  className="type-label text-ink-2 hover:text-ink py-2 underline-offset-4 hover:underline"
                >
                  System status
                </Link>
              </div>
            </DialogContent>
          </Dialog>
        </div>
      </div>
    </header>
  );
}
