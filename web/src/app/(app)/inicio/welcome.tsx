"use client";

import { Pencil } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import type { Mood } from "@/components/avatar";
import { Stage } from "@/components/stage";
import { Notice } from "@/components/ui";
import { api, type Conversation, type Voice } from "@/lib/api";
import { useCurrentStatus } from "@/lib/status";

import { type Activity, Composer, type Question } from "../chat/composer";

const count = (many: number, one: string, more: string) => (many === 1 ? one : `${many} ${more}`);

function greeting() {
  const hour = new Date().getHours();
  return hour < 5 || hour >= 18 ? "Boa noite" : hour < 12 ? "Bom dia" : "Boa tarde";
}

/** O avatar recebe o dono, diz o que espera por ele e já aceita a primeira mensagem. */
export function Welcome({ unread, pending }: { unread?: number; pending?: number }) {
  const router = useRouter();
  const status = useCurrentStatus();
  const [name, setName] = useState("");
  const [voice, setVoice] = useState(false);
  const [activity, setActivity] = useState<Activity>("parado");
  const [sent, setSent] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    // Sem o nome ou sem o microfone, a tela continua servindo.
    api<{ first_name: string }>("/api/v1/me").then((me) => setName(me.first_name), () => undefined);
    api<Voice>("/api/v1/voice").then((found) => setVoice(found.enabled), () => undefined);
  }, []);

  async function send(question: Question) {
    setError("");
    setSent(true);
    try {
      const path = "/api/v1/contexts/pessoal/conversations";
      const created = await api<Conversation>(path, "POST", question);
      router.push(`/chat?contexto=pessoal&conversa=${created.id}`);
      return true;
    } catch (cause) {
      setSent(false);
      setError((cause as Error).message);
      return false;
    }
  }

  const mood: Mood = sent
    ? "pensando"
    : activity !== "parado"
      ? activity
      : status?.stopped_at
        ? "dormindo"
        : pending
          ? "pedindo"
          : "pronto";
  const news = [
    pending && count(pending, "1 pedido espera a sua aprovação", "pedidos esperam a sua aprovação"),
    unread && count(unread, "1 aviso é novo", "avisos são novos"),
  ].filter(Boolean);

  return (
    <div className="mb-10">
      <Stage mood={mood}>
        <h1 className="font-display text-4xl leading-[1.05] font-semibold tracking-tight text-balance sm:text-5xl">
          {greeting()}
          {name && `, ${name}`}
        </h1>
        <p className="mt-3 max-w-sm text-lg text-pretty">
          {unread === undefined
            ? "Conferindo o que há de novo…"
            : news.length
              ? `${news.join(" e ")}.`
              : "Nada espera por você agora."}
        </p>
        <Link
          href="/aparencia"
          className="mt-4 inline-flex min-h-10 items-center gap-2 font-display font-medium underline decoration-ink/30 underline-offset-4 hover:decoration-ink"
        >
          <Pencil className="size-4" aria-hidden />
          Mudar o visual
        </Link>
      </Stage>
      <div className="mt-5 space-y-3">
        <Composer
          slug="pessoal"
          busy={false}
          voice={voice}
          placeholder="Fale com o Dephus"
          onListen={() => undefined}
          onSend={send}
          onStop={() => undefined}
          onActivity={setActivity}
        />
        {error && <Notice>{error}</Notice>}
      </div>
    </div>
  );
}
