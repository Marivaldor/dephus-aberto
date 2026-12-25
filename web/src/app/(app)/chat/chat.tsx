"use client";

import { MessagesSquare, Paperclip, Plus, Square, Trash2, Volume2 } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";

import type { Mood } from "@/components/avatar";
import { Stage } from "@/components/stage";
import { Button, Loading, Notice } from "@/components/ui";
import { Select } from "@/components/ui/select";
import {
  api,
  type AIOverview,
  type Context,
  type Conversation,
  type Memory,
  type Message,
  type Voice,
} from "@/lib/api";
import { cn } from "@/lib/cn";
import { formatDate } from "@/lib/format";
import { useSpeech } from "@/lib/speech";
import { useCurrentStatus } from "@/lib/status";

import { type Activity, Composer, type Question } from "./composer";
import { ToolCalls } from "./tool-calls";
import { useConversation } from "./use-conversation";

/** Começos de conversa. Só preenchem o campo: quem envia é o dono. */
const STARTERS = ["O que vence esta semana?", "Crie uma tarefa para ", "Me ajude a planejar "];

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
  const [voice, setVoice] = useState<Voice | null>(null);
  const blocked = !context || (context.requires_authorization && !context.authorization_reference);
  const status = useCurrentStatus();
  const [activity, setActivity] = useState<Activity>("parado");
  const [starter, setStarter] = useState("");
  const [showList, setShowList] = useState(false); // só no celular
  const speech = useSpeech(!!voice?.online_voices && !blocked);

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
    // Sem esta leitura o chat segue por texto, sem microfone.
    api<Voice>("/api/v1/voice").then(setVoice, () => undefined);
  }, []);

  // Lê só a resposta que terminou com esta tela aberta, nunca o histórico.
  const followed = useRef("");
  const last = messages?.at(-1);
  const { speak } = speech;
  useEffect(() => {
    if (activeId) {
      followed.current = activeId;
    } else if (followed.current && last?.id === followed.current) {
      followed.current = "";
      if (voice?.read_aloud && last.status === "done") speak(last.id, last.content);
    }
  }, [activeId, last, voice, speak]);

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
  const lastTools = messages?.at(-1)?.tools.length; // propostas e opções chegam depois do texto
  useEffect(() => {
    if (lastText === undefined) return; // conversa nova: o avatar fica à vista
    end.current?.scrollIntoView({ block: "end" });
  }, [lastText, lastTools, id]);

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

  const send = (question: Question) =>
    attempt(async () => {
      if (id) {
        await api(`/api/v1/conversations/${id}/messages`, "POST", question);
        await reload();
      } else {
        const path = `/api/v1/contexts/${slug}/conversations`;
        const created = await api<Conversation>(path, "POST", question);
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
  const waiting = messages?.some((m) => m.tools.some((t) => t.action?.status === "pendente"));
  const mood: Mood = activeId
    ? "pensando"
    : speech.speaking
      ? "falando"
      : activity !== "parado"
        ? activity
        : status?.stopped_at
          ? "dormindo"
          : waiting
            ? "pedindo"
            : "pronto";
  const doing = {
    pensando: tool || "Pensando na resposta",
    falando: "Lendo em voz alta",
    ouvindo: "Ouvindo você",
    atento: "Acompanhando o que você escreve",
    pedindo: "Espera a sua aprovação",
    dormindo: "Parada geral ativa. O chat continua",
    pronto: "Pronto para ajudar",
  }[mood];

  return (
    <div data-wide className="grid grid-cols-1 gap-x-8 lg:grid-cols-[1fr_15rem]">
      <section
        aria-label="Conversa"
        className="flex min-h-[calc(100dvh-8rem)] min-w-0 flex-col max-lg:order-last md:min-h-[calc(100dvh-3.5rem)]"
      >
        <Stage
          mood={mood}
          size={id ? "small" : "large"}
          className={cn("lg:mr-0 lg:w-auto", id && "sticky top-0 z-10 lg:rounded-b-none")}
        >
          <h1
            className={cn(
              "font-display font-semibold tracking-tight",
              id ? "truncate text-xl" : "text-4xl sm:text-5xl",
            )}
          >
            {conversation?.title ?? "Nova conversa"}
          </h1>
          <p className={cn("truncate", id ? "text-sm" : "mt-2 text-lg")}>{doing}</p>
          <button
            type="button"
            aria-expanded={showList}
            aria-controls="conversas"
            onClick={() => {
              setShowList(!showList);
              window.scrollTo({ top: 0 });
            }}
            className="flex min-h-9 cursor-pointer items-center gap-2 font-display font-medium lg:hidden"
          >
            <MessagesSquare className="size-4" aria-hidden />
            {showList ? "Esconder conversas" : "Ver conversas"}
          </button>
        </Stage>
        <div className="flex-1 space-y-6 py-6" aria-live="polite" aria-busy={!!activeId}>
          <Guidance overview={overview} context={context} />
          {!id && (
            <ul aria-label="Sugestões" className="flex flex-wrap gap-2">
              {STARTERS.map((text) => (
                <li key={text}>
                  <Button variant="outline" onClick={() => setStarter(text)}>
                    {text.trim()}
                    {text.endsWith(" ") && "…"}
                  </Button>
                </li>
              ))}
            </ul>
          )}
          {id && !messages && !error && <Loading />}
          {messages?.map((message) => (
            <Bubble
              key={message.id}
              slug={slug}
              message={message}
              overview={overview}
              tool={message.id === activeId ? tool : ""}
              reload={reload}
              speech={speech}
            />
          ))}
          <div ref={end} className="scroll-mb-32" />
        </div>
        <div className="sticky bottom-0 space-y-3 bg-page pb-4">
          {(error || actionError) && <Notice>{error || actionError}</Notice>}
          {speech.speaking && (
            <Button variant="outline" onClick={speech.stop}>
              <Square className="size-4" aria-hidden />
              Parar leitura
            </Button>
          )}
          <Composer
            key={`${slug} ${id ?? `nova ${starter}`}`}
            slug={slug}
            busy={!!activeId}
            voice={!!voice?.enabled}
            suggestion={id ? "" : starter}
            onActivity={setActivity}
            onListen={speech.stop}
            onSend={send}
            onStop={stop}
          />
        </div>
      </section>

      <aside
        id="conversas"
        className={cn("space-y-4 max-lg:pb-12 lg:sticky lg:top-7 lg:block lg:self-start", !showList && "hidden")}
      >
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
        <Button variant="outline" className="w-full" onClick={() => {
            setStarter("");
            setShowList(false);
            open();
          }}>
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
                    "block truncate rounded-full px-3.5 py-2 text-sm text-muted hover:text-ink",
                    item.id === id && "bg-accent-soft font-medium text-ink",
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
  speech,
}: {
  slug: string;
  message: Message;
  overview: AIOverview | null;
  tool: string;
  reload: () => Promise<void>;
  speech: ReturnType<typeof useSpeech>;
}) {
  if (message.role === "user") {
    return (
      <div className="ml-auto w-fit max-w-[85%] space-y-2 rounded-[1.375rem] rounded-br-md bg-accent px-4.5 py-3 text-on-accent">
        <p className="break-words whitespace-pre-wrap">{message.content}</p>
        {message.attachments.length > 0 && (
          <ul aria-label="Anexos" className="space-y-1 text-sm">
            {message.attachments.map((file) => (
              <li key={file.document} className="flex items-center gap-1.5 wrap-anywhere">
                <Paperclip className="size-3.5 shrink-0" aria-hidden />
                <Link href={`/arquivos/${file.document}`} className="underline">
                  {file.name}
                </Link>
              </li>
            ))}
          </ul>
        )}
      </div>
    );
  }
  const label = overview?.models.find((m) => m.key === message.model)?.label ?? message.model;
  const waiting = message.status === "queued" || message.status === "running";
  return (
    <article aria-label="Resposta do Dephus" className="max-w-[70ch] space-y-3">
      {message.content && (
        <div className="prose-chat w-fit max-w-full rounded-[1.375rem] rounded-tl-md bg-accent-soft px-4.5 py-3 break-words">
          <Markdown remarkPlugins={[remarkGfm]} disallowedElements={["img"]}>
            {message.content}
          </Markdown>
        </div>
      )}
      {waiting && (tool || !message.content) && (
        <p className="px-1 text-muted">{tool ? `${tool}. Continuando…` : "Preparando a resposta…"}</p>
      )}
      {message.status === "failed" && <Notice>{message.error}</Notice>}
      {(message.status === "stopped" || label) && (
        <p className="text-xs text-muted">
          {[message.status === "stopped" && "Interrompida", label].filter(Boolean).join(", ")}
        </p>
      )}
      {!waiting && message.content && speech.available && speech.speaking !== message.id && (
        <button
          type="button"
          className="flex min-h-8 cursor-pointer items-center gap-1.5 text-xs text-muted hover:text-ink"
          onClick={() => speech.speak(message.id, message.content)}
        >
          <Volume2 className="size-3.5" aria-hidden />
          Ouvir
        </button>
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
