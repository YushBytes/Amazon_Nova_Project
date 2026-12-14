"use client";

import { Tooltip as T } from "radix-ui";

export const TooltipProvider = ({ children }: { children: React.ReactNode }) => (
  <T.Provider delayDuration={300}>{children}</T.Provider>
);

/** Supplementary label. Never the only place information lives (DESIGN.md §6). */
export function Tooltip({ content, children }: { content: string; children: React.ReactNode }) {
  return (
    <T.Root>
      <T.Trigger asChild>{children}</T.Trigger>
      <T.Portal>
        <T.Content
          sideOffset={6}
          className="type-small bg-ink text-raised z-50 max-w-64 px-2.5 py-1.5 shadow-(--shadow-overlay)"
        >
          {content}
        </T.Content>
      </T.Portal>
    </T.Root>
  );
}
