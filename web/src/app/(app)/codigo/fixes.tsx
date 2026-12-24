"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { type FormEvent, useState } from "react";

import { Button, Field, Loading, Notice, PageHeader } from "@/components/ui";
import { Area } from "@/components/ui/area";
import { Section } from "@/components/ui/section";
import { Select } from "@/components/ui/select";
import { api, type Context, type Fix, type FixList } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { useLoad } from "@/lib/use-load";

const ZIP = "zip";

export function Fixes() {
  const router = useRouter();
  const slug = useSearchParams().get("contexto") ?? "desenvolvimento";
  const contexts = useLoad<Context[]>("/api/v1/contexts");
  const { data, error } = useLoad<FixList>(`/api/v1/contexts/${slug}/fixes`);

  return (
    <>
      <PageHeader title="Código">
        O Dephus copia o projeto, propõe um plano e, se você autorizar, corrige a cópia e roda os
        testes antes e depois. O original não muda.
      </PageHeader>
      <div className="mb-8 max-w-xs">
        <Select
          label="Contexto"
          value={slug}
          onChange={(event) => router.push(`/codigo?contexto=${event.target.value}`)}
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
      {data && !data.allowed && (
        <Notice tone="warn">
          Este contexto exige autorização formal antes de guardar código. O registro fica em{" "}
          <Link href="/contextos" className="underline">
            Contextos
          </Link>
          .
        </Notice>
      )}
      {data?.allowed && (
        <div className="space-y-9">
          {data.ai.allowed ? (
            <NewFix key={slug} slug={slug} data={data} />
          ) : (
            <Notice tone="warn">
              {data.ai.name
                ? "Este contexto não permite enviar código à IA externa. A chave fica em "
                : "Falta escolher um modelo em "}
              <Link href={data.ai.name ? "/contextos" : "/ia"} className="underline">
                {data.ai.name ? "Contextos" : "IA e custos"}
              </Link>
              .
            </Notice>
          )}
          <Section title="Recentes">
            <ul className="divide-y divide-line border-y border-line">
              {data.items.length === 0 && (
                <li className="py-4 text-muted">Nenhuma correção neste contexto.</li>
              )}
              {data.items.map((fix) => (
                <li key={fix.id} className="py-4 break-words">
                  <Link href={`/codigo/${fix.id}`} className="font-medium underline">
                    {fix.title}
                  </Link>
                  <p className="text-sm text-muted">
                    {fix.source}
                    {fix.issue && `, issue #${fix.issue}`}. {fix.status_label}.{" "}
                    {formatDate(fix.created_at)}.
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

function NewFix({ slug, data }: { slug: string; data: FixList }) {
  const router = useRouter();
  const [source, setSource] = useState(data.repositories[0]?.id ?? ZIP);
  const [issue, setIssue] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [title, setTitle] = useState("");
  const [problem, setProblem] = useState("");
  const [budget, setBudget] = useState("0.50");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const repository = data.repositories.find((row) => row.id === source);

  async function submit(event: FormEvent) {
    event.preventDefault();
    const form = new FormData();
    const add = (name: string, value: string) => value && form.append(name, value);
    add("title", title);
    add("problem", problem);
    add("budget_usd", budget);
    if (repository) {
      add("repository", repository.id);
      add("issue", issue);
    } else if (file) form.append("package", file);
    setBusy(true);
    setError("");
    try {
      const created = await api<Fix>(`/api/v1/contexts/${slug}/fixes`, "POST", form);
      router.push(`/codigo/${created.id}`);
    } catch (cause) {
      setError((cause as Error).message);
      setBusy(false);
    }
  }

  return (
    <Section title="Corrigir um problema">
      <form onSubmit={submit} aria-label="Corrigir um problema" className="max-w-2xl space-y-4">
        {data.repositories.length > 0 && (
          <Select
            label="Projeto"
            value={source}
            onChange={(event) => {
              setSource(event.target.value);
              setIssue("");
            }}
          >
            {data.repositories.map((row) => (
              <option key={row.id} value={row.id}>
                {row.name}
              </option>
            ))}
            <option value={ZIP}>Enviar um arquivo .zip</option>
          </Select>
        )}
        {repository ? (
          <Select label="Issue" value={issue} onChange={(event) => setIssue(event.target.value)}>
            <option value="">Nenhuma, descrever abaixo</option>
            {repository.issues.map((row) => (
              <option key={row.number} value={row.number}>
                #{row.number}: {row.title}
              </option>
            ))}
          </Select>
        ) : (
          <Field
            label="Projeto em .zip"
            type="file"
            required
            accept=".zip"
            className="py-2 text-sm"
            hint="Até 300 arquivos de texto. Senhas, chaves e dependências instaladas ficam de fora."
            onChange={(event) => setFile(event.target.files?.[0] ?? null)}
          />
        )}
        {!issue && (
          <Field
            label="Título"
            required
            maxLength={200}
            value={title}
            onChange={(event) => setTitle(event.target.value)}
          />
        )}
        <Area
          label={issue ? "Complemento (opcional)" : "O que acontece e o que deveria acontecer"}
          rows={4}
          required={!issue}
          maxLength={10000}
          value={problem}
          onChange={(event) => setProblem(event.target.value)}
        />
        <div className="max-w-48">
          <Field
            label="Limite de gasto (US$)"
            type="number"
            required
            min={0.05}
            max={20}
            step={0.05}
            value={budget}
            onChange={(event) => setBudget(event.target.value)}
          />
        </div>
        {error && <Notice>{error}</Notice>}
        <div className="space-y-2">
          <Button disabled={busy}>{busy ? "Enviando…" : "Analisar"}</Button>
          <p className="text-sm text-muted">
            O código vai para {data.ai.name}. Nesta etapa, nada é alterado.
          </p>
        </div>
      </form>
    </Section>
  );
}
