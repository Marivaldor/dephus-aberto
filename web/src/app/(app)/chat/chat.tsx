"use client";

import { ArrowUp, Plus, Square, Trash2 } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { type FormEvent, type KeyboardEvent, useEffect, useRef, useState } from "react";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";

import { Button, Loading, Notice } from "@/components/ui";
import { Select } from "@/components/ui/select";
import {
  api,
  type AIOverview,
  type Context,
  type Conversation,
  type Memory,
  type Message,
} from "@/lib/api";
import { cn } from "@/lib/cn";
import { formatDate } from "@/lib/format";

import { ToolCalls } from "./tool-calls";
import { useConversation } from "./use-conversation";

export function Chat() {
  const router = useRouter();
  const params = useSearchParams();
  const slug = params.get("contexto") ?? "pessoal";
  const id = params.get("conversa");
  const [contexts, setContexts] = useState<Context[]>([]);
  const [overview, setOverview] = useState<AIOverview | null>(null);
  const [list, setList] = useState<{ slug: string; items: Conversation[] } | null>(null);
  const [actionError, setActionError] = useState("");
  const { conversation, messages, activeId, tool, error, reload } = useConversation(id);
  const end = useRef<HTMLDivElement>(null);
  const context = contexts.find((c) => c.slug === slug);

  useEffect(() => {
    Promise.all([api<Context[]>("/api/v1/contexts"), api<AIOverview>("/api/v1/ai")]).then(
      ([allContexts, ai]) => {
        setContexts(allContexts);
        setOverview(ai);
      },
      (cause: Error) => setActionError(cause.message),
    );
  }, []);

  useEffect(() => {
    let current = true;
    api<Conversation[]>(`/api/v1/contexts/${slug}/conversations`).then(
      (items) => current && setList({ slug, items }),
      (cause: Error) => current && setActionError(cause.message),
    );
    return () => {
      current = false;
    };
  }, [slug, id]);

  const lastText = messages?.at(-1)?.content;
  useEffect(() => {
    end.current?.scrollIntoView({ block: "end" });
  }, [lastText, id]);

  const open = (conversationId?: string) =>
    router.push(`/chat?contexto=${slug}${conversationId ? `&conversa=${conversationId}` : ""}`);

  async function attempt(action: () => Promise<void>) {
    setActionError("");
    try {
      await action();
      return true;
    } catch (cause) {
      setActionError((cause as Error).message);
      return false;
    }
  }

  const send = (content: string) =>
    attempt(async () => {
      if (id) {
        await api(`/api/v1/conversations/${id}/messages`, "POST", { content });
        await reload();
      } else {
        const created = await api<Conversation>(
          `/api/v1/contexts/${slug}/conversations`,
          "POST",
          { content },
        );
        open(created.id);
      }
    });

  const stop = () => attempt(async () => void (await api(`/api/v1/messages/${activeId}/stop`, "POST")));

  const remove = () =>
    attempt(async () => {
      await api(`/api/v1/conversations/${id}`, "DELETE");
      open();
    });

  const items = list?.slug === slug ? list.items : null;

  return (
    <div className="grid grid-cols-1 gap-6 lg:grid-cols-[1fr_14rem]">
      <section
        aria-label="Conversa"
        className="flex min-h-[calc(100dvh-13rem)] min-w-0 flex-col md:min-h-[calc(100dvh-3.5rem)]"
      >
        <h1 className="text-xl font-semibold tracking-tight">
          {conversation?.title ?? "Nova conversa"}
        </h1>
        <div className="flex-1 space-y-6 py-6" aria-live="polite" aria-busy={!!activeId}>
          <Guidance overview={overview} context={context} />
          {id && !messages && !error && <Loading />}
          {messages?.map((message) => (
            <Bubble
              key={message.id}
              slug={slug}
              message={message}
              overview={overview}
              tool={message.id === activeId ? tool : ""}
              reload={reload}
            />
          ))}
          <div ref={end} />
        </div>
        <div className="sticky bottom-0 space-y-3 bg-page pb-4">
          {(error || actionError) && <Notice>{error || actionError}</Notice>}
          <Composer key={id ?? "nova"} busy={!!activeId} onSend={send} onStop={stop} />
        </div>
      </section>

      <aside className="space-y-4 border-t border-line pt-5 lg:order-last lg:border-t-0 lg:pt-0">
        <Select
          label="Contexto"
          value={slug}
          onChange={(event) => router.push(`/chat?contexto=${event.target.value}`)}
        >
          {contexts.map((c) => (
            <option key={c.slug} value={c.slug}>
              {c.name}
            </option>
          ))}
        </Select>
        <Button variant="outline" className="w-full" onClick={() => open()}>
          <Plus className="size-4" aria-hidden />
          Nova conversa
        </Button>
        <nav aria-label="Conversas deste contexto">
          {items?.length === 0 && (
            <p className="text-sm text-muted">Nenhuma conversa neste contexto.</p>
          )}
          <ul className="space-y-0.5">
            {items?.map((item) => (
              <li key={item.id}>
                <Link
                  href={`/chat?contexto=${slug}&conversa=${item.id}`}
                  aria-current={item.id === id ? "page" : undefined}
                  className={cn(
                    "block truncate rounded-lg px-3 py-2 text-sm text-muted hover:text-ink",
                    item.id === id && "bg-accent-soft text-ink",
                  )}
                >
                  {item.title}
                </Link>
              </li>
            ))}
          </ul>
        </nav>
        <PendingMemories key={slug} slug={slug} busy={!!activeId} />
        {conversation && <DeleteButton key={conversation.id} onConfirm={remove} />}
      </aside>
    </div>
  );
}

