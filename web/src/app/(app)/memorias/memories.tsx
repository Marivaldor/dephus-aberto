"use client";

import { Download, Plus } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import { Button, Loading, Notice, PageHeader } from "@/components/ui";
import { Select } from "@/components/ui/select";
import { api, type Context, type Memory } from "@/lib/api";
import { formatDate, formatDay } from "@/lib/format";

import { ImportPanel } from "./import-panel";
import { KINDS, MemoryForm, type MemoryInput } from "./memory-form";

const ORIGINS = {
  manual: "Escrita por você",
  chat: "Conversa",
  importacao: "Importada de arquivo",
  reuniao: "Ata aprovada",
};

export function Memories() {
  const router = useRouter();
  const slug = useSearchParams().get("contexto") ?? "pessoal";
  const [contexts, setContexts] = useState<Context[]>([]);
  const [loaded, setLoaded] = useState<{ slug: string; items: Memory[] } | null>(null);
  const [error, setError] = useState("");
  const [adding, setAdding] = useState(false);
  const base = `/api/v1/contexts/${slug}/memories`;

  useEffect(() => {
    api<Context[]>("/api/v1/contexts").then(setContexts, (cause: Error) => setError(cause.message));
  }, []);

  const reload = useCallback(async () => {
    try {
      setLoaded({ slug, items: await api<Memory[]>(`/api/v1/contexts/${slug}/memories`) });
    } catch (cause) {
      setError((cause as Error).message);
    }
  }, [slug]);

  useEffect(() => {
    let current = true;
    api<Memory[]>(`/api/v1/contexts/${slug}/memories`).then(
      (items) => current && setLoaded({ slug, items }),
      (cause: Error) => current && setError(cause.message),
    );
    return () => {
      current = false;
    };
  }, [slug]);

  async function change(path: string, method: string, data?: object) {
    setError("");
    try {
      await api(path, method, data);
      await reload();
      return true;
    } catch (cause) {
      setError((cause as Error).message);
      return false;
    }
  }

  const items = loaded?.slug === slug ? loaded.items : null;
  const pending = items?.filter((m) => m.status === "sugerida") ?? [];
  const active = items?.filter((m) => m.status === "ativa") ?? [];
  const replaced = items?.filter((m) => m.status === "substituida") ?? [];
  const textOf = (id: string | null) => items?.find((m) => m.id === id)?.text;

  return (
    <>
      <PageHeader title="Memórias">
        O que o Dephus sabe e usa nas conversas deste contexto. Uma sugestão só passa a valer depois
        que você confirma.
      </PageHeader>
      <div className="mb-8 flex flex-wrap items-end gap-3">
        <Select
          label="Contexto"
          value={slug}
          onChange={(event) => router.push(`/memorias?contexto=${event.target.value}`)}
        >
          {contexts.map((c) => (
            <option key={c.slug} value={c.slug}>
              {c.name}
            </option>
          ))}
        </Select>
        <Button onClick={() => setAdding(true)} disabled={adding}>
          <Plus className="size-4" aria-hidden />
          Nova memória
        </Button>
        <a
          href={`${base}/export`}
          download
          className="inline-flex min-h-10 items-center gap-2 rounded-lg border border-line bg-panel px-4 text-sm font-medium transition-colors hover:bg-accent-soft"
        >
          <Download className="size-4" aria-hidden />
          Exportar
        </a>
        <ImportPanel key={slug} url={`${base}/import`} onDone={reload} />
      </div>
      {error && <Notice>{error}</Notice>}
      {adding && (
        <div className="mb-8 rounded-xl border border-line bg-panel p-5">
          <MemoryForm
            label="Nova memória"
            onCancel={() => setAdding(false)}
            onSave={async (data) => {
              if (await change(base, "POST", data)) setAdding(false);
            }}
          />
        </div>
      )}
      {!items && !error && <Loading />}

      {pending.length > 0 && (
        <Section title="Para revisar">
          {pending.map((memory) => (
            <Row key={memory.id} slug={slug} memory={memory} change={change}>
              {memory.conflicts_with ? (
                <>
                  <p className="text-sm text-muted">
                    Parece contrariar: <span className="text-ink">{textOf(memory.conflicts_with)}</span>
                  </p>
                  <Button
                    onClick={() =>
                      change(`/api/v1/memories/${memory.id}/confirm`, "POST", { replace: true })
                    }
                  >
                    Substituir a anterior
                  </Button>
                  <Button
                    variant="outline"
                    onClick={() => change(`/api/v1/memories/${memory.id}/confirm`, "POST", {})}
                  >
                    Manter as duas
                  </Button>
                </>
              ) : (
                <Button onClick={() => change(`/api/v1/memories/${memory.id}/confirm`, "POST", {})}>
                  Confirmar
                </Button>
              )}
            </Row>
          ))}
        </Section>
      )}

      {items && (
        <Section title="Ativas">
          {active.length === 0 && (
            <li className="py-4 text-muted">
              Nenhuma memória ativa. Escreva uma ou converse no chat para receber sugestões.
            </li>
          )}
          {active.map((memory) => (
            <Row key={memory.id} slug={slug} memory={memory} change={change} />
          ))}
        </Section>
      )}

      {replaced.length > 0 && (
        <details className="mt-8">
          <summary className="cursor-pointer font-medium">
            Substituídas ({replaced.length}), guardadas e fora de uso
          </summary>
          <ul className="mt-3 divide-y divide-line border-y border-line">
            {replaced.map((memory) => (
              <Row key={memory.id} slug={slug} memory={memory} change={change}>
                <p className="text-sm text-muted">
                  Substituída em {formatDate(memory.replaced_at ?? memory.created_at)}
                  {textOf(memory.replaced_by) && <> por: {textOf(memory.replaced_by)}</>}
                </p>
              </Row>
            ))}
          </ul>
        </details>
      )}
    </>
  );
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section aria-label={title} className="mt-8">
      <h2 className="mb-3 font-medium">{title}</h2>
      <ul className="divide-y divide-line border-y border-line">{children}</ul>
    </section>
  );
}

