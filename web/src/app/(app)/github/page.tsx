"use client";

import { type FormEvent, useState } from "react";

import { useSensitiveAction } from "@/components/confirm-code";
import { RemoveButton } from "@/components/remove-button";
import { Button, Field, Loading, Notice, PageHeader } from "@/components/ui";
import { Section } from "@/components/ui/section";
import { Select } from "@/components/ui/select";
import {
  api,
  type Github,
  type GithubCheck,
  type GithubItem,
  type GithubRepository,
} from "@/lib/api";
import { formatDate } from "@/lib/format";
import { useLoad, usePolling } from "@/lib/use-load";

const PATH = "/api/v1/github";
const OPEN = ["na_fila", "enviando", "conferindo"];
const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;

export default function GithubPage() {
  const { data, error, reload, act } = useLoad<Github>(PATH);
  const { run, dialog } = useSensitiveAction();
  const [leaving, setLeaving] = useState(false);
  const busy =
    data?.state === "conferindo" ||
    (data?.state === "conectado" &&
      (data.listing ||
        data.repositories.some((r) => r.reading) ||
        data.submissions.some((s) => OPEN.includes(s.status))));
  usePolling(busy, reload, 3000);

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
      <PageHeader title="GitHub">
        Acompanhe issues, revisões e testes dos repositórios que você escolher. O Dephus só escreve
        no GitHub depois da sua aprovação, um envio de cada vez.
      </PageHeader>
      {error && <Notice>{error}</Notice>}
      <Section title="Situação">
        <p className="font-medium">
          {data.degraded ? "Com problema" : data.state_label}
          {data.login && `, conta ${data.login}`}
          {data.simulated && " (GitHub fictício, para testes)"}
        </p>
        {data.error && (
          <div className="mt-3">
            <Notice>{data.error}</Notice>
          </div>
        )}
        <div className="mt-4 flex flex-wrap gap-2">
          {data.state === "suspenso" && (
            <Button onClick={() => change("/retry", "POST")}>Tentar de novo</Button>
          )}
          {data.state === "conectado" && (
            <Button
              variant="outline"
              disabled={data.listing}
              onClick={() => change("/refresh", "POST")}
            >
              {data.listing ? "Lendo o GitHub" : "Atualizar agora"}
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

      {(data.state === "conectado" || data.repositories.length > 0) && (
        <Section
          title="Repositórios"
          note="Cada repositório pertence a um só contexto e é lido a cada cinco minutos. O Dephus guarda os títulos. O código só é lido quando você pede uma correção ou libera a leitura pelo chat."
        >
          <ul className="divide-y divide-line border-y border-line">
            {data.repositories.length === 0 && (
              <li className="py-4 text-muted">Nenhum repositório escolhido ainda.</li>
            )}
            {data.repositories.map((repository) => (
              <Repository
                key={repository.id}
                repository={repository}
                allow={(changes) => change(`/repositories/${repository.id}`, "PATCH", changes)}
                onRemoved={reload}
              />
            ))}
          </ul>
          {data.state === "conectado" && !data.listing && (
            <AddForm data={data} add={(body) => change("/repositories", "POST", body)} />
          )}
        </Section>
      )}

      {data.submissions.length > 0 && (
        <Section
          title="Últimos envios"
          note="Se a confirmação do GitHub se perder, o Dephus procura o envio lá antes de repetir."
        >
          <ul className="divide-y divide-line border-y border-line text-sm">
            {data.submissions.map((item) => (
              <li key={item.id} className="flex flex-wrap justify-between gap-x-6 gap-y-1 py-2.5">
                <span className="min-w-0 break-words">
                  {item.purpose} em {item.repository_name}:{" "}
                  {item.url ? <Out href={item.url}>{item.title}</Out> : item.title}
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

function Repository({
  repository,
  allow,
  onRemoved,
}: {
  repository: GithubRepository;
  allow: (changes: {
    can_read_code?: boolean;
    can_write?: boolean;
    can_push?: boolean;
  }) => Promise<boolean>;
  onRemoved: () => void;
}) {
  const [open, setOpen] = useState(false);
  const { issues, pulls } = repository;
  const counts = `${plural(issues, "issue", "issues")} e ${plural(pulls, "pull request", "pull requests")} em aberto`;

  return (
    <li aria-label={repository.name} className="space-y-3 py-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="font-medium break-words">
            <Out href={repository.url}>{repository.name}</Out>
          </p>
          <p className="text-sm text-muted">
            {repository.context_name}, {repository.private ? "privado" : "público"}
            {repository.synced_at
              ? `, lido em ${formatDate(repository.synced_at)}`
              : ", ainda não lido"}
          </p>
        </div>
        <RemoveButton
          label={`Remover ${repository.name} do Dephus`}
          path={`${PATH}/repositories/${repository.id}`}
          onRemoved={onRemoved}
        />
      </div>
      {repository.blocked ? (
        <Notice>Leitura parada. O contexto exige autorização formal, registrada em Contextos.</Notice>
      ) : (
        <>
          {repository.error && <Notice>{repository.error}</Notice>}
          {!repository.error && repository.synced_at && repository.stale && (
            <Notice>Sem leitura recente. O que aparece aqui pode ter mudado.</Notice>
          )}
          {repository.gaps.map((gap) => (
            <p key={gap} className="text-sm text-muted">
              {gap}
            </p>
          ))}
          <Checks checks={repository.checks} />
          {repository.synced_at && !repository.error && (
            <Button variant="outline" aria-expanded={open} onClick={() => setOpen(!open)}>
              {open ? "Fechar a lista" : counts}
            </Button>
          )}
          {open && <Items key={repository.synced_at} id={repository.id} />}
          <Permission
            title="Permitir leitura do código"
            note="O chat pode abrir os arquivos deste projeto para responder a você. O que ele ler vai para o provedor de IA. O token precisa de Contents em leitura, e o contexto, de Ferramentas no chat."
            checked={repository.can_read_code}
            change={(can_read_code) => void allow({ can_read_code })}
          />
          <Permission
            title="Permitir propostas de escrita"
            note="O chat pode preparar issues e comentários. Nada sai sem a sua aprovação."
            checked={repository.can_write}
            change={(can_write) => void allow({ can_write })}
          />
          {repository.can_write && (
            <Permission
              title="Permitir envio de código"
              note="A tela Código pode preparar ramos novos e pull requests, cada um com a sua aprovação. O ramo principal não é alterado."
              checked={repository.can_push}
              change={(can_push) => void allow({ can_push })}
            />
          )}
        </>
      )}
    </li>
  );
}

function Permission({
  title,
  note,
  checked,
  change,
}: {
  title: string;
  note: string;
  checked: boolean;
  change: (value: boolean) => void;
}) {
  return (
    <label className="flex max-w-xl cursor-pointer items-start gap-3 text-sm">
      <input
        type="checkbox"
        checked={checked}
        onChange={(event) => change(event.target.checked)}
        className="mt-0.5 size-5 shrink-0 accent-(--accent)"
      />
      <span>
        <span className="block font-medium">{title}</span>
        <span className="text-muted">{note}</span>
      </span>
    </label>
  );
}

function Items({ id }: { id: string }) {
  const { data, error } = useLoad<GithubItem[]>(`${PATH}/repositories/${id}`);
  if (!data) return error ? <Notice>{error}</Notice> : <Loading />;
  if (data.length === 0) return <p className="text-sm text-muted">Nada em aberto.</p>;
  return (
    <ul className="divide-y divide-line border-l-2 border-line pl-4 text-sm">
      {data.map((item) => {
        const marks = [
          item.kind === "pull" ? (item.draft ? "Rascunho" : "Pull request") : "Issue",
          item.review && "espera sua revisão",
          item.assigned && "atribuído a você",
          item.author && `de ${item.author}`,
          ...item.labels,
          `atualizado em ${formatDate(item.updated_at)}`,
        ].filter(Boolean);
        return (
          <li key={item.id} className="space-y-1 py-2.5">
            <p className="break-words">
              <Out href={item.url}>
                #{item.number} {item.title}
              </Out>
            </p>
            <p className="text-muted">{marks.join(", ")}</p>
            <Checks checks={item.checks} />
          </li>
        );
      })}
    </ul>
  );
}

function Checks({ checks }: { checks: GithubCheck[] }) {
  if (checks.length === 0) return null;
  return (
    <ul className="flex flex-wrap gap-x-5 gap-y-1 text-sm">
      {checks.map((check) => (
        <li key={check.url}>
          <Out href={check.url}>{check.workflow}</Out>:{" "}
          <span className={check.result === "falhou" ? "font-medium text-danger" : "text-muted"}>
            {check.result_label.toLowerCase()} em {check.branch}
          </span>
        </li>
      ))}
    </ul>
  );
}

function AddForm({
  data,
  add,
}: {
  data: Github;
  add: (body: { id: number; context: string }) => Promise<boolean>;
}) {
  const [id, setId] = useState("");
  const [context, setContext] = useState("");

  if (data.available.length === 0) {
    return (
      <p className="mt-4 text-sm text-muted">
        {data.repositories.length > 0
          ? "Todos os repositórios da lista já foram escolhidos."
          : "A conta não mostrou nenhum repositório."}
      </p>
    );
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (await add({ id: Number(id), context })) setId("");
  }

  return (
    <form
      onSubmit={submit}
      className="mt-5 grid max-w-3xl items-end gap-3 sm:grid-cols-[1fr_14rem_auto]"
    >
      <Select label="Repositório" required value={id} onChange={(e) => setId(e.target.value)}>
        <option value="">Escolha</option>
        {data.available.map((repository) => (
          <option key={repository.id} value={repository.id}>
            {repository.name}
            {repository.private ? "" : " (público)"}
          </option>
        ))}
      </Select>
      <Select
        label="Contexto"
        required
        value={context}
        onChange={(e) => setContext(e.target.value)}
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
      title="Conectar sua conta"
      note="Use um token de acesso restrito, só para os repositórios que o Dephus vai acompanhar."
    >
      <ol className="mb-4 list-decimal space-y-1 pl-5 text-sm">
        <li>
          No GitHub, abra{" "}
          <Out href="https://github.com/settings/personal-access-tokens/new">
            a criação de token restrito
          </Out>
          , escolha uma validade e marque só os repositórios desejados.
        </li>
        <li>
          Em permissões, dê leitura a Issues, Pull requests, Actions e Contents. Contents permite ao
          chat analisar o código dos projetos que você liberar. Para o Dephus criar issues e
          comentar, troque Issues para leitura e escrita. Para enviar correções da tela Código, troque também
          Contents e Pull requests para leitura e escrita.
        </li>
        <li>Cole o token aqui. Ele é cifrado e não aparece de novo.</li>
      </ol>
      <form onSubmit={submit} className="flex max-w-xl flex-wrap items-end gap-3">
        <div className="min-w-64 flex-1">
          <Field
            label="Token do GitHub"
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

function Out({ href, children }: { href: string; children: React.ReactNode }) {
  return (
    <a href={href} target="_blank" rel="noreferrer" className="underline">
      {children}
    </a>
  );
}
