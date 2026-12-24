"use client";

import { Sparkles } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";

import { Button, Loading, Notice, PageHeader } from "@/components/ui";
import { Area } from "@/components/ui/area";
import { Section } from "@/components/ui/section";
import { Select } from "@/components/ui/select";
import { api, type Context, type Plan, type PlanDocument, type PlanSummary } from "@/lib/api";
import { requestDraft } from "@/lib/draft";
import { formatDay } from "@/lib/format";
import { useLoad } from "@/lib/use-load";

import { Editor } from "./editor";

const BLANK: PlanDocument = {
  goal: "",
  criteria: [],
  capacity: 4,
  stages: [{ id: "e1", title: "", deliverable: "" }],
  items: [],
  risks: [],
};

export function Plans() {
  const router = useRouter();
  const slug = useSearchParams().get("contexto") ?? "pessoal";
  const contexts = useLoad<Context[]>("/api/v1/contexts");
  const { data, error } = useLoad<PlanSummary[]>(`/api/v1/contexts/${slug}/plans`);
  const [editing, setEditing] = useState<PlanDocument | null>(null);

  if (editing) {
    return (
      <Editor
        heading="Novo plano"
        title=""
        document={editing}
        onSave={async (title, document) => {
          const path = `/api/v1/contexts/${slug}/plans`;
          const saved = await api<Plan>(path, "POST", { title, document });
          router.push(`/planejamento/${saved.id}`);
        }}
        onClose={() => setEditing(null)}
      />
    );
  }
  return (
    <>
      <PageHeader title="Planejamento">
        Um objetivo dividido em etapas, com responsáveis, prazos e dependências. Nada vai para as
        tarefas ou para a agenda sem você confirmar.
      </PageHeader>
      <div className="mb-8 max-w-xs">
        <Select
          label="Contexto"
          value={slug}
          onChange={(event) => router.push(`/planejamento?contexto=${event.target.value}`)}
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
          <Section title="Seus planos">
            <ul className="mb-4 divide-y divide-line border-y border-line">
              {data.length === 0 && (
                <li className="py-4 text-muted">Nenhum plano neste contexto.</li>
              )}
              {data.map((plan) => (
                <li key={plan.id} className="py-4 break-words">
                  <Link href={`/planejamento/${plan.id}`} className="font-medium underline">
                    {plan.title}
                  </Link>
                  <p className="text-sm text-muted">
                    {plan.done} de {plan.items} atividades feitas.{" "}
                    {plan.due ? `Último prazo em ${formatDay(plan.due)}.` : "Sem prazo definido."}
                  </p>
                </li>
              ))}
            </ul>
            <Button onClick={() => setEditing(BLANK)}>Novo plano</Button>
          </Section>
          <Describe key={slug} slug={slug} onReady={setEditing} />
        </div>
      )}
    </>
  );
}

function Describe({ slug, onReady }: { slug: string; onReady: (document: PlanDocument) => void }) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function prepare() {
    setBusy(true);
    setError("");
    try {
      const { document } = await requestDraft<{ document: PlanDocument }>(
        `/api/v1/contexts/${slug}/plans/draft`,
        "/api/v1/plans/drafts",
        text,
      );
      onReady(document);
    } catch (cause) {
      setError((cause as Error).message);
      setBusy(false);
    }
  }

  return (
    <Section
      title="Começar por um objetivo"
      note="A IA prepara um rascunho e você confere tudo antes de salvar. O que você não disser, como pessoas e datas, fica em aberto. Exige IA liberada no contexto e tem custo."
    >
      <div className="max-w-2xl space-y-3">
        <Area
          label="Objetivo"
          placeholder="Implantar o sistema de controle de estoque na loja até o fim de março"
          maxLength={4000}
          value={text}
          onChange={(event) => setText(event.target.value)}
        />
        <Button variant="outline" disabled={busy || text.trim().length < 10} onClick={prepare}>
          <Sparkles className="size-4" aria-hidden />
          {busy ? "Preparando…" : "Preparar rascunho"}
        </Button>
        {error && <Notice>{error}</Notice>}
      </div>
    </Section>
  );
}
