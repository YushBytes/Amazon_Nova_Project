"use client";

import { DropdownMenu as M } from "radix-ui";
import { cn } from "@/lib/utils/cn";

export const DropdownMenu = M.Root;
export const DropdownMenuTrigger = M.Trigger;

export function DropdownMenuContent({ children }: { children: React.ReactNode }) {
  return (
    <M.Portal>
      <M.Content
        sideOffset={4}
        align="end"
        className="bg-raised border-ink z-50 min-w-44 border p-1 shadow-(--shadow-overlay)"
      >
        {children}
      </M.Content>
    </M.Portal>
  );
}

export function DropdownMenuItem({
  children,
  onSelect,
  destructive = false,
  disabled,
}: {
  children: React.ReactNode;
  onSelect?: () => void;
  destructive?: boolean;
  disabled?: boolean;
}) {
  return (
    <M.Item
      onSelect={onSelect}
      disabled={disabled}
      className={cn(
        "type-body data-highlighted:bg-sunken flex h-9 cursor-default items-center px-3 outline-none select-none data-disabled:opacity-45",
        destructive && "text-accent",
      )}
    >
      {children}
    </M.Item>
  );
}
