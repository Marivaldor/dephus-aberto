"use client";

import { ArrowUp, Paperclip, Square, X } from "lucide-react";
import {
  type ChangeEvent,
  type FormEvent,
  type KeyboardEvent,
  useEffect,
  useRef,
  useState,
} from "react";

import { Button } from "@/components/ui";
import { api } from "@/lib/api";

export type Question = { content: string; attachments: string[]; client_id: string };

type Stored = { id: string; name: string; status: string; error: string };
type Attached = { key: string; name: string; id: string; state: string; error: string };

const MAX_FILES = 5;
const pause = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

/** Mensagem e anexos. O arquivo é guardado em Arquivos e só pode ser enviado depois de lido. */
export function Composer({
  slug,
  busy,
  onSend,
  onStop,
}: {
  slug: string;
  busy: boolean;
  onSend: (question: Question) => Promise<boolean>;
  onStop: () => void;
}) {
  const [text, setText] = useState("");
  const [files, setFiles] = useState<Attached[]>([]);
  const [sending, setSending] = useState(false);
  // O mesmo código enquanto a pergunta é a mesma: repetir um envio sem resposta não a duplica.
  const attempt = useRef({ question: "", code: "" });
  const present = useRef(true);
  const picker = useRef<HTMLInputElement>(null);
  const waiting = files.some((file) => file.state === "enviando" || file.state === "lendo");
  const ready = files.filter((file) => file.state === "pronto");

  useEffect(() => {
    present.current = true;
    return () => {
      present.current = false;
    };
  }, []);

  const change = (key: string, now: Partial<Attached>) =>
    setFiles((all) => all.map((file) => (file.key === key ? { ...file, ...now } : file)));

  async function attach(file: File) {
    const key = crypto.randomUUID();
    setFiles((all) => [...all, { key, name: file.name, id: "", state: "enviando", error: "" }]);
    try {
      const form = new FormData();
      form.append("file", file);
      form.append("reuse", "true");
      let stored = await api<Stored>(`/api/v1/contexts/${slug}/documents`, "POST", form);
      change(key, { id: stored.id, name: stored.name, state: "lendo" });
      while (present.current && stored.status !== "pronto") {
        if (stored.status === "falhou") throw new Error(stored.error);
        await pause(1500);
        stored = await api<Stored>(`/api/v1/documents/${stored.id}`);
      }
      change(key, { state: "pronto" });
    } catch (cause) {
      change(key, { state: "falhou", error: (cause as Error).message });
    }
  }

  function choose(event: ChangeEvent<HTMLInputElement>) {
    const chosen = [...(event.target.files ?? [])].slice(0, MAX_FILES - files.length);
    event.target.value = "";
    chosen.forEach((file) => void attach(file));
  }

  async function submit(event?: FormEvent) {
    event?.preventDefault();
    if (!text.trim() || busy || sending || waiting) return;
    const attachments = [...new Set(ready.map((file) => file.id))];
    const question = JSON.stringify([text, attachments]);
    if (attempt.current.question !== question) {
      attempt.current = { question, code: crypto.randomUUID() };
    }
    setSending(true);
    if (await onSend({ content: text, attachments, client_id: attempt.current.code })) {
      attempt.current = { question: "", code: "" };
      setText("");
      setFiles([]);
    }
    setSending(false);
  }

  function onKeyDown(event: KeyboardEvent) {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      void submit();
    }
  }

  return (
    <form
      onSubmit={submit}
      className="rounded-xl border border-line bg-panel p-2 focus-within:border-accent"
    >
      {files.length > 0 && (
        <ul aria-label="Arquivos anexados" className="space-y-1 px-2 pt-1 pb-2 text-sm">
          {files.map((file) => (
            <li key={file.key} className="flex items-start gap-2">
              <span className="min-w-0 flex-1 wrap-anywhere">
                {file.name}
                <span className="text-muted">
                  {file.state === "enviando" && ", enviando"}
                  {file.state === "lendo" && ", lendo o conteúdo"}
                </span>
                {file.error && <span className="block text-danger">{file.error}</span>}
              </span>
              <button
                type="button"
                aria-label={`Retirar ${file.name}`}
                className="rounded p-1 text-muted hover:text-ink"
                onClick={() => setFiles((all) => all.filter((other) => other.key !== file.key))}
              >
                <X className="size-4" aria-hidden />
              </button>
            </li>
          ))}
        </ul>
      )}
      <div className="flex items-end gap-2">
        <input
          ref={picker}
          type="file"
          multiple
          hidden
          aria-label="Anexar arquivos"
          accept=".pdf,.docx,.md,.txt,.csv"
          onChange={choose}
        />
        <Button
          type="button"
          variant="outline"
          className="px-3"
          aria-label="Anexar arquivo"
          title="PDF, DOCX, MD, TXT ou CSV, até 10 MB. Fica guardado em Arquivos."
          disabled={files.length >= MAX_FILES}
          onClick={() => picker.current?.click()}
        >
          <Paperclip className="size-4" aria-hidden />
        </Button>
        <textarea
          aria-label="Mensagem"
          placeholder="Escreva sua mensagem"
          value={text}
          onChange={(event) => setText(event.target.value)}
          onKeyDown={onKeyDown}
          rows={1}
          maxLength={20000}
          className="field-sizing-content max-h-48 min-h-10 min-w-0 flex-1 resize-none bg-transparent px-2 py-2 text-base outline-none"
        />
        {busy ? (
          <Button type="button" variant="outline" onClick={onStop}>
            <Square className="size-4" aria-hidden />
            Parar
          </Button>
        ) : (
          <Button
            disabled={sending || waiting || !text.trim()}
            aria-label="Enviar"
            className="px-3"
          >
            <ArrowUp className="size-4" aria-hidden />
          </Button>
        )}
      </div>
    </form>
  );
}
