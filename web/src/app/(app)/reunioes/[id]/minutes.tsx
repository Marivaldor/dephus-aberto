"use client";

import { type FormEvent, useState } from "react";

import { Button, Field } from "@/components/ui";
import { Area } from "@/components/ui/area";
import { Section } from "@/components/ui/section";
import { Select } from "@/components/ui/select";
import type { MeetingDetail, MeetingItem, MeetingKind } from "@/lib/api";
import { formatDay } from "@/lib/format";

import type { Send } from "./preparation";

const KINDS: [MeetingKind, string, string][] = [
  ["decisao", "Decisões", "Decisão"],
  ["pendencia", "Pendências", "Pendência"],
  ["proposta", "Propostas discutidas, sem decisão", "Proposta discutida"],
  ["duvida", "Dúvidas em aberto", "Dúvida em aberto"],
];

const EMPTY = { kind: "pendencia" as MeetingKind, text: "", responsible: "", due_date: "" };

export function Minutes({
  data,
  editable,
  send,
}: {
  data: MeetingDetail;
  editable: boolean;
  send: Send;
}) {
  const [adding, setAdding] = useState(false);
  const written = data.items.length > 0;

  return (
    <Section
      title="Ata"
      note={
        editable && written
          ? "Confira cada item com o trecho citado. A IA pode errar o tipo e deixar algo de fora."
          : undefined
      }
    >
      <div className="space-y-6">
        {data.topics.length > 0 && (
          <p className="break-words">
            <span className="font-medium">Assuntos:</span> {data.topics.join("; ")}.
          </p>
        )}
        {KINDS.map(([kind, title]) => {
          const items = data.items.filter((item) => item.kind === kind);
          if (!items.length) return null;
          return (
            <section key={kind} aria-label={title}>
              <h3 className="font-medium">{title}</h3>
              <ul className="mt-2 divide-y divide-line border-y border-line">
                {items.map((item) => (
                  <Row key={item.id} item={item} editable={editable} send={send} />
                ))}
              </ul>
            </section>
          );
        })}
        {editable && adding && (
          <ItemForm
            initial={EMPTY}
            label="Incluir na ata"
            cancel={() => setAdding(false)}
            save={async (body) => {
              const saved = await send("/items", body);
              if (saved) setAdding(false);
              return saved;
            }}
          />
        )}
        {editable && (
          <div className="flex flex-wrap gap-2">
            {written && (
              <Button onClick={() => send("/approve", { version: data.version })}>
                Aprovar ata
              </Button>
            )}
            {!adding && (
              <Button variant="outline" onClick={() => setAdding(true)}>
                Escrever um item
              </Button>
            )}
          </div>
        )}
      </div>
    </Section>
  );
}

function Row({ item, editable, send }: { item: MeetingItem; editable: boolean; send: Send }) {
  const [editing, setEditing] = useState(false);
  const [asking, setAsking] = useState(false);
  const path = `/items/${item.id}`;

  if (editing && editable) {
    return (
      <li className="py-4">
        <ItemForm
          initial={{ ...item, due_date: item.due_date ?? "" }}
          label="Salvar item"
          cancel={() => setEditing(false)}
          save={async (body) => {
            const saved = await send(path, body, "PATCH");
            if (saved) setEditing(false);
            return saved;
          }}
        />
      </li>
    );
  }
  const due = item.due_date
    ? `prazo ${formatDay(item.due_date)}`
    : item.due_words
      ? "prazo a definir"
      : "sem prazo";
  return (
    <li aria-label={item.text} className="flex flex-wrap items-start gap-x-4 gap-y-2 py-3">
      <div className="min-w-0 flex-1 basis-64 space-y-1 break-words">
        <p>{item.text}</p>
        {item.kind === "pendencia" && (
          <p className="text-sm text-muted">
            {item.responsible || "sem responsável"}, {due}
            {item.due_words && ` (dito: “${item.due_words}”)`}
          </p>
        )}
        {item.quote && (
          <blockquote className="border-l-2 border-line pl-3 text-sm whitespace-pre-line text-muted">
            Fala {item.line}
            {item.edited && ", ajustado por você"}
            {"\n"}
            {item.quote}
          </blockquote>
        )}
        {!item.quote && <p className="text-sm text-muted">Escrito por você</p>}
      </div>
      {editable && (
        <div className="flex gap-2">
          <Button
            variant="outline"
            aria-label={`Editar: ${item.text}`}
            onClick={() => setEditing(true)}
          >
            Editar
          </Button>
          <Button
            variant="danger"
            aria-label={asking ? "Confirmar retirada" : `Tirar da ata: ${item.text}`}
            onBlur={() => setAsking(false)}
            onClick={() => (asking ? send(path, undefined, "DELETE") : setAsking(true))}
          >
            {asking ? "Confirmar" : "Tirar"}
          </Button>
        </div>
      )}
    </li>
  );
}

function ItemForm({
  initial,
  label,
  save,
  cancel,
}: {
  initial: typeof EMPTY;
  label: string;
  save: (body: object) => Promise<boolean>;
  cancel: () => void;
}) {
  const [form, setForm] = useState({
    kind: initial.kind,
    text: initial.text,
    responsible: initial.responsible,
    due_date: initial.due_date,
  });
  const set = (changes: Partial<typeof form>) => setForm((now) => ({ ...now, ...changes }));

  function submit(event: FormEvent) {
    event.preventDefault();
    void save({ ...form, due_date: form.due_date || null });
  }

  return (
    <form onSubmit={submit} aria-label="Item da ata" className="max-w-2xl space-y-4">
      <Select
        label="Tipo"
        value={form.kind}
        onChange={(event) => set({ kind: event.target.value as MeetingKind })}
      >
        {KINDS.map(([kind, , name]) => (
          <option key={kind} value={kind}>
            {name}
          </option>
        ))}
      </Select>
      <Area
        label="Texto"
        required
        maxLength={500}
        value={form.text}
        onChange={(event) => set({ text: event.target.value })}
      />
      {form.kind === "pendencia" && (
        <div className="grid gap-3 sm:grid-cols-2">
          <Field
            label="Responsável (opcional)"
            maxLength={120}
            value={form.responsible}
            onChange={(event) => set({ responsible: event.target.value })}
          />
          <Field
            label="Prazo (opcional)"
            type="date"
            value={form.due_date}
            onChange={(event) => set({ due_date: event.target.value })}
          />
        </div>
      )}
      <div className="flex gap-2">
        <Button>{label}</Button>
        <Button type="button" variant="outline" onClick={cancel}>
          Cancelar
        </Button>
      </div>
    </form>
  );
}
