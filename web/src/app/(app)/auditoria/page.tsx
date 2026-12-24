"use client";

import { useEffect, useState } from "react";

import { Button, Loading, Notice, PageHeader } from "@/components/ui";
import { api, type AuditEvent } from "@/lib/api";
import { ACTIONS } from "@/lib/actions";
import { formatDate } from "@/lib/format";

const FIELDS: Record<string, string> = {
  autonomy_level: "autonomia",
  external_ai_allowed: "IA externa",
  authorization_reference: "autorização",
  name: "nome",
  primary_model: "modelo principal",
  fallback_model: "modelo reserva",
  monthly_limit_usd: "teto mensal",
  retention_days: "retenção",
  suggest_memories: "sugestão de memórias",
};

const show = (value: unknown) =>
  value === true ? "sim" : value === false ? "não" : value === "" ? "vazio" : String(value);

function describe(event: AuditEvent) {
  if (event.action.startsWith("acao.")) return String(event.details.ferramenta);
  if (/^(autorizacao|monitoramento)\./.test(event.action)) return event.target;
  if (event.action.startsWith("ia.") && event.action !== "ia.configuracao_alterada") {
    return event.target;
  }
  if (!["contexto.alterado", "ia.configuracao_alterada"].includes(event.action)) return "";
  const changes = Object.entries(event.details as Record<string, { de: unknown; para: unknown }>)
    .map(([field, { de, para }]) => `${FIELDS[field] ?? field} de ${show(de)} para ${show(para)}`)
    .join("; ");
  return event.target ? `${event.target}: ${changes}` : changes;
}

type Page = { results: AuditEvent[]; next: string | null };

export default function AuditPage() {
  const [events, setEvents] = useState<AuditEvent[] | null>(null);
  const [next, setNext] = useState<string | null>(null);
  const [error, setError] = useState("");

  function append(page: Page) {
    setEvents((list) => [...(list ?? []), ...page.results]);
    // Usa só o caminho: o servidor monta o endereço com o domínio interno.
    const url = page.next && new URL(page.next);
    setNext(url ? url.pathname + url.search : null);
  }

  useEffect(() => {
    let active = true;
    api<Page>("/api/v1/audit").then(
      (page) => active && append(page),
      (cause: Error) => active && setError(cause.message),
    );
    return () => {
      active = false;
    };
  }, []);

  return (
    <>
      <PageHeader title="Auditoria">
        Registro do que aconteceu na conta. O banco de dados impede alterar ou apagar estes eventos.
      </PageHeader>
      {error && <Notice>{error}</Notice>}
      {!events && !error && <Loading />}
      {events && (
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-line text-muted">
              <tr>
                <th className="py-2 pr-4 font-medium">Quando</th>
                <th className="py-2 pr-4 font-medium">Evento</th>
                <th className="py-2 font-medium">IP</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {events.map((event) => (
                <tr key={event.id} className="align-top">
                  <td className="py-3 pr-4 whitespace-nowrap tabular-nums">
                    {formatDate(event.created_at)}
                  </td>
                  <td className="py-3 pr-4">
                    {ACTIONS[event.action] ?? event.action}
                    {describe(event) && <p className="text-muted">{describe(event)}</p>}
                  </td>
                  <td className="py-3 font-mono text-xs leading-5">{event.ip ?? ""}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {next && (
        <Button
          variant="outline"
          className="mt-4"
          onClick={() =>
            api<Page>(next).then(append, (cause: Error) => setError(cause.message))
          }
        >
          Carregar mais
        </Button>
      )}
    </>
  );
}