function Guidance({ overview, context }: { overview: AIOverview | null; context?: Context }) {
  if (!overview || !context) return null;
  const model = overview.models.find((m) => m.key === overview.settings.primary_model);
  const provider = overview.providers.find((p) => p.slug === model?.provider);
  if (!model || !provider?.configured) {
    return (
      <Notice tone="warn">
        Falta escolher o modelo ou gravar a chave do provedor em{" "}
        <Link href="/ia" className="underline">
          IA e custos
        </Link>
        .
      </Notice>
    );
  }
  if (provider.external && !context.external_ai_allowed) {
    return (
      <Notice tone="warn">
        A IA externa está bloqueada em {context.name}. Nada do que você escrever aqui será enviado a
        um provedor. A regra fica em{" "}
        <Link href="/contextos" className="underline">
          Contextos
        </Link>
        .
      </Notice>
    );
  }
  return null;
}

function Bubble({
  slug,
  message,
  overview,
  tool,
  reload,
}: {
  slug: string;
  message: Message;
  overview: AIOverview | null;
  tool: string;
  reload: () => Promise<void>;
}) {
  if (message.role === "user") {
    return (
      <p className="ml-auto w-fit max-w-[85%] rounded-xl bg-accent-soft px-4 py-2.5 break-words whitespace-pre-wrap">
        {message.content}
      </p>
    );
  }
  const label = overview?.models.find((m) => m.key === message.model)?.label ?? message.model;
  const waiting = message.status === "queued" || message.status === "running";
  return (
    <article aria-label="Resposta do Dephus" className="max-w-[70ch] space-y-3">
      {message.content && (
        <div className="prose-chat break-words">
          <Markdown remarkPlugins={[remarkGfm]} disallowedElements={["img"]}>
            {message.content}
          </Markdown>
        </div>
      )}
      {waiting && (tool || !message.content) && (
        <p className="text-muted">{tool ? `${tool}. Continuando…` : "Preparando a resposta…"}</p>
      )}
      {message.status === "failed" && <Notice>{message.error}</Notice>}
      {(message.status === "stopped" || label) && (
        <p className="text-xs text-muted">
          {[message.status === "stopped" && "Interrompida", label].filter(Boolean).join(", ")}
        </p>
      )}
      {!waiting && message.tools.length > 0 && <ToolCalls calls={message.tools} reload={reload} />}
      {!waiting && message.files.length > 0 && <UsedFiles files={message.files} />}
      {!waiting && message.memories.length > 0 && <UsedMemories slug={slug} memories={message.memories} />}
    </article>
  );
}

