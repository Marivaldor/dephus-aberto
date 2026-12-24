"use client";

import { Plus } from "lucide-react";
import { type FormEvent, useState } from "react";

import { Button, Field } from "@/components/ui";
import { Section } from "@/components/ui/section";
import type { ResearchDetail } from "@/lib/api";

const MAX = 6;

/** Nada saiu para a internet até aqui. Só os textos marcados saem. */
export function Review({
  data,
  onApprove,
}: {
  data: ResearchDetail;
  onApprove: (searches: string[]) => Promise<boolean>;
}) {
  const [searches, setSearches] = useState(() =>
    data.searches.map(({ text }) => ({ text, on: true })),
  );
  const [busy, setBusy] = useState(false);
  const chosen = searches.filter(({ text, on }) => on && text.trim());
  const change = (position: number, changes: { text?: string; on?: boolean }) =>
    setSearches((now) => now.map((s, index) => (index === position ? { ...s, ...changes } : s)));

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    if (!(await onApprove(chosen.map(({ text }) => text.trim())))) setBusy(false);
  }

  return (
    <Section
      title="Confira as buscas"
      note="Estes textos serão enviados a um serviço de busca na internet. Ajuste ou desmarque o que não deve sair, como nomes de pessoas e dados internos."
    >
      <form onSubmit={submit} aria-label="Buscas" className="max-w-2xl space-y-3">
        {searches.map((search, position) => (
          <div key={position} className="flex items-center gap-3">
            <input
              type="checkbox"
              aria-label={`Incluir a busca ${position + 1}`}
              checked={search.on}
              onChange={(event) => change(position, { on: event.target.checked })}
              className="size-5 shrink-0 accent-(--accent)"
            />
            <input
              aria-label={`Busca ${position + 1}`}
              maxLength={300}
              value={search.text}
              onChange={(event) => change(position, { text: event.target.value })}
              className="h-11 min-w-0 flex-1 rounded-lg border border-line bg-panel px-3 text-base"
            />
          </div>
        ))}
        {data.links.length > 0 && (
          <div className="text-sm">
            <p>Também serão lidas as páginas que você indicou:</p>
            <ul className="list-disc pl-5 break-all">
              {data.links.map((link) => (
                <li key={link}>{link}</li>
              ))}
            </ul>
          </div>
        )}
        <div className="flex flex-wrap gap-2">
          <Button disabled={busy || (chosen.length === 0 && data.links.length === 0)}>
            Aprovar e pesquisar
          </Button>
          {searches.length < MAX && (
            <Button
              type="button"
              variant="outline"
              onClick={() => setSearches((now) => [...now, { text: "", on: true }])}
            >
              <Plus className="size-4" aria-hidden />
              Adicionar busca
            </Button>
          )}
        </div>
      </form>
    </Section>
  );
}

export function Limits({
  data,
  onResume,
}: {
  data: ResearchDetail;
  onResume: (limits: { budget_usd: string; minutes: number }) => Promise<boolean>;
}) {
  const [budget, setBudget] = useState(data.budget_usd);
  const [minutes, setMinutes] = useState(String(data.minutes));
  return (
    <div className="print:hidden">
      <Section
        title="Continuar"
        note="Retoma de onde parou. O que já foi buscado e lido não é cobrado de novo. O limite é o total da pesquisa, contando o que já foi gasto."
      >
        <form
          aria-label="Continuar a pesquisa"
          onSubmit={(event) => {
            event.preventDefault();
            void onResume({ budget_usd: budget, minutes: Number(minutes) });
          }}
          className="grid max-w-2xl items-end gap-3 sm:grid-cols-[1fr_1fr_auto]"
        >
          <Field
            label="Limite de gasto (US$)"
            type="number"
            required
            min={0.05}
            max={20}
            step={0.05}
            value={budget}
            onChange={(event) => setBudget(event.target.value)}
          />
          <Field
            label="Mais quantos minutos"
            type="number"
            required
            min={1}
            max={240}
            value={minutes}
            onChange={(event) => setMinutes(event.target.value)}
          />
          <Button className="min-h-11">
            {data.status === "falhou" ? "Tentar de novo" : "Retomar"}
          </Button>
        </form>
      </Section>
    </div>
  );
}
