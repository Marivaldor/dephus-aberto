"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";

import { Button, Loading, Notice, PageHeader } from "@/components/ui";
import { Section } from "@/components/ui/section";
import { Select } from "@/components/ui/select";
import { ACTIONS } from "@/lib/actions";
import { api, type Operation as Work, type OperationDetail, type Operations } from "@/lib/api";
import { cn } from "@/lib/cn";
import { formatDate, formatDuration, formatUsd } from "@/lib/format";
import { useLoad, usePolling } from "@/lib/use-load";

const STATES = {
  abertas: "Em aberto",
  ativa: "Trabalhando",
  aguardando: "Aguardando",
  parando: "Parando",
  pausada: "Pausadas",
  concluida: "Concluídas",
  falhou: "Falharam",
  cancelada: "Canceladas",
};
const PERIODS = { "1": "Último dia", "7": "7 dias", "30": "30 dias", "90": "90 dias" };
const COMMANDS = {
  pausar: "Pausar",
  retomar: "Retomar",
  tentar: "Tentar de novo",
  cancelar: "Cancelar",
};
const OPEN = ["ativa", "parando", "aguardando", "pausada"];

export function Operation() {
  const router = useRouter();
  const query = useSearchParams();
  const { data, error, reload } = useLoad<Operations>(`/api/v1/operations?${query}`);
  usePolling(true, reload, 4000);

  function filter(name: string, value: string) {
    const next = new URLSearchParams(query);
    if (value) next.set(name, value);
    else next.delete(name);
    router.replace(`/operacao?${next}`, { scroll: false });
  }
  const select = (name: string, label: string, options: [string, string][], all = "Todos") => (
    <Select
      label={label}
      value={query.get(name) ?? ""}
      onChange={(event) => filter(name, event.target.value)}
    >
      <option value="">{all}</option>
      {options.map(([value, text]) => (
        <option key={value} value={value}>
          {text}
        </option>
      ))}
    </Select>
  );
  const open = data?.items.filter((work) => OPEN.includes(work.state)) ?? [];
  const closed = data?.items.filter((work) => !OPEN.includes(work.state)) ?? [];

  return (
    <>
      <PageHeader title="Operação">
        Tudo o que o Dephus está fazendo ou fez, em um lugar só. A lista se atualiza sozinha e é a
        mesma em qualquer aparelho.
      </PageHeader>
      {error && <Notice>{error}</Notice>}
      {!data && !error && <Loading />}
      {data && (
        <div className="space-y-8">
          <Health health={data.health} />
          <form aria-label="Filtros" className="grid grid-cols-2 gap-3 lg:grid-cols-5">
            {select(
              "context",
              "Contexto",
              data.contexts.map((c) => [c.slug, c.name]),
            )}
            {select(
              "kind",
              "Agente",
              data.kinds.map((k) => [k.key, k.label]),
            )}
            {select(
              "project",
              "Plano",
              data.projects.map((p) => [p.id, p.title]),
            )}
            {select("state", "Situação", Object.entries(STATES), "Todas")}
            <Select
              label="Período"
              value={query.get("days") ?? "7"}
              onChange={(event) => filter("days", event.target.value)}
            >
              {Object.entries(PERIODS).map(([value, text]) => (
                <option key={value} value={value}>
                  {text}
                </option>
              ))}
            </Select>
          </form>
          <Works title="Em aberto" empty="Nada em andamento agora." works={open} reload={reload} />
          <Works
            title="Encerrados"
            empty="Nada encerrado com estes filtros."
            works={closed}
            reload={reload}
          />
        </div>
      )}
    </>
  );
}

function Health({ health }: { health: Operations["health"] }) {
  const { worker_seen: seen, queue } = health;
  // O sinal é enviado a cada minuto pelo próprio processo que executa os trabalhos.
  const [now] = useState(() => Date.now());
  const alive = !!seen && Math.max(now, Date.parse(seen)) - Date.parse(seen) < 180_000;
  if (!alive) {
    return (
      <Notice>
        O processo que executa os trabalhos não dá sinal
        {seen ? ` desde ${formatDate(seen)}` : ""}. Nada novo começa até ele voltar.
      </Notice>
    );
  }
  return (
    <p className="text-sm text-muted">
      {health.stopped
        ? "Parada geral ativa: nenhum trabalho autônomo começa."
        : "Processo de trabalho em funcionamento."}{" "}
      {queue ? `${queue} item(ns) na fila.` : "Fila vazia."}
    </p>
  );
}

