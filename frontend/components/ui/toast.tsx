"use client";

import { createContext, useCallback, useContext, useState } from "react";
import { Toast as T } from "radix-ui";
import { X } from "lucide-react";
import { cn } from "@/lib/utils/cn";
import { toneFill, type Tone } from "./tone";

interface ToastMessage {
  id: number;
  title: string;
  description?: string;
  tone: Extract<Tone, "success" | "danger" | "info" | "warning">;
}

const ToastContext = createContext<((toast: Omit<ToastMessage, "id">) => void) | null>(null);

/** Success toasts auto-dismiss after 5s; errors stay until closed (DESIGN.md §6). */
export function ToastProvider({ children }: { children: React.ReactNode }) {
  const [toasts, setToasts] = useState<ToastMessage[]>([]);
  const show = useCallback((toast: Omit<ToastMessage, "id">) => {
    setToasts((current) => [...current, { ...toast, id: Date.now() + Math.random() }]);
  }, []);

  return (
    <ToastContext.Provider value={show}>
      <T.Provider swipeDirection="right">
        {children}
        {toasts.map((toast) => (
          <T.Root
            key={toast.id}
            duration={toast.tone === "danger" ? Infinity : 5000}
            type={toast.tone === "danger" ? "foreground" : "background"}
            onOpenChange={(open) => {
              if (!open) setToasts((current) => current.filter((t) => t.id !== toast.id));
            }}
            className="bg-raised border-ink relative flex gap-3 border py-3 pr-10 pl-4 shadow-(--shadow-overlay)"
          >
            <span
              aria-hidden="true"
              className={cn("absolute inset-y-0 left-0 w-[3px]", toneFill[toast.tone])}
            />
            <div className="flex flex-col gap-0.5">
              <T.Title className="type-label">{toast.title}</T.Title>
              {toast.description ? (
                <T.Description className="type-small text-ink-2">{toast.description}</T.Description>
              ) : null}
            </div>
            <T.Close
              aria-label="Dismiss notification"
              className="text-muted hover:text-ink absolute top-2 right-2 p-1"
            >
              <X aria-hidden="true" className="size-4" strokeWidth={1.5} />
            </T.Close>
          </T.Root>
        ))}
        <T.Viewport className="fixed right-0 bottom-0 z-50 flex w-full max-w-sm flex-col gap-2 p-4 outline-none" />
      </T.Provider>
    </ToastContext.Provider>
  );
}

export function useToast() {
  const show = useContext(ToastContext);
  if (!show) throw new Error("useToast must be used inside <ToastProvider>.");
  return show;
}
