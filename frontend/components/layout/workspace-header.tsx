import Link from "next/link";
import { ChevronRight } from "lucide-react";

export interface Crumb {
  label: string;
  href?: string;
}

export function Breadcrumbs({ items }: { items: ReadonlyArray<Crumb> }) {
  return (
    <nav aria-label="Breadcrumb">
      <ol className="type-small text-muted flex flex-wrap items-center gap-1.5">
        {items.map((item, index) => {
          const last = index === items.length - 1;
          return (
            <li key={item.label} className="flex items-center gap-1.5">
              {item.href && !last ? (
                <Link
                  href={item.href}
                  className="hover:text-ink underline-offset-4 hover:underline"
                >
                  {item.label}
                </Link>
              ) : (
                <span
                  aria-current={last ? "page" : undefined}
                  className={last ? "text-ink" : undefined}
                >
                  {item.label}
                </span>
              )}
              {last ? null : (
                <ChevronRight aria-hidden="true" className="size-3.5" strokeWidth={1.5} />
              )}
            </li>
          );
        })}
      </ol>
    </nav>
  );
}

export function WorkspaceHeader({
  crumbs,
  title,
  description,
  actions,
}: {
  crumbs: ReadonlyArray<Crumb>;
  title: string;
  description?: string;
  actions?: React.ReactNode;
}) {
  return (
    <div className="mb-8 flex flex-col gap-3">
      <Breadcrumbs items={crumbs} />
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="flex flex-col gap-2">
          <h1 className="type-h1">{title}</h1>
          {description ? <p className="type-body text-ink-2 max-w-prose">{description}</p> : null}
        </div>
        {actions}
      </div>
    </div>
  );
}
