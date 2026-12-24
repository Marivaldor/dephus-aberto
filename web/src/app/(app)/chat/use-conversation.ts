"use client";

import { useCallback, useEffect, useState } from "react";

import { api, type Conversation, type Message } from "@/lib/api";

type Loaded = Conversation & { messages: Message[] };

const isActive = (message?: Message) =>
  message?.status === "queued" || message?.status === "running";

/** Carrega a conversa e acompanha a resposta em andamento, inclusive após perder a conexão. */
export function useConversation(id: string | null) {
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [live, setLive] = useState({ id: "", text: "", tool: "" });
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);

  const reload = useCallback(async () => {
    if (!id) return;
    try {
      setLoaded(await api<Loaded>(`/api/v1/conversations/${id}`));
      setError("");
    } catch (cause) {
      setError((cause as Error).message);
    }
  }, [id]);

  useEffect(() => {
    let current = true;
    if (id) {
      api<Loaded>(`/api/v1/conversations/${id}`).then(
        (value) => {
          if (!current) return;
          setLoaded(value);
          setError("");
        },
        (cause: Error) => current && setError(cause.message),
      );
    }
    return () => {
      current = false;
    };
  }, [id]);

  const conversation = loaded?.id === id ? loaded : null;
  const last = conversation?.messages.at(-1);
  const activeId = isActive(last) ? last?.id : undefined;

  useEffect(() => {
    if (!activeId) return;
    // O navegador reconecta sozinho e envia Last-Event-ID, então nada se repete nem se perde.
    let retry: ReturnType<typeof setTimeout> | undefined;
    const source = new EventSource(`/api/v1/messages/${activeId}/events`);
    const append = (text: string) =>
      setLive((now) => ({
        id: activeId,
        text: (now.id === activeId ? now.text : "") + text,
        tool: "",
      }));
    source.addEventListener("delta", (event) => append(JSON.parse(event.data)));
    source.addEventListener("reset", () => setLive({ id: activeId, text: "", tool: "" }));
    source.addEventListener("tool", (event) =>
      setLive((now) => ({
        id: activeId,
        text: now.id === activeId ? now.text : "",
        tool: JSON.parse(event.data),
      })),
    );
    source.addEventListener("done", () => {
      source.close();
      void reload();
    });
    source.addEventListener("error", () => {
      // Com o servidor reiniciando, a resposta é um erro HTTP e o navegador desiste. Nós não.
      if (source.readyState !== EventSource.CLOSED) return;
      retry = setTimeout(async () => {
        await reload();
        setLive({ id: activeId, text: "", tool: "" });
        setAttempt((count) => count + 1);
      }, 2000);
    });
    return () => {
      clearTimeout(retry);
      source.close();
    };
  }, [activeId, attempt, reload]);

  const messages = conversation?.messages.map((message) =>
    message.id === activeId && live.id === activeId ? { ...message, content: live.text } : message,
  );
  const tool = live.id === activeId ? live.tool : "";
  return { conversation, messages, activeId, tool, error, reload };
}
