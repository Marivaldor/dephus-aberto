"use client";

import { type ChangeEvent, useCallback, useEffect, useState } from "react";

import { Button, Notice } from "@/components/ui";
import { Select } from "@/components/ui/select";
import { api, type ChatGPTPlan } from "@/lib/api";

const PATH = "/api/v1/ai/chatgpt";

/** Conexão com o plano do ChatGPT. O login roda no computador do dono e chega por arquivo. */
export function ChatGPTPlanSection({
  run,
  onChange,
}: {
  run: (action: () => Promise<unknown>) => Promise<boolean>;
  onChange: () => Promise<unknown>;
}) {
  const [plan, setPlan] = useState<ChatGPTPlan | null>(null);
  const [message, setMessage] = useState<{ tone?: "warn"; text: string } | null>(null);

  const load = useCallback(
    () =>
      api<ChatGPTPlan>(PATH).then(setPlan, (cause: Error) => setMessage({ text: cause.message })),
    [],
  );
  useEffect(() => {
    void load();
  }, [load]);

  async function send(method: string, body?: object, done?: (plan: ChatGPTPlan) => string) {
    setMessage(null);
    try {
      let answer: ChatGPTPlan | undefined;
      await run(async () => {
        answer = await api<ChatGPTPlan>(PATH, method, body);
      });
      if (!answer) return;
      setPlan(answer);
      const text = answer.notice || done?.(answer);
      if (text) setMessage({ tone: "warn", text });
      await onChange();
    } catch (cause) {
      setMessage({ text: (cause as Error).message });
    }
  }

  async function importFile(event: ChangeEvent<HTMLInputElement>) {
    const input = event.target;
    const file = input.files?.[0];
    if (!file) return;
    let data: object;
    try {
      data = JSON.parse(await file.text());
    } catch {
      setMessage({ text: "Este arquivo não é o que o programa de conexão gera." });
      return;
    } finally {
      input.value = "";
    }
    await send(
      "POST",
      data,
      () =>
        "Conectado. As conversas atendidas por este modelo consomem o seu plano do ChatGPT. Apague o arquivo importado.",
    );
  }

  const command =
    plan &&
    `python conectar_chatgpt.py --host-id ${plan.host_id}` +
      (plan.client_id ? ` --client-id ${plan.client_id}` : "");

  return (
    <section aria-label="Plano do ChatGPT">
      <h2 className="font-semibold">Plano do ChatGPT</h2>
      <p className="mt-1 max-w-2xl text-sm text-muted">
        Usa a franquia do seu plano Plus ou Pro, sem gastar saldo de API. Atende só às conversas que
        você inicia: sugestões de memória e tarefas de fundo não usam o plano.{" "}
        <a
          href="https://help.openai.com/en/articles/20001542-using-your-chatgpt-plan-in-other-apps-and-sites"
          target="_blank"
          rel="noreferrer"
          className="underline"
        >
          Como funciona na OpenAI
        </a>
      </p>
      <div className="mt-4 max-w-2xl space-y-4">
        {message && <Notice tone={message.tone}>{message.text}</Notice>}
        {plan?.connected && (
          <>
            <p className="text-sm">
              Usando o plano do ChatGPT{plan.email && ` de ${plan.email}`}.{" "}
              <a
                href="https://chatgpt.com/settings/usage"
                target="_blank"
                rel="noreferrer"
                className="underline"
              >
                Gerenciar uso
              </a>
            </p>
            <Select
              label="Modelo do plano"
              value={plan.model}
              onChange={(e) => send("PATCH", { model: e.target.value })}
            >
              {plan.models.map((m) => (
                <option key={m.slug} value={m.slug}>
                  {m.label}
                </option>
              ))}
            </Select>
            <div className="flex flex-wrap gap-2">
              <Button variant="outline" onClick={() => send("PATCH", {})}>
                Atualizar lista de modelos
              </Button>
              <Button
                variant="danger"
                onClick={() =>
                  send("DELETE", undefined, (answer) =>
                    answer.revoked
                      ? "Desconectado. A OpenAI confirmou o encerramento."
                      : "Os dados foram apagados daqui, mas a OpenAI não confirmou. Encerre também nas configurações do ChatGPT.",
                  )
                }
              >
                Desconectar
              </Button>
            </div>
          </>
        )}
        {plan && !plan.connected && (
          <ol className="list-decimal space-y-3 pl-5 text-sm">
            <li>
              No seu computador,{" "}
              <a href="/conectar_chatgpt.py" download className="underline">
                baixe o programa de conexão
              </a>
              . Ele precisa do Python 3.10 ou mais novo.
            </li>
            <li>
              Na pasta do arquivo, rode o comando abaixo e entre na página da OpenAI que se abrir:
              <code className="mt-2 block overflow-x-auto rounded-md border border-line p-3 text-xs whitespace-nowrap">
                {command}
              </code>
            </li>
            <li>
              <label className="block">
                Importe o arquivo conexao-chatgpt.json e depois apague-o:
                <input
                  type="file"
                  accept="application/json,.json"
                  onChange={importFile}
                  className="mt-2 block w-full text-sm"
                />
              </label>
            </li>
          </ol>
        )}
      </div>
    </section>
  );
}
