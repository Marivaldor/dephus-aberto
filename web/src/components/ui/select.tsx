"use client";

import { type ComponentProps, useId } from "react";

import { cn } from "@/lib/cn";

export function Select({
  label,
  hideLabel,
  className,
  children,
  ...props
}: ComponentProps<"select"> & { label: string; hideLabel?: boolean }) {
  const id = useId();
  return (
    <div className="space-y-1.5">
      <label htmlFor={id} className={cn("block text-sm font-medium", hideLabel && "sr-only")}>
        {label}
      </label>
      <select
        id={id}
        className={cn("h-11 w-full rounded-lg border border-line bg-panel px-2 text-base", className)}
        {...props}
      >
        {children}
      </select>
    </div>
  );
}
