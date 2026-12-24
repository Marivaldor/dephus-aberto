"use client";

import { useState } from "react";

import { Section } from "@/components/ui/section";
import { Select } from "@/components/ui/select";
import type { Plan, PlanItem, PlanStatus } from "@/lib/api";
import { cn } from "@/lib/cn";
import { formatDay, localDay } from "@/lib/format";

type Props = { plan: Plan; onStatus: (item: string, status: PlanStatus) => void };

const VIEWS = { lista: "Lista", quadro: "Quadro", linha: "Linha do tempo" } as const;
const COLUMNS: [PlanStatus, string][] = [
  ["a-fazer", "A fazer"],
  ["fazendo", "Fazendo"],
  ["feita", "Feita"],
];
const PRIORITY = { alta: "Prioridade alta", media: "", baixa: "Prioridade baixa" };

const today = () => localDay(new Date().toISOString());

export function Views(props: Props) {
  const [view, setView] = useState<keyof typeof VIEWS>("lista");
  return (
    <Section title="Atividades">
      <div
        role="group"
        aria-label="Forma de ver"
        className="mb-4 inline-flex rounded-lg border border-line p-1"
      >
        {Object.entries(VIEWS).map(([key, label]) => (
          <button
            key={key}
            type="button"
            aria-pressed={view === key}
            onClick={() => setView(key as keyof typeof VIEWS)}
            className={cn(
              "min-h-9 cursor-pointer rounded-md px-3 text-sm",
              view === key ? "bg-accent-soft font-medium" : "text-muted hover:text-ink",
            )}
          >
            {label}
          </button>
        ))}
      </div>
      {view === "lista" && <List {...props} />}
      {view === "quadro" && <Board {...props} />}
      {view === "linha" && <Timeline plan={props.plan} />}
    </Section>
  );
}

function Facts({ plan, item }: { plan: Plan; item: PlanItem }) {
  const late = item.due && item.due < today() && plan.progress[item.id] !== "feita";
  const names = item.after.map((key) => plan.document.items.find((i) => i.id === key)?.title);
  return (
    <div className="text-sm text-muted">
      <p>
        {item.responsible || "Sem responsável"}.{" "}
        <span className={cn(late && "text-danger")}>
          {item.due ? `${late ? "Atrasada, prazo era" : "Prazo"} ${formatDay(item.due)}` : "Sem prazo"}
        </span>
        . {item.hours ? `${item.hours.toLocaleString("pt-BR")} h` : "Sem estimativa"}.{" "}
        {PRIORITY[item.priority] && `${PRIORITY[item.priority]}. `}
        {plan.tasks.includes(item.id) && "Já está nas tarefas."}
      </p>
      {names.length > 0 && <p>Depois de: {names.join(", ")}.</p>}
      {item.criterion && <p>Pronta quando: {item.criterion}</p>}
    </div>
  );
}

function StatusSelect({ plan, item, onStatus }: Props & { item: PlanItem }) {
  return (
    <Select
      label={`Situação de ${item.title}`}
      hideLabel
      value={plan.progress[item.id] ?? "a-fazer"}
      onChange={(event) => onStatus(item.id, event.target.value as PlanStatus)}
      className="h-10 w-auto text-sm"
    >
      {COLUMNS.map(([key, label]) => (
        <option key={key} value={key}>
          {label}
        </option>
      ))}
    </Select>
  );
}

function List({ plan, onStatus }: Props) {
  return (
    <div className="space-y-6">
      {plan.document.stages.map((stage) => {
        const items = plan.document.items.filter((item) => item.stage === stage.id);
        return (
          <section key={stage.id} aria-label={stage.title}>
            <h3 className="font-medium break-words">{stage.title}</h3>
            {stage.deliverable && (
              <p className="text-sm break-words text-muted">Entrega: {stage.deliverable}</p>
            )}
            <ul className="mt-2 divide-y divide-line border-y border-line">
              {items.length === 0 && (
                <li className="py-3 text-sm text-muted">Nenhuma atividade nesta etapa.</li>
              )}
              {items.map((item) => (
                <li key={item.id} className="flex flex-wrap items-start gap-x-4 gap-y-2 py-3">
                  <div className="min-w-0 flex-1 basis-56 break-words">
                    <p
                      className={cn(
                        plan.progress[item.id] === "feita" && "text-muted line-through",
                      )}
                    >
                      {item.title}
                    </p>
                    <Facts plan={plan} item={item} />
                  </div>
                  <StatusSelect plan={plan} item={item} onStatus={onStatus} />
                </li>
              ))}
            </ul>
          </section>
        );
      })}
    </div>
  );
}

