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
