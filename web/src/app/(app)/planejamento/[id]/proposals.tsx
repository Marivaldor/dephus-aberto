"use client";

import { type FormEvent, type ReactNode, useState } from "react";

import { Button, Field, Loading, Notice } from "@/components/ui";
import { Section } from "@/components/ui/section";
import { Select } from "@/components/ui/select";
import { api, type Plan, type PlanBlocks, type PlanDelay } from "@/lib/api";
import { formatDate, formatDay, formatTime } from "@/lib/format";
import { useLoad } from "@/lib/use-load";

type Props = { plan: Plan; onDone: (message: string) => Promise<void> };

const day = (value: string | null) => (value ? formatDay(value) : "em aberto");

/** Lista de propostas: tudo vem marcado e só o que continuar marcado é aplicado. */
function Choices<T>({
  items,
  keyOf,
  render,
  button,
  onApply,
}: {
  items: T[];
  keyOf: (item: T) => string;
  render: (item: T) => ReactNode;
  button: string;
  onApply: (chosen: T[]) => Promise<void>;
}) {
  const [skipped, setSkipped] = useState<string[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const chosen = items.filter((item) => !skipped.includes(keyOf(item)));

  async function apply() {
    setBusy(true);
    setError("");
    try {
      await onApply(chosen);
    } catch (cause) {
      setError((cause as Error).message);
      setBusy(false);
    }
  }

  return (
    <div className="space-y-3">
      <ul className="divide-y divide-line border-y border-line">
        {items.map((item) => {
          const key = keyOf(item);
          return (
            <li key={key}>
              <label className="flex cursor-pointer items-start gap-3 py-3">
                <input
                  type="checkbox"
                  checked={!skipped.includes(key)}
                  onChange={(event) =>
                    setSkipped((now) =>
                      event.target.checked ? now.filter((k) => k !== key) : [...now, key],
                    )
                  }
                  className="mt-0.5 size-5 shrink-0 accent-(--accent)"
                />
                <span className="min-w-0 break-words">{render(item)}</span>
              </label>
            </li>
          );
        })}
      </ul>
      {error && <Notice>{error}</Notice>}
      <Button disabled={busy || chosen.length === 0} onClick={apply}>
        {button} ({chosen.length})
      </Button>
    </div>
  );
}

export function Delay({ plan, onDone }: Props) {
  const { stages, items } = plan.document;
  const pending = items.filter((item) => plan.progress[item.id] !== "feita");
  const [target, setTarget] = useState("");
  const [workdays, setWorkdays] = useState("5");
  const [proposal, setProposal] = useState<PlanDelay | null>(null);
  const [error, setError] = useState("");
  const body = { version: plan.version, target, workdays: Number(workdays) };

  async function calculate(event: FormEvent) {
    event.preventDefault();
    setError("");
    setProposal(null);
    try {
      setProposal(await api<PlanDelay>(`/api/v1/plans/${plan.id}/delay`, "POST", body));
    } catch (cause) {
      setError((cause as Error).message);
    }
  }

  return (
    <Section
      title="Adiar"
      note="Veja o que muda antes de decidir. A conta usa dias úteis e não considera feriados."
    >
      <form onSubmit={calculate} className="grid items-end gap-3 sm:grid-cols-[1fr_10rem_auto]">
        <Select
          label="O que vai atrasar"
          required
          value={target}
          onChange={(event) => {
            setTarget(event.target.value);
            setProposal(null);
          }}
        >
          <option value="">Escolha</option>
          <optgroup label="Etapas">
            {stages.map((stage) => (
              <option key={stage.id} value={stage.id}>
                {stage.title}
              </option>
            ))}
          </optgroup>
          <optgroup label="Atividades">
            {pending.map((item) => (
              <option key={item.id} value={item.id}>
                {item.title}
              </option>
            ))}
          </optgroup>
        </Select>
        <Field
          label="Dias úteis"
          type="number"
          required
          min={1}
          max={260}
          value={workdays}
          onChange={(event) => {
            setWorkdays(event.target.value);
            setProposal(null);
          }}
        />
        <Button variant="outline" className="min-h-11">
          Ver o que muda
        </Button>
      </form>
      {error && (
        <div className="mt-3">
          <Notice>{error}</Notice>
        </div>
      )}
      {proposal && (
        <div className="mt-5 space-y-4">
          <p>
            Fim previsto: {day(proposal.finish.from)}
            {proposal.finish.to !== proposal.finish.from && (
              <>
                {" "}
                passa para <strong>{day(proposal.finish.to)}</strong>
              </>
            )}
            {proposal.finish.to === proposal.finish.from && ", sem mudança"}.
          </p>
          {proposal.changes.length === 0 && (
            <p className="text-muted">Nenhuma data preenchida muda com este adiamento.</p>
          )}
          {proposal.changes.length > 0 && (
            <Choices
              key={`${target} ${workdays}`}
              items={proposal.changes}
              keyOf={(line) => line.id}
              button="Aplicar selecionadas"
              onApply={async (chosen) => {
                await api(`/api/v1/plans/${plan.id}/delay`, "POST", {
                  ...body,
                  apply: chosen.map((line) => line.id),
                });
                await onDone(`${chosen.length} mudança(s) aplicada(s). A versão anterior foi guardada.`);
              }}
              render={(line) => (
                <>
                  {line.title}
                  <span className="block text-sm">
                    {line.start.from !== line.start.to &&
                      `Início de ${day(line.start.from)} para ${day(line.start.to)}. `}
                    {line.due.from !== line.due.to
                      ? `Prazo de ${day(line.due.from)} para ${day(line.due.to)}.`
                      : !line.due.from && "Prazo continua em aberto."}
                  </span>
                  <span className="block text-sm text-muted">
                    {line.stage}. {line.responsible || "Sem responsável"}. Motivo: {line.cause}.
                  </span>
                </>
              )}
            />
          )}
          {proposal.unknown.length > 0 && (
            <div className="text-sm">
              <p className="font-medium">Também podem ser afetadas, mas estão sem data:</p>
              <ul className="list-disc pl-5 break-words">
                {proposal.unknown.map((line) => (
                  <li key={line.id}>
                    {line.title} ({line.cause})
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}
    </Section>
  );
}

export function TaskPicker({ plan, onDone }: Props) {
  const items = plan.document.items.filter(
    (item) => !plan.tasks.includes(item.id) && plan.progress[item.id] !== "feita",
  );
  return (
    <Section
      title="Criar tarefas"
      note="As escolhidas entram na sua lista de Tarefas. Concluir lá também conclui aqui."
    >
      {items.length === 0 ? (
        <p className="text-muted">Todas as atividades em aberto já têm tarefa.</p>
      ) : (
        <Choices
          items={items}
          keyOf={(item) => item.id}
          button="Criar tarefas"
          onApply={async (chosen) => {
            await api(`/api/v1/plans/${plan.id}/tasks`, "POST", {
              version: plan.version,
              items: chosen.map((item) => item.id),
            });
            await onDone(`${chosen.length} tarefa(s) criada(s).`);
          }}
          render={(item) => (
            <>
              {item.title}
              <span className="block text-sm text-muted">
                {item.responsible || "Sem responsável"}.{" "}
                {item.due ? `Prazo ${formatDay(item.due)}` : "Sem prazo"}.
              </span>
            </>
          )}
        />
      )}
    </Section>
  );
}

export function Blocks({ plan, onDone }: Props) {
  const { data, error } = useLoad<PlanBlocks>(`/api/v1/plans/${plan.id}/blocks`);
  const warnings: [string, string[]][] = data
    ? [
        ["Terminam depois do prazo", data.late],
        ["Não couberam nos próximos 10 dias úteis", data.unplaced],
        ["Sem estimativa de horas", data.no_estimate],
      ]
    : [];
  return (
    <Section
      title="Reservar horários"
      note={`Horários livres em dias úteis, das 9h às 12h e das 13h às 18h, com até ${plan.document.capacity.toLocaleString("pt-BR")} h por dia. Nenhum compromisso existente é alterado.`}
    >
      {error && <Notice>{error}</Notice>}
      {!data && !error && <Loading />}
      {data && (
        <div className="space-y-4">
          {warnings.map(
            ([label, names]) =>
              names.length > 0 && (
                <p key={label} className="text-sm break-words">
                  <span className="font-medium">{label}:</span> {names.join(", ")}.
                </p>
              ),
          )}
          {data.blocks.length === 0 ? (
            <p className="text-muted">Não há horário a propor agora.</p>
          ) : (
            <Choices
              items={data.blocks}
              keyOf={(block) => block.starts_at}
              button="Reservar na agenda"
              onApply={async (chosen) => {
                await api(`/api/v1/plans/${plan.id}/blocks`, "POST", {
                  version: plan.version,
                  blocks: chosen.map(({ id, starts_at, ends_at }) => ({ id, starts_at, ends_at })),
                });
                await onDone(`${chosen.length} horário(s) reservado(s) na agenda.`);
              }}
              render={(block) => (
                <>
                  {block.title}
                  <span className="block text-sm text-muted">
                    {formatDate(block.starts_at)} às {formatTime(block.ends_at)}
                  </span>
                </>
              )}
            />
          )}
        </div>
      )}
    </Section>
  );
}
