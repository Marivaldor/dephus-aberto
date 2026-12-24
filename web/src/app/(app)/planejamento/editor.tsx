"use client";

import { Plus, Trash2 } from "lucide-react";
import { type FormEvent, useEffect, useState } from "react";

import { Button, Field, Notice, PageHeader } from "@/components/ui";
import { Area } from "@/components/ui/area";
import { Section } from "@/components/ui/section";
import { Select } from "@/components/ui/select";
import type { PlanDocument, PlanItem } from "@/lib/api";

function nextId(prefix: string, used: { id: string }[]) {
  let number = used.length + 1;
  while (used.some((part) => part.id === `${prefix}${number}`)) number += 1;
  return `${prefix}${number}`;
}

const without = <T,>(list: T[], position: number) => list.filter((_, index) => index !== position);

const merge = <T,>(list: T[], position: number, changes: Partial<T>) =>
  list.map((part, index) => (index === position ? { ...part, ...changes } : part));

export function Editor({
  heading,
  title: initialTitle,
  document: initial,
  onSave,
  onClose,
}: {
  heading: string;
  title: string;
  document: PlanDocument;
  onSave: (title: string, document: PlanDocument) => Promise<void>;
  onClose: () => void;
}) {
  const [title, setTitle] = useState(initialTitle);
  const [plan, setPlan] = useState(initial);
  // Em texto corrido, para não perder a linha que ainda está sendo escrita.
  const [criteria, setCriteria] = useState(initial.criteria.join("\n"));
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  // O editor troca a tela no lugar: sem isto, abriria na altura do botão clicado.
  useEffect(() => {
    window.scrollTo(0, 0);
  }, []);

  const change = (changes: Partial<PlanDocument>) => setPlan((now) => ({ ...now, ...changes }));

  function removeItem(position: number) {
    const gone = plan.items[position].id;
    change({
      items: without(plan.items, position).map((item) => ({
        ...item,
        after: item.after.filter((key) => key !== gone),
      })),
    });
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    const unnamed = plan.items.findIndex((item) => !item.title.trim());
    if (unnamed >= 0) {
      setError(`Dê um nome à atividade ${unnamed + 1} ou remova.`);
      return;
    }
    setBusy(true);
    setError("");
    const lines = criteria.split("\n").map((line) => line.trim());
    try {
      await onSave(title, { ...plan, criteria: lines.filter(Boolean) });
    } catch (cause) {
      setError((cause as Error).message);
      setBusy(false);
    }
  }

  return (
    <>
      <PageHeader title={heading}>
        Deixe em branco o que ainda não souber. Responsáveis e datas em aberto continuam em aberto.
      </PageHeader>
      <form onSubmit={submit} aria-label="Plano" className="max-w-3xl space-y-9">
        <div className="space-y-4">
          <Field
            label="Nome do plano"
            required
            maxLength={160}
            value={title}
            onChange={(event) => setTitle(event.target.value)}
          />
          <Area
            label="Objetivo"
            maxLength={2000}
            value={plan.goal}
            onChange={(event) => change({ goal: event.target.value })}
          />
          <Area
            label="Como saber que terminou"
            hint="Um critério por linha."
            value={criteria}
            onChange={(event) => setCriteria(event.target.value)}
          />
          <div className="max-w-60">
            <Field
              label="Horas de trabalho por dia útil"
              type="number"
              min={0.5}
              max={12}
              step={0.5}
              required
              value={plan.capacity}
              onChange={(event) => change({ capacity: Number(event.target.value) })}
            />
          </div>
        </div>

        <Section title="Etapas">
          <ul className="mb-3 space-y-3">
            {plan.stages.map((stage, position) => (
              <li key={stage.id} className="grid items-end gap-3 sm:grid-cols-[1fr_1fr_auto]">
                <Field
                  label={`Etapa ${position + 1}`}
                  required
                  maxLength={200}
                  value={stage.title}
                  onChange={(event) =>
                    change({ stages: merge(plan.stages, position, { title: event.target.value }) })
                  }
                />
                <Field
                  label="O que fica pronto"
                  maxLength={500}
                  value={stage.deliverable}
                  onChange={(event) =>
                    change({
                      stages: merge(plan.stages, position, { deliverable: event.target.value }),
                    })
                  }
                />
                <Button
                  type="button"
                  variant="danger"
                  className="min-h-11 justify-self-start"
                  aria-label={`Remover etapa ${position + 1}`}
                  disabled={
                    plan.stages.length === 1 || plan.items.some((item) => item.stage === stage.id)
                  }
                  title="Só uma etapa sem atividades pode ser removida"
                  onClick={() => change({ stages: without(plan.stages, position) })}
                >
                  <Trash2 className="size-4" aria-hidden />
                </Button>
              </li>
            ))}
          </ul>
          <Button
            type="button"
            variant="outline"
            onClick={() =>
              change({
                stages: [
                  ...plan.stages,
                  { id: nextId("e", plan.stages), title: "", deliverable: "" },
                ],
              })
            }
          >
            <Plus className="size-4" aria-hidden />
            Adicionar etapa
          </Button>
        </Section>

        <Section title="Atividades">
          <ul className="mb-3 divide-y divide-line border-y border-line">
            {plan.items.length === 0 && (
              <li className="py-4 text-muted">Nenhuma atividade ainda.</li>
            )}
            {plan.items.map((item, position) => (
              <ItemFields
                key={item.id}
                item={item}
                position={position}
                plan={plan}
                onChange={(changes) => change({ items: merge(plan.items, position, changes) })}
                onRemove={() => removeItem(position)}
              />
            ))}
          </ul>
          <Button
            type="button"
            variant="outline"
            onClick={() =>
              change({
                items: [
                  ...plan.items,
                  {
                    id: nextId("a", plan.items),
                    stage: plan.items.at(-1)?.stage ?? plan.stages[0].id,
                    title: "",
                    responsible: "",
                    hours: null,
                    start: null,
                    due: null,
                    priority: "media",
                    after: [],
                    criterion: "",
                  },
                ],
              })
            }
          >
            <Plus className="size-4" aria-hidden />
            Adicionar atividade
          </Button>
        </Section>

        <Section title="Riscos">
          <ul className="mb-3 space-y-3">
            {plan.risks.map((risk, position) => (
              <li key={position} className="grid items-end gap-3 sm:grid-cols-[1fr_1fr_auto]">
                <Field
                  label={`Risco ${position + 1}`}
                  required
                  maxLength={200}
                  value={risk.title}
                  onChange={(event) =>
                    change({ risks: merge(plan.risks, position, { title: event.target.value }) })
                  }
                />
                <Field
                  label="O que fazer se acontecer"
                  maxLength={500}
                  value={risk.response}
                  onChange={(event) =>
                    change({ risks: merge(plan.risks, position, { response: event.target.value }) })
                  }
                />
                <Button
                  type="button"
                  variant="danger"
                  className="min-h-11 justify-self-start"
                  aria-label={`Remover risco ${position + 1}`}
                  onClick={() => change({ risks: without(plan.risks, position) })}
                >
                  <Trash2 className="size-4" aria-hidden />
                </Button>
              </li>
            ))}
          </ul>
          <Button
            type="button"
            variant="outline"
            onClick={() => change({ risks: [...plan.risks, { title: "", response: "" }] })}
          >
            <Plus className="size-4" aria-hidden />
            Adicionar risco
          </Button>
        </Section>

        {error && <Notice>{error}</Notice>}
        <div className="flex flex-wrap gap-2">
          <Button disabled={busy}>Salvar plano</Button>
          <Button type="button" variant="outline" onClick={onClose}>
            Cancelar
          </Button>
        </div>
      </form>
    </>
  );
}

