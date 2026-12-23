"use client";

import { Upload } from "lucide-react";
import { type ChangeEvent, useEffect, useRef, useState } from "react";

import { Button, Notice } from "@/components/ui";
import { api, type MemoryKind } from "@/lib/api";

import { KINDS } from "./memory-form";

type Entry = {
  key: string;
  kind: MemoryKind;
  text: string;
  state: "nova" | "alterada" | "igual" | "excluida";
  current_text: string | null;
};

/** Lê o arquivo, mostra a comparação e só grava o que o dono marcar. */
export function ImportPanel({ url, onDone }: { url: string; onDone: () => Promise<void> }) {
  const input = useRef<HTMLInputElement>(null);
  const [content, setContent] = useState("");
  const [entries, setEntries] = useState<Entry[] | null>(null);
  const [error, setError] = useState("");

  async function read(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    setError("");
    try {
      const text = await file.text();
      const compared = await api<Entry[]>(url, "POST", { content: text });
      setContent(text);
      setEntries(compared);
    } catch (cause) {
      setError((cause as Error).message);
    }
  }

  return (
    <>
      <input
        ref={input}
        type="file"
        accept=".md,.markdown,.txt,text/markdown,text/plain"
        aria-label="Arquivo de memórias"
        onChange={read}
        className="sr-only"
        tabIndex={-1}
      />
      <Button variant="outline" onClick={() => input.current?.click()}>
        <Upload className="size-4" aria-hidden />
        Importar
      </Button>
      {error && <Notice>{error}</Notice>}
      {entries && (
        <CompareDialog
          entries={entries}
          onCancel={() => setEntries(null)}
          onConfirm={async (selected) => {
            await api(url, "POST", { content, selected });
            setEntries(null);
            await onDone();
          }}
        />
      )}
    </>
  );
}

function CompareDialog({
  entries,
  onCancel,
  onConfirm,
}: {
  entries: Entry[];
  onCancel: () => void;
  onConfirm: (selected: string[]) => Promise<void>;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const changes = entries.filter((entry) => entry.state !== "igual");
  const [selected, setSelected] = useState(
    () => new Set(changes.filter((e) => e.state !== "excluida").map((e) => e.key)),
  );
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => ref.current?.showModal(), []);

  function toggle(key: string) {
    setSelected((now) => {
      const next = new Set(now);
      if (!next.delete(key)) next.add(key);
      return next;
    });
  }

  async function confirm() {
    setBusy(true);
    try {
      await onConfirm([...selected]);
    } catch (cause) {
      setError((cause as Error).message);
      setBusy(false);
    }
  }

  const same = entries.length - changes.length;
  return (
    <dialog
      ref={ref}
      onCancel={(event) => {
        event.preventDefault();
        onCancel();
      }}
      aria-labelledby="import-title"
      className="m-auto max-h-[85dvh] w-[min(40rem,calc(100vw-2rem))] overflow-y-auto rounded-xl border border-line bg-panel p-6 text-ink"
    >
      <h2 id="import-title" className="text-lg font-semibold">
        Comparar antes de importar
      </h2>
      <p className="mt-1 text-sm text-muted">
        {changes.length === 0
          ? "O arquivo não traz nada de novo."
          : "Só entra o que estiver marcado. Memórias que faltam no arquivo não são apagadas."}
        {same > 0 && ` Já existentes: ${same}.`}
      </p>
      <ul className="my-4 divide-y divide-line border-y border-line">
        {changes.map((entry) => (
          <li key={entry.key}>
            <label className="flex cursor-pointer items-start gap-3 py-3 text-sm">
              <input
                type="checkbox"
                checked={selected.has(entry.key)}
                onChange={() => toggle(entry.key)}
                className="mt-0.5 size-5 shrink-0 accent-(--accent)"
              />
              <span className="min-w-0 break-words">
                {entry.text}
                <span className="mt-1 block text-muted">
                  {KINDS[entry.kind]}.{" "}
                  {entry.state === "alterada" && `Substitui: ${entry.current_text}`}
                  {entry.state === "excluida" && "Você já excluiu ou recusou esta memória."}
                  {entry.state === "nova" && "Nova."}
                </span>
              </span>
            </label>
          </li>
        ))}
      </ul>
      {error && <Notice>{error}</Notice>}
      <div className="flex justify-end gap-2">
        <Button variant="outline" onClick={onCancel}>
          Cancelar
        </Button>
        <Button disabled={busy || selected.size === 0} onClick={confirm}>
          Importar {selected.size}
        </Button>
      </div>
    </dialog>
  );
}
