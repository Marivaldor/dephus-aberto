"use client";

import { type FormEvent, useState } from "react";

import { useSensitiveAction } from "@/components/confirm-code";
import { Button, Field, Loading, Notice, PageHeader } from "@/components/ui";
import { Section } from "@/components/ui/section";
import { api, type Telegram, type TelegramCode } from "@/lib/api";
import { formatDate, formatTime } from "@/lib/format";
import { useLoad, usePolling } from "@/lib/use-load";

const PATH = "/api/v1/telegram";
const PERMISSIONS = [
  ["notices", "Avisar", "Diz que há algo novo, sem o conteúdo."],
  ["content", "Mostrar o texto", "O texto aparece ao tocar em Ver."],
  ["chat", "Conversar", "Perguntas e respostas passam pelo Telegram."],
] as const;

export default function TelegramPage() {
  const { data, error, reload, act } = useLoad<Telegram>(PATH);
  const { run, dialog } = useSensitiveAction();
  const [code, setCode] = useState<TelegramCode | null>(null);
  const [leaving, setLeaving] = useState(false);
  // O código some sozinho quando a conta é vinculada.
  const pending = code && data?.linked_at === code.linked_at ? code : null;
  usePolling(data?.state === "conferindo" || pending !== null, reload);

  if (!data) return error ? <Notice>{error}</Notice> : <Loading />;

  const change = (path: string, method: string, body?: object) =>
    act(() => run(() => api(PATH + path, method, body)));

  async function createCode() {
    await act(() => run(async () => setCode(await api<TelegramCode>(`${PATH}/code`, "POST"))));
  }

  async function disconnect() {
    setLeaving(false);
    setCode(null);
    await act(() => api(PATH, "DELETE"));
  }

  const configured = !["", "revogado"].includes(data.state);

  return (
    <div className="space-y-9">
      <PageHeader title="Telegram">
        Receba avisos, decida ações, converse e pare tudo pelo celular. O Dephus busca as mensagens,
        então nenhuma porta do servidor é aberta.
      </PageHeader>
      {error && <Notice>{error}</Notice>}
      <Section title="Situação">
        <p className="font-medium">
          {data.degraded ? "Com problema" : data.state_label}
          {data.simulated && " (Telegram fictício, para testes)"}
        </p>
        <dl className="mt-2 space-y-1 text-sm text-muted">
          {data.bot && <Fact name="Bot">@{data.bot}</Fact>}
          {data.account && data.linked_at && (
            <Fact name="Conta">
              {data.account}, vinculada em {formatDate(data.linked_at)}
            </Fact>
          )}
          {data.refused_count > 0 && data.refused_at && (
            <Fact name="Recusadas">
              {data.refused_count} de contas desconhecidas ou grupos, a última em{" "}
              {formatDate(data.refused_at)}
            </Fact>
          )}
        </dl>
        {data.error && (
          <div className="mt-3">
            <Notice>{data.error}</Notice>
          </div>
        )}
        {data.degraded && !data.running && (
          <div className="mt-3">
            <Notice>O serviço que lê o Telegram não deu sinal nos últimos minutos.</Notice>
          </div>
        )}
        <div className="mt-4 flex flex-wrap gap-2">
          {data.state === "suspenso" && (
            <Button onClick={() => change("/retry", "POST")}>Tentar de novo</Button>
          )}
          {configured && (
            <Button
              variant="danger"
              onClick={() => (leaving ? void disconnect() : setLeaving(true))}
              onBlur={() => setLeaving(false)}
            >
              {leaving ? "Confirmar: apagar token e vínculo" : "Desconectar"}
            </Button>
          )}
        </div>
      </Section>

      {!configured && <TokenForm save={(token) => change("", "PUT", { token })} />}

      {(data.state === "configurado" || data.state === "conectado") && (
        <Section
          title={data.account ? "Trocar de conta" : "Vincular sua conta"}
          note="O código vale dez minutos e uma única vez. Só a conta que o usar será atendida."
        >
          {pending ? (
            <div className="max-w-xl space-y-3 text-sm">
              <p>
                No celular, abra{" "}
                <a href={pending.link} target="_blank" rel="noreferrer" className="underline">
                  este link do bot
                </a>{" "}
                e toque em Iniciar. Ou envie ao bot a linha abaixo até {formatTime(pending.expires_at)}.
              </p>
              <code
                aria-label="Linha de vínculo"
                className="block rounded-lg border border-line bg-panel px-3 py-2 font-mono break-all"
              >
                /start {pending.code}
              </code>
            </div>
          ) : (
            <Button variant={data.account ? "outline" : "primary"} onClick={createCode}>
              Gerar código
            </Button>
          )}
        </Section>
      )}

      {data.state === "conectado" && (
        <>
          <Section
            title="O que cada contexto envia"
            note="O Telegram guarda as conversas com bots nos servidores dele, sem criptografia de ponta a ponta. Libere só o que puder ficar lá. Silêncio e limite diário são os mesmos do painel."
          >
            <ul className="divide-y divide-line border-y border-line">
              {data.contexts.map((context) => (
                <li
                  key={context.slug}
                  aria-label={context.name}
                  className="grid gap-3 py-4 md:grid-cols-[9rem_1fr] md:gap-6"
                >
                  <span className="font-medium">{context.name}</span>
                  {context.blocked ? (
                    <span className="text-sm text-muted">
                      Bloqueado. Exige autorização formal, registrada em Contextos.
                    </span>
                  ) : (
                    <div className="grid gap-3 sm:grid-cols-3">
                      {PERMISSIONS.map(([key, label, hint]) => (
                        <Check
                          key={key}
                          label={label}
                          hint={hint}
                          checked={context[key]}
                          onChange={(value) =>
                            change(`/contexts/${context.slug}`, "PATCH", { [key]: value })
                          }
                        />
                      ))}
                    </div>
                  )}
                </li>
              ))}
            </ul>
          </Section>
          <Section title="Aprovações">
            <div className="max-w-xl">
              <Check
                label="Aprovar ações pelo Telegram"
                hint="Quem estiver com seu celular desbloqueado poderá aprovar, sem segundo fator. O que não pode ser desfeito continua só no painel. Recusar e parar tudo funcionam sempre."
                checked={data.can_approve}
                onChange={(value) => change("", "PATCH", { can_approve: value })}
              />
            </div>
          </Section>
        </>
      )}

      {data.deliveries.length > 0 && (
        <Section title="Últimos envios" note="O texto das mensagens não fica guardado aqui.">
          <ul className="divide-y divide-line border-y border-line text-sm">
            {data.deliveries.map((item) => (
              <li key={item.id} className="flex flex-wrap justify-between gap-x-6 gap-y-1 py-2.5">
                <span>
                  {item.purpose}, {item.context}
                </span>
                <span className="text-muted">
                  {item.status_label}, {formatDate(item.created_at)}
                </span>
                {item.error && <span className="w-full text-muted">{item.error}</span>}
              </li>
            ))}
          </ul>
        </Section>
      )}
      {dialog}
    </div>
  );
}

