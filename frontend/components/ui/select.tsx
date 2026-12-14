"use client";

import { Select as S } from "radix-ui";
import { Check, ChevronDown } from "lucide-react";
import { cn } from "@/lib/utils/cn";
import { Field, controlClasses } from "./field";

interface SelectProps {
  label: string;
  options: ReadonlyArray<{ value: string; label: string; disabled?: boolean }>;
  value?: string;
  defaultValue?: string;
  onValueChange?: (value: string) => void;
  placeholder?: string;
  help?: string;
  error?: string;
  disabled?: boolean;
}

export function Select({
  label,
  options,
  placeholder = "Select…",
  help,
  error,
  ...props
}: SelectProps) {
  return (
    <Field label={label} help={help} error={error}>
      {({ id, describedBy, invalid }) => (
        <S.Root {...props}>
          <S.Trigger
            id={id}
            aria-describedby={describedBy}
            aria-invalid={invalid || undefined}
            className={cn(controlClasses, "flex h-10 items-center justify-between gap-2 text-left")}
          >
            <S.Value placeholder={placeholder} />
            <S.Icon>
              <ChevronDown aria-hidden="true" className="text-muted size-4" strokeWidth={1.5} />
            </S.Icon>
          </S.Trigger>
          <S.Portal>
            <S.Content
              position="popper"
              sideOffset={4}
              className="bg-raised border-ink z-50 min-w-(--radix-select-trigger-width) border shadow-(--shadow-overlay)"
            >
              <S.Viewport className="p-1">
                {options.map((option) => (
                  <S.Item
                    key={option.value}
                    value={option.value}
                    disabled={option.disabled}
                    className="type-body data-highlighted:bg-sunken relative flex h-9 cursor-default items-center pr-3 pl-8 outline-none select-none data-disabled:opacity-45"
                  >
                    <S.ItemIndicator className="absolute left-2">
                      <Check aria-hidden="true" className="size-4" strokeWidth={1.5} />
                    </S.ItemIndicator>
                    <S.ItemText>{option.label}</S.ItemText>
                  </S.Item>
                ))}
              </S.Viewport>
            </S.Content>
          </S.Portal>
        </S.Root>
      )}
    </Field>
  );
}
