"use client";

import { type ComponentProps, useId } from "react";

/** Campo de texto que cresce com o conteúdo. */
export function Area({
  label,
  hint,
  ...props
}: ComponentProps<"textarea"> & { label: string; hint?: string }) {
  const id = useId();
  return (
    <div className="space-y-1.5">
      <label htmlFor={id} className="block text-sm font-medium">
        {label}
      </label>
      <textarea
        id={id}
        rows={2}
        aria-describedby={hint ? `${id}-note` : undefined}
        className="field-sizing-content w-full rounded-lg border border-line bg-panel px-3 py-2 text-base"
        {...props}
      />
      {hint && (
        <p id={`${id}-note`} className="text-sm text-muted">
          {hint}
        </p>
      )}
    </div>
  );
}
