"use client";

import { type FormEvent, type ReactNode, useCallback, useEffect, useState } from "react";

import { useSensitiveAction } from "@/components/confirm-code";
import { ChatGPTPlanSection } from "@/components/chatgpt-plan";
import { Button, Field, Loading, Notice, PageHeader } from "@/components/ui";
import { Select } from "@/components/ui/select";
import { api, type AIOverview, type Budget } from "@/lib/api";
import { formatUsd } from "@/lib/format";

type Save = (path: string, method: string, data?: object) => Promise<boolean>;

export default function AIPage() {
  const [data, setData] = useState<AIOverview | null>(null);
  const [error, setError] = useState("");
  const { run, dialog } = useSensitiveAction();

  const load = useCallback(
    () => api<AIOverview>("/api/v1/ai").then(setData, (cause: Error) => setError(cause.message)),
    [],
  );
  useEffect(() => {
    void load();
  }, [load]);

  const save: Save = async (path, method, body) => {
    setError("");
    try {
      const done = await run(() => api(path, method, body));
      if (done) await load();
      return done;
    } catch (cause) {
      setError((cause as Error).message);
      return false;
    }
  };

  return (
    <>
      <PageHeader title="IA e custos">
        Escolha os modelos, grave as chaves e limite o gasto. O custo máximo de cada resposta é
        reservado antes do envio, então o teto não é ultrapassado.
      </PageHeader>
      {error && <Notice>{error}</Notice>}
      {!data && !error && <Loading />}
      {data && (
        <div className="space-y-10">
          <Spending data={data} />
          <Models key={JSON.stringify(data.settings)} data={data} save={save} />
          <Providers data={data} save={save} />
          {data.models.some((m) => m.provider === "chatgpt") && (
            <ChatGPTPlanSection run={run} onChange={load} />
          )}
          <Budgets data={data} save={save} />
        </div>
      )}
      {dialog}
    </>
  );
}

function Section({ title, note, children }: { title: string; note?: string; children: ReactNode }) {
  return (
    <section aria-label={title}>
      <h2 className="font-semibold">{title}</h2>
      {note && <p className="mt-1 max-w-2xl text-sm text-muted">{note}</p>}
      <div className="mt-4">{children}</div>
    </section>
  );
}

