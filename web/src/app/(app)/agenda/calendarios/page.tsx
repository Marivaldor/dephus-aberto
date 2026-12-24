"use client";

import Link from "next/link";
import { type FormEvent, useState } from "react";

import { useSensitiveAction } from "@/components/confirm-code";
import { RemoveButton } from "@/components/remove-button";
import { Button, Field, Loading, Notice, PageHeader } from "@/components/ui";
import { Section } from "@/components/ui/section";
import { Select } from "@/components/ui/select";
import { api, type GoogleAgenda, type GoogleCalendar } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { useLoad, usePolling, useWaiting } from "@/lib/use-load";

const PATH = "/api/v1/google-calendar";
const OPEN = ["na_fila", "enviando", "conferindo"];

export default function CalendarsPage() {
  const { data, error, reload, act } = useLoad<GoogleAgenda>(PATH);
  const { run, dialog } = useSensitiveAction();
  const [leaving, setLeaving] = useState(false);
  const busy =
    data?.state === "conferindo" ||
    (data?.state === "conectado" &&
      (data.calendars.some((c) => !c.synced_at && !c.error && !c.blocked) ||
        data.submissions.some((s) => OPEN.includes(s.status))));
  const [refreshing, refreshed] = useWaiting();
  usePolling(busy || refreshing, reload, 3000);

  if (!data) return error ? <Notice>{error}</Notice> : <Loading />;

  const change = (path: string, method: string, body?: object) =>
    act(() => run(() => api(PATH + path, method, body)));
  const configured = !["", "revogado"].includes(data.state);

  async function disconnect() {
    setLeaving(false);
    await act(() => api(PATH, "DELETE"));
  }

  return (
    <div className="space-y-9">
      <PageHeader title="Calendários externos">
        Traga para a{" "}
        <Link href="/agenda" className="underline">
          agenda
        </Link>{" "}
        os compromissos do Google Agenda. O Dephus só cria algo lá depois da sua aprovação, um
        compromisso de cada vez.
      </PageHeader>
      {error && <Notice>{error}</Notice>}
      <Section title="Situação">
        <p className="font-medium">
          {data.degraded ? "Com problema" : data.state_label}
          {data.simulated && " (Google fictício, para testes)"}
        </p>
        {data.email && (
          <p className="mt-1 text-sm break-words text-muted">
            Conta de serviço: <span className="select-all">{data.email}</span>
          </p>
        )}
        {data.error && (
          <div className="mt-3">
            <Notice>{data.error}</Notice>
          </div>
        )}
        <div className="mt-4 flex flex-wrap gap-2">
          {data.state === "suspenso" && (
            <Button onClick={() => change("/retry", "POST")}>Tentar de novo</Button>
          )}
          {data.state === "conectado" && data.calendars.length > 0 && (
            <Button variant="outline" onClick={() => {
                refreshed();
                void change("/refresh", "POST");
              }}>
              Atualizar agora
            </Button>
          )}
          {configured && (
            <Button
              variant="danger"
              onClick={() => (leaving ? void disconnect() : setLeaving(true))}
              onBlur={() => setLeaving(false)}
            >
              {leaving ? "Confirmar: apagar chave e cópias" : "Desconectar"}
            </Button>
          )}
        </div>
      </Section>

      {data.state !== "conectado" && data.state !== "conferindo" && (
        <KeyForm save={(key) => change("", "PUT", { key })} />
      )}

      {(data.state === "conectado" || data.calendars.length > 0) && (
        <Section
          title="Calendários"
          note="Cada calendário pertence a um só contexto e é lido a cada cinco minutos. O Dephus guarda título, horário e local, não a descrição nem os convidados."
        >
          <ul className="divide-y divide-line border-y border-line">
            {data.calendars.length === 0 && (
              <li className="py-4 text-muted">Nenhum calendário escolhido ainda.</li>
            )}
            {data.calendars.map((calendar) => (
              <Calendar
                key={calendar.id}
                calendar={calendar}
                allow={(value) =>
                  change(`/calendars/${calendar.id}`, "PATCH", { can_write: value })
                }
                onRemoved={reload}
              />
            ))}
          </ul>
          {data.state === "conectado" && (
            <AddForm data={data} add={(body) => change("/calendars", "POST", body)} />
          )}
        </Section>
      )}

      {data.submissions.length > 0 && (
        <Section
          title="Últimos envios"
          note="Se a confirmação do Google se perder, o Dephus procura o compromisso lá antes de repetir."
        >
          <ul className="divide-y divide-line border-y border-line text-sm">
            {data.submissions.map((item) => (
              <li key={item.id} className="flex flex-wrap justify-between gap-x-6 gap-y-1 py-2.5">
                <span className="min-w-0 break-words">
                  {item.url ? <Out href={item.url}>{item.title}</Out> : item.title}, em{" "}
                  {item.calendar_name}, para {formatDate(item.starts_at)}
                </span>
                <span className="text-muted">
                  {item.status_label}, {formatDate(item.created_at)}
                </span>
                {item.error && <span className="w-full text-muted">{item.error}</span>}
              </li>
            ))}
          </ul>
        </Section>
      )}
      {dialog}
    </div>
  );
}

