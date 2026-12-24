"use client";

import Link from "next/link";
import { useState } from "react";

import { Button } from "@/components/ui";
import { Section } from "@/components/ui/section";
import { Select } from "@/components/ui/select";
import type { MeetingDetail, MeetingItem } from "@/lib/api";

import type { Send } from "./preparation";

export function Outputs({ data, send }: { data: MeetingDetail; send: Send }) {
  const [destination, setDestination] = useState(data.destinations[0]?.id ?? "");
  const [asked, setAsked] = useState(false);

  return (
    <Section title="O que fazer com a ata" note="Cada item abaixo só acontece se você pedir.">
      <div className="space-y-6">
        <Choice
          title="Criar tarefas"
          items={data.items.filter((item) => item.kind === "pendencia")}
          done={(item) => item.task !== null}
          note="Tarefa criada"
          button={(count) => (count === 1 ? "Criar 1 tarefa" : `Criar ${count} tarefas`)}
          save={(items) => send("/tasks", { items })}
        />
        <Choice
          title="Guardar decisões nas memórias"
          items={data.items.filter((item) => item.kind === "decisao")}
          done={(item) => item.memory !== null}
          note="Guardada"
          button={(count) => (count === 1 ? "Guardar 1 decisão" : `Guardar ${count} decisões`)}
          save={(items) => send("/decisions", { items })}
        />
        <div className="flex flex-wrap items-center gap-3">
          {data.document ? (
            <p>
              A ata está em{" "}
              <Link href={`/arquivos/${data.document}`} className="underline">
                Arquivos
              </Link>{" "}
              e pode ser usada no chat.
            </p>
          ) : (
            <Button variant="outline" onClick={() => send("/file")}>
              Guardar em Arquivos
            </Button>
          )}
        </div>
        {data.destinations.length > 0 && (
          <div className="flex max-w-2xl flex-wrap items-end gap-3">
            <div className="min-w-48 flex-1">
              <Select
                label="Página no Notion, dentro de"
                value={destination}
                onChange={(event) => setDestination(event.target.value)}
              >
                {data.destinations.map((place) => (
                  <option key={place.id} value={place.id}>
                    {place.name}
                  </option>
                ))}
              </Select>
            </div>
            <Button
              variant="outline"
              className="min-h-11"
              onClick={async () => setAsked(await send("/notion", { destination }))}
            >
              Preparar envio
            </Button>
            {asked && (
              <p role="status" className="basis-full text-sm">
                O envio espera a sua decisão em{" "}
                <Link href="/aprovacoes" className="underline">
                  Aprovações
                </Link>
                .
              </p>
            )}
          </div>
        )}
      </div>
    </Section>
  );
}

function Choice({
  title,
  items,
  done,
  note,
  button,
  save,
}: {
  title: string;
  items: MeetingItem[];
  done: (item: MeetingItem) => boolean;
  note: string;
  button: (count: number) => string;
  save: (items: string[]) => Promise<boolean>;
}) {
  const [left, setLeft] = useState<string[]>([]); // desmarcados pelo dono
  if (!items.length) return null;
  const chosen = items.filter((item) => !done(item) && !left.includes(item.id));

  return (
    <fieldset>
      <legend className="font-medium">{title}</legend>
      <ul className="mt-2 divide-y divide-line border-y border-line">
        {items.map((item) => (
          <li key={item.id}>
            <label className="flex min-h-11 cursor-pointer items-center gap-3 py-2">
              <input
                type="checkbox"
                disabled={done(item)}
                checked={done(item) || !left.includes(item.id)}
                onChange={(event) =>
                  setLeft((now) =>
                    event.target.checked ? now.filter((id) => id !== item.id) : [...now, item.id],
                  )
                }
                className="size-5 shrink-0 accent-(--accent)"
              />
              <span className="min-w-0 break-words">
                {item.text}
                {done(item) && <span className="text-sm text-muted"> ({note})</span>}
              </span>
            </label>
          </li>
        ))}
      </ul>
      {chosen.length > 0 && (
        <Button className="mt-3" onClick={() => save(chosen.map((item) => item.id))}>
          {button(chosen.length)}
        </Button>
      )}
    </fieldset>
  );
}
