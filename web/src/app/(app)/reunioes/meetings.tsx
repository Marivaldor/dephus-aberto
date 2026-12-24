"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { type FormEvent, useState } from "react";

import { Button, Field, Loading, Notice, PageHeader } from "@/components/ui";
import { Section } from "@/components/ui/section";
import { Select } from "@/components/ui/select";
import { api, type Context, type Meeting, type MeetingList } from "@/lib/api";
import { formatDate, formatTime, localDay, toInstant } from "@/lib/format";
import { useLoad } from "@/lib/use-load";

export function Meetings() {
  const router = useRouter();
  const params = useSearchParams();
  const slug = params.get("contexto") ?? "pessoal";
  const wanted = params.get("compromisso") ?? "";
  const contexts = useLoad<Context[]>("/api/v1/contexts");
  const { data, error } = useLoad<MeetingList>(`/api/v1/contexts/${slug}/meetings`);
  const existing = data?.items.find((meeting) => wanted && meeting.event === wanted);

  return (
    <>
      <PageHeader title="Reuniões">
        Antes, a pauta com o que já foi decidido e o que ficou pendente. Depois, a ata a partir da
        transcrição, com o trecho de origem de cada item.
      </PageHeader>
      <div className="mb-8 max-w-xs">
        <Select
          label="Contexto"
          value={slug}
          onChange={(event) => router.push(`/reunioes?contexto=${event.target.value}`)}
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
          Este contexto exige autorização formal antes de guardar reuniões. O registro fica em{" "}
          <Link href="/contextos" className="underline">
            Contextos
          </Link>
          .
        </Notice>
      )}
      {data?.allowed && (
        <div className="space-y-9">
          {existing ? (
            <p className="border-y border-line py-4">
              Este compromisso já tem uma preparação:{" "}
              <Link href={`/reunioes/${existing.id}`} className="font-medium underline">
                {existing.title}
              </Link>
            </p>
          ) : (
            <NewMeeting key={`${slug}${wanted}`} slug={slug} events={data.events} wanted={wanted} />
          )}
          <Section title="Recentes">
            <ul className="divide-y divide-line border-y border-line">
              {data.items.length === 0 && (
                <li className="py-4 text-muted">Nenhuma reunião neste contexto.</li>
              )}
              {data.items.map((meeting) => (
                <li key={meeting.id} className="py-4 break-words">
                  <Link href={`/reunioes/${meeting.id}`} className="font-medium underline">
                    {meeting.title}
                  </Link>
                  <p className="text-sm text-muted">
                    {formatDate(meeting.starts_at)}. {meeting.status_label}.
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

function NewMeeting({
  slug,
  events,
  wanted,
}: {
  slug: string;
  events: MeetingList["events"];
  wanted: string;
}) {
  const router = useRouter();
  const fill = (id: string) => {
    const event = events.find((e) => e.id === id);
    return event
      ? {
          event: id,
          title: event.title,
          day: localDay(event.starts_at),
          time: formatTime(event.starts_at),
        }
      : { event: "", title: "", day: "", time: "" };
  };
  const [form, setForm] = useState(() => fill(wanted));
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const set = (changes: Partial<typeof form>) => setForm((now) => ({ ...now, ...changes }));

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const created = await api<Meeting>(`/api/v1/contexts/${slug}/meetings`, "POST", {
        title: form.title,
        starts_at: toInstant(form.day, form.time),
        event: form.event || null,
      });
      router.push(`/reunioes/${created.id}`);
    } catch (cause) {
      setError((cause as Error).message);
      setBusy(false);
    }
  }

  return (
    <Section title="Preparar uma reunião">
      <form onSubmit={submit} aria-label="Preparar uma reunião" className="max-w-2xl space-y-4">
        {events.length > 0 && (
          <Select
            label="Compromisso da agenda"
            value={form.event}
            onChange={(event) => setForm(fill(event.target.value))}
          >
            <option value="">Nenhum, preencher abaixo</option>
            {events.map((event) => (
              <option key={event.id} value={event.id}>
                {formatDate(event.starts_at)}: {event.title}
              </option>
            ))}
          </Select>
        )}
        <Field
          label="Assunto"
          required
          maxLength={200}
          value={form.title}
          onChange={(event) => set({ title: event.target.value })}
        />
        <div className="grid grid-cols-2 gap-3">
          <Field
            label="Dia"
            type="date"
            required
            value={form.day}
            onChange={(event) => set({ day: event.target.value })}
          />
          <Field
            label="Hora"
            type="time"
            required
            value={form.time}
            onChange={(event) => set({ time: event.target.value })}
          />
        </div>
        {error && <Notice>{error}</Notice>}
        <Button disabled={busy}>Preparar</Button>
      </form>
    </Section>
  );
}
