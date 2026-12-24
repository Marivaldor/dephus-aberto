"use client";

import { Plus } from "lucide-react";
import Link from "next/link";
import { type FormEvent, useState } from "react";

import { Button, Notice } from "@/components/ui";
import { Area } from "@/components/ui/area";
import { Section } from "@/components/ui/section";
import type { MeetingDetail, MeetingPreparation, MeetingReference } from "@/lib/api";
import { formatDay } from "@/lib/format";
import { useLoad } from "@/lib/use-load";

export type Send = (place: string, body?: object, method?: string) => Promise<boolean>;

const lines = (text: string) =>
  text
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean);

const GROUPS = [
  ["pending", "Ficou pendente"],
  ["decisions", "Já foi decidido"],
  ["questions", "Perguntas e propostas em aberto"],
  ["documents", "Arquivos e páginas"],
  ["projects", "No GitHub"],
  ["previous", "Reuniões anteriores"],
] as const;

export function Preparation({
  data,
  editable,
  send,
}: {
  data: MeetingDetail;
  editable: boolean;
  send: Send;
}) {
  const found = useLoad<MeetingPreparation>(`/api/v1/meetings/${data.id}/preparation`);
  const groups = GROUPS.filter(([key]) => found.data?.[key].length);

  return (
    <>
      <Section title="Pauta e participantes">
        {/* A chave refaz o formulário quando a pauta muda por fora dele. */}
        <Details key={data.version} data={data} editable={editable} send={send} />
        {editable && !!found.data?.suggested_agenda.length && (
          <div className="mt-5">
            <h3 className="text-sm font-medium">Sugestões para a pauta</h3>
            <ul className="mt-2 divide-y divide-line border-y border-line">
              {found.data.suggested_agenda.map((text) => (
                <li key={text} className="flex items-center gap-3 py-2">
                  <span className="min-w-0 flex-1 break-words">{text}</span>
                  <Button
                    variant="outline"
                    aria-label={`Incluir na pauta: ${text}`}
                    onClick={async () => {
                      if (await send("", { agenda: [...data.agenda, text] }, "PATCH")) {
                        await found.reload();
                      }
                    }}
                  >
                    <Plus className="size-4" aria-hidden />
                    Incluir
                  </Button>
                </li>
              ))}
            </ul>
          </div>
        )}
      </Section>
      <Section
        title="O que já existe sobre o assunto"
        note="Ligado por palavras em comum com o assunto, só neste contexto e sem IA. Pode faltar algo ou sobrar."
      >
        {found.error && <Notice>{found.error}</Notice>}
        {found.data && groups.length === 0 && (
          <p className="border-y border-line py-4 text-muted">Nada encontrado.</p>
        )}
        <div className="space-y-5">
          {groups.map(([key, title]) => (
            <div key={key}>
              <h3 className="text-sm font-medium">{title}</h3>
              <ul className="mt-2 divide-y divide-line border-y border-line">
                {found.data?.[key].map((row, position) => (
                  <Reference key={position} row={row} gaps={key === "pending"} />
                ))}
              </ul>
            </div>
          ))}
        </div>
      </Section>
    </>
  );
}

function Reference({ row, gaps }: { row: MeetingReference; gaps: boolean }) {
  const notes = [
    row.date && formatDay(row.date),
    gaps && (row.responsible || "sem responsável"),
    gaps && (row.due_date ? `prazo ${formatDay(row.due_date)}` : "sem prazo"),
  ].filter(Boolean);
  const text = <span className="underline">{row.text}</span>;
  return (
    <li className="py-2.5 break-words">
      {row.link.startsWith("/") ? (
        <Link href={row.link}>{text}</Link>
      ) : (
        <a href={row.link} target="_blank" rel="noreferrer">
          {text}
        </a>
      )}
      {notes.length > 0 && <span className="text-sm text-muted"> ({notes.join(", ")})</span>}
    </li>
  );
}

function Details({ data, editable, send }: { data: MeetingDetail; editable: boolean; send: Send }) {
  const [agenda, setAgenda] = useState(data.agenda.join("\n"));
  const [people, setPeople] = useState(data.participants.join("\n"));
  const changed =
    agenda !== data.agenda.join("\n") || people !== data.participants.join("\n");

  function submit(event: FormEvent) {
    event.preventDefault();
    void send("", { agenda: lines(agenda), participants: lines(people) }, "PATCH");
  }

  return (
    <form onSubmit={submit} aria-label="Pauta e participantes" className="max-w-2xl space-y-4">
      <Area
        label="Pauta"
        hint="Um assunto por linha."
        disabled={!editable}
        value={agenda}
        onChange={(event) => setAgenda(event.target.value)}
      />
      <Area
        label="Participantes"
        hint="Um nome por linha. Quem falar na transcrição entra sozinho."
        disabled={!editable}
        value={people}
        onChange={(event) => setPeople(event.target.value)}
      />
      {editable && changed && <Button>Salvar</Button>}
    </form>
  );
}
