"use client";

import { RefreshCw } from "lucide-react";
import Link from "next/link";
import { type FormEvent, useState } from "react";

import { Button, Field, Loading, Notice } from "@/components/ui";
import { Section } from "@/components/ui/section";
import { api, type Briefing, type BriefingItem, type BriefingSettings } from "@/lib/api";
import { formatDate, formatTime } from "@/lib/format";
import { useLoad } from "@/lib/use-load";

const PATH = "/api/v1/briefing";
const NATURES = { confirmado: "", inferencia: "Inferência", sugestao: "Sugestão" };

export function DailyBriefing() {
  const { data, error, act } = useLoad<Briefing>(PATH);
  const [busy, setBusy] = useState(false);
  const today = data?.today;
  const gaps = today?.sources.filter((s) => s.state !== "ok" && s.state !== "vazia") ?? [];

  async function generate() {
    setBusy(true);
    await act(() => api(PATH, "POST"));
    setBusy(false);
  }

  return (
    <Section title="Resumo do dia">
      {error && <Notice>{error}</Notice>}
      {!data && !error && <Loading />}
      {data && (
        <div className="space-y-5">
          <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
            <Button variant="outline" disabled={busy} onClick={generate}>
              <RefreshCw className="size-4" aria-hidden />
              {today ? "Atualizar resumo" : "Gerar resumo de hoje"}
            </Button>
            <p className="text-sm text-muted">
              {today && `Atualizado em ${formatDate(today.generated_at)}. `}
              {data.settings.enabled
                ? `Automático às ${data.settings.time.slice(0, 5)}. `
                : "Automático desligado. "}
              <Link href="/monitoramento#resumo" className="underline">
                Configurar
              </Link>
            </p>
          </div>
          {gaps.map((source) => (
            <Notice key={source.key} tone="warn">
              {source.label}: {source.state === "indisponivel" ? "indisponível" : "desatualizada"}.{" "}
              {source.detail}
            </Notice>
          ))}
          {today?.sections.length === 0 && (
            <p className="text-muted">Nada exige a sua atenção hoje nas fontes consultadas.</p>
          )}
          {today?.sections.map((section) => (
            <div key={section.key}>
              <h3 className="text-sm font-medium">{section.label}</h3>
              <ul className="mt-1 divide-y divide-line border-y border-line">
                {section.items.map((item) => (
                  <Item key={item.id} item={item} />
                ))}
              </ul>
            </div>
          ))}
          {!!today?.free.length && (
            <p className="text-sm">
              <span className="font-medium">Intervalos livres no expediente:</span>{" "}
              {today.free.map(([a, b]) => `${formatTime(a)} às ${formatTime(b)}`).join(", ")}
            </p>
          )}
          {today && (
            <details className="text-sm text-muted">
              <summary className="cursor-pointer py-1">Fontes consultadas</summary>
              <ul className="mt-1 space-y-1">
                {today.sources.map((source) => (
                  <li key={source.key}>
                    {source.label}: {STATES[source.state]}, leitura em {formatDate(source.read_at)}
                  </li>
                ))}
              </ul>
            </details>
          )}
        </div>
      )}
    </Section>
  );
}

const STATES = {
  ok: "com dados",
  vazia: "sem itens",
  indisponivel: "indisponível",
  desatualizada: "desatualizada",
};

function Item({ item }: { item: BriefingItem }) {
  const nature = NATURES[item.nature];
  return (
    <li className="py-3">
      <Link href={item.link} className="break-words hover:underline">
        {item.title}
      </Link>
      <p className="break-words text-sm text-muted">
        {nature && <span className="font-medium">{nature}. </span>}
        {item.detail}
      </p>
      {item.related.length > 0 && (
        <div className="mt-1 text-sm">
          <p className="text-muted">Pode estar relacionado, por palavras em comum:</p>
          <ul className="ml-4 list-disc">
            {item.related.map((other) => (
              <li key={other.text} className="break-words">
                <Link href={other.link} className="underline">
                  {other.text}
                </Link>
              </li>
            ))}
          </ul>
        </div>
      )}
    </li>
  );
}

export function BriefingSchedule() {
  const { data, error, act } = useLoad<Briefing>(PATH);
  return (
    <div id="resumo">
      <Section
        title="Resumo do dia"
        note="Reúne agenda, tarefas, aprovações e decisões uma vez por dia. Só lê: nunca cria compromissos nem altera tarefas."
      >
        {error && <Notice>{error}</Notice>}
        {data && <Schedule key={JSON.stringify(data.settings)} settings={data.settings} act={act} />}
      </Section>
    </div>
  );
}

function Schedule({
  settings,
  act,
}: {
  settings: BriefingSettings;
  act: (action: () => Promise<unknown>) => Promise<boolean>;
}) {
  const [form, setForm] = useState({
    time: settings.time.slice(0, 5),
    work_start: settings.work_start.slice(0, 5),
    work_end: settings.work_end.slice(0, 5),
  });
  const save = (body: object) => act(() => api(`${PATH}/settings`, "PATCH", body));
  const fields = [
    ["time", "Horário do resumo"],
    ["work_start", "Expediente começa"],
    ["work_end", "Expediente termina"],
  ] as const;

  return (
    <div className="space-y-4">
      <label className="flex w-fit cursor-pointer items-center gap-3">
        <input
          type="checkbox"
          checked={settings.enabled}
          onChange={(event) => save({ enabled: event.target.checked })}
          className="size-5 shrink-0 accent-(--accent)"
        />
        Gerar e avisar automaticamente todos os dias
      </label>
      <form
        onSubmit={(event: FormEvent) => {
          event.preventDefault();
          void save(form);
        }}
        className="grid max-w-2xl gap-4 sm:grid-cols-3"
      >
        {fields.map(([key, label]) => (
          <Field
            key={key}
            label={label}
            type="time"
            required
            value={form[key]}
            onChange={(event) => setForm({ ...form, [key]: event.target.value })}
          />
        ))}
        <Button className="w-fit">Salvar horários</Button>
      </form>
    </div>
  );
}
