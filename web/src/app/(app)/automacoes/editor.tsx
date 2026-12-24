"use client";

import { Plus, Sparkles, Trash2 } from "lucide-react";
import { type ReactNode, useEffect, useRef, useState } from "react";

import { Button, Field, Notice, PageHeader } from "@/components/ui";
import { Section } from "@/components/ui/section";
import { Select } from "@/components/ui/select";
import {
  api,
  type AutomationAction,
  type AutomationDefinition,
  type AutomationOptions,
  type AutomationTrigger,
  type Context,
  type Simulation,
} from "@/lib/api";
import { cn } from "@/lib/cn";
import { formatDate } from "@/lib/format";

import { Report } from "./report";

const DAYS = ["Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom"];
const DAY_NAMES = ["Segunda", "Terça", "Quarta", "Quinta", "Sexta", "Sábado", "Domingo"];
const SYSTEM = "infraestrutura";

const pause = (time: number) => new Promise((resolve) => setTimeout(resolve, time));

/** Só os campos do formato: a lista de automações traz outros junto. */
const only = ({ name, trigger, conditions, actions }: AutomationDefinition) => ({
  name,
  trigger,
  conditions,
  actions,
});

export function Editor({
  id,
  context: initialContext,
  definition,
  options,
  contexts,
  onClose,
}: {
  id: string | null;
  context: string;
  definition: AutomationDefinition;
  options: AutomationOptions;
  contexts: Context[];
  onClose: () => void;
}) {
  const form = useRef<HTMLFormElement>(null);
  const [context, setContext] = useState(initialContext);
  const [draft, setDraft] = useState(() => only(definition));
  const [simulation, setSimulation] = useState<Simulation | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  // O editor troca a lista no lugar: sem isto, abriria na altura do botão clicado.
  useEffect(() => {
    window.scrollTo(0, 0);
  }, []);

  function change(changes: Partial<AutomationDefinition>) {
    setSimulation(null); // o resultado anterior não vale para o que mudou
    setDraft((current) => ({ ...current, ...changes }));
  }

  async function run(action: () => Promise<void>) {
    setBusy(true);
    setError("");
    try {
      await action();
    } catch (cause) {
      setError((cause as Error).message);
    }
    setBusy(false);
  }

  const save = () =>
    run(async () => {
      await (id
        ? api(`/api/v1/automations/${id}`, "PUT", draft)
        : api(`/api/v1/contexts/${context}/automations`, "POST", draft));
      onClose();
    });

  const simulate = () =>
    form.current?.reportValidity() &&
    run(async () =>
      setSimulation(
        await api<Simulation>(`/api/v1/contexts/${context}/automations/simulate`, "POST", draft),
      ),
    );

  return (
    <>
      <PageHeader title={id ? "Editar automação" : "Nova automação"}>
        {id
          ? "As mudanças valem a partir da próxima execução."
          : "Ela é salva desligada. Você liga na lista quando quiser."}
      </PageHeader>
      <div className="max-w-3xl space-y-8">
        <div className="max-w-xs">
          <Select
            label="Contexto"
            value={context}
            disabled={!!id}
            onChange={(event) => {
              setContext(event.target.value);
              setSimulation(null);
            }}
          >
            {contexts.map((c) => (
              <option key={c.slug} value={c.slug}>
                {c.name}
              </option>
            ))}
          </Select>
        </div>
        {!id && (
          <Describe
            context={context}
            onReady={(ready) => {
              setDraft(ready);
              setSimulation(null);
            }}
          />
        )}
        <form
          ref={form}
          aria-label="Automação"
          onSubmit={(event) => {
            event.preventDefault();
            void save();
          }}
          className="space-y-8"
        >
          <Field
            label="Nome"
            required
            maxLength={120}
            value={draft.name}
            onChange={(event) => change({ name: event.target.value })}
          />
          <Section title="Quando">
            <Trigger
              trigger={draft.trigger}
              options={options}
              system={context === SYSTEM}
              onChange={(trigger) => change({ trigger })}
            />
          </Section>
          <Section title="Se" note="Opcional. Todas as condições precisam ser atendidas.">
            <Conditions draft={draft} options={options} change={change} />
          </Section>
          <Section title="Então">
            <Actions
              draft={draft}
              options={options}
              system={context === SYSTEM}
              change={change}
            />
          </Section>
          {error && <Notice>{error}</Notice>}
          <div className="flex flex-wrap gap-2">
            <Button disabled={busy}>{id ? "Salvar" : "Salvar desligada"}</Button>
            <Button type="button" variant="outline" disabled={busy} onClick={simulate}>
              Simular agora
            </Button>
            <Button type="button" variant="outline" onClick={onClose}>
              Cancelar
            </Button>
          </div>
        </form>
        {simulation && <Result simulation={simulation} />}
      </div>
    </>
  );
}

