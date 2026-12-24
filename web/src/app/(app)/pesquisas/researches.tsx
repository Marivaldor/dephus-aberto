"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { type FormEvent, useState } from "react";

import { Button, Field, Loading, Notice, PageHeader } from "@/components/ui";
import { Area } from "@/components/ui/area";
import { Section } from "@/components/ui/section";
import { Select } from "@/components/ui/select";
import { api, type Context, type Research, type ResearchList } from "@/lib/api";
import { formatDate, formatUsd } from "@/lib/format";
import { useLoad } from "@/lib/use-load";

const words = (text: string) => text.split(/[\s,;]+/).filter(Boolean);

export function Researches() {
  const router = useRouter();
  const slug = useSearchParams().get("contexto") ?? "pessoal";
  const contexts = useLoad<Context[]>("/api/v1/contexts");
  const { data, error } = useLoad<ResearchList>(`/api/v1/contexts/${slug}/researches`);

  return (
    <>
      <PageHeader title="Pesquisas">
        Perguntas que exigem várias fontes. A IA sugere as buscas, você aprova cada uma, e só elas
        saem para a internet.
      </PageHeader>
      <div className="mb-8 max-w-xs">
        <Select
          label="Contexto"
          value={slug}
          onChange={(event) => router.push(`/pesquisas?contexto=${event.target.value}`)}
        >
          {contexts.data?.map((c) => (
            <option key={c.slug} value={c.slug}>
              {c.name}
            </option>
          ))}
        </Select>
      </div>
      {error && <Notice>{error}</Notice>}
      {!data && !error && <Loading />}
      {data && (
        <div className="space-y-9">
          <SearchState data={data} />
          <NewResearch key={slug} slug={slug} plans={data.plans} />
          <Section title="Recentes">
            <ul className="divide-y divide-line border-y border-line">
              {data.items.length === 0 && (
                <li className="py-4 text-muted">Nenhuma pesquisa neste contexto.</li>
              )}
              {data.items.map((research) => (
                <li key={research.id} className="py-4 break-words">
                  <Link href={`/pesquisas/${research.id}`} className="font-medium underline">
                    {research.question}
                  </Link>
                  <p className="text-sm text-muted">
                    {research.status_label}. {formatDate(research.created_at)}. Gasto de{" "}
                    {formatUsd(research.spent_usd)}.
                  </p>
                </li>
              ))}
            </ul>
          </Section>
        </div>
      )}
    </>
  );
}

function SearchState({ data }: { data: ResearchList }) {
  if (data.search === "ausente") {
    return (
      <Notice tone="warn">
        Falta a chave da Tavily, o serviço que faz as buscas. Grave em{" "}
        <Link href="/ia" className="underline">
          IA e custos
        </Link>
        .
      </Notice>
    );
  }
  if (data.search === "simulada") {
    return <Notice tone="warn">Busca simulada: as páginas encontradas são fictícias.</Notice>;
  }
  if (!data.external_ai_allowed) {
    return (
      <Notice tone="warn">
        Este contexto não permite serviços externos, então nenhuma busca será feita. A chave fica em{" "}
        <Link href="/contextos" className="underline">
          Contextos
        </Link>
        .
      </Notice>
    );
  }
  return null;
}

function NewResearch({ slug, plans }: { slug: string; plans: ResearchList["plans"] }) {
  const router = useRouter();
  const [form, setForm] = useState({
    question: "",
    scope: "",
    domains: "",
    links: "",
    plan: "",
    budget_usd: "0.50",
    minutes: "20",
  });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const set = (changes: Partial<typeof form>) => setForm((now) => ({ ...now, ...changes }));

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const created = await api<Research>(`/api/v1/contexts/${slug}/researches`, "POST", {
        ...form,
        plan: form.plan || null,
        domains: words(form.domains),
        links: words(form.links),
      });
      router.push(`/pesquisas/${created.id}`);
    } catch (cause) {
      setError((cause as Error).message);
      setBusy(false);
    }
  }

  return (
    <Section title="Nova pesquisa">
      <form onSubmit={submit} aria-label="Nova pesquisa" className="max-w-2xl space-y-4">
        <Area
          label="Pergunta"
          required
          minLength={10}
          maxLength={500}
          value={form.question}
          onChange={(event) => set({ question: event.target.value })}
        />
        <div className="grid gap-3 sm:grid-cols-2">
          <Field
            label="Limite de gasto (US$)"
            type="number"
            required
            min={0.05}
            max={20}
            step={0.05}
            value={form.budget_usd}
            onChange={(event) => set({ budget_usd: event.target.value })}
          />
          <Field
            label="Prazo (minutos)"
            type="number"
            required
            min={1}
            max={240}
            value={form.minutes}
            onChange={(event) => set({ minutes: event.target.value })}
          />
        </div>
        <details>
          <summary className="cursor-pointer py-1 text-sm">Escopo, sites e plano (opcional)</summary>
          <div className="mt-3 space-y-4">
            <Area
              label="Escopo"
              hint="O que incluir, o que deixar de fora e para que serve a resposta."
              maxLength={2000}
              value={form.scope}
              onChange={(event) => set({ scope: event.target.value })}
            />
            <Area
              label="Buscar só nestes sites"
              hint="Um por linha, como gov.br. Vazio busca em qualquer site público."
              value={form.domains}
              onChange={(event) => set({ domains: event.target.value })}
            />
            <Area
              label="Ler também estas páginas"
              hint="Até 5 endereços completos, um por linha. Não use links que só você deveria ver."
              value={form.links}
              onChange={(event) => set({ links: event.target.value })}
            />
            {plans.length > 0 && (
              <Select
                label="Ligada ao plano"
                value={form.plan}
                onChange={(event) => set({ plan: event.target.value })}
              >
                <option value="">Nenhum</option>
                {plans.map((plan) => (
                  <option key={plan.id} value={plan.id}>
                    {plan.title}
                  </option>
                ))}
              </Select>
            )}
          </div>
        </details>
        {error && <Notice>{error}</Notice>}
        <Button disabled={busy}>Preparar buscas</Button>
        <p className="text-sm text-muted">
          A pergunta e o escopo vão para o modelo de IA. A internet só recebe as buscas que você
          aprovar na próxima tela.
        </p>
      </form>
    </Section>
  );
}
