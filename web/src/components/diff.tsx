import { cn } from "@/lib/cn";

/** Diferenças no formato do Git. As linhas trazem o sinal, além da cor. */
export function Diff({ text }: { text: string }) {
  return (
    <pre
      tabIndex={0}
      aria-label="Diferenças"
      className="max-h-[36rem] overflow-auto rounded-lg border border-line bg-panel py-2 text-xs leading-5"
    >
      <code className="block w-max min-w-full">
        {text
          .replace(/\n$/, "")
          .split("\n")
          .map((line, position) => (
            <span
              key={position}
              className={cn(
                "block px-3",
                /^(diff --git|---|\+\+\+|new file|deleted file) ?/.test(line)
                  ? "font-medium"
                  : line.startsWith("+")
                    ? "bg-added"
                    : line.startsWith("-")
                      ? "bg-removed"
                      : "text-muted",
              )}
            >
              {line || " "}
            </span>
          ))}
      </code>
    </pre>
  );
}
