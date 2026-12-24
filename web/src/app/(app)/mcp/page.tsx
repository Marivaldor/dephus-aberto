"use client";

import Link from "next/link";
import { type FormEvent, useState } from "react";

import { useSensitiveAction } from "@/components/confirm-code";
import { RemoveButton } from "@/components/remove-button";
import { Button, Field, Loading, Notice, PageHeader } from "@/components/ui";
import { Section } from "@/components/ui/section";
import { Select } from "@/components/ui/select";
import { api, type Mcp, type McpServer, type McpTool } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { useLoad, usePolling } from "@/lib/use-load";

const PATH = "/api/v1/mcp";
const OPEN = ["na_fila", "executando"];

type Change = (path: string, method: string, body?: object) => Promise<boolean>;

export default function McpPage() {
  const { data, error, reload, act } = useLoad<Mcp>(PATH);
  const { run, dialog } = useSensitiveAction();
  const busy =
    !!data &&
    (data.servers.some((s) => s.state === "conferindo" && !s.failures && !s.blocked) ||
      data.calls.some((c) => OPEN.includes(c.status)));
  usePolling(busy, reload, 3000);

  if (!data) return error ? <Notice>{error}</Notice> : <Loading />;

  const change: Change = (path, method, body) =>
    act(() => run(() => api(PATH + path, method, body)));
  const closed = data.servers.length > 0 && !data.contexts.some((item) => item.ready);

  return (
    <div className="space-y-9">
      <PageHeader title="Servidores MCP">
        Dê ao chat ferramentas de outros sistemas. Cada servidor fica em um contexto, e nenhuma
        ferramenta funciona antes de você ler o que ela faz e ligar.
      </PageHeader>
      {error && <Notice>{error}</Notice>}
      {data.simulated && (
        <p className="text-sm text-muted">Servidores fictícios, para testes. Nada sai daqui.</p>
      )}
      {closed && (
        <Notice>
          Para o chat usar as ferramentas, ligue <strong>Ferramentas no chat</strong> e o nível
          Copiloto em{" "}
          <Link href="/contextos" className="underline">
            Contextos
          </Link>
          .
        </Notice>
      )}

      {data.servers.map((server) => (
        <Server key={server.id} server={server} change={change} onRemoved={reload} />
      ))}

      <AddForm data={data} add={(body) => change("", "POST", body)} />

      {data.calls.length > 0 && (
        <Section
          title="Últimos usos aprovados"
          note="Um uso sem confirmação nunca é repetido, porque o servidor pode já ter feito o que foi pedido. O texto do resultado é do servidor."
        >
          <ul className="divide-y divide-line border-y border-line text-sm">
            {data.calls.map((item) => (
              <li key={item.id} className="space-y-1 py-3">
                <div className="flex flex-wrap justify-between gap-x-6 gap-y-1">
                  <span className="min-w-0 break-words">
                    {item.tool}, em {item.server_name}
                  </span>
                  <span className="text-muted">
                    {item.status_label}, {formatDate(item.created_at)}
                  </span>
                </div>
                {item.error && <p className="text-muted">{item.error}</p>}
                {item.result && <Text label="Ver resultado">{item.result}</Text>}
              </li>
            ))}
          </ul>
        </Section>
      )}
      {dialog}
    </div>
  );
}

function Server({
  server,
  change,
  onRemoved,
}: {
  server: McpServer;
  change: Change;
  onRemoved: () => void;
}) {
  const path = `/servers/${server.id}`;
  const status = server.failures > 1 ? "Com problema" : server.state_label;
  return (
    <section aria-label={server.name} className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 flex-1 basis-60">
          <h2 className="text-lg font-semibold break-words">{server.name}</h2>
          <p className="text-sm break-all text-muted">{server.url}</p>
          <p className="text-sm text-muted">
            {server.context_name}, {status.toLowerCase()}
            {server.checked_at && `, conferido em ${formatDate(server.checked_at)}`}
          </p>
        </div>
        <RemoveButton
          label={`Remover ${server.name} do Dephus`}
          path={`${PATH}${path}`}
          onRemoved={onRemoved}
        />
      </div>
      {server.blocked ? (
        <Notice>Parado. O contexto exige autorização formal, registrada em Contextos.</Notice>
      ) : (
        <>
          {server.error && <Notice>{server.error}</Notice>}
          {server.gap && <p className="text-sm text-muted">{server.gap}</p>}
          {server.state === "suspenso" ? (
            <Recover server={server} change={change} />
          ) : (
            <Button variant="outline" onClick={() => change(`${path}/refresh`, "POST")}>
              Ler ferramentas agora
            </Button>
          )}
        </>
      )}
      {server.checked_at && server.tools.length === 0 && (
        <p className="text-sm text-muted">O servidor não oferece ferramentas a este token.</p>
      )}
      <ul className="divide-y divide-line border-y border-line empty:hidden">
        {server.tools.map((tool) => (
          <Tool key={tool.id + tool.fingerprint} tool={tool} change={change} />
        ))}
      </ul>
    </section>
  );
}