function ItemFields({
  item,
  position,
  plan,
  onChange,
  onRemove,
}: {
  item: PlanItem;
  position: number;
  plan: PlanDocument;
  onChange: (changes: Partial<PlanItem>) => void;
  onRemove: () => void;
}) {
  const [open, setOpen] = useState(!item.title);
  const name = item.title || `Atividade ${position + 1}`;
  const others = plan.items.filter((other) => other.id !== item.id && other.title);
  return (
    <li>
      <details open={open} onToggle={(event) => setOpen(event.currentTarget.open)}>
        <summary className="cursor-pointer py-3 font-medium break-words">{name}</summary>
        <div role="group" aria-label={name} className="space-y-4 pb-5">
          <Field
            label="Nome da atividade"
            maxLength={200}
            value={item.title}
            onChange={(event) => onChange({ title: event.target.value })}
          />
          <div className="grid gap-3 sm:grid-cols-3">
            <Select
              label="Etapa"
              value={item.stage}
              onChange={(event) => onChange({ stage: event.target.value })}
            >
              {plan.stages.map((stage, index) => (
                <option key={stage.id} value={stage.id}>
                  {stage.title || `Etapa ${index + 1}`}
                </option>
              ))}
            </Select>
            <Field
              label="Responsável"
              maxLength={120}
              value={item.responsible}
              onChange={(event) => onChange({ responsible: event.target.value })}
            />
            <Select
              label="Prioridade"
              value={item.priority}
              onChange={(event) =>
                onChange({ priority: event.target.value as PlanItem["priority"] })
              }
            >
              <option value="alta">Alta</option>
              <option value="media">Média</option>
              <option value="baixa">Baixa</option>
            </Select>
            <Field
              label="Início"
              type="date"
              value={item.start ?? ""}
              onChange={(event) => onChange({ start: event.target.value || null })}
            />
            <Field
              label="Prazo"
              type="date"
              value={item.due ?? ""}
              onChange={(event) => onChange({ due: event.target.value || null })}
            />
            <Field
              label="Estimativa em horas"
              type="number"
              min={0.5}
              max={400}
              step={0.5}
              value={item.hours ?? ""}
              onChange={(event) =>
                onChange({ hours: event.target.value ? Number(event.target.value) : null })
              }
            />
          </div>
          <Field
            label="Pronta quando"
            maxLength={500}
            value={item.criterion}
            onChange={(event) => onChange({ criterion: event.target.value })}
          />
          {others.length > 0 && (
            <fieldset>
              <legend className="text-sm font-medium">Só começa depois de</legend>
              <div className="mt-1.5 grid gap-x-4 sm:grid-cols-2">
                {others.map((other) => (
                  <label key={other.id} className="flex cursor-pointer items-start gap-2 py-1.5">
                    <input
                      type="checkbox"
                      checked={item.after.includes(other.id)}
                      onChange={(event) =>
                        onChange({
                          after: event.target.checked
                            ? [...item.after, other.id]
                            : item.after.filter((key) => key !== other.id),
                        })
                      }
                      className="mt-0.5 size-5 shrink-0 accent-(--accent)"
                    />
                    <span className="min-w-0 text-sm break-words">{other.title}</span>
                  </label>
                ))}
              </div>
            </fieldset>
          )}
          <Button type="button" variant="danger" onClick={onRemove}>
            <Trash2 className="size-4" aria-hidden />
            Remover atividade
          </Button>
        </div>
      </details>
    </li>
  );
}