function Row({
  slug,
  memory,
  change,
  children,
}: {
  slug: string;
  memory: Memory;
  change: (path: string, method: string, data?: object) => Promise<boolean>;
  children?: React.ReactNode;
}) {
  const [editing, setEditing] = useState(false);
  const [asking, setAsking] = useState(false);
  const path = `/api/v1/memories/${memory.id}`;
  const pending = memory.status === "sugerida";

  if (editing) {
    return (
      <li className="py-5">
        <MemoryForm
          label="Editar memória"
          memory={memory}
          onCancel={() => setEditing(false)}
          onSave={async (data: MemoryInput) => {
            if (await change(path, "PATCH", data)) setEditing(false);
          }}
        />
      </li>
    );
  }
  return (
    <li className="space-y-3 py-4">
      <p className="max-w-[70ch] break-words">{memory.text}</p>
      <p className="flex flex-wrap gap-x-4 gap-y-1 text-sm text-muted">
        <span>{KINDS[memory.kind]}</span>
        <span>
          {memory.origin === "chat" && memory.origin_conversation ? (
            <Link href={`/chat?contexto=${slug}&conversa=${memory.origin_conversation}`} className="underline">
              {ORIGINS.chat}
            </Link>
          ) : (
            ORIGINS[memory.origin]
          )}{" "}
          em {formatDate(memory.created_at)}
        </span>
        <span>Importância {memory.importance}</span>
        {memory.origin === "chat" && (
          <span>
            {memory.inferred ? "Dedução do modelo" : "Dita por você"}, confiança {memory.confidence}%
          </span>
        )}
        {memory.valid_until && <span>Vale até {formatDay(memory.valid_until)}</span>}
      </p>
      <div className="flex flex-wrap items-center gap-2">
        {children}
        {memory.status !== "substituida" && (
          <Button variant="outline" onClick={() => setEditing(true)}>
            Editar
          </Button>
        )}
        <Button
          variant="danger"
          onClick={() => (asking || pending ? change(path, "DELETE") : setAsking(true))}
          onBlur={() => setAsking(false)}
        >
          {pending ? "Recusar" : asking ? "Confirmar exclusão" : "Excluir"}
        </Button>
      </div>
    </li>
  );
}