function Works({
  title,
  empty,
  works,
  reload,
}: {
  title: string;
  empty: string;
  works: Work[];
  reload: () => Promise<unknown>;
}) {
  return (
    <Section title={title}>
      <ul className="divide-y divide-line border-y border-line">
        {works.length === 0 && <li className="py-4 text-muted">{empty}</li>}
        {works.map((work) => (
          <Row key={work.id} work={work} reload={reload} />
        ))}
      </ul>
    </Section>
  );
}

function Row({ work, reload }: { work: Work; reload: () => Promise<unknown> }) {
  const [open, setOpen] = useState(false);
  const [asking, setAsking] = useState(false);
  const [error, setError] = useState("");

  async function send(command: string) {
    if (command === "cancelar" && !asking) {
      setAsking(true);
      return;
    }
    setAsking(false);
    setError("");
    try {
      await api(`/api/v1/operations/${work.kind}/${work.id}/${command}`, "POST");
    } catch (cause) {
      setError((cause as Error).message);
    }
    await reload();
  }

  return (
    <li aria-label={work.title} className="py-4">
      <div className="flex flex-wrap items-start gap-x-4 gap-y-3">
        <div className="min-w-0 flex-1 basis-72 break-words">
          <Link href={work.href} className="font-medium underline">
            {work.title}
          </Link>
          <p className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-sm">
            <span
              className={cn(
                "rounded-md px-1.5 py-0.5",
                work.state === "ativa" && "bg-accent-soft",
                (work.state === "parando" || work.state === "aguardando") && "bg-warn-soft text-warn",
                work.state === "falhou" && "border border-danger text-danger",
                ["pausada", "concluida", "cancelada"].includes(work.state) &&
                  "border border-line text-muted",
              )}
            >
              {work.status}
            </span>
            {work.step && <span>{work.step}</span>}
          </p>
          <p className="mt-1 text-sm text-muted">
            {work.kind_label}, {work.context_name}. {formatDate(work.started_at)}
            {work.seconds !== null && `, ${formatDuration(work.seconds)}`}.
            {Number(work.cost_usd) > 0 && ` ${formatUsd(work.cost_usd)}.`}
            {work.project && ` Plano: ${work.project.title}.`}
          </p>
          {work.result && <p className="mt-1 text-sm">{work.result}</p>}
        </div>
        <div className="flex flex-wrap gap-2">
          {work.can.map((command) => (
            <Button
              key={command}
              variant={command === "cancelar" ? "danger" : "outline"}
              aria-label={`${COMMANDS[command]}: ${work.title}`}
              onClick={() => send(command)}
              onBlur={() => setAsking(false)}
            >
              {command === "cancelar" && asking ? "Confirmar" : COMMANDS[command]}
            </Button>
          ))}
          <Button
            variant="outline"
            aria-expanded={open}
            aria-label={`Detalhes: ${work.title}`}
            onClick={() => setOpen(!open)}
          >
            Detalhes
          </Button>
        </div>
      </div>
      {error && (
        <div className="mt-3">
          <Notice>{error}</Notice>
        </div>
      )}
      {open && <Detail work={work} />}
    </li>
  );
}

function Detail({ work }: { work: Work }) {
  const { data, error, reload } = useLoad<OperationDetail>(
    `/api/v1/operations/${work.kind}/${work.id}`,
  );
  usePolling(OPEN.includes(work.state), reload, 4000);
  if (!data) return error ? <Notice>{error}</Notice> : <Loading />;
  return (
    <div className="mt-4 space-y-4 rounded-lg border border-line bg-panel p-4 text-sm break-words">
      {data.steps.length > 0 && (
        <div>
          <h3 className="font-medium">Etapas</h3>
          <ul className="mt-1 list-disc pl-5">
            {data.steps.map((step, position) => (
              <li key={position}>
                {step.text} <span className="text-muted">({step.status})</span>
              </li>
            ))}
          </ul>
        </div>
      )}
      <div>
        <h3 className="font-medium">Histórico</h3>
        {data.events.length === 0 && <p className="mt-1 text-muted">Nenhum registro ainda.</p>}
        <ol className="mt-1 space-y-1">
          {data.events.map((event, position) => (
            <li key={position}>
              <span className="text-muted">{formatDate(event.at)}</span>{" "}
              {event.audit ? (ACTIONS[event.text] ?? event.text) : event.text}
            </li>
          ))}
        </ol>
      </div>
      {data.ai_calls.length > 0 && (
        <div>
          <h3 className="font-medium">Chamadas à IA e à busca</h3>
          <ul className="mt-1 space-y-1">
            {data.ai_calls.map((call, position) => (
              <li key={position}>
                {call.task}, {call.model}: {call.tokens.toLocaleString("pt-BR")} unidades,{" "}
                {formatUsd(call.cost_usd)}
                {call.failure && <span className="text-danger"> (falhou)</span>}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
