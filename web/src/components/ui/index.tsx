"use client";

import { type ComponentProps, type ReactNode, useId } from "react";

import { cn } from "@/lib/cn";

export function Button({
  variant = "primary",
  className,
  ...props
}: ComponentProps<"button"> & { variant?: "primary" | "outline" | "danger" }) {
  return (
    <button
      className={cn(
        "inline-flex min-h-10 cursor-pointer items-center justify-center gap-2 rounded-full px-4.5 font-display text-[0.9375rem] font-medium whitespace-nowrap transition-colors disabled:cursor-not-allowed disabled:opacity-55",
        variant === "primary" && "bg-accent text-on-accent hover:opacity-90",
        variant === "outline" && "border border-line bg-panel text-ink hover:bg-accent-soft",
        variant === "danger" && "border border-line bg-panel text-danger hover:border-danger",
        className,
      )}
      {...props}
    />
  );
}

export function Field({
  label,
  hint,
  error,
  className,
  ...props
}: ComponentProps<"input"> & { label: string; hint?: ReactNode; error?: string }) {
  const id = useId();
  return (
    <div className="space-y-1.5">
      <label htmlFor={id} className="block text-sm font-medium">
        {label}
      </label>
      <input
        id={id}
        aria-invalid={!!error}
        aria-describedby={error || hint ? `${id}-note` : undefined}
        className={cn(
          "h-11 w-full rounded-lg border border-line bg-panel px-3 text-base aria-invalid:border-danger",
          className,
        )}
        {...props}
      />
      {(error || hint) && (
        <p id={`${id}-note`} className={cn("text-sm", error ? "text-danger" : "text-muted")}>
          {error || hint}
        </p>
      )}
    </div>
  );
}

export function CodeField(props: Omit<ComponentProps<typeof Field>, "label"> & { label?: string }) {
  return (
    <Field
      label="Código do aplicativo autenticador"
      inputMode="numeric"
      autoComplete="one-time-code"
      required
      className="font-mono tracking-[0.3em]"
      {...props}
    />
  );
}

export function Notice({ tone = "danger", children }: { tone?: "danger" | "warn"; children: ReactNode }) {
  return (
    <p
      role={tone === "danger" ? "alert" : undefined}
      className={cn(
        "rounded-lg px-3 py-2 text-sm",
        tone === "danger" ? "border border-danger text-danger" : "bg-warn-soft text-warn",
      )}
    >
      {children}
    </p>
  );
}

export function PageHeader({ title, children }: { title: string; children: ReactNode }) {
  return (
    <header className="mb-6 max-w-2xl">
      <h1 className="font-display text-3xl font-semibold tracking-tight text-balance">{title}</h1>
      <p className="mt-1.5 text-muted">{children}</p>
    </header>
  );
}

export function Loading() {
  return (
    <p role="status" className="py-10 text-center text-sm text-muted">
      Carregando…
    </p>
  );
}