function Spending({ data }: { data: AIOverview }) {
  const spent = Number(data.spent_usd);
  const limit = Number(data.settings.monthly_limit_usd);
  const share = limit ? Math.min(spent / limit, 1) : 1;
  const rows = [
    ...data.by_task.map((r) => ({ kind: "Tarefa", name: `${r.agent} / ${r.task}`, ...r })),
    ...data.by_model.map((r) => ({
      kind: "Modelo",
      name: data.models.find((m) => m.key === r.model)?.label ?? r.model,
      ...r,
    })),
    ...data.by_context.map((r) => ({ kind: "Contexto", name: r.context, ...r })),
  ];
  return (
    <Section title="Gasto deste mês">
      <p className="text-2xl font-semibold tabular-nums">
        {formatUsd(spent)}{" "}
        <span className="text-base font-normal text-muted">de {formatUsd(limit)}</span>
      </p>
      <div
        role="progressbar"
        aria-label="Parte do teto já usada"
        aria-valuenow={Math.round(share * 100)}
        className="mt-3 h-2 max-w-md overflow-hidden rounded-full bg-line"
      >
        <div className="h-full bg-accent" style={{ width: `${share * 100}%` }} />
      </div>
      {share >= 0.8 && (
        <div className="mt-3 max-w-md">
          <Notice tone="warn">
            {share >= 1
              ? "Teto atingido. Novas chamadas estão bloqueadas até o próximo mês ou um novo teto."
              : "Mais de 80% do teto mensal já foi usado."}
          </Notice>
        </div>
      )}
      {rows.length > 0 && (
        <div className="mt-5 overflow-x-auto">
          <table className="w-full max-w-2xl text-left text-sm">
            <thead className="border-b border-line text-muted">
              <tr>
                <th className="py-2 pr-4 font-medium">Por</th>
                <th className="py-2 pr-4 font-medium">Nome</th>
                <th className="py-2 pr-4 text-right font-medium">Chamadas</th>
                <th className="py-2 text-right font-medium">Custo</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line tabular-nums">
              {rows.map((row) => (
                <tr key={row.kind + row.name}>
                  <td className="py-2 pr-4 text-muted">{row.kind}</td>
                  <td className="py-2 pr-4">{row.name}</td>
                  <td className="py-2 pr-4 text-right">{row.calls}</td>
                  <td className="py-2 text-right">{formatUsd(row.cost_usd)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Section>
  );
}

function Models({ data, save }: { data: AIOverview; save: Save }) {
  const [form, setForm] = useState(data.settings);
  const changed = JSON.stringify(form) !== JSON.stringify(data.settings);
  const options = data.models.map((m) => (
    <option key={m.key} value={m.key}>
      {m.provider === "chatgpt"
        ? `${m.label}: usa a franquia do plano`
        : `${m.label}: ${formatUsd(m.input_price)} entrada, ${formatUsd(m.output_price)} saída`}
    </option>
  ));
  return (
    <Section
      title="Modelos"
      note="Preços por milhão de tokens, conferidos entre 23 e 25/12/2026. Se o principal falhar, ficar sem saldo ou passar do teto, o reserva assume e a troca fica na auditoria."
    >
      <form
        onSubmit={(event) => {
          event.preventDefault();
          void save("/api/v1/ai", "PATCH", form);
        }}
        className="grid max-w-2xl gap-4 sm:grid-cols-2"
      >
        <Select
          label="Modelo principal"
          value={form.primary_model}
          onChange={(e) => setForm({ ...form, primary_model: e.target.value })}
        >
          <option value="">Escolha um modelo</option>
          {options}
        </Select>
        <Select
          label="Modelo reserva"
          value={form.fallback_model}
          onChange={(e) => setForm({ ...form, fallback_model: e.target.value })}
        >
          <option value="">Sem reserva</option>
          {options}
        </Select>
        <Field
          label="Teto mensal (US$)"
          type="number"
          min="0"
          step="0.01"
          required
          value={form.monthly_limit_usd}
          onChange={(e) => setForm({ ...form, monthly_limit_usd: e.target.value })}
        />
        <div className="flex items-end">
          <Button disabled={!changed} className="h-11">
            Salvar modelos e teto
          </Button>
        </div>
      </form>
    </Section>
  );
}

function Providers({ data, save }: { data: AIOverview; save: Save }) {
  return (
    <Section
      title="Provedores"
      note="A chave é cifrada ao ser gravada e nunca volta a ser exibida. Assinaturas de chat não servem como chave: cada provedor cobra a API à parte. A exceção é o OpenCode Go, que usa a franquia da assinatura."
    >
      <ul className="max-w-2xl divide-y divide-line border-y border-line">
        {data.providers
          .filter((p) => p.external && p.slug !== "chatgpt")
          .map((provider) => (
            <ProviderRow key={provider.slug} provider={provider} save={save} />
          ))}
      </ul>
    </Section>
  );
}

function ProviderRow({
  provider,
  save,
}: {
  provider: AIOverview["providers"][number];
  save: Save;
}) {
  const [editing, setEditing] = useState(false);
  const [key, setKey] = useState("");
  const path = `/api/v1/ai/providers/${provider.slug}`;

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (await save(path, "PUT", { api_key: key.trim() })) {
      setKey("");
      setEditing(false);
    }
  }

  return (
    <li className="py-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <p className="font-medium">{provider.name}</p>
          <p className="text-sm text-muted">
            {provider.configured ? "Chave gravada" : "Sem chave"},{" "}
            <a href={provider.key_url} target="_blank" rel="noreferrer" className="underline">
              onde obter
            </a>
          </p>
        </div>
        <div className="flex gap-2">
          <Button variant="outline" onClick={() => setEditing(!editing)}>
            {editing ? "Cancelar" : provider.configured ? "Trocar chave" : "Gravar chave"}
          </Button>
          {provider.configured && (
            <Button variant="danger" onClick={() => save(path, "DELETE")}>
              Remover
            </Button>
          )}
        </div>
      </div>
      {editing && (
        <form onSubmit={submit} className="mt-3 flex flex-wrap items-end gap-2">
          {provider.note && (
            <div className="w-full">
              <Notice tone="warn">{provider.note}</Notice>
            </div>
          )}
          <div className="flex-1">
            <Field
              label={`Chave de API: ${provider.name}`}
              type="password"
              autoComplete="off"
              minLength={8}
              required
              value={key}
              onChange={(e) => setKey(e.target.value)}
            />
          </div>
          <Button className="h-11">Gravar</Button>
        </form>
      )}
    </li>
  );
}

function Budgets({ data, save }: { data: AIOverview; save: Save }) {
  const [form, setForm] = useState<Budget>({ agent: "assistente", task: "", monthly_limit_usd: "" });
  const slug = (value: string) => value.toLowerCase().replace(/[^a-z0-9_-]/g, "");
  return (
    <Section
      title="Tetos por agente e tarefa"
      note="Valem junto com o teto mensal. Hoje existe um agente, o assistente, com a tarefa chat. Sem tarefa, o teto vale para o agente inteiro."
    >
      <ul className="max-w-2xl divide-y divide-line">
        {data.budgets.map((budget) => (
          <li
            key={`${budget.agent}/${budget.task}`}
            className="flex items-center justify-between gap-3 py-2"
          >
            <span>
              {budget.agent}
              {budget.task && ` / ${budget.task}`}: {formatUsd(budget.monthly_limit_usd)} por mês
            </span>
            <Button
              variant="danger"
              onClick={() =>
                save(`/api/v1/ai/budgets?agent=${budget.agent}&task=${budget.task}`, "DELETE")
              }
            >
              Remover
            </Button>
          </li>
        ))}
      </ul>
      <form
        onSubmit={(event) => {
          event.preventDefault();
          void save("/api/v1/ai/budgets", "PUT", form);
        }}
        className="mt-2 grid max-w-2xl items-end gap-3 sm:grid-cols-[1fr_1fr_8rem_auto]"
      >
        <Field
          label="Agente"
          required
          value={form.agent}
          onChange={(e) => setForm({ ...form, agent: slug(e.target.value) })}
        />
        <Field
          label="Tarefa (opcional)"
          value={form.task}
          onChange={(e) => setForm({ ...form, task: slug(e.target.value) })}
        />
        <Field
          label="US$ por mês"
          type="number"
          min="0"
          step="0.01"
          required
          value={form.monthly_limit_usd}
          onChange={(e) => setForm({ ...form, monthly_limit_usd: e.target.value })}
        />
        <Button className="h-11">Definir teto</Button>
      </form>
    </Section>
  );
}