function Recover({ server, change }: { server: McpServer; change: Change }) {
  const [token, setToken] = useState("");
  const path = `/servers/${server.id}`;

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (await change(path, "PATCH", { token: token.trim() })) setToken("");
  }

  return (
    <form onSubmit={submit} className="flex max-w-2xl flex-wrap items-end gap-3">
      <div className="min-w-0 flex-1 basis-56">
        <Field
          label={`Novo token de ${server.name}`}
          type="password"
          required
          autoComplete="off"
          value={token}
          onChange={(event) => setToken(event.target.value)}
        />
      </div>
      <Button className="min-h-11">Trocar token</Button>
      <Button
        type="button"
        variant="outline"
        className="min-h-11"
        onClick={() => change(`${path}/retry`, "POST")}
      >
        Tentar de novo
      </Button>
    </form>
  );
}

function Tool({ tool, change }: { tool: McpTool; change: Change }) {
  const label = tool.title || tool.name;

  // Só o que está nesta tela é liberado: a impressão digital vai junto.
  const set = (mode: string) =>
    mode
      ? change(`/tools/${tool.id}`, "PATCH", { mode, fingerprint: tool.fingerprint })
      : change(`/tools/${tool.id}`, "DELETE");

  return (
    <li aria-label={label} className="space-y-3 py-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 flex-1 basis-60">
          <p className="font-medium break-words">{label}</p>
          <p className="text-sm break-all text-muted">
            {tool.name}
            {tool.read_only
              ? ". O servidor diz que só consulta"
              : ". Pode alterar algo no outro sistema"}
          </p>
        </div>
        {!tool.problem && !tool.changed && (
          <div className="w-full sm:w-60">
            <Select
              label={`Uso de ${label}`}
              value={tool.mode}
              onChange={(event) => void set(event.target.value)}
            >
              <option value="">Desligada</option>
              <option value="perguntar">Perguntar a cada uso</option>
              {tool.read_only && <option value="livre">Usar sem perguntar</option>}
            </Select>
          </div>
        )}
      </div>
      {tool.problem && <Notice>Não pode ser ligada. {tool.problem}</Notice>}
      {tool.changed && (
        <div className="space-y-3">
          <Notice>
            O servidor mudou esta ferramenta depois que você a liberou. Ela está pausada até você
            conferir.
          </Notice>
          {tool.before && <Text label="Ver como era">{tool.before}</Text>}
          <div className="flex flex-wrap gap-2">
            {!tool.problem && (
              <Button onClick={() => void set("perguntar")}>
                Aceitar a nova e perguntar a cada uso
              </Button>
            )}
            <Button variant="outline" onClick={() => void set("")}>
              Desligar
            </Button>
          </div>
        </div>
      )}
      {tool.mode === "livre" && !tool.changed && (
        <p className="text-sm text-muted">
          O modelo escolhe os dados que envia, sem passar por você. Eles aparecem na conversa.
        </p>
      )}
      <Text label="Ver o que a ferramenta declara" open={tool.changed}>{tool.definition}</Text>
    </li>
  );
}

function Text({
  label,
  open,
  children,
}: {
  label: string;
  open?: boolean;
  children: string;
}) {
  return (
    <details className="text-sm" open={open}>
      <summary className="cursor-pointer py-1 underline">{label}</summary>
      <pre
        tabIndex={0}
        aria-label={label}
        className="mt-2 max-h-80 overflow-auto rounded-lg border border-line p-3 text-xs break-words whitespace-pre-wrap"
      >
        {children}
      </pre>
    </details>
  );
}

const EMPTY = { name: "", url: "", token: "", context: "" };

function AddForm({ data, add }: { data: Mcp; add: (body: typeof EMPTY) => Promise<boolean> }) {
  const [form, setForm] = useState(EMPTY);
  const set = (field: keyof typeof EMPTY) => (event: { target: { value: string } }) =>
    setForm({ ...form, [field]: event.target.value });

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (await add(form)) setForm(EMPTY);
  }

  return (
    <Section
      title="Adicionar servidor"
      note="Use só servidores em que você confia: eles recebem os dados enviados em cada uso. O Dephus aceita token fixo, ainda não login por OAuth."
    >
      <form onSubmit={submit} className="grid max-w-3xl items-end gap-3 sm:grid-cols-2">
        <Field
          label="Nome"
          required
          maxLength={60}
          autoComplete="off"
          value={form.name}
          onChange={set("name")}
        />
        <Select label="Contexto" required value={form.context} onChange={set("context")}>
          <option value="">Escolha</option>
          {data.contexts.map((item) => (
            <option key={item.slug} value={item.slug} disabled={item.blocked}>
              {item.name}
              {item.blocked ? " (exige autorização)" : ""}
            </option>
          ))}
        </Select>
        <Field
          label="Endereço do servidor"
          type="url"
          required
          autoComplete="off"
          placeholder="https://exemplo.com/mcp"
          value={form.url}
          onChange={set("url")}
        />
        <Field
          label="Token, se o servidor pedir"
          type="password"
          autoComplete="off"
          value={form.token}
          onChange={set("token")}
        />
        <Button className="min-h-11 justify-self-start">Adicionar</Button>
      </form>
    </Section>
  );
}