function Describe({
  context,
  onReady,
}: {
  context: string;
  onReady: (definition: AutomationDefinition) => void;
}) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [ready, setReady] = useState(false);

  async function prepare() {
    setBusy(true);
    setError("");
    setReady(false);
    try {
      const path = `/api/v1/contexts/${context}/automations/draft`;
      const { id } = await api<{ id: string }>(path, "POST", { text });
      const deadline = Date.now() + 180_000;
      while (true) {
        await pause(1500);
        const state = await api<{
          status: "pendente" | "pronto" | "falhou";
          error?: string;
          definition?: AutomationDefinition;
        }>(`/api/v1/automations/drafts/${id}`);
        if (state.definition) {
          onReady(state.definition);
          setReady(true);
          break;
        }
        if (state.error) throw new Error(state.error);
        if (Date.now() > deadline) throw new Error("A IA demorou demais. Tente de novo.");
      }
    } catch (cause) {
      setError((cause as Error).message);
    }
    setBusy(false);
  }

  return (
    <Section
      title="Descrever com suas palavras"
      note="Opcional. A IA preenche o formulário abaixo e você confere. Exige IA liberada no contexto e tem custo."
    >
      <div className="space-y-3">
        <textarea
          aria-label="Descrição da automação"
          placeholder="Toda quarta às 9h, me avise para conferir o backup"
          maxLength={1000}
          rows={2}
          value={text}
          onChange={(event) => setText(event.target.value)}
          className="field-sizing-content w-full rounded-lg border border-line bg-panel px-3 py-2 text-base"
        />
        <Button
          type="button"
          variant="outline"
          disabled={busy || text.trim().length < 10}
          onClick={prepare}
        >
          <Sparkles className="size-4" aria-hidden />
          {busy ? "Preparando…" : "Preparar rascunho"}
        </Button>
        {error && <Notice>{error}</Notice>}
        {ready && (
          <p role="status" className="text-sm">
            Rascunho pronto. Confira cada campo antes de salvar.
          </p>
        )}
      </div>
    </Section>
  );
}

function Trigger({
  trigger,
  options,
  system,
  onChange,
}: {
  trigger: AutomationTrigger;
  options: AutomationOptions;
  system: boolean;
  onChange: (trigger: AutomationTrigger) => void;
}) {
  const situations = options.situations.filter((s) => system || !s.system);
  // Um dos quatro jeitos de disparar. No formato, semana e mês são o mesmo tipo.
  const kind =
    trigger.type === "horario" ? (trigger.month_day === null ? "semana" : "mes") : trigger.type;

  function choose(value: string) {
    const time = trigger.type === "horario" ? trigger.time : "08:00";
    if (value === "semana") onChange({ type: "horario", time, weekdays: [0], month_day: null });
    if (value === "mes") onChange({ type: "horario", time, weekdays: [], month_day: 1 });
    if (value === "situacao") onChange({ type: "situacao", collector: situations[0].key });
    if (value === "compromisso") onChange({ type: "compromisso", minutes: 30 });
  }

  return (
    <div className="space-y-4">
      <div className="grid gap-4 sm:grid-cols-2">
        <Select label="Gatilho" value={kind} onChange={(event) => choose(event.target.value)}>
          <option value="semana">Dias da semana</option>
          <option value="mes">Um dia do mês</option>
          <option value="situacao">Situação do Monitoramento</option>
          <option value="compromisso">Antes de um compromisso</option>
        </Select>
        {trigger.type === "horario" && (
          <Field
            label="Horário de Brasília"
            type="time"
            required
            value={trigger.time}
            onChange={(event) => onChange({ ...trigger, time: event.target.value })}
          />
        )}
        {trigger.type === "situacao" && (
          <Select
            label="Situação"
            value={trigger.collector}
            onChange={(event) => onChange({ ...trigger, collector: event.target.value })}
          >
            {!situations.some((s) => s.key === trigger.collector) && (
              <option value={trigger.collector}>Escolha uma situação</option>
            )}
            {situations.map((s) => (
              <option key={s.key} value={s.key}>
                {s.label}
              </option>
            ))}
          </Select>
        )}
        {trigger.type === "compromisso" && (
          <NumberField
            label="Minutos antes"
            min={5}
            max={1440}
            value={trigger.minutes}
            onChange={(minutes) => onChange({ ...trigger, minutes })}
          />
        )}
      </div>
      {trigger.type === "horario" && trigger.month_day !== null && (
        <div className="max-w-xs">
          <NumberField
            label="Dia do mês"
            hint="Em meses mais curtos, vale o último dia."
            min={1}
            max={31}
            value={trigger.month_day}
            onChange={(month_day) => onChange({ ...trigger, month_day })}
          />
        </div>
      )}
      {trigger.type === "horario" && trigger.month_day === null && (
        <fieldset>
          <legend className="text-sm font-medium">Dias</legend>
          <div className="mt-2 flex flex-wrap gap-x-5 gap-y-1">
            {DAYS.map((day, index) => (
              <label key={day} className="flex min-h-10 cursor-pointer items-center gap-2 text-sm">
                <input
                  type="checkbox"
                  aria-label={DAY_NAMES[index]}
                  checked={trigger.weekdays.includes(index)}
                  onChange={(event) =>
                    onChange({
                      ...trigger,
                      weekdays: event.target.checked
                        ? [...trigger.weekdays, index].sort()
                        : trigger.weekdays.filter((d) => d !== index),
                    })
                  }
                  className="size-5 accent-(--accent)"
                />
                {day}
              </label>
            ))}
          </div>
        </fieldset>
      )}
      {trigger.type === "situacao" && (
        <p className="text-sm text-muted">
          Usa a verificação e o limite definidos no Monitoramento. Executa uma vez quando a situação
          surge e outra se ela piorar ou ganhar itens novos.
        </p>
      )}
    </div>
  );
}