function Calendar({
  calendar,
  allow,
  onRemoved,
}: {
  calendar: GoogleCalendar;
  allow: (value: boolean) => Promise<boolean>;
  onRemoved: () => void;
}) {
  const total = `${calendar.events} ${calendar.events === 1 ? "compromisso" : "compromissos"}`;
  return (
    <li aria-label={calendar.name} className="space-y-3 py-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 flex-1 basis-60">
          <p className="font-medium break-words">{calendar.name}</p>
          <p className="text-sm break-words text-muted">
            {calendar.context_name}
            {calendar.synced_at
              ? `, ${total}, lido em ${formatDate(calendar.synced_at)}`
              : ", ainda não lido"}
          </p>
          {calendar.name !== calendar.external_id && (
            <p className="text-sm break-all text-muted">{calendar.external_id}</p>
          )}
        </div>
        <RemoveButton
          label={`Remover ${calendar.name} do Dephus`}
          path={`${PATH}/calendars/${calendar.id}`}
          onRemoved={onRemoved}
        />
      </div>
      {calendar.blocked ? (
        <Notice>Leitura parada. O contexto exige autorização formal, registrada em Contextos.</Notice>
      ) : (
        <>
          {calendar.error && <Notice>{calendar.error}</Notice>}
          {!calendar.error && calendar.synced_at && calendar.stale && (
            <Notice>Sem leitura recente. O que aparece na agenda pode ter mudado.</Notice>
          )}
          {calendar.gaps.map((gap) => (
            <p key={gap} className="text-sm text-muted">
              {gap}
            </p>
          ))}
          <label className="flex max-w-xl cursor-pointer items-start gap-3 text-sm">
            <input
              type="checkbox"
              checked={calendar.can_write}
              disabled={!calendar.writable && !calendar.can_write}
              onChange={(event) => void allow(event.target.checked)}
              className="mt-0.5 size-5 shrink-0 accent-(--accent)"
            />
            <span>
              <span className="block font-medium">Permitir propostas de compromisso</span>
              <span className="text-muted">
                {calendar.writable
                  ? "O chat pode preparar compromissos, sem convidados. Nada sai sem a sua aprovação."
                  : "No Google, este calendário foi compartilhado só para leitura."}
              </span>
            </span>
          </label>
        </>
      )}
    </li>
  );
}

function AddForm({
  data,
  add,
}: {
  data: GoogleAgenda;
  add: (body: { external_id: string; context: string }) => Promise<boolean>;
}) {
  const [id, setId] = useState("");
  const [context, setContext] = useState("");

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (await add({ external_id: id.trim(), context })) setId("");
  }

  return (
    <div className="mt-6 space-y-4">
      <ol className="list-decimal space-y-1 pl-5 text-sm">
        <li>
          No <Out href="https://calendar.google.com/calendar/r/settings">Google Agenda</Out>, abra as
          configurações do calendário e compartilhe-o com a conta de serviço mostrada acima, com
          permissão para ver todos os detalhes. Para o Dephus também criar compromissos, permita
          fazer alterações nos eventos.
        </li>
        <li>
          Na mesma tela, em Integrar agenda, copie o ID da agenda. No calendário principal, ele é o
          endereço da sua conta.
        </li>
      </ol>
      <form
        onSubmit={submit}
        className="grid max-w-3xl items-end gap-3 sm:grid-cols-[1fr_14rem_auto]"
      >
        <Field
          label="ID da agenda"
          required
          autoComplete="off"
          value={id}
          onChange={(event) => setId(event.target.value)}
        />
        <Select
          label="Contexto"
          required
          value={context}
          onChange={(event) => setContext(event.target.value)}
        >
          <option value="">Escolha</option>
          {data.contexts.map((item) => (
            <option key={item.slug} value={item.slug} disabled={item.blocked}>
              {item.name}
              {item.blocked ? " (exige autorização)" : ""}
            </option>
          ))}
        </Select>
        <Button className="min-h-11">Acompanhar</Button>
      </form>
    </div>
  );
}

function KeyForm({ save }: { save: (key: string) => Promise<boolean> }) {
  const [file, setFile] = useState<File | null>(null);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (file) await save(await file.text());
  }

  return (
    <Section
      title="Conectar o Google Agenda"
      note="Use uma conta de serviço: ela só alcança os calendários que você compartilhar com ela, e não a sua conta."
    >
      <ol className="mb-4 list-decimal space-y-1 pl-5 text-sm">
        <li>
          No <Out href="https://console.cloud.google.com/projectcreate">Google Cloud</Out>, crie um
          projeto e ative a{" "}
          <Out href="https://console.cloud.google.com/apis/library/calendar-json.googleapis.com">
            Google Calendar API
          </Out>
          .
        </li>
        <li>
          Em{" "}
          <Out href="https://console.cloud.google.com/iam-admin/serviceaccounts">
            contas de serviço
          </Out>
          , crie uma sem nenhum papel no projeto e gere uma chave do tipo JSON.
        </li>
        <li>
          Envie o arquivo aqui e depois apague-o do computador. A chave é cifrada e não aparece de
          novo.
        </li>
      </ol>
      <form onSubmit={submit} className="flex max-w-xl flex-wrap items-end gap-3">
        <label className="min-w-0 flex-1 basis-64 text-sm">
          <span className="mb-1.5 block font-medium">Arquivo da chave</span>
          <input
            type="file"
            accept="application/json,.json"
            required
            onChange={(event) => setFile(event.target.files?.[0] ?? null)}
            className="block min-h-11 w-full max-w-full file:mr-3 file:min-h-11 file:cursor-pointer file:rounded-lg file:border file:border-solid file:border-line file:bg-transparent file:px-4 file:font-medium"
          />
        </label>
        <Button className="min-h-11">Conectar</Button>
      </form>
    </Section>
  );
}

function Out({ href, children }: { href: string; children: React.ReactNode }) {
  return (
    <a href={href} target="_blank" rel="noreferrer" className="underline">
      {children}
    </a>
  );
}
