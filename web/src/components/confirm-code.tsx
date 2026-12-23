"use client";

import { type FormEvent, useCallback, useEffect, useRef, useState } from "react";

import { Button, CodeField } from "@/components/ui";
import { ApiError, auth } from "@/lib/api";

type Pending = { retry: () => Promise<void>; cancel: () => void };

/**
 * Executa uma ação sensível. Se o servidor pedir confirmação recente do segundo fator,
 * abre o diálogo, confirma o código e repete a ação. Resolve com false se for cancelada.
 */
export function useSensitiveAction() {
  const [pending, setPending] = useState<Pending | null>(null);

  const run = useCallback(async (action: () => Promise<unknown>): Promise<boolean> => {
    try {
      await action();
      return true;
    } catch (error) {
      if (!(error instanceof ApiError) || error.code !== "reauthentication_required") throw error;
    }
    return new Promise((resolve, reject) => {
      setPending({
        retry: async () => {
          setPending(null);
          await action().then(() => resolve(true), reject);
        },
        cancel: () => {
          setPending(null);
          resolve(false);
        },
      });
    });
  }, []);

  return { run, dialog: pending && <ConfirmDialog pending={pending} /> };
}

function ConfirmDialog({ pending }: { pending: Pending }) {
  const ref = useRef<HTMLDialogElement>(null);
  const [code, setCode] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => ref.current?.showModal(), []);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    try {
      await auth.confirmCode(code.trim());
    } catch (cause) {
      const wrong = cause instanceof ApiError && cause.status === 400;
      setError(
        wrong
          ? "Código incorreto ou já utilizado. Aguarde o próximo código no aplicativo."
          : (cause as Error).message,
      );
      setBusy(false);
      return;
    }
    await pending.retry();
  }

  return (
    <dialog
      ref={ref}
      onCancel={(event) => {
        event.preventDefault();
        pending.cancel();
      }}
      aria-labelledby="confirm-title"
      className="m-auto w-[min(26rem,calc(100vw-2rem))] rounded-xl border border-line bg-panel p-6 text-ink"
    >
      <form onSubmit={submit} className="space-y-4">
        <div>
          <h2 id="confirm-title" className="text-lg font-semibold">
            Confirme que é você
          </h2>
          <p className="mt-1 text-sm text-muted">
            Esta alteração muda uma regra de segurança. A confirmação vale por cinco minutos.
          </p>
        </div>
        <CodeField autoFocus value={code} onChange={(e) => setCode(e.target.value)} error={error} />
        <div className="flex justify-end gap-2">
          <Button type="button" variant="outline" onClick={pending.cancel}>
            Cancelar
          </Button>
          <Button disabled={busy}>Confirmar alteração</Button>
        </div>
      </form>
    </dialog>
  );
}
