import { useCallback, useEffect, useState } from "react";

import { api } from "@/lib/api";

/** Lê um endereço da API e oferece `act` para alterar algo e reler em seguida. */
export function useLoad<T>(path: string) {
  const [loaded, setLoaded] = useState<{ path: string; data: T } | null>(null);
  const [error, setError] = useState("");

  const reload = useCallback(
    () =>
      api<T>(path).then(
        (data) => setLoaded({ path, data }),
        (cause: Error) => setError(cause.message),
      ),
    [path],
  );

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
