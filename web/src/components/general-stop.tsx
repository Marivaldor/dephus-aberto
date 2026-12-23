"use client";

import { OctagonX } from "lucide-react";
import { useState } from "react";

import { useSensitiveAction } from "@/components/confirm-code";
import { Button, Notice } from "@/components/ui";
import { api } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { refreshStatus } from "@/lib/status";

/** Parar pede só uma confirmação na tela. Retomar pede o segundo fator. */
export function StopButton() {
  const [asking, setAsking] = useState(false);
  const [failed, setFailed] = useState("");

  async function stop() {
    if (!asking) return setAsking(true);
    setAsking(false);
    setFailed("");
    try {
      await api("/api/v1/stop", "POST");
    } catch (cause) {
      setFailed((cause as Error).message);
    }
    refreshStatus();
  }

  return (
    <>
      <Button variant="danger" onClick={stop} onBlur={() => setAsking(false)}>
        <OctagonX className="size-4" aria-hidden />
        {asking ? "Confirmar parada" : "Parar tudo"}
      </Button>
      {failed && <Notice>{failed}</Notice>}
    </>
  );
}

export function StoppedBanner({ since }: { since: string }) {
  const { run, dialog } = useSensitiveAction();
  const [error, setError] = useState("");

  async function resume() {
    setError("");
    try {
      await run(() => api("/api/v1/stop", "DELETE"));
    } catch (cause) {
      setError((cause as Error).message);
    }
    refreshStatus();
  }

  return (
    <div
      role="status"
      className="mb-6 flex flex-wrap items-center gap-3 rounded-lg border border-danger px-4 py-3 text-sm"
    >
      <p className="min-w-0 flex-1 basis-64">
        <strong className="font-semibold text-danger">Parada geral ativa</strong> desde{" "}
        {formatDate(since)}. Monitoramento, avisos, ações e sugestões estão suspensos. O chat
        continua.
      </p>
      <Button variant="outline" onClick={resume}>
        Retomar
      </Button>
      {error && <Notice>{error}</Notice>}
      {dialog}
    </div>
  );
}
