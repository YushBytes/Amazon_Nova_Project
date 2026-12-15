"use client";

import { Dialog as D } from "radix-ui";
import { X } from "lucide-react";
import { cn } from "@/lib/utils/cn";

export const Dialog = D.Root;
export const DialogTrigger = D.Trigger;
export const DialogClose = D.Close;

const placements = {
  center: "top-1/2 left-1/2 w-[min(32rem,calc(100vw-2rem))] -translate-x-1/2 -translate-y-1/2",
  drawer: "top-0 left-0 h-dvh w-[min(20rem,85vw)] overflow-y-auto",
} as const;

interface DialogContentProps {
  title: string;
  /** `drawer` slides in from the left edge (mobile navigation). */
  placement?: keyof typeof placements;
  description?: string;
  children?: React.ReactNode;
  className?: string;
  /**
   * For a dialog opened from code (no DialogTrigger): the element to focus
   * when it closes. Radix returns focus only to a Trigger, so without this
   * focus would fall to the page body.
   */
  returnFocus?: React.RefObject<HTMLElement | null>;
}

/** Focus is trapped while open and returned to the trigger on close; Esc closes. */
export function DialogContent({
  title,
  description,
  children,
  className,
  placement = "center",
  returnFocus,
}: DialogContentProps) {
  return (
    <D.Portal>
      <D.Overlay className="bg-scrim fixed inset-0 z-40" />
      <D.Content
        className={cn(
          "bg-raised border-ink fixed z-50 border p-6 shadow-(--shadow-overlay)",
          placements[placement],
          className,
        )}
        onCloseAutoFocus={(event) => {
          if (returnFocus?.current) {
            event.preventDefault();
            returnFocus.current.focus();
          }
        }}
        // Radix requires an explicit undefined when there is deliberately no description.
        {...(description ? {} : { "aria-describedby": undefined })}
      >
        <div className="mb-4 flex items-start justify-between gap-4">
          <D.Title className="type-h3">{title}</D.Title>
          <D.Close aria-label="Close" className="text-muted hover:text-ink -m-1 p-1">
            <X aria-hidden="true" className="size-5" strokeWidth={1.5} />
          </D.Close>
        </div>
        {description ? (
          <D.Description className="type-body text-ink-2 mb-4">{description}</D.Description>
        ) : null}
        {children}
      </D.Content>
    </D.Portal>
  );
}
