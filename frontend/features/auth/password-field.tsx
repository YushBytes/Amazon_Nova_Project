"use client";

import { useState } from "react";
import { Eye, EyeOff } from "lucide-react";
import { Field, controlClasses } from "@/components/ui/field";
import { cn } from "@/lib/utils/cn";

interface PasswordFieldProps extends Omit<
  React.InputHTMLAttributes<HTMLInputElement>,
  "id" | "type"
> {
  label: string;
  help?: string;
  error?: string;
  ref?: React.Ref<HTMLInputElement>;
}

/** A password input with a show/hide toggle. Paste and password managers work
 * as usual; the value is never stored anywhere but the input itself. */
export function PasswordField({ label, help, error, className, ...props }: PasswordFieldProps) {
  const [visible, setVisible] = useState(false);
  return (
    <Field label={label} help={help} error={error}>
      {({ id, describedBy, invalid }) => (
        <div className="relative">
          <input
            id={id}
            type={visible ? "text" : "password"}
            aria-describedby={describedBy}
            aria-invalid={invalid || undefined}
            spellCheck={false}
            autoCapitalize="none"
            className={cn(controlClasses, "h-10 pr-11", className)}
            {...props}
          />
          <button
            type="button"
            aria-controls={id}
            aria-pressed={visible}
            aria-label={visible ? "Hide password" : "Show password"}
            onClick={() => setVisible((v) => !v)}
            className="text-muted hover:text-ink absolute inset-y-0 right-0 flex w-10 items-center justify-center"
          >
            {visible ? (
              <EyeOff aria-hidden="true" className="size-4" strokeWidth={1.5} />
            ) : (
              <Eye aria-hidden="true" className="size-4" strokeWidth={1.5} />
            )}
          </button>
        </div>
      )}
    </Field>
  );
}
