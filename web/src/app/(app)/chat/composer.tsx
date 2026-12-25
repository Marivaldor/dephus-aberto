"use client";

import { ArrowUp, Check, Mic, Paperclip, Square, X } from "lucide-react";
import {
  type ChangeEvent,
  type FormEvent,
  type KeyboardEvent,
  useCallback,
  useEffect,
  useRef,
  useState,
} from "react";

import { Button, Notice } from "@/components/ui";
import { api } from "@/lib/api";
import { MAX_SECONDS, useDictation } from "@/lib/use-dictation";

export type Question = { content: string; attachments: string[]; client_id: string };

/** O que o dono está fazendo aqui, para o avatar acompanhar. */
export type Activity = "parado" | "atento" | "ouvindo";

type Stored = { id: string; name: string; status: string; error: string };
type Attached = { key: string; name: string; id: string; state: string; error: string };

const MAX_FILES = 5;
const clock = (seconds: number) =>
  `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
const pause = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

/** Mensagem e anexos. O arquivo é guardado em Arquivos e só pode ser enviado depois de lido. */
export function Composer({
  slug,
  busy,
  voice,
  placeholder = "Escreva sua mensagem",
  suggestion = "",
  onListen,
  onSend,
  onStop,
  onActivity,
}: {
  slug: string;
  busy: boolean;
  voice: boolean;
  placeholder?: string;
  /** Começo de mensagem escolhido pelo dono. Entra no campo e nunca é enviado sozinho. */
  suggestion?: string;
  onListen: () => void;
  onSend: (question: Question) => Promise<boolean>;
  onStop: () => void;
  onActivity?: (now: Activity) => void;
}) {
  const [text, setText] = useState(suggestion);
  const [files, setFiles] = useState<Attached[]>([]);
  const [sending, setSending] = useState(false);
  // O mesmo código enquanto a pergunta é a mesma: repetir um envio sem resposta não a duplica.
  const attempt = useRef({ question: "", code: "" });
  const present = useRef(true);
  const picker = useRef<HTMLInputElement>(null);
  const field = useRef<HTMLTextAreaElement>(null);
  const [dictated, setDictated] = useState(false);
  // O ditado entra no fim do que já foi escrito e nunca é enviado sozinho.
  const receive = useCallback((heard: string) => {
    setText((now) => (now.trim() ? `${now.trimEnd()} ${heard}` : heard));
    setDictated(true);
    field.current?.focus();
  }, []);
  const mic = useDictation(slug, receive);
  const listening = mic.state !== "parado";
  const activity = mic.state === "ouvindo" ? "ouvindo" : text ? "atento" : "parado";
  useEffect(() => onActivity?.(activity), [activity, onActivity]);
  useEffect(() => {
    if (suggestion) field.current?.focus();
  }, [suggestion]);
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
    if (!text.trim() || busy || sending || waiting || listening) return;
    const attachments = [...new Set(ready.map((file) => file.id))];
    const question = JSON.stringify([text, attachments]);
    if (attempt.current.question !== question) {
      attempt.current = { question, code: crypto.randomUUID() };
    }
    setSending(true);
    if (await onSend({ content: text, attachments, client_id: attempt.current.code })) {
      attempt.current = { question: "", code: "" };
      setText("");
      setDictated(false);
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
      className="rounded-[1.75rem] border-2 border-line bg-panel p-1.5 focus-within:border-accent"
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
      {listening && (
        <div className="flex flex-wrap items-center gap-2 px-2 pt-1 pb-2">
          <p role="status" className="flex min-w-0 flex-1 items-center gap-2 text-sm">
            {mic.state === "pedindo" && "Aguardando a permissão do microfone…"}
            {mic.state === "transcrevendo" && "Transcrevendo no seu servidor…"}
            {mic.state === "ouvindo" && (
              <>
                <span aria-hidden className="h-2 w-16 overflow-hidden rounded-full bg-line">
                  <span
                    className="block h-full bg-danger transition-[width]"
                    style={{ width: `${Math.round(mic.level * 100)}%` }}
                  />
                </span>
                Ouvindo
              </>
            )}
          </p>
          {mic.state === "ouvindo" && (
            <span className="text-sm text-muted tabular-nums">
              {clock(mic.seconds)} de {clock(MAX_SECONDS)}
            </span>
          )}
          <Button type="button" variant="outline" onClick={mic.cancel}>
            <X className="size-4" aria-hidden />
            Descartar
          </Button>
          {mic.state === "ouvindo" && (
            <Button type="button" onClick={mic.finish}>
              <Check className="size-4" aria-hidden />
              Concluir
            </Button>
          )}
        </div>
      )}
      {mic.error && !listening && (
        <div className="px-1 pb-2">
          <Notice tone="warn">{mic.error}</Notice>
        </div>
      )}
      {dictated && text && !listening && (
        <p className="px-2 pt-1 pb-2 text-sm text-muted">
          Texto ditado. Confira nomes, datas e valores antes de enviar.
        </p>
      )}
      <div className="flex items-end gap-1">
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
          className="size-11 border-transparent px-0"
          aria-label="Anexar arquivo"
          title="PDF, DOCX, MD, TXT ou CSV, até 10 MB. Fica guardado em Arquivos."
          disabled={files.length >= MAX_FILES}
          onClick={() => picker.current?.click()}
        >
          <Paperclip className="size-5" aria-hidden />
        </Button>
        {voice && (
          <Button
            type="button"
            variant="outline"
            className="size-11 border-transparent px-0"
            aria-label="Ditar"
            title="A transcrição é feita no seu servidor, e você revisa antes de enviar."
            disabled={listening}
            onClick={() => {
              onListen();
              void mic.start();
            }}
          >
            <Mic className="size-5" aria-hidden />
          </Button>
        )}
        <textarea
          ref={field}
          aria-label="Mensagem"
          placeholder={placeholder}
          value={text}
          onChange={(event) => setText(event.target.value)}
          onKeyDown={onKeyDown}
          rows={1}
          maxLength={20000}
          className="field-sizing-content max-h-48 min-h-11 min-w-0 flex-1 resize-none bg-transparent px-2 py-2.5 text-base outline-none placeholder:text-muted"
        />
        {busy ? (
          <Button type="button" variant="outline" onClick={onStop}>
            <Square className="size-4" aria-hidden />
            Parar
          </Button>
        ) : (
          <Button
            disabled={sending || waiting || listening || !text.trim()}
            aria-label="Enviar"
            className="size-11 px-0"
          >
            <ArrowUp className="size-5" aria-hidden />
          </Button>
        )}
      </div>
    </form>
  );
}
