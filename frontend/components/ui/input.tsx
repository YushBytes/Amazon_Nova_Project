"use client";

import { cn } from "@/lib/utils/cn";
import { Field, controlClasses } from "./field";

interface InputProps extends Omit<React.InputHTMLAttributes<HTMLInputElement>, "id"> {
  label: string;
  help?: string;
  error?: string;
}

export function Input({ label, help, error, className, ...props }: InputProps) {
  return (
    <Field label={label} help={help} error={error}>
      {({ id, describedBy, invalid }) => (
        <input
          id={id}
          aria-describedby={describedBy}
          aria-invalid={invalid || undefined}
          className={cn(controlClasses, "h-10", className)}
          {...props}
        />
      )}
    </Field>
  );
}
