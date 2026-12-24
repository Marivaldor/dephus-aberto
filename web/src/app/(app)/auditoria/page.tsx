"use client";

import { useEffect, useState } from "react";

import { Button, Loading, Notice, PageHeader } from "@/components/ui";
import { api, type AuditEvent } from "@/lib/api";
import { formatDate } from "@/lib/format";

const LABELS: Record<string, string> = {
  "conta.criada": "Conta criada",
  "login.sucesso": "Entrada na conta",
  "login.falha": "Tentativa de entrada recusada",
  "login.saida": "Saída da conta",
  "segundo_fator.ativado": "Segundo fator ativado",
  "segundo_fator.removido": "Segundo fator removido",
  "segundo_fator.confirmado": "Segundo fator confirmado",
  "segundo_fator.falha": "Código do segundo fator recusado",
  "segundo_fator.codigos_renovados": "Códigos de recuperação renovados",
  "senha.alterada": "Senha alterada",
  "sessao.ip_alterado": "Sessão mudou de endereço IP",
  "sessao.encerrada": "Sessão encerrada",
  "contexto.alterado": "Contexto alterado",
  "ia.configuracao_alterada": "Configuração de IA alterada",
  "ia.chave_gravada": "Chave de provedor gravada",
  "ia.chave_removida": "Chave de provedor removida",
  "ia.chatgpt_conectado": "Plano do ChatGPT conectado",
  "ia.chatgpt_modelo": "Modelo do plano do ChatGPT alterado",
  "ia.chatgpt_desconectado": "Plano do ChatGPT desconectado",
  "ia.teto_definido": "Teto de gasto definido",
  "ia.teto_removido": "Teto de gasto removido",
  "ia.troca_de_modelo": "Modelo reserva acionado",
  "arquivo.excluido": "Arquivo excluído",
  "chat.falha": "Resposta do chat falhou",
  "chat.conversa_excluida": "Conversa excluída",
  "memoria.criada": "Memória criada",
  "memoria.confirmada": "Memória confirmada",
  "memoria.recusada": "Sugestão de memória recusada",
  "memoria.editada": "Memória editada",
  "memoria.excluida": "Memória excluída",
  "memoria.exportada": "Memórias exportadas",
  "memoria.importada": "Memórias importadas",
  "avisos.configuracao_alterada": "Silêncio e limite de avisos alterados",
  "monitoramento.regra_alterada": "Regra de monitoramento alterada",
  "acao.preparada": "Ação preparada",
  "acao.aprovada": "Ação aprovada",
  "acao.recusada": "Ação recusada",
  "acao.expirada": "Ação expirou sem resposta",
  "acao.cancelada": "Ação cancelada",
  "acao.executada": "Ação executada",
  "acao.falhou": "Ação falhou",
  "chat.ferramenta": "Ferramenta usada no chat",
  "skill.criada": "Skill criada",
  "skill.versao_criada": "Versão de Skill criada",
  "skill.ativada": "Skill ativada",
  "skill.desligada": "Skill desligada",
  "skill.excluida": "Skill excluída",
  "automacao.criada": "Automação criada",
  "automacao.alterada": "Automação alterada",
  "automacao.ligada": "Automação ligada",
  "automacao.pausada": "Automação pausada",
  "automacao.excluida": "Automação excluída",
  "automacao.falhou": "Automação falhou",
  "autorizacao.concedida": "Autorização permanente concedida",
  "autorizacao.retirada": "Autorização permanente retirada",
  "parada_geral.ativada": "Parada geral ativada",
  "parada_geral.encerrada": "Parada geral encerrada",
};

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
                    {LABELS[event.action] ?? event.action}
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
