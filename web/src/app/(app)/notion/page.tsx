"use client";

import Link from "next/link";
import { type FormEvent, type ReactNode, useState } from "react";

import { useSensitiveAction } from "@/components/confirm-code";
import { RemoveButton } from "@/components/remove-button";
import { Button, Field, Loading, Notice, PageHeader } from "@/components/ui";
import { Section } from "@/components/ui/section";
import { Select } from "@/components/ui/select";
import { api, type Notion, type NotionSource } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { useLoad, usePolling, useWaiting } from "@/lib/use-load";

const PATH = "/api/v1/notion";
const OPEN = ["na_fila", "enviando", "conferindo"];

export default function NotionPage() {
  const { data, error, reload, act } = useLoad<Notion>(PATH);
  const { run, dialog } = useSensitiveAction();
  const [leaving, setLeaving] = useState(false);
  const busy =
    data?.state === "conferindo" ||
    (data?.state === "conectado" &&
      (data.sources.some((s) => !s.synced_at && !s.error && !s.blocked) ||
        data.submissions.some((s) => OPEN.includes(s.status))));
  const [refreshing, refreshed] = useWaiting();
  usePolling(busy || refreshing, reload, 3000);

  if (!data) return error ? <Notice>{error}</Notice> : <Loading />;

  const change = (path: string, method: string, body?: object) =>
    act(() => run(() => api(PATH + path, method, body)));
  const configured = !["", "revogado"].includes(data.state);

  async function disconnect() {
    setLeaving(false);
    await act(() => api(PATH, "DELETE"));
  }

  return (
    <div className="space-y-9">
      <PageHeader title="Notion">
        Traga páginas e bases para a busca em{" "}
        <Link href="/arquivos" className="underline">
          Arquivos
        </Link>{" "}
        e para o chat. O Dephus só cria algo lá depois da sua aprovação, uma página de cada vez.
      </PageHeader>
      {error && <Notice>{error}</Notice>}
      <Section title="Situação">
        <p className="font-medium">
          {data.degraded ? "Com problema" : data.state_label}
          {data.simulated && " (Notion fictício, para testes)"}
        </p>
        {data.workspace && (
          <p className="mt-1 text-sm break-words text-muted">Espaço: {data.workspace}</p>
        )}
        {data.error && (
          <div className="mt-3">
            <Notice>{data.error}</Notice>
          </div>
        )}
        <div className="mt-4 flex flex-wrap gap-2">
          {data.state === "suspenso" && (
            <Button onClick={() => change("/retry", "POST")}>Tentar de novo</Button>
          )}
          {data.state === "conectado" && data.sources.length > 0 && (
            <Button variant="outline" onClick={() => {
                refreshed();
                void change("/refresh", "POST");
              }}>
              Atualizar agora
            </Button>
          )}
          {configured && (
            <Button
              variant="danger"
              onClick={() => (leaving ? void disconnect() : setLeaving(true))}
              onBlur={() => setLeaving(false)}
            >
              {leaving ? "Confirmar: apagar token e cópias" : "Desconectar"}
            </Button>
          )}
        </div>
      </Section>

      {data.state !== "conectado" && data.state !== "conferindo" && (
        <TokenForm save={(token) => change("", "PUT", { token })} />
      )}

      {(data.state === "conectado" || data.sources.length > 0) && (
        <Section
          title="Páginas de entrada"
          note="Tudo o que está dentro de uma página de entrada vai para o mesmo contexto. As mudanças chegam em até meia hora. O Dephus guarda o texto e os campos, não os anexos nem os dados de pessoas."
        >
          <ul className="divide-y divide-line border-y border-line">
            {data.sources.length === 0 && (
              <li className="py-4 text-muted">Nenhuma página escolhida ainda.</li>
            )}
            {data.sources.map((source) => (
              <Source
                key={source.id}
                source={source}
                save={(body) => change(`/sources/${source.id}`, "PATCH", body)}
                onRemoved={reload}
              />
            ))}
          </ul>
          {data.state === "conectado" && (
            <AddForm data={data} add={(body) => change("/sources", "POST", body)} />
          )}
        </Section>
      )}

      {data.submissions.length > 0 && (
        <Section
          title="Últimos envios"
          note="Se a confirmação do Notion se perder, o Dephus procura a página lá antes de repetir."
        >
          <ul className="divide-y divide-line border-y border-line text-sm">
            {data.submissions.map((item) => (
              <li key={item.id} className="flex flex-wrap justify-between gap-x-6 gap-y-1 py-2.5">
                <span className="min-w-0 break-words">
                  {item.url ? <Out href={item.url}>{item.title}</Out> : item.title}, em{" "}
                  {item.source_name}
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

function Source({
  source,
  save,
  onRemoved,
}: {
  source: NotionSource;
  save: (body: { can_write: boolean } | { use_in_chat: boolean }) => Promise<boolean>;
  onRemoved: () => void;
}) {
  const total = `${source.pages} ${source.pages === 1 ? "página" : "páginas"}`;
  return (
    <li aria-label={source.name} className="space-y-3 py-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 flex-1 basis-60">
          <p className="font-medium break-words">
            {source.url ? <Out href={source.url}>{source.name}</Out> : source.name}
          </p>
          <p className="text-sm break-words text-muted">
            {source.context_name}, {total}
            {source.synced_at
              ? `, conferido em ${formatDate(source.synced_at)}`
              : !source.error && !source.blocked && ", leitura em andamento"}
          </p>
        </div>
        <RemoveButton
          label={`Remover ${source.name} do Dephus`}
          path={`${PATH}/sources/${source.id}`}
          onRemoved={onRemoved}
        />
      </div>
      {source.blocked ? (
        <Notice>Leitura parada. O contexto exige autorização formal, registrada em Contextos.</Notice>
      ) : (
        <>
          {source.error && <Notice>{source.error}</Notice>}
          {!source.error && source.synced_at && source.stale && (
            <Notice>Sem leitura recente. O texto copiado pode ter mudado.</Notice>
          )}
          {source.gaps.map((gap) => (
            <p key={gap} className="text-sm text-muted">
              {gap}
            </p>
          ))}
          <Option
            title="Usar no chat"
            note="Os trechos ligados à pergunta vão para o modelo de IA que estiver escolhido."
            checked={source.use_in_chat}
            onChange={(value) => void save({ use_in_chat: value })}
          />
          <Option
            title="Permitir propostas de página"
            note={
              source.writable
                ? "O chat pode preparar páginas aqui dentro. Nada sai sem a sua aprovação."
                : "Este destino ainda não foi lido ou não aceita páginas novas."
            }
            checked={source.can_write}
            disabled={!source.writable && !source.can_write}
            onChange={(value) => void save({ can_write: value })}
          />
        </>
      )}
    </li>
  );
}

function Option({
  title,
  note,
  checked,
  disabled,
  onChange,
}: {
  title: string;
  note: string;
  checked: boolean;
  disabled?: boolean;
  onChange: (value: boolean) => void;
}) {
  return (
    <label className="flex max-w-xl cursor-pointer items-start gap-3 text-sm">
      <input
        type="checkbox"
        checked={checked}
        disabled={disabled}
        onChange={(event) => onChange(event.target.checked)}
        className="mt-0.5 size-5 shrink-0 accent-(--accent)"
      />
      <span>
        <span className="block font-medium">{title}</span>
        <span className="text-muted">{note}</span>
      </span>
    </label>
  );
}

function AddForm({
  data,
  add,
}: {
  data: Notion;
  add: (body: { link: string; context: string }) => Promise<boolean>;
}) {
  const [link, setLink] = useState("");
  const [context, setContext] = useState("");

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (await add({ link: link.trim(), context })) setLink("");
  }

  return (
    <div className="mt-6 space-y-4">
      <ol className="list-decimal space-y-1 pl-5 text-sm">
        <li>
          No Notion, abra a página ou a base, entre no menu de três pontos, em Conexões, e adicione
          a conexão criada para o Dephus. As páginas de dentro vão junto.
        </li>
        <li>Copie o link dela e cole aqui.</li>
      </ol>
      <form
        onSubmit={submit}
        className="grid max-w-3xl items-end gap-3 sm:grid-cols-[1fr_14rem_auto]"
      >
        <Field
          label="Link da página"
          required
          autoComplete="off"
          value={link}
          onChange={(event) => setLink(event.target.value)}
        />
        <Select
          label="Contexto"
          required
          value={context}
          onChange={(event) => setContext(event.target.value)}
        >
          <option value="">Escolha</option>
          {data.contexts.map((item) => (
            <option key={item.slug} value={item.slug} disabled={item.blocked}>
              {item.name}
              {item.blocked ? " (exige autorização)" : ""}
            </option>
          ))}
        </Select>
        <Button className="min-h-11">Acompanhar</Button>
      </form>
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
      title="Conectar o Notion"
      note="Use uma conexão interna: ela só vê as páginas que você liberar. O token pessoal não é aceito, porque alcança tudo o que a sua conta alcança."
    >
      <ol className="mb-4 list-decimal space-y-1 pl-5 text-sm">
        <li>
          No <Out href="https://app.notion.com/developers/connections">portal do Notion</Out>, crie
          uma conexão com token de API. É preciso ser dono do espaço.
        </li>
        <li>
          Em Configuration, deixe só a leitura de conteúdo. Inclua a inserção de conteúdo se quiser
          que o Dephus também crie páginas.
        </li>
        <li>Copie o token e cole aqui. Ele é cifrado e não aparece de novo.</li>
      </ol>
      <form onSubmit={submit} className="flex max-w-xl flex-wrap items-end gap-3">
        <div className="min-w-0 flex-1 basis-64">
          <Field
            label="Token do Notion"
            type="password"
            required
            autoComplete="off"
            value={token}
            onChange={(event) => setToken(event.target.value)}
          />
        </div>
        <Button className="min-h-11">Conectar</Button>
      </form>
    </Section>
  );
}

function Out({ href, children }: { href: string; children: ReactNode }) {
  return (
    <a href={href} target="_blank" rel="noreferrer" className="underline">
      {children}
    </a>
  );
}
