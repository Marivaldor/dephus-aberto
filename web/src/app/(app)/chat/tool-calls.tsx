"use client";

import { useState } from "react";

import { useSensitiveAction } from "@/components/confirm-code";
import { Button, Notice } from "@/components/ui";
import { type ActionRequest, api, type ToolCall } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { refreshStatus } from "@/lib/status";

/** Propostas ficam sempre à vista. As consultas ficam recolhidas, com o que foi lido. */
export function ToolCalls({ calls, reload }: { calls: ToolCall[]; reload: () => Promise<void> }) {
  // Dois pedidos iguais viram uma proposta só.
  const actions = new Map(calls.flatMap((c) => (c.action ? [[c.action.id, c.action]] : [])));
  return (
    <div className="space-y-3">
      {[...actions.values()].map((action) => (
        <Proposal key={action.id} action={action} reload={reload} />
      ))}
      {calls.map(
        (call) =>
          call.options.length > 0 && <Options key={call.id} call={call} reload={reload} />,
      )}
      <details className="text-xs text-muted">
        <summary className="cursor-pointer">Ferramentas usadas: {calls.length}</summary>
        <ul className="mt-2 space-y-3 border-l border-line pl-3">
          {calls.map((call) => (
            <li key={call.id} className="space-y-1 wrap-anywhere">
              <p>
                <span className="font-medium text-ink">{call.label}</span>
                {call.ok ? "" : ", recusada"}
              </p>
              {call.arguments !== "{}" && <pre className="whitespace-pre-wrap">{call.arguments}</pre>}
              <pre className="max-h-60 overflow-y-auto whitespace-pre-wrap">{call.result}</pre>
            </li>
          ))}
        </ul>
      </details>
    </div>
  );
}

/** Pedido com mais de um sentido: nada acontece até o dono tocar em uma opção. */
function Options({ call, reload }: { call: ToolCall; reload: () => Promise<void> }) {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function choose(option: number) {
    setBusy(true);
    setError("");
    try {
      await api(`/api/v1/tool-calls/${call.id}/choose`, "POST", { option });
      await reload();
      setTimeout(() => void reload(), 2000); // a execução acontece em outro processo
    } catch (cause) {
      setError((cause as Error).message);
    }
    refreshStatus();
    setBusy(false);
  }

  return (
    <section aria-label="Escolha uma opção" className="space-y-3 rounded-xl border border-line p-4">
      <div>
        <p className="font-medium">Qual destas opções?</p>
        <p className="text-sm text-muted">Nada muda até você tocar em uma. Tocar confirma.</p>
      </div>
      <ul className="space-y-2">
        {call.options.map(([title, ...lines], option) => (
          <li key={option}>
            <button
              type="button"
              disabled={busy}
              onClick={() => void choose(option)}
              className="w-full cursor-pointer rounded-lg border border-line bg-panel px-3 py-2 text-left text-sm wrap-anywhere hover:border-accent disabled:opacity-55"
            >
              <span className="block font-medium">{title}</span>
              {lines.map((line) => (
                <span key={line} className="block text-muted">
                  {line}
                </span>
              ))}
            </button>
          </li>
        ))}
      </ul>
      {error && <Notice>{error}</Notice>}
    </section>
  );
}

function Proposal({ action, reload }: { action: ActionRequest; reload: () => Promise<void> }) {
  const { run, dialog } = useSensitiveAction();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const pending = action.status === "pendente";

  async function decide(verb: "approve" | "reject") {
    setBusy(true);
    setError("");
    try {
      await run(() =>
        api(`/api/v1/actions/${action.id}/${verb}`, "POST", { fingerprint: action.fingerprint }),
      );
      await reload();
      // A execução acontece em outro processo, logo depois da aprovação.
      if (verb === "approve") setTimeout(() => void reload(), 2000);
    } catch (cause) {
      setError((cause as Error).message);
    }
    refreshStatus();
    setBusy(false);
  }

  return (
    <section aria-label={action.summary} className="space-y-3 rounded-xl border border-line p-4">
      <div>
        <p className="font-medium wrap-anywhere">{action.summary}</p>
        <p className="text-sm text-muted">
          {pending
            ? `Aguarda sua aprovação até ${formatDate(action.expires_at)}`
            : `${action.status_label}. ${action.result}`}
        </p>
      </div>
      {pending && (
        <>
          <ul className="list-disc space-y-0.5 pl-5 text-sm wrap-anywhere">
            {action.preview.map((line, position) => (
              <li key={position} className="whitespace-pre-wrap">
                {line}
              </li>
            ))}
          </ul>
          {action.external && (
            <Notice tone="warn">
              Sai do Dephus: estes dados vão para outro sistema, em seu nome, e outras pessoas podem ver.
            </Notice>
          )}
          <div className="flex gap-2">
            <Button disabled={busy} onClick={() => decide("approve")}>
              Aprovar
            </Button>
            <Button variant="outline" disabled={busy} onClick={() => decide("reject")}>
              Recusar
            </Button>
          </div>
        </>
      )}
      {error && <Notice>{error}</Notice>}
      {dialog}
    </section>
  );
}
