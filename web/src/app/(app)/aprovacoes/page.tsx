"use client";

import { useSensitiveAction } from "@/components/confirm-code";
import { Diff } from "@/components/diff";
import { Button, Loading, Notice, PageHeader } from "@/components/ui";
import { Section } from "@/components/ui/section";
import { type ActionRequest, api } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { refreshStatus } from "@/lib/status";
import { useLoad } from "@/lib/use-load";

type Tool = {
  tool: string;
  label: string;
  description: string;
  destructive: boolean;
  external: boolean;
  contexts: { slug: string; name: string; autonomy_level: number; allowed: boolean }[];
};

/** Um envio de código traz as diferenças inteiras, que precisam de outra forma de leitura. */
const isText = (line: string) => !line.startsWith("diff --git ");

export default function ApprovalsPage() {
  const { data, error, act } = useLoad<{ pending: ActionRequest[]; history: ActionRequest[] }>(
    "/api/v1/actions",
  );
  const tools = useLoad<Tool[]>("/api/v1/authorizations");
  const { run, dialog } = useSensitiveAction();

  async function decide(action: ActionRequest, verb: "approve" | "reject") {
    await act(() =>
      run(() =>
        api(`/api/v1/actions/${action.id}/${verb}`, "POST", { fingerprint: action.fingerprint }),
      ),
    );
    refreshStatus();
    // A execução é imediata, mas acontece em outro processo.
    if (verb === "approve") setTimeout(() => void act(async () => undefined), 2000);
  }

  return (
    <>
      <PageHeader title="Aprovações">
        Ações que o Dephus preparou. Cada aprovação vale uma vez, só para o que está escrito aqui, e
        expira em 48 horas.
      </PageHeader>
      {(error || tools.error) && <Notice>{error || tools.error}</Notice>}
      {!data && !error && <Loading />}
      {data && (
        <div className="space-y-9">
          <Section title="Aguardando você">
            <ul className="divide-y divide-line border-y border-line">
              {data.pending.length === 0 && (
                <li className="py-4 text-muted">Nada depende da sua aprovação agora.</li>
              )}
              {data.pending.map((action) => (
                <li key={action.id} className="space-y-3 py-5">
                  <div>
                    <p className="font-medium">{action.summary}</p>
                    <p className="text-sm text-muted">
                      {action.context}. {action.tool_label}. Expira em{" "}
                      {formatDate(action.expires_at)}
                    </p>
                  </div>
                  <ul className="list-disc space-y-0.5 pl-5 text-sm break-words">
                    {action.preview.filter(isText).map((line, position) => (
                      <li key={position} className="whitespace-pre-wrap">
                        {line}
                      </li>
                    ))}
                  </ul>
                  {action.preview
                    .filter((line) => !isText(line))
                    .map((line, position) => (
                      <Diff key={position} text={line} />
                    ))}
                  {action.external && (
                    <Notice tone="warn">
                      Sai do Dephus: estes dados vão para outro sistema, em seu nome, e outras pessoas podem ver.
                    </Notice>
                  )}
                  {action.destructive && (
                    <Notice tone="warn">Não pode ser desfeita. Pede o segundo fator.</Notice>
                  )}
                  <div className="flex gap-2">
                    <Button onClick={() => decide(action, "approve")}>Aprovar</Button>
                    <Button variant="outline" onClick={() => decide(action, "reject")}>
                      Recusar
                    </Button>
                  </div>
                </li>
              ))}
            </ul>
          </Section>

          {tools.data && (
            <Section
              title="Autorizações permanentes"
              note="Marque onde o Dephus pode agir sem perguntar. Só vale em contextos com autonomia Executor ou superior. O que ele fizer aparece no histórico."
            >
              <ul className="divide-y divide-line border-y border-line">
                {tools.data.map((tool) => (
                  <li key={tool.tool} className="py-4">
                    <p className="font-medium">{tool.label}</p>
                    <p className="text-sm text-muted">{tool.description}</p>
                    {tool.destructive || tool.external ? (
                      <p className="mt-2 text-sm">Sempre pede sua aprovação.</p>
                    ) : (
                      <div className="mt-3 flex flex-wrap gap-x-6 gap-y-3">
                        {tool.contexts.map((context) => (
                          <label
                            key={context.slug}
                            className="flex cursor-pointer items-start gap-2 text-sm"
                          >
                            <input
                              type="checkbox"
                              checked={context.allowed}
                              onChange={(event) => {
                                const body = {
                                  context: context.slug,
                                  tool: tool.tool,
                                  allowed: event.target.checked,
                                };
                                void tools.act(() =>
                                  run(() => api("/api/v1/authorizations", "PUT", body)),
                                );
                              }}
                              className="size-5 shrink-0 accent-(--accent)"
                            />
                            <span>
                              {context.name}
                              {context.allowed && context.autonomy_level < 3 && (
                                <span className="block text-muted">
                                  Sem efeito: autonomia abaixo de Executor
                                </span>
                              )}
                            </span>
                          </label>
                        ))}
                      </div>
                    )}
                  </li>
                ))}
              </ul>
            </Section>
          )}

          {data.history.length > 0 && (
            <Section title="Histórico">
              <ul className="divide-y divide-line border-y border-line">
                {data.history.map((action) => (
                  <li key={action.id} className="py-3">
                    <p className="break-words">{action.summary}</p>
                    <p className="text-sm text-muted">
                      {action.status_label}
                      {action.automatic && ", com autorização permanente"},{" "}
                      {formatDate(action.finished_at ?? action.created_at)}. {action.result}
                    </p>
                  </li>
                ))}
              </ul>
            </Section>
          )}
        </div>
      )}
      {dialog}
    </>
  );
}
