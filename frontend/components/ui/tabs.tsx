"use client";

import { Tabs as T } from "radix-ui";

export const Tabs = T.Root;
export const TabsContent = T.Content;

/** Text tabs, 2px ink underline on the active tab; arrow keys move between tabs. */
export function TabsList({
  label,
  tabs,
}: {
  label: string;
  tabs: ReadonlyArray<{ value: string; label: string }>;
}) {
  return (
    <T.List aria-label={label} className="border-rule flex gap-6 border-b">
      {tabs.map((tab) => (
        <T.Trigger
          key={tab.value}
          value={tab.value}
          className="type-label text-muted hover:text-ink data-[state=active]:border-ink data-[state=active]:text-ink -mb-px border-b-2 border-transparent py-2.5"
        >
          {tab.label}
        </T.Trigger>
      ))}
    </T.List>
  );
}