function UsedFiles({ files }: { files: Message["files"] }) {
  return (
    <details className="text-xs text-muted">
      <summary className="cursor-pointer">Trechos de arquivos enviados ao modelo: {files.length}</summary>
      <ul className="mt-2 space-y-1.5 border-l border-line pl-3">
        {files.map((file) => (
          <li key={file.number} className="break-words">
            [{file.number}]{" "}
            <Link href={`/arquivos/${file.document}#trecho-${file.position}`} className="underline">
              {file.name}
              {file.page ? `, página ${file.page}` : `, trecho ${file.position}`}
            </Link>
          </li>
        ))}
      </ul>
    </details>
  );
}

function UsedMemories({ slug, memories }: { slug: string; memories: Message["memories"] }) {
  return (
    <details className="text-xs text-muted">
      <summary className="cursor-pointer">Memórias consultadas: {memories.length}</summary>
      <ul className="mt-2 space-y-1.5 border-l border-line pl-3">
        {memories.map((memory) => (
          <li key={memory.id}>
            <span className="text-ink">{memory.text}</span>{" "}
            {memory.origin === "chat" && memory.origin_conversation ? (
              <Link href={`/chat?contexto=${slug}&conversa=${memory.origin_conversation}`} className="underline">
                Conversa de {formatDate(memory.created_at)}
              </Link>
            ) : (
              <>
                {memory.origin === "manual" ? "Escrita por você" : "Importada"} em{" "}
                {formatDate(memory.created_at)}
              </>
            )}
          </li>
        ))}
      </ul>
    </details>
  );
}

/** As sugestões chegam alguns segundos depois da resposta, por isso há novas consultas. */
function PendingMemories({ slug, busy }: { slug: string; busy: boolean }) {
  const [count, setCount] = useState(0);

  useEffect(() => {
    if (busy) return;
    let current = true;
    const check = () =>
      api<Memory[]>(`/api/v1/contexts/${slug}/memories?status=sugerida`).then(
        (items) => current && setCount(items.length),
        () => undefined, // é só um aviso: a tela de memórias mostra o erro, se houver
      );
    const timers = [0, 4000, 15000].map((delay) => setTimeout(check, delay));
    return () => {
      current = false;
      timers.forEach(clearTimeout);
    };
  }, [slug, busy]);

  if (!count) return null;
  return (
    <Link href={`/memorias?contexto=${slug}`} className="block text-sm text-accent underline">
      {count === 1 ? "1 memória para revisar" : `${count} memórias para revisar`}
    </Link>
  );
}

function Composer({
  busy,
  onSend,
  onStop,
}: {
  busy: boolean;
  onSend: (text: string) => Promise<boolean>;
  onStop: () => void;
}) {
  const [text, setText] = useState("");
  const [sending, setSending] = useState(false);

  async function submit(event?: FormEvent) {
    event?.preventDefault();
    if (!text.trim() || busy || sending) return;
    setSending(true);
    if (await onSend(text)) setText("");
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
      className="flex items-end gap-2 rounded-xl border border-line bg-panel p-2 focus-within:border-accent"
    >
      <textarea
        aria-label="Mensagem"
        placeholder="Escreva sua mensagem"
        value={text}
        onChange={(event) => setText(event.target.value)}
        onKeyDown={onKeyDown}
        rows={1}
        maxLength={20000}
        className="field-sizing-content max-h-48 min-h-10 flex-1 resize-none bg-transparent px-2 py-2 text-base outline-none"
      />
      {busy ? (
        <Button type="button" variant="outline" onClick={onStop}>
          <Square className="size-4" aria-hidden />
          Parar
        </Button>
      ) : (
        <Button disabled={sending || !text.trim()} aria-label="Enviar" className="px-3">
          <ArrowUp className="size-4" aria-hidden />
        </Button>
      )}
    </form>
  );
}

function DeleteButton({ onConfirm }: { onConfirm: () => void }) {
  const [asking, setAsking] = useState(false);
  return (
    <Button
      variant="danger"
      className="w-full"
      onClick={() => (asking ? onConfirm() : setAsking(true))}
      onBlur={() => setAsking(false)}
    >
      <Trash2 className="size-4" aria-hidden />
      {asking ? "Confirmar exclusão" : "Excluir conversa"}
    </Button>
  );
}
