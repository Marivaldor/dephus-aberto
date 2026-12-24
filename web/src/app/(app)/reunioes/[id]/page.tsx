"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";

import { RemoveButton } from "@/components/remove-button";
import { Button, Loading, Notice } from "@/components/ui";
import { Section } from "@/components/ui/section";
import { api, type MeetingDetail } from "@/lib/api";
import { formatDate, formatUsd } from "@/lib/format";
import { useLoad, usePolling } from "@/lib/use-load";

import { Minutes } from "./minutes";
import { Outputs } from "./outputs";
import { Preparation } from "./preparation";
import { Transcript } from "./transcript";

export default function MeetingPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const path = `/api/v1/meetings/${id}`;
  const { data, error, act, reload } = useLoad<MeetingDetail>(path);
  const working = data?.status === "lendo" || data?.status === "cancelando";
  usePolling(working, reload);

  if (!data) return error ? <Notice>{error}</Notice> : <Loading />;
  const list = `/reunioes?contexto=${data.context}`;
  const approved = data.status === "aprovada";
  const editable = !working && !approved;
  const send = (place: string, body = {}, method = "POST") =>
    act(() => api(path + place, method, body));
  const written = data.items.length > 0;
  const minutes = <Minutes data={data} editable={editable} send={send} />;
  const preparation = <Preparation data={data} editable={editable} send={send} />;

  return (
    <>
      <header className="mb-6 max-w-2xl">
        <h1 className="text-2xl font-semibold tracking-tight text-balance break-words">
          {data.title}
        </h1>
        <p className="mt-1.5 text-muted">{formatDate(data.starts_at)}, horário de Brasília</p>
      </header>
      <div className="space-y-9">
        <div className="space-y-3">
          <div role="status">
            <p className="font-medium">
              {data.status_label}
              {working && `… ${data.read_lines} de ${data.total_lines} falas`}
            </p>
            {data.reason && <p className="break-words">{data.reason}</p>}
          </div>
          {Number(data.spent_usd) > 0 && (
            <p className="text-sm text-muted">Gasto de IA: {formatUsd(data.spent_usd)}.</p>
          )}
          {error && <Notice>{error}</Notice>}
          {data.coverage && <Notice tone="warn">{data.coverage}</Notice>}
          <div className="flex flex-wrap gap-2 print:hidden">
            {data.can.cancel && (
              <Button variant="outline" onClick={() => send("/cancel")}>
                Interromper
              </Button>
            )}
            {approved && (
              <Button variant="outline" onClick={() => send("/reopen")}>
                Reabrir para alterar
              </Button>
            )}
            {data.items.length > 0 && (
              <a
                href={`${path}/markdown`}
                className="inline-flex min-h-10 items-center rounded-lg border border-line bg-panel px-4 text-sm font-medium hover:bg-accent-soft"
              >
                Baixar em Markdown
              </a>
            )}
            {!working && (
              <RemoveButton
                label="Excluir reunião"
                path={path}
                onRemoved={() => router.push(list)}
              />
            )}
          </div>
        </div>

        {approved && <Outputs data={data} send={send} />}
        {/* Com a ata em revisão, ela vem antes da preparação. */}
        {written && minutes}
        {!approved && !written && preparation}
        {!approved && <Transcript data={data} editable={editable} send={send} />}
        {!approved && written && preparation}
        {!written && editable && minutes}
        {approved && (
          <Section title="Participantes">
            <p className="break-words">{data.participants.join(", ") || "Não informados."}</p>
          </Section>
        )}
        <Link href={list} className="inline-block text-sm underline print:hidden">
          Voltar às reuniões
        </Link>
      </div>
    </>
  );
}
