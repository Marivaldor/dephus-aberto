import { api } from "@/lib/api";

const pause = (time: number) => new Promise((resolve) => setTimeout(resolve, time));

/** Pede um rascunho à IA e espera ficar pronto. Nada é gravado: quem chama preenche o editor. */
export async function requestDraft<T extends object>(start: string, read: string, text: string) {
  const { id } = await api<{ id: string }>(start, "POST", { text });
  const deadline = Date.now() + 180_000;
  while (true) {
    await pause(1500);
    const state = await api<{ status: string; error?: string } & Partial<T>>(`${read}/${id}`);
    if (state.status === "pronto") return state as T;
    if (state.error) throw new Error(state.error);
    if (Date.now() > deadline) throw new Error("A IA demorou demais. Tente de novo.");
  }
}
