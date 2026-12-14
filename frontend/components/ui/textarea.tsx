"use client";

import { cn } from "@/lib/utils/cn";
import { Field, controlClasses } from "./field";

interface TextareaProps extends Omit<React.TextareaHTMLAttributes<HTMLTextAreaElement>, "id"> {
  label: string;
  help?: string;
  error?: string;
}

export function Textarea({ label, help, error, className, rows = 4, ...props }: TextareaProps) {
  return (
    <Field label={label} help={help} error={error}>
      {({ id, describedBy, invalid }) => (
        <textarea
          id={id}
          rows={rows}
          aria-describedby={describedBy}
          aria-invalid={invalid || undefined}
          className={cn(controlClasses, "py-2", className)}
          {...props}
        />
      )}
    </Field>
  );
}
