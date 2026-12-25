"use client";

import { type FormEvent, useEffect, useState } from "react";

import { useSensitiveAction } from "@/components/confirm-code";
import { Button, Field, Loading, Notice, PageHeader } from "@/components/ui";
import { api, type Context } from "@/lib/api";

const LEVELS = [
  ["Observador", "Somente consulta e acompanha."],
  ["Assistente", "Analisa e recomenda."],
  ["Copiloto", "Prepara ações e pede sua aprovação."],
  ["Executor", "Executa o que você já autorizou."],
  ["Autônomo supervisionado", "Executa fluxos dentro de limites e orçamento."],
];

export default function ContextsPage() {
  const [contexts, setContexts] = useState<Context[] | null>(null);
  const [error, setError] = useState("");
  const { run, dialog } = useSensitiveAction();

  useEffect(() => {
    api<Context[]>("/api/v1/contexts").then(setContexts, (cause: Error) => setError(cause.message));
  }, []);

  async function save(slug: string, changes: Partial<Context>) {
    let updated: Context | undefined;
    const done = await run(async () => {
      updated = await api<Context>(`/api/v1/contexts/${slug}`, "PATCH", changes);
    });
    if (done && updated) {
      const saved = updated;
      setContexts((list) => list?.map((c) => (c.slug === slug ? saved : c)) ?? null);
    }
    return done;
  }

  return (
    <>
      <PageHeader title="Contextos">
        Cada contexto é uma fronteira: seus dados não aparecem nos outros. O bloqueio de IA externa já
        vale para o chat. O nível de autonomia define se ele só observa, sugere, pede aprovação ou
        age com autorização.
      </PageHeader>
      {error && <Notice>{error}</Notice>}
      {!contexts && !error && <Loading />}
      <ul className="divide-y divide-line border-y border-line">
        {contexts?.map((context) => (
          <ContextRow key={`${context.slug}-${context.updated_at}`} context={context} save={save} />
        ))}
      </ul>
      {dialog}
    </>
  );
}

function ContextRow({
  context,
  save,
}: {
  context: Context;
  save: (slug: string, changes: Partial<Context>) => Promise<boolean>;
}) {
  const [level, setLevel] = useState(context.autonomy_level);
  const [allowed, setAllowed] = useState(context.external_ai_allowed);
  const [reference, setReference] = useState(context.authorization_reference);
  const [suggest, setSuggest] = useState(context.suggest_memories);
  const [tools, setTools] = useState(context.chat_tools);
  const [retention, setRetention] = useState(String(context.retention_days ?? ""));
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const changed =
    level !== context.autonomy_level ||
    allowed !== context.external_ai_allowed ||
    suggest !== context.suggest_memories ||
    tools !== context.chat_tools ||
    retention !== String(context.retention_days ?? "") ||
    reference !== context.authorization_reference;

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      await save(context.slug, {
        autonomy_level: level,
        external_ai_allowed: allowed,
        suggest_memories: suggest,
        chat_tools: tools,
        retention_days: retention ? Number(retention) : null,
        authorization_reference: reference.trim(),
      });
    } catch (cause) {
      setError((cause as Error).message);
    }
    setBusy(false);
  }

  return (
    <li className="py-5">
      <form
        onSubmit={submit}
        aria-label={context.name}
        className="grid gap-4 lg:grid-cols-[10rem_1fr_13rem] lg:gap-8"
      >
        <h2 className="font-medium">{context.name}</h2>
        <div className="space-y-4">
          <label className="block text-sm">
            <span className="mb-1.5 block font-medium">Autonomia</span>
            <select
              value={level}
              onChange={(e) => setLevel(Number(e.target.value))}
              className="h-10 w-full max-w-xs rounded-lg border border-line bg-panel px-2"
            >
              {LEVELS.map(([name], value) => (
                <option key={name} value={value}>
                  {value}. {name}
                </option>
              ))}
            </select>
            <span className="mt-1.5 block text-muted">{LEVELS[level][1]}</span>
          </label>
          <Field
            label="Guardar conversas por (dias)"
            type="number"
            min={1}
            max={3650}
            placeholder="Sem prazo"
            className="max-w-xs"
            value={retention}
            onChange={(e) => setRetention(e.target.value)}
            hint="Depois desse prazo sem uso, o Dephus propõe a exclusão e espera sua aprovação."
          />
          {context.requires_authorization && (
            <Field
              label="Autorização formal"
              value={reference}
              maxLength={300}
              onChange={(e) => setReference(e.target.value)}
              hint="Documento da empresa que permite enviar estes dados a serviços externos, como IA e Telegram."
            />
          )}
          {error && <Notice>{error}</Notice>}
          {changed && (
            <Button disabled={busy} className="w-fit">
              Salvar alterações
            </Button>
          )}
        </div>
        <div className="space-y-4">
        <label className="flex h-fit cursor-pointer items-start gap-3 text-sm">
          <input
            type="checkbox"
            checked={allowed}
            onChange={(e) => setAllowed(e.target.checked)}
            className="mt-0.5 size-5 shrink-0 accent-(--accent)"
          />
          <span>
            <span className="block font-medium">IA externa</span>
            <span className="text-muted">
              {allowed ? "Permitida neste contexto" : "Bloqueada neste contexto"}
            </span>
          </span>
        </label>
        <label className="flex h-fit cursor-pointer items-start gap-3 text-sm">
          <input
            type="checkbox"
            checked={suggest}
            onChange={(e) => setSuggest(e.target.checked)}
            className="mt-0.5 size-5 shrink-0 accent-(--accent)"
          />
          <span>
            <span className="block font-medium">Sugerir memórias</span>
            <span className="text-muted">Uma chamada extra de IA após cada resposta</span>
          </span>
        </label>
        <label className="flex h-fit cursor-pointer items-start gap-3 text-sm">
          <input
            type="checkbox"
            checked={tools}
            onChange={(e) => setTools(e.target.checked)}
            className="mt-0.5 size-5 shrink-0 accent-(--accent)"
          />
          <span>
            <span className="block font-medium">Ferramentas no chat</span>
            <span className="text-muted">
              O modelo consulta tarefas, agenda, arquivos, projetos do GitHub e Skills deste contexto. O
              que ele ler vai para o provedor de IA
            </span>
          </span>
        </label>
        </div>
      </form>
    </li>
  );
}
