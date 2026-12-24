"use client";

import { Trash2 } from "lucide-react";
import Link from "next/link";
import { type FormEvent, useState } from "react";

import { Button, Field, Loading, Notice, PageHeader } from "@/components/ui";
import { Section } from "@/components/ui/section";
import { Select } from "@/components/ui/select";
import { api, type CalendarEvent, type Context } from "@/lib/api";
import { formatDay, formatTime, localDay, toInstant } from "@/lib/format";
import { useLoad } from "@/lib/use-load";

type Act = (action: () => Promise<unknown>) => Promise<boolean>;

const EMPTY = { title: "", day: "", start: "", end: "", location: "", confirmed: true };

export default function AgendaPage() {
  const contexts = useLoad<Context[]>("/api/v1/contexts");
  const { data, error, act } = useLoad<CalendarEvent[]>("/api/v1/events");
  const [editing, setEditing] = useState<string | null>(null);
  const days = Map.groupBy(data ?? [], (event) => localDay(event.starts_at));

  return (
    <>
      <PageHeader title="Agenda">
        Compromissos dos próximos 60 dias, de todos os contextos, no horário de Brasília. Os que
        você escreve aqui e os copiados de{" "}
        <Link href="/agenda/calendarios" className="underline">
          calendários externos
        </Link>
        .
      </PageHeader>
      {(error || contexts.error) && <Notice>{error || contexts.error}</Notice>}
      <div className="space-y-9">
        <Section title="Novo compromisso">
          <EventForm
            initial={EMPTY}
            contexts={contexts.data ?? []}
            label="Adicionar compromisso"
            save={(slug, body) =>
              act(() => api(`/api/v1/contexts/${slug}/events`, "POST", body))
            }
          />
        </Section>
        {!data && !error && <Loading />}
        {data?.length === 0 && (
          <p className="border-y border-line py-4 text-muted">Nenhum compromisso à frente.</p>
        )}
        {[...days].map(([day, events]) => (
          <Section key={day} title={formatDay(day)}>
            <ul className="divide-y divide-line border-y border-line">
              {events.map((event) =>
                editing === event.id ? (
                  <li key={event.id} className="py-4">
                    <EventForm
                      initial={{
                        title: event.title,
                        day: localDay(event.starts_at),
                        start: formatTime(event.starts_at),
                        end: formatTime(event.ends_at),
                        location: event.location,
                        confirmed: event.confirmed,
                      }}
                      label="Salvar"
                      cancel={() => setEditing(null)}
                      save={async (_, body) => {
                        const path = `/api/v1/events/${event.id}`;
                        const saved = await act(() => api(path, "PATCH", body));
                        if (saved) setEditing(null);
                        return saved;
                      }}
                    />
                  </li>
                ) : (
                  <Row key={event.id} event={event} act={act} edit={() => setEditing(event.id)} />
                ),
              )}
            </ul>
          </Section>
        ))}
      </div>
    </>
  );
}

function EventForm({
  initial,
  contexts,
  label,
  save,
  cancel,
}: {
  initial: typeof EMPTY;
  contexts?: Context[];
  label: string;
  save: (slug: string, body: object) => Promise<boolean>;
  cancel?: () => void;
}) {
  const [form, setForm] = useState(initial);
  const [slug, setSlug] = useState("pessoal");
  const set = (changes: Partial<typeof form>) => setForm((now) => ({ ...now, ...changes }));

  async function submit(event: FormEvent) {
    event.preventDefault();
    const body = {
      title: form.title,
      location: form.location,
      confirmed: form.confirmed,
      starts_at: toInstant(form.day, form.start),
      // Um fim antes do início significa que o compromisso atravessa a meia-noite.
      ends_at: toInstant(form.day, form.end, form.end <= form.start ? 1 : 0),
    };
    if (await save(slug, body)) setForm(initial);
  }

  return (
    <form onSubmit={submit} className="grid max-w-3xl items-end gap-4 sm:grid-cols-6">
      <div className="sm:col-span-4">
        <Field
          label="Compromisso"
          required
          maxLength={200}
          value={form.title}
          onChange={(event) => set({ title: event.target.value })}
        />
      </div>
      {contexts && (
        <div className="sm:col-span-2">
          <Select label="Contexto" value={slug} onChange={(event) => setSlug(event.target.value)}>
            {contexts.map((c) => (
              <option key={c.slug} value={c.slug}>
                {c.name}
              </option>
            ))}
          </Select>
        </div>
      )}
      <div className="sm:col-span-2">
        <Field
          label="Dia"
          type="date"
          required
          value={form.day}
          onChange={(event) => set({ day: event.target.value })}
        />
      </div>
      <div className="grid grid-cols-2 gap-4 sm:col-span-2">
        <Field
          label="Início"
          type="time"
          required
          value={form.start}
          onChange={(event) => set({ start: event.target.value })}
        />
        <Field
          label="Fim"
          type="time"
          required
          value={form.end}
          onChange={(event) => set({ end: event.target.value })}
        />
      </div>
      <div className="sm:col-span-2">
        <Field
          label="Local ou link (opcional)"
          maxLength={300}
          value={form.location}
          onChange={(event) => set({ location: event.target.value })}
        />
      </div>
      <label className="flex min-h-11 cursor-pointer items-center gap-3 sm:col-span-2">
        <input
          type="checkbox"
          checked={form.confirmed}
          onChange={(event) => set({ confirmed: event.target.checked })}
          className="size-5 shrink-0 accent-(--accent)"
        />
        Confirmado
      </label>
      <div className="flex gap-3 sm:col-span-4">
        <Button className="min-h-11">{label}</Button>
        {cancel && (
          <Button type="button" variant="outline" className="min-h-11" onClick={cancel}>
            Cancelar
          </Button>
        )}
      </div>
    </form>
  );
}

function Row({ event, act, edit }: { event: CalendarEvent; act: Act; edit: () => void }) {
  const [asking, setAsking] = useState(false);
  return (
    <li className="flex flex-wrap items-center gap-x-4 gap-y-2 py-3">
      <div className="min-w-0 flex-1 basis-60">
        <p className="break-words">
          <span className="font-medium tabular-nums">
            {event.all_day
              ? "Dia inteiro"
              : `${formatTime(event.starts_at)} às ${formatTime(event.ends_at)}`}
          </span>{" "}
          {event.title}
        </p>
        <p className="break-words text-sm text-muted">
          {[
            event.context,
            event.calendar,
            event.location,
            !event.confirmed && "a confirmar",
            !event.busy && "não ocupa o horário",
          ]
            .filter(Boolean)
            .join(", ")}
        </p>
      </div>
      {event.calendar ? (
        event.url && (
          <a
            href={event.url}
            target="_blank"
            rel="noreferrer"
            aria-label={`Abrir ${event.title} no Google`}
            className="text-sm underline"
          >
            Abrir no Google
          </a>
        )
      ) : (
        <div className="flex gap-2">
          <Button variant="outline" aria-label={`Editar ${event.title}`} onClick={edit}>
            Editar
          </Button>
          <Button
            variant="danger"
            aria-label={asking ? "Confirmar exclusão" : `Excluir ${event.title}`}
            onClick={() =>
              asking ? act(() => api(`/api/v1/events/${event.id}`, "DELETE")) : setAsking(true)
            }
            onBlur={() => setAsking(false)}
          >
            {asking ? "Confirmar" : <Trash2 className="size-4" aria-hidden />}
          </Button>
        </div>
      )}
    </li>
  );
}
