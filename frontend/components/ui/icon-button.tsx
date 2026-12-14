"use client";

import { cn } from "@/lib/utils/cn";
import { buttonClasses, type ButtonProps } from "./button";
import { Tooltip } from "./tooltip";

interface IconButtonProps extends Omit<ButtonProps, "children" | "asChild" | "loading"> {
  /** Accessible name and tooltip text. Required: an icon alone has no name. */
  label: string;
  icon: React.ReactNode;
}

export function IconButton({
  label,
  icon,
  size = "md",
  variant = "ghost",
  className,
  type,
  ...props
}: IconButtonProps) {
  return (
    <Tooltip content={label}>
      <button
        type={type ?? "button"}
        aria-label={label}
        className={cn(
          buttonClasses(variant, size),
          size === "sm" ? "w-8 px-0" : "w-10 px-0",
          className,
        )}
        {...props}
      >
        <span aria-hidden="true">{icon}</span>
      </button>
    </Tooltip>
  );
}
