"use client";

import { type FormEvent, useState } from "react";

import { useSensitiveAction } from "@/components/confirm-code";
import { Button, Loading, Notice, PageHeader } from "@/components/ui";
import { Section } from "@/components/ui/section";
import { api, type Push } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { useLoad, usePolling } from "@/lib/use-load";

const PATH = "/api/v1/push";

export default function PhonePage() {
  const { data, error, reload, act } = useLoad<Push>(PATH);
  const { run, dialog } = useSensitiveAction();
  const [leaving, setLeaving] = useState(false);
  usePolling(data?.testing === true, reload);

  if (!data) return error ? <Notice>{error}</Notice> : <Loading />;

  const save = (files: { key: string; app: string }) =>
    act(() => run(() => api(PATH, "PUT", files)));

  async function disconnect() {
    setLeaving(false);
    await act(() => api(PATH, "DELETE"));
  }

  return (
    <div className="space-y-9">
      <PageHeader title="Celular">
        Receba um aviso no aplicativo mesmo com ele fechado. A tela bloqueada mostra só a quantidade
        de avisos, nunca o assunto.
      </PageHeader>
      {error && <Notice>{error}</Notice>}
      <Section title="Situação">
        <p className="font-medium">
          {data.state_label}
          {data.simulated && " (Firebase fictício, para testes)"}
        </p>
        <div className="mt-2 space-y-1 text-sm text-muted">
          {data.project && <p>Projeto: {data.project}</p>}
          {data.sent_at && <p>Último envio aceito: {formatDate(data.sent_at)}</p>}
        </div>
        {data.error && (
          <div className="mt-3">
            <Notice>{data.error}</Notice>
          </div>
        )}
        {data.state && (
          <div className="mt-4 flex flex-wrap gap-2">
            {data.state === "pronto" && data.devices.length > 0 && (
              <Button
                disabled={data.testing}
                onClick={() => void act(() => api(`${PATH}/test`, "POST"))}
              >
                {data.testing ? "Enviando" : "Enviar aviso de teste"}
              </Button>
            )}
            <Button
              variant="danger"
              onClick={() => (leaving ? void disconnect() : setLeaving(true))}
              onBlur={() => setLeaving(false)}
            >
              {leaving ? "Confirmar: apagar chave e aparelhos" : "Desligar"}
            </Button>
          </div>
        )}
      </Section>

      {data.state && (
        <Section
          title="Aparelhos"
          note="Encerrar a sessão do aplicativo, em Sessões, também tira o aparelho desta lista."
        >
          {data.devices.length === 0 ? (
            <p className="text-sm text-muted">
              Nenhum. No aplicativo, abra Mais e ligue Avisar com o aplicativo fechado.
            </p>
          ) : (
            <ul className="divide-y divide-line border-y border-line text-sm">
              {data.devices.map((device) => (
                <li key={device.id} className="flex flex-wrap justify-between gap-x-6 py-2.5">
                  <span>{device.name}</span>
                  <span className="text-muted">Desde {formatDate(device.created_at)}</span>
                </li>
              ))}
            </ul>
          )}
        </Section>
      )}

      <FilesForm replacing={data.state !== ""} save={save} />
      {dialog}
    </div>
  );
}

function FilesForm({
  replacing,
  save,
}: {
  replacing: boolean;
  save: (files: { key: string; app: string }) => Promise<boolean>;
}) {
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const picked = (name: string) => (form.elements.namedItem(name) as HTMLInputElement).files?.[0];
    const [app, key] = [picked("app"), picked("key")];
    if (app && key && (await save({ app: await app.text(), key: await key.text() }))) form.reset();
  }

  return (
    <Section
      title={replacing ? "Trocar os arquivos" : "Configurar"}
      note="O Firebase é o serviço do Google que acorda o aplicativo. É gratuito. O Google sabe que um aviso chegou e quando, mas não o assunto."
    >
      <ol className="mb-4 max-w-2xl list-decimal space-y-1 pl-5 text-sm">
        <li>
          No{" "}
          <a
            href="https://console.firebase.google.com"
            target="_blank"
            rel="noreferrer"
            className="underline"
          >
            console do Firebase
          </a>
          , crie um projeto só para o Dephus, sem o Google Analytics.
        </li>
        <li>
          Adicione um aplicativo Android com o nome de pacote <code>app.dephus.dephus</code> e baixe
          o arquivo google-services.json.
        </li>
        <li>
          Em Configurações do projeto, Contas de serviço, gere uma nova chave privada. Apague o
          arquivo do computador depois de enviar: ele dá acesso ao projeto.
        </li>
      </ol>
      <form onSubmit={submit} className="max-w-xl space-y-4">
        <FileField name="app" label="Arquivo google-services.json" />
        <FileField name="key" label="Arquivo da chave privada" />
        <Button>Gravar</Button>
      </form>
    </Section>
  );
}

function FileField({ name, label }: { name: string; label: string }) {
  return (
    <label className="block text-sm font-medium">
      {label}
      <input
        type="file"
        name={name}
        accept="application/json,.json"
        required
        className="mt-1.5 block w-full text-sm font-normal text-muted file:mr-3 file:min-h-11 file:cursor-pointer file:rounded-lg file:border file:border-line file:bg-panel file:px-3 file:text-ink"
      />
    </label>
  );
}
