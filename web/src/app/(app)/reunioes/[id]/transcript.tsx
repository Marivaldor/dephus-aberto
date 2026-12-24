"use client";

import Link from "next/link";
import { type FormEvent, useState } from "react";

import { Button, Field, Notice } from "@/components/ui";
import { Area } from "@/components/ui/area";
import { Section } from "@/components/ui/section";
import { api, type MeetingDetail, type MeetingLine } from "@/lib/api";
import { formatDate } from "@/lib/format";

import type { Send } from "./preparation";

export function Transcript({
  data,
  editable,
  send,
}: {
  data: MeetingDetail;
  editable: boolean;
  send: Send;
}) {
  const [replacing, setReplacing] = useState(false);
  const [asking, setAsking] = useState(false);
  const spoken = data.transcript;

  return (
    <Section title="Transcrição">
      {spoken && !replacing && (
        <div className="space-y-4">
          <p className="break-words">
            {spoken.name}, {data.total_lines} {data.total_lines === 1 ? "fala" : "falas"}.{" "}
            <span className="text-sm text-muted">
              Autorização declarada por você em {formatDate(spoken.consent_at)}.
            </span>
          </p>
          <Lines id={data.id} />
          {editable && (
            <div className="flex flex-wrap gap-2">
              <Button variant="outline" onClick={() => setReplacing(true)}>
                Trocar transcrição
              </Button>
              <Button
                variant="danger"
                onBlur={() => setAsking(false)}
                onClick={() =>
                  asking ? send("/transcript", undefined, "DELETE") : setAsking(true)
                }
              >
                {asking ? "Confirmar: apagar as falas" : "Apagar transcrição"}
              </Button>
            </div>
          )}
          {data.can.read && <Read data={data} send={send} />}
        </div>
      )}
      {editable && (!spoken || replacing) && (
        <Import
          replacing={replacing}
          done={() => setReplacing(false)}
          send={send}
          drops={data.items.some((item) => item.line !== null)}
        />
      )}
    </Section>
  );
}

function Import({
  replacing,
  drops,
  done,
  send,
}: {
  replacing: boolean;
  drops: boolean;
  done: () => void;
  send: Send;
}) {
  const [text, setText] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [consent, setConsent] = useState(false);
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    let body: object = { text, consent };
    if (file) {
      const form = new FormData();
      form.append("file", file);
      form.append("consent", String(consent));
      body = form;
    }
    setBusy(true);
    if (await send("/transcript", body)) done();
    setBusy(false);
  }

  return (
    <form onSubmit={submit} aria-label="Importar transcrição" className="max-w-2xl space-y-4">
      <Field
        label="Arquivo da transcrição"
        type="file"
        accept=".vtt,.srt,.txt,.md"
        className="py-2 text-sm"
        hint="Até 2 MB, nos formatos .vtt, .srt, .txt ou .md. O Dephus ainda não transcreve áudio."
        onChange={(event) => setFile(event.target.files?.[0] ?? null)}
      />
      {!file && (
        <Area
          label="Ou cole o texto"
          rows={4}
          placeholder={"Ana: Bom dia.\nBruno: Vamos começar."}
          value={text}
          onChange={(event) => setText(event.target.value)}
        />
      )}
      <label className="flex cursor-pointer items-start gap-3">
        <input
          type="checkbox"
          required
          checked={consent}
          onChange={(event) => setConsent(event.target.checked)}
          className="mt-0.5 size-5 shrink-0 accent-(--accent)"
        />
        <span>
          Tenho autorização para usar esta transcrição, e os participantes sabem que a reunião foi
          registrada.
        </span>
      </label>
      {replacing && drops && (
        <Notice tone="warn">
          Trocar a transcrição tira da ata os itens que vieram da anterior. Os que você escreveu
          ficam.
        </Notice>
      )}
      <div className="flex flex-wrap gap-2">
        <Button disabled={busy || (!file && !text.trim())}>
          {busy ? "Importando…" : "Importar"}
        </Button>
        {replacing && (
          <Button type="button" variant="outline" onClick={done}>
            Cancelar
          </Button>
        )}
      </div>
    </form>
  );
}

function Read({ data, send }: { data: MeetingDetail; send: Send }) {
  const [budget, setBudget] = useState(data.budget_usd);
  if (!data.ai.allowed) {
    return (
      <Notice tone="warn">
        A IA não pode ler esta transcrição: {data.ai.name
          ? "o contexto não permite serviços externos. A chave fica em "
          : "falta escolher um modelo em "}
        <Link href={data.ai.name ? "/contextos" : "/ia"} className="underline">
          {data.ai.name ? "Contextos" : "IA e custos"}
        </Link>
        . Você pode escrever a ata abaixo.
      </Notice>
    );
  }
  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        void send("/read", { budget_usd: budget });
      }}
      aria-label="Organizar a ata"
      className="max-w-2xl space-y-3"
    >
      <div className="grid grid-cols-[minmax(0,12rem)_auto] items-end justify-start gap-3">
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
        <Button className="min-h-11">
          {data.read_lines ? "Continuar a ata" : "Organizar a ata"}
        </Button>
      </div>
      <p className="text-sm text-muted">
        As falas vão para {data.ai.name}. Nada é criado nem enviado sem a sua revisão.
      </p>
    </form>
  );
}

function Lines({ id }: { id: string }) {
  const [lines, setLines] = useState<MeetingLine[] | null>(null);
  const [error, setError] = useState("");

  return (
    <details
      onToggle={(event) => {
        if (!event.currentTarget.open || lines) return;
        api<{ lines: MeetingLine[] }>(`/api/v1/meetings/${id}/transcript`).then(
          (found) => setLines(found.lines),
          (cause: Error) => setError(cause.message),
        );
      }}
    >
      <summary className="cursor-pointer py-1 text-sm underline">Ver as falas</summary>
      {error && <Notice>{error}</Notice>}
      <ol className="mt-2 max-h-96 space-y-1.5 overflow-y-auto border-y border-line py-3">
        {lines?.map((line, position) => (
          <li key={position} className="grid grid-cols-[2.5rem_1fr] gap-2 break-words">
            <span className="text-right text-sm text-muted tabular-nums">{position + 1}</span>
            <span className="min-w-0">
              {line.speaker && <span className="font-medium">{line.speaker}: </span>}
              {line.text}
            </span>
          </li>
        ))}
      </ol>
    </details>
  );
}
