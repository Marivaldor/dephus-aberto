import type { ReactNode } from "react";

import { cn } from "@/lib/cn";

import { Avatar, type Mood } from "./avatar";

/** Faixa de cor cheia no alto da tela, com o avatar sentado na borda de baixo. */
export function Stage({
  mood,
  size = "large",
  children,
  className,
}: {
  mood: Mood;
  size?: "large" | "small";
  children: ReactNode;
  className?: string;
}) {
  const active = mood === "ouvindo" || mood === "falando";
  return (
    <div
      className={cn(
        // cqw mede a folha de conteúdo sem as margens, que a faixa também cobre.
        "-mx-5 -mt-7 flex w-[calc(100cqw+2.5rem)] justify-between gap-4 bg-stage px-5 text-ink md:-mx-10 md:w-[calc(100cqw+5rem)] md:px-10 lg:rounded-b-[1.75rem]",
        size === "large" ? "items-end pt-10" : "items-end pt-3",
        className,
      )}
    >
      <div className={cn("min-w-0 flex-1", size === "large" ? "self-center pb-8" : "self-center py-2")}>
        {children}
      </div>
      <Avatar
        mood={mood}
        className={cn(
          "transition-[width] duration-300",
          size === "large" ? "w-32 sm:w-56" : active ? "w-28" : "w-16",
        )}
      />
    </div>
  );
}
