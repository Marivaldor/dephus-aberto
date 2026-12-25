import { Avatar } from "./avatar";

/** Sentado na linha do nome, com a cor e o acessório que o dono escolheu. */
export function Logo({ className }: { className?: string }) {
  return (
    <span className="flex items-end gap-2 font-display text-2xl leading-none font-semibold tracking-tight">
      <Avatar className={className ?? "w-10"} />
      Dephus
    </span>
  );
}
