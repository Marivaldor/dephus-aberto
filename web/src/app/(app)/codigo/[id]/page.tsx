"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";

import { RemoveButton } from "@/components/remove-button";
import { Button, Loading, Notice } from "@/components/ui";
import { Section } from "@/components/ui/section";
import { api, type FixDetail } from "@/lib/api";
import { formatUsd } from "@/lib/format";
import { useLoad, usePolling } from "@/lib/use-load";

import { Changes } from "./changes";
import { Delivery } from "./delivery";
import { Authorize, Plan } from "./plan";
import { Tests } from "./tests";

const SENDING = ["na_fila", "enviando", "conferindo"];

export default function FixPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const path = `/api/v1/fixes/${id}`;
  const { data, error, act, reload } = useLoad<FixDetail>(path);
  const working = ["analisando", "corrigindo", "cancelando"].includes(data?.status ?? "");
  const sending = data?.submissions.some((row) => SENDING.includes(row.status));
  usePolling(working || sending, reload);

  if (!data) return error ? <Notice>{error}</Notice> : <Loading />;
  const list = `/codigo?contexto=${data.context}`;
  const send = (place: string, body = {}) => act(() => api(path + place, "POST", body));
  const review = data.status === "revisao";

  return (
    <>
      <header className="mb-6 max-w-2xl">
        <h1 className="text-2xl font-semibold tracking-tight text-balance break-words">
          {data.title}
        </h1>
        <p className="mt-1.5 break-words text-muted">
          {data.source}
          {data.issue && `, issue #${data.issue}`}
        </p>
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
          {Number(data.spent_usd) > 0 && (
            <p className="text-sm text-muted">
              Gasto de IA: {formatUsd(data.spent_usd)}, de até {formatUsd(data.budget_usd)}.
            </p>
          )}
          {error && <Notice>{error}</Notice>}
          <div className="flex flex-wrap gap-2">
            {data.can.cancel && (
              <Button variant="outline" onClick={() => send("/cancel")}>
                Interromper
              </Button>
            )}
            {data.can.analyze && <Button onClick={() => send("/analyze")}>Analisar de novo</Button>}
            {!working && (
              <RemoveButton
                label="Excluir correção"
                path={path}
                onRemoved={() => router.push(list)}
              />
            )}
          </div>
        </div>

        {review && <Changes data={data} path={path} />}
        {review && data.changed.length > 0 && <Delivery data={data} send={send} />}
        {!review && data.plan && <Plan data={data} />}
        {!review && data.baseline && (
          <Section title="Testes do projeto hoje">
            <Tests run={data.baseline} />
          </Section>
        )}
        {data.can.edit && <Authorize key={data.version} data={data} send={send} />}
        {review && data.plan && <Plan data={data} />}
        {data.problem && (
          <Section title="Problema informado">
            <p className="max-w-2xl break-words whitespace-pre-wrap">{data.problem}</p>
          </Section>
        )}
        {data.files > 0 && (
          <Section title="Cópia do projeto">
            <p>
              {data.files} {data.files === 1 ? "arquivo copiado" : "arquivos copiados"}.
            </p>
            {data.skipped.length > 0 && (
              <details className="mt-1">
                <summary className="cursor-pointer py-1 text-sm underline">
                  Ver o que ficou de fora ({data.skipped.length})
                </summary>
                <ul className="mt-2 max-h-80 divide-y divide-line overflow-y-auto border-y border-line text-sm">
                  {data.skipped.map((row) => (
                    <li key={row.path} className="py-2 break-words">
                      <code>{row.path}</code>: <span className="text-muted">{row.reason}</span>
                    </li>
                  ))}
                </ul>
              </details>
            )}
          </Section>
        )}
        <Link href={list} className="inline-block text-sm underline">
          Voltar às correções
        </Link>
      </div>
    </>
  );
}
