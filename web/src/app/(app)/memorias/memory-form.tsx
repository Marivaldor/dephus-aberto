"use client";

import { type FormEvent, useState } from "react";

import { Button, Field } from "@/components/ui";
import { Select } from "@/components/ui/select";
import type { Memory, MemoryKind } from "@/lib/api";

export const KINDS: Record<MemoryKind, string> = {
  preferencia: "Preferência",
  fato: "Fato",
  decisao: "Decisão",
  objetivo: "Objetivo",
  pessoa: "Pessoa",
  procedimento: "Procedimento",
};

export type MemoryInput = Pick<Memory, "kind" | "text" | "importance" | "valid_until">;

export function MemoryForm({
  label,
  memory,
  onSave,
  onCancel,
}: {
  label: string;
  memory?: Memory;
  onSave: (data: MemoryInput) => Promise<void>;
  onCancel: () => void;
}) {
  const [data, setData] = useState<MemoryInput>({
    kind: memory?.kind ?? "preferencia",
    text: memory?.text ?? "",
    importance: memory?.importance ?? 3,
    valid_until: memory?.valid_until ?? null,
  });
  const [busy, setBusy] = useState(false);
  const set = (changes: Partial<MemoryInput>) => setData((now) => ({ ...now, ...changes }));

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    await onSave(data);
    setBusy(false);
  }

  return (
    <form onSubmit={submit} aria-label={label} className="space-y-4">
      <label className="block text-sm">
        <span className="mb-1.5 block font-medium">Texto da memória</span>
        <textarea
          required
          autoFocus
          minLength={3}
          maxLength={1000}
          rows={2}
          value={data.text}
          onChange={(event) => set({ text: event.target.value })}
          className="field-sizing-content w-full rounded-lg border border-line bg-panel px-3 py-2 text-base"
        />
      </label>
      <div className="grid gap-4 sm:grid-cols-3">
        <Select
          label="Tipo"
          value={data.kind}
          onChange={(event) => set({ kind: event.target.value as MemoryKind })}
        >
          {Object.entries(KINDS).map(([value, name]) => (
            <option key={value} value={value}>
              {name}
            </option>
          ))}
        </Select>
        <Select
          label="Importância"
          value={data.importance}
          onChange={(event) => set({ importance: Number(event.target.value) })}
        >
          {[1, 2, 3, 4, 5].map((value) => (
            <option key={value}>{value}</option>
          ))}
        </Select>
        <Field
          label="Vale até (opcional)"
          type="date"
          value={data.valid_until ?? ""}
          onChange={(event) => set({ valid_until: event.target.value || null })}
        />
      </div>
      <div className="flex gap-2">
        <Button disabled={busy}>Salvar memória</Button>
        <Button type="button" variant="outline" onClick={onCancel}>
          Cancelar
        </Button>
      </div>
    </form>
  );
}
