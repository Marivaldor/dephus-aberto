import { createContext, useContext, useEffect, useState } from "react";

import { api } from "@/lib/api";

export type Status = { unread: number; pending: number; stopped_at: string | null };

const CHANGED = "dephus:status";

/** Pede ao menu que atualize os contadores logo, sem esperar a próxima consulta. */
export const refreshStatus = () => window.dispatchEvent(new Event(CHANGED));

export function useStatus(enabled: boolean) {
  const [status, setStatus] = useState<Status | null>(null);
  useEffect(() => {
    if (!enabled) return;
    let current = true;
    const load = () => {
      if (document.hidden) return;
      api<Status>("/api/v1/status").then(
        (value) => current && setStatus(value),
        () => undefined, // falha momentânea: os contadores ficam como estavam
      );
    };
    load();
    const timer = setInterval(load, 15_000);
    window.addEventListener(CHANGED, load);
    document.addEventListener("visibilitychange", load);
    return () => {
      current = false;
      clearInterval(timer);
      window.removeEventListener(CHANGED, load);
      document.removeEventListener("visibilitychange", load);
    };
  }, [enabled]);
  return status;
}

export const StatusContext = createContext<Status | null>(null);

/** Os contadores que o menu já lê, para outras partes da tela. */
export const useCurrentStatus = () => useContext(StatusContext);