function Board({ plan, onStatus }: Props) {
  return (
    <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
      {COLUMNS.map(([key, label]) => {
        const items = plan.document.items.filter(
          (item) => (plan.progress[item.id] ?? "a-fazer") === key,
        );
        return (
          <section key={key} aria-label={label} className="min-w-0">
            <h3 className="text-sm font-medium">
              {label} <span className="text-muted">({items.length})</span>
            </h3>
            <ul className="mt-2 space-y-2">
              {items.map((item) => (
                <li
                  key={item.id}
                  className="space-y-2 rounded-lg border border-line bg-panel p-3 break-words"
                >
                  <p className="font-medium">{item.title}</p>
                  <Facts plan={plan} item={item} />
                  <StatusSelect plan={plan} item={item} onStatus={onStatus} />
                </li>
              ))}
            </ul>
          </section>
        );
      })}
    </div>
  );
}

const DAY = 86_400_000;
const number = (day: string) => Date.parse(day) / DAY;

function Timeline({ plan }: { plan: Plan }) {
  const dated = plan.document.items.filter((item) => item.start || item.due);
  const undated = plan.document.items.filter((item) => !item.start && !item.due);
  const days = dated.flatMap((item) => [item.start, item.due]).filter((day) => day !== null);
  const first = Math.min(...days.map(number));
  const total = Math.max(...days.map(number)) - first + 1;
  const now = (number(today()) - first + 0.5) / total;
  const showNow = now >= 0 && now <= 1;

  return (
    <div>
      {dated.length === 0 && (
        <p className="text-muted">Nenhuma atividade tem data. Preencha início ou prazo ao editar.</p>
      )}
      {dated.length > 0 && (
        <>
          <div className="flex justify-between border-b border-line pb-1 text-sm text-muted">
            <span>{formatDay(days.reduce((a, b) => (a < b ? a : b)))}</span>
            <span>{formatDay(days.reduce((a, b) => (a > b ? a : b)))}</span>
          </div>
          <ul>
            {dated.map((item) => {
              const start = number(item.start ?? item.due!) - first;
              const end = number(item.due ?? item.start!) - first + 1;
              const done = plan.progress[item.id] === "feita";
              return (
                <li key={item.id} className="border-b border-line pt-2">
                  <div className="flex flex-wrap justify-between gap-x-4 text-sm">
                    <span className="min-w-0 break-words">
                      {item.title}
                      {done && <span className="text-muted"> (feita)</span>}
                    </span>
                    <span className="text-muted">
                      {item.start && item.due
                        ? `${formatDay(item.start)} a ${formatDay(item.due)}`
                        : item.due
                          ? `até ${formatDay(item.due)}, início em aberto`
                          : `desde ${formatDay(item.start!)}, prazo em aberto`}
                    </span>
                  </div>
                  <div aria-hidden className="relative h-7">
                    {showNow && (
                      <div
                        className="absolute inset-y-0 w-px bg-danger"
                        style={{ left: `${now * 100}%` }}
                      />
                    )}
                    <div
                      className={cn(
                        "absolute top-2 h-3 min-w-1.5 rounded-sm bg-accent",
                        done && "opacity-40",
                      )}
                      style={{
                        left: `${(start / total) * 100}%`,
                        width: `${((end - start) / total) * 100}%`,
                      }}
                    />
                  </div>
                </li>
              );
            })}
          </ul>
          {showNow && (
            <p className="mt-2 text-sm text-muted">A linha vermelha marca hoje.</p>
          )}
        </>
      )}
      {undated.length > 0 && (
        <p className="mt-4 text-sm break-words">
          Sem data: {undated.map((item) => item.title).join(", ")}.
        </p>
      )}
    </div>
  );
}
