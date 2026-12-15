"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { cn } from "@/lib/utils/cn";
import { APP_NAV } from "./navigation";

/** Shared by the desktop sidebar and the mobile drawer. */
export function AppNav({ onNavigate }: { onNavigate?: () => void }) {
  const pathname = usePathname();
  // A section stays current on its sub-pages (a project's detail page is
  // still "Projects").
  const isCurrent = (href: string) => pathname === href || pathname.startsWith(`${href}/`);
  return (
    <nav aria-label="Application" className="flex flex-col gap-6">
      {APP_NAV.map(({ group, items }) => (
        <div key={group} className="flex flex-col gap-1">
          {/* A list label, not a heading: sidebar labels must not precede the page h1. */}
          <p id={`nav-group-${group}`} className="type-caption text-muted px-3 pb-1">
            {group}
          </p>
          <ul aria-labelledby={`nav-group-${group}`} className="flex flex-col">
            {items.map((item) =>
              item.href ? (
                <li key={item.label}>
                  <Link
                    href={item.href}
                    onClick={onNavigate}
                    aria-current={isCurrent(item.href) ? "page" : undefined}
                    className={cn(
                      "type-body flex min-h-10 items-center px-3 transition-colors duration-(--duration-micro)",
                      isCurrent(item.href)
                        ? "bg-raised text-ink shadow-[inset_2px_0_0_var(--color-accent)]"
                        : "text-ink-2 hover:bg-sunken hover:text-ink",
                    )}
                  >
                    {item.label}
                  </Link>
                </li>
              ) : (
                <li
                  key={item.label}
                  className="flex min-h-10 items-center justify-between gap-2 px-3"
                >
                  <span className="type-body text-muted">{item.label}</span>
                  <span className="type-caption text-muted">
                    <span className="sr-only">not built yet, planned for </span>
                    {item.phase}
                  </span>
                </li>
              ),
            )}
          </ul>
        </div>
      ))}
    </nav>
  );
}