function NumberField({
  value,
  onChange,
  ...props
}: {
  label: string;
  hint?: ReactNode;
  min: number;
  max: number;
  required?: boolean;
  value: number | null;
  onChange: (value: number) => void;
}) {
  // O texto digitado fica aqui: apagar o campo para digitar outro número não vira zero.
  const [text, setText] = useState(value === null ? "" : String(value));
  const current = text === "" ? null : Number(text);
  const shown = value === null || Number.isNaN(value) || current === value ? text : String(value);
  return (
    <Field
      type="number"
      required
      {...props}
      value={shown}
      onChange={(event) => {
        setText(event.target.value);
        onChange(event.target.value === "" ? NaN : Number(event.target.value));
      }}
    />
  );
}

type Part = {
  draft: AutomationDefinition;
  options: AutomationOptions;
  change: (changes: Partial<AutomationDefinition>) => void;
};

const replaced = <T,>(items: T[], index: number, item: T) =>
  items.map((old, position) => (position === index ? item : old));
const without = <T,>(items: T[], index: number) => items.filter((_, i) => i !== index);

function Conditions({ draft, options, change }: Part) {
  const { conditions } = draft;
  return (
    <div className="space-y-4">
      {conditions.map((condition, index) => {
        const set = (changes: Partial<typeof condition>) =>
          change({ conditions: replaced(conditions, index, { ...condition, ...changes }) });
        return (
          <div
            key={index}
            className="grid items-end gap-3 border-l-2 border-line pl-4 sm:grid-cols-[1fr_10rem_7rem_auto]"
          >
            <Select
              label="Medida"
              value={condition.measure}
              onChange={(event) => set({ measure: event.target.value })}
            >
              {options.measures.map((m) => (
                <option key={m.key} value={m.key}>
                  {m.label}
                </option>
              ))}
            </Select>
            <Select
              label="Comparação"
              value={condition.operator}
              onChange={(event) => set({ operator: event.target.value as "minimo" | "maximo" })}
            >
              <option value="minimo">No mínimo</option>
              <option value="maximo">No máximo</option>
            </Select>
            <NumberField
              label="Valor"
              min={0}
              max={100000}
              value={condition.value}
              onChange={(value) => set({ value })}
            />
            <Remove
              label="Remover condição"
              onClick={() => change({ conditions: without(conditions, index) })}
            />
          </div>
        );
      })}
      {conditions.length < 5 && (
        <Add
          onClick={() =>
            change({
              conditions: [
                ...conditions,
                { measure: options.measures[0].key, operator: "minimo", value: 1 },
              ],
            })
          }
        >
          Adicionar condição
        </Add>
      )}
    </div>
  );
}

