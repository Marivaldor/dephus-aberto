import { useCallback, useEffect, useRef, useState } from "react";

import { api } from "@/lib/api";

/** Lê um endereço da API e oferece `act` para alterar algo e reler em seguida. */
export function useLoad<T>(path: string) {
  const [loaded, setLoaded] = useState<{ path: string; data: T } | null>(null);
  const [error, setError] = useState("");
  const asked = useRef(0);
  const shown = useRef(0);

  // Uma leitura mais antiga que responde por último não desfaz na tela o que acabou de mudar.
  const reload = useCallback(() => {
    const turn = ++asked.current;
    return api<T>(path).then(
      (data) => {
        if (turn < shown.current) return;
        shown.current = turn;
        setLoaded({ path, data });
      },
      (cause: Error) => setError(cause.message),
    );
  }, [path]);

  useEffect(() => {
    let current = true;
    api<T>(path).then(
      (data) => current && setLoaded({ path, data }),
      (cause: Error) => current && setError(cause.message),
    );
    return () => {
      current = false;
    };
  }, [path]);

  const act = useCallback(
    async (action: () => Promise<unknown>) => {
      setError("");
      try {
        const result = await action();
        await reload();
        return result !== false;
      } catch (cause) {
        setError((cause as Error).message);
        return false;
      }
    },
    [reload],
  );

  return { data: loaded?.path === path ? loaded.data : null, error, reload, act };
}

/** Relê enquanto `active`, com a aba visível. */
export function usePolling(active: boolean | undefined, reload: () => unknown, time = 2000) {
  useEffect(() => {
    if (!active) return;
    const timer = setInterval(() => !document.hidden && void reload(), time);
    return () => clearInterval(timer);
  }, [active, reload, time]);
}

/** Verdadeiro por alguns segundos depois de `start`: uma leitura pedida termina em outro processo. */
export function useWaiting(time = 20_000) {
  const [until, setUntil] = useState(0);
  useEffect(() => {
    if (!until) return;
    const timer = setTimeout(() => setUntil(0), time);
    return () => clearTimeout(timer);
  }, [until, time]);
  return [until > 0, useCallback(() => setUntil(Date.now()), [])] as const;
}
