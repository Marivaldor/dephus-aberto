"use client";

import { Printer } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";

import { RemoveButton } from "@/components/remove-button";
import { Button, Loading, Notice } from "@/components/ui";
import { Section } from "@/components/ui/section";
import { api, type ResearchDetail } from "@/lib/api";
import { formatDate, formatUsd } from "@/lib/format";
import { useLoad, usePolling } from "@/lib/use-load";

import { Limits, Review } from "./forms";
import { Report } from "./report";

const WORKING = ["planejando", "na-fila", "pesquisando", "pausando", "cancelando"];
const SEARCH = {
  sugerida: "sugerida",
  pendente: "na fila",
  feita: "feita",
  falhou: "falhou",
} as Record<string, string>;

export default function ResearchPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const path = `/api/v1/researches/${id}`;
  const { data, error, act, reload } = useLoad<ResearchDetail>(path);
  const working = !!data && WORKING.includes(data.status);
  usePolling(working, reload);

  if (!data) return error ? <Notice>{error}</Notice> : <Loading />;
  const list = `/pesquisas?contexto=${data.context}`;
  const send = (action: string, body = {}) => act(() => api(`${path}/${action}`, "POST", body));

  return (
    <>
      <header className="mb-6 max-w-2xl">
        <h1 className="text-2xl font-semibold tracking-tight text-balance break-words">
          {data.question}
        </h1>
        {data.scope && <p className="mt-1.5 break-words text-muted">{data.scope}</p>}
      </header>
      <div className="space-y-9">
        <div className="space-y-3">
          <div role="status">
            <p className="font-medium">
              {data.status_label}
              {working && "…"}
            </p>
            {data.reason && <p className="break-words">{data.reason}</p>}
          </div>
          <p className="text-sm text-muted">
            Gasto de {formatUsd(data.spent_usd)}, limite de {formatUsd(data.budget_usd)}.{" "}
            {data.finished_at
              ? `Encerrada em ${formatDate(data.finished_at)}.`
              : data.deadline_at
                ? `Prazo até ${formatDate(data.deadline_at)}.`
                : `Prazo de ${data.minutes} min depois que você aprovar as buscas.`}
          </p>
          {error && <Notice>{error}</Notice>}
          <div className="flex flex-wrap gap-2 print:hidden">
            {data.report && (
              <>
                <a
                  href={`${path}/markdown`}
                  className="inline-flex min-h-10 items-center rounded-lg border border-line bg-panel px-4 text-sm font-medium hover:bg-accent-soft"
                >
                  Baixar em Markdown
                </a>
                <Button variant="outline" onClick={() => window.print()}>
                  <Printer className="size-4" aria-hidden />
                  Imprimir ou salvar em PDF
                </Button>
              </>
            )}
            {data.can.pause && (
              <Button variant="outline" onClick={() => send("pause")}>
                Pausar
              </Button>
            )}
            {data.can.cancel && (
              <Button variant="danger" onClick={() => send("cancel")}>
                Cancelar pesquisa
              </Button>
            )}
            {!working && (
              <RemoveButton
                label="Excluir pesquisa"
                path={path}
                onRemoved={() => router.push(list)}
              />
            )}
          </div>
        </div>

        {data.status === "revisao" && (
          <Review data={data} onApprove={(searches) => send("approve", { searches })} />
        )}
        {data.can.resume && <Limits data={data} onResume={(limits) => send("resume", limits)} />}
        {data.report && <Report data={data} report={data.report} />}

        {data.status !== "revisao" && data.searches.length > 0 && (
          <div className="print:hidden">
            <Section title="Buscas">
              <ul className="divide-y divide-line border-y border-line">
                {data.searches.map((search, position) => (
                  <li key={position} className="py-2.5 break-words">
                    {search.text || "Páginas indicadas por você"}
                    <span className="text-sm text-muted">
                      {" "}
                      ({SEARCH[search.status]}
                      {search.status === "feita" && `, ${search.found} página(s)`})
                    </span>
                  </li>
                ))}
              </ul>
            </Section>
          </div>
        )}
        <div className="print:hidden">
          <Section title="Histórico">
            <ol className="space-y-1.5 text-sm">
              {data.events.map((event) => (
                <li key={event.id} className="break-words">
                  <span className="text-muted">{formatDate(event.created_at)}</span> {event.text}
                </li>
              ))}
            </ol>
          </Section>
        </div>
        <Link href={list} className="inline-block text-sm underline print:hidden">
          Voltar às pesquisas
        </Link>
      </div>
    </>
  );
}