function Actions({ draft, options, system, change }: Part & { system: boolean }) {
  const { actions } = draft;
  const reports = options.reports.filter((r) => system || !r.system);

  function blank(type: string): AutomationAction {
    if (type === "relatorio") return { type, report: reports[0].key };
    if (type === "tarefa") return { type, title: "", notes: "", due_in_days: null };
    return { type: "aviso", title: "", body: "" };
  }

  return (
    <div className="space-y-5">
      {actions.map((action, index) => {
        const set = (value: AutomationAction) =>
          change({ actions: replaced(actions, index, value) });
        return (
          <div key={index} className="space-y-3 border-l-2 border-line pl-4">
            <div className={cn("grid items-end gap-3", actions.length > 1 && "sm:grid-cols-[1fr_auto]")}>
              <Select
                label="Ação"
                value={action.type}
                onChange={(event) => set(blank(event.target.value))}
              >
                <option value="relatorio">Montar um relatório e avisar</option>
                <option value="aviso">Enviar um aviso no painel</option>
                <option value="tarefa">Propor uma tarefa</option>
              </Select>
              {actions.length > 1 && (
                <Remove
                  label="Remover ação"
                  onClick={() => change({ actions: without(actions, index) })}
                />
              )}
            </div>
            {action.type === "relatorio" && (
              <>
                <Select
                  label="Relatório"
                  value={action.report}
                  onChange={(event) => set({ ...action, report: event.target.value })}
                >
                  {!reports.some((r) => r.key === action.report) && (
                    <option value={action.report}>Escolha um relatório</option>
                  )}
                  {reports.map((r) => (
                    <option key={r.key} value={r.key}>
                      {r.label}
                    </option>
                  ))}
                </Select>
                <p className="text-sm text-muted">
                  {reports.find((r) => r.key === action.report)?.description}
                </p>
              </>
            )}
            {action.type !== "relatorio" && (
              <Field
                label={action.type === "aviso" ? "Título do aviso" : "Título da tarefa"}
                required
                maxLength={200}
                value={action.title}
                onChange={(event) => set({ ...action, title: event.target.value })}
              />
            )}
            {action.type === "aviso" && (
              <Field
                label="Texto do aviso (opcional)"
                maxLength={1000}
                value={action.body}
                onChange={(event) => set({ ...action, body: event.target.value })}
              />
            )}
            {action.type === "tarefa" && (
              <>
                <div className="grid gap-3 sm:grid-cols-[1fr_12rem]">
                  <Field
                    label="Observações (opcional)"
                    maxLength={2000}
                    value={action.notes}
                    onChange={(event) => set({ ...action, notes: event.target.value })}
                  />
                  <Field
                    label="Prazo em dias (opcional)"
                    type="number"
                    min={0}
                    max={365}
                    value={action.due_in_days ?? ""}
                    onChange={(event) => {
                      const days = event.target.value;
                      set({ ...action, due_in_days: days === "" ? null : Number(days) });
                    }}
                  />
                </div>
                <p className="text-sm text-muted">
                  Vai para Aprovações nos contextos em nível Copiloto. Abaixo disso, vira só uma
                  sugestão.
                </p>
              </>
            )}
          </div>
        );
      })}
      {actions.length < 3 && (
        <Add onClick={() => change({ actions: [...actions, blank("aviso")] })}>Adicionar ação</Add>
      )}
    </div>
  );
}

function Add({ onClick, children }: { onClick: () => void; children: ReactNode }) {
  return (
    <Button type="button" variant="outline" onClick={onClick}>
      <Plus className="size-4" aria-hidden />
      {children}
    </Button>
  );
}

function Remove({ label, onClick }: { label: string; onClick: () => void }) {
  return (
    <Button
      type="button"
      variant="danger"
      aria-label={label}
      className="min-h-11 w-fit"
      onClick={onClick}
    >
      <Trash2 className="size-4" aria-hidden />
    </Button>
  );
}

function Result({ simulation }: { simulation: Simulation }) {
  return (
    <Section
      title="Simulação"
      note="Leitura dos dados de agora. Nada foi gravado, avisado ou enviado para aprovação."
    >
      <div className="space-y-4 text-sm">
        <p>
          {simulation.trigger}.{" "}
          {simulation.next.length > 0 && `Próximas: ${simulation.next.map(formatDate).join("; ")}.`}
        </p>
        {simulation.situations.length > 0 && (
          <div>
            <p>Já em aberto. Ao ligar, a automação executa uma vez para cada:</p>
            <ul className="mt-1 list-disc pl-5 break-words">
              {simulation.situations.map((text) => (
                <li key={text}>{text}</li>
              ))}
            </ul>
          </div>
        )}
        {simulation.conditions.length > 0 && (
          <ul className="list-disc pl-5">
            {simulation.conditions.map((condition) => (
              <li key={condition.text}>
                {condition.text}. {condition.ok ? "Atendida." : "Não atendida."}
              </li>
            ))}
          </ul>
        )}
        {!simulation.would_run && (
          <Notice tone="warn">Com os dados de agora, a automação não faria nada.</Notice>
        )}
        <div className="space-y-4">
          <p className="font-medium">Ações</p>
          {simulation.actions.map((action, index) => (
            <div key={index} className="space-y-3">
              <p className="break-words">
                {index + 1}. {action.text}.
              </p>
              {action.report.length > 0 && (
                <div className="border-l-2 border-line pl-4">
                  <Report sections={action.report} />
                </div>
              )}
            </div>
          ))}
        </div>
        {simulation.hold && (
          <p className="text-muted">
            Um aviso enviado agora ficaria retido: {simulation.hold.toLowerCase()}.
          </p>
        )}
      </div>
    </Section>
  );
}
