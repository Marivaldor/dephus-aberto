"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect } from "react";

import { Loading, Notice, PageHeader } from "@/components/ui";
import type { FileText } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { useLoad } from "@/lib/use-load";

export default function FilePage() {
  const { id } = useParams<{ id: string }>();
  const { data, error } = useLoad<FileText>(`/api/v1/documents/${id}`);

  // O texto chega depois da página, então o trecho pedido no endereço é localizado aqui.
  const wanted = data ? window.location.hash.slice(1) : "";

  useEffect(() => {
    document.getElementById(wanted)?.scrollIntoView({ block: "center" });
  }, [wanted]);

  if (error) return <Notice>{error}</Notice>;
  if (!data) return <Loading />;
  return (
    <>
      <PageHeader title={data.name}>
        {data.origin
          ? `Cópia do texto que está em ${data.origin === "reuniao" ? "Reuniões" : "Notion"}`
          : `Texto lido do arquivo enviado em ${formatDate(data.created_at)}`}
        , dividido em trechos. O final de um trecho pode se repetir no seguinte.
      </PageHeader>
      <p className="mb-6 flex flex-wrap gap-x-5 gap-y-2 text-sm">
        <Link href={`/arquivos?contexto=${data.context}`} className="underline">
          Voltar aos arquivos
        </Link>
        <a href={`/api/v1/documents/${id}/file`} className="underline">
          {data.origin ? "Baixar a cópia" : "Baixar o original"}
        </a>
        {data.url.startsWith("/") && (
          <Link href={data.url} className="underline">
            Abrir a reunião
          </Link>
        )}
        {data.url.startsWith("https://") && (
          <a href={data.url} target="_blank" rel="noreferrer" className="underline">
            Abrir no Notion
          </a>
        )}
      </p>
      <ol className="max-w-3xl divide-y divide-line border-y border-line">
        {data.text.map((chunk) => (
          <li
            key={chunk.position}
            id={`trecho-${chunk.position}`}
            aria-current={wanted === `trecho-${chunk.position}` || undefined}
            className="px-3 py-4 aria-[current]:bg-accent-soft"
          >
            <p className="text-sm text-muted">
              Trecho {chunk.position}
              {chunk.page && `, página ${chunk.page}`}
              {chunk.heading && `, ${chunk.heading}`}
            </p>
            <p className="mt-1 break-words whitespace-pre-line">{chunk.text}</p>
          </li>
        ))}
      </ol>
    </>
  );
}
