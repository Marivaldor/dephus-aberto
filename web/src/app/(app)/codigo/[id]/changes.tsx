import { Diff } from "@/components/diff";
import { Notice } from "@/components/ui";
import { Section } from "@/components/ui/section";
import type { FixDetail } from "@/lib/api";

import { Part, Risks } from "./plan";
import { Comparison } from "./tests";

export function Changes({ data, path }: { data: FixDetail; path: string }) {
  const file = `correcao-${data.id.replaceAll("-", "").slice(0, 10)}.patch`;
  const good = data.verdict.kind === "corrigida";
  return (
    <>
      <Section title="Resultado">
        <div className="space-y-4">
          {data.verdict.text &&
            (good ? (
              <p className="font-medium">{data.verdict.text}</p>
            ) : (
              <Notice tone="warn">{data.verdict.text}</Notice>
            ))}
          {data.warnings.map((warning) => (
            <Notice key={warning} tone="warn">
              {warning}
            </Notice>
          ))}
          {data.unresolved && (
            <Part title="O que ficou sem resolver">
              <pre className="max-w-2xl text-sm whitespace-pre-wrap break-words">
                {data.unresolved}
              </pre>
            </Part>
          )}
          <Comparison data={data} />
        </div>
      </Section>
      {data.changed.length > 0 && (
        <Section
          title="Alterações"
          note="Leia antes de usar. Um teste que passa não garante que a mudança é a certa."
        >
          <div className="space-y-5">
            <div className="max-w-2xl space-y-4 break-words">
              {data.explanation && <p>{data.explanation}</p>}
              <Risks risks={data.risks} />
            </div>
            <Diff text={data.diff} />
            {data.diff_cut && (
              <Notice tone="warn">A lista foi cortada. O arquivo baixado traz tudo.</Notice>
            )}
            <div className="max-w-2xl space-y-2 text-sm">
              <a
                href={`${path}/patch`}
                className="inline-flex min-h-10 items-center rounded-lg border border-line bg-panel px-4 font-medium hover:bg-accent-soft"
              >
                Baixar alterações
              </a>
              <p className="break-words">
                Na pasta do projeto, <code>git apply {file}</code> aplica e{" "}
                <code>git apply -R {file}</code> desfaz.
              </p>
            </div>
          </div>
        </Section>
      )}
    </>
  );
}