function TokenForm({ save }: { save: (token: string) => Promise<boolean> }) {
  const [token, setToken] = useState("");

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (await save(token.trim())) setToken("");
  }

  return (
    <Section
      title="Conectar um bot"
      note="Crie um bot só para o Dephus. Não use o de outro sistema: dois programas não conseguem ler o mesmo bot."
    >
      <ol className="mb-4 list-decimal space-y-1 pl-5 text-sm">
        <li>
          No Telegram, abra a conversa com{" "}
          <a href="https://t.me/BotFather" target="_blank" rel="noreferrer" className="underline">
            @BotFather
          </a>{" "}
          e envie /newbot.
        </li>
        <li>Escolha um nome e copie o token que ele mostrar.</li>
        <li>Cole o token aqui. Ele é cifrado e não aparece de novo.</li>
      </ol>
      <form onSubmit={submit} className="flex max-w-xl flex-wrap items-end gap-3">
        <div className="min-w-64 flex-1">
          <Field
            label="Token do bot"
            type="password"
            autoComplete="off"
            required
            value={token}
            onChange={(event) => setToken(event.target.value)}
          />
        </div>
        <Button className="min-h-11">Conectar</Button>
      </form>
    </Section>
  );
}

function Fact({ name, children }: { name: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-wrap gap-x-2">
      <dt className="font-medium">{name}:</dt>
      <dd>{children}</dd>
    </div>
  );
}

function Check({
  label,
  hint,
  checked,
  onChange,
}: {
  label: string;
  hint: string;
  checked: boolean;
  onChange: (value: boolean) => void;
}) {
  return (
    <label className="flex cursor-pointer items-start gap-3 text-sm">
      <input
        type="checkbox"
        checked={checked}
        onChange={(event) => onChange(event.target.checked)}
        className="mt-0.5 size-5 shrink-0 accent-(--accent)"
      />
      <span>
        <span className="block font-medium">{label}</span>
        <span className="text-muted">{hint}</span>
      </span>
    </label>
  );
}
