"use client";

import { useCallback, useEffect, useState } from "react";

import { Button, Loading, Notice, PageHeader } from "@/components/ui";
import { auth, type Session } from "@/lib/api";
import { describeDevice, formatDate } from "@/lib/format";

export default function SessionsPage() {
  const [sessions, setSessions] = useState<Session[] | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(
    () =>
      auth.sessions().then(
        ({ data }) =>
          setSessions(
            data.toSorted(
              (a, b) =>
                Number(b.is_current) - Number(a.is_current) || b.last_seen_at - a.last_seen_at,
            ),
          ),
        (cause: Error) => setError(cause.message),
      ),
    [],
  );

  useEffect(() => {
    void load();
  }, [load]);

  async function end(ids: number[]) {
    setBusy(true);
    setError("");
    try {
      await auth.endSessions(ids);
      await load();
    } catch (cause) {
      setError((cause as Error).message);
    }
    setBusy(false);
  }

  const others = sessions?.filter((s) => !s.is_current) ?? [];

  return (
    <>
      <PageHeader title="Sessões">
        Aparelhos com acesso à sua conta. Encerre os que você não reconhece e troque a senha.
      </PageHeader>
      {error && <Notice>{error}</Notice>}
      {!sessions && !error && <Loading />}
      <ul className="divide-y divide-line border-y border-line">
        {sessions?.map((session) => (
          <li key={session.id} className="flex flex-wrap items-center justify-between gap-3 py-4">
            <div>
              <p className="font-medium">{describeDevice(session.user_agent)}</p>
              <p className="text-sm text-muted">
                IP {session.ip}, último uso em {formatDate(session.last_seen_at)}
              </p>
            </div>
            {session.is_current ? (
              <span className="rounded-md bg-accent-soft px-2.5 py-1 text-sm">Esta sessão</span>
            ) : (
              <Button variant="danger" disabled={busy} onClick={() => end([session.id])}>
                Encerrar
              </Button>
            )}
          </li>
        ))}
      </ul>
      {others.length > 1 && (
        <Button
          variant="danger"
          className="mt-5"
          disabled={busy}
          onClick={() => end(others.map((s) => s.id))}
        >
          Encerrar todas as outras
        </Button>
      )}
    </>
  );
}
