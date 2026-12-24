"use client";

import { Trash2 } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useState } from "react";

import { Button, Loading, Notice, PageHeader } from "@/components/ui";
import { Section } from "@/components/ui/section";
import {
  api,
  type Automation,
  type AutomationDefinition,
  type AutomationRun,
  type AutomationTemplate,
  type Automations as Data,
  type Context,
} from "@/lib/api";
import { cn } from "@/lib/cn";
import { formatDate } from "@/lib/format";
import { useLoad } from "@/lib/use-load";

import { Editor } from "./editor";
import { Report } from "./report";

type Act = (action: () => Promise<unknown>) => Promise<boolean>;
type Editing = { id: string | null; context: string; definition: AutomationDefinition };

const BLANK: AutomationDefinition = {
  name: "",
  trigger: { type: "horario", time: "08:00", weekdays: [0], month_day: null },
  conditions: [],
  actions: [{ type: "aviso", title: "", body: "" }],
};

export function Automations() {
  const { data, error, act } = useLoad<Data>("/api/v1/automations");
  const contexts = useLoad<Context[]>("/api/v1/contexts");
  const shown = useSearchParams().get("execucao");
  const [editing, setEditing] = useState<Editing | null>(null);

  if (editing && data && contexts.data) {
    return (
      <Editor
        {...editing}
        options={data.options}
        contexts={contexts.data}
        onClose={() => {
          setEditing(null);
          void act(async () => undefined);
        }}
      />
    );
  }
  return (
    <>
      <PageHeader title="Automações">
        Rotinas que o Dephus executa sozinho. Toda automação nasce desligada, e nenhuma envia algo
        para fora do Dephus.
      </PageHeader>
      {(error || contexts.error) && <Notice>{error || contexts.error}</Notice>}
      {!data && !error && <Loading />}
      {data && (
        <div className="space-y-9">
          {shown && <SingleRun key={shown} id={shown} />}
          <Section title="Suas automações">
            <ul className="mb-4 divide-y divide-line border-y border-line">
              {data.automations.length === 0 && (
                <li className="py-4 text-muted">
                  Nenhuma ainda. Comece por um modelo ou crie do zero.
                </li>
              )}
              {data.automations.map((automation) => (
                <Row
                  key={automation.id}
                  automation={automation}
                  act={act}
                  onEdit={() =>
                    setEditing({
                      id: automation.id,
                      context: automation.context,
                      definition: automation,
                    })
                  }
                />
              ))}
            </ul>
            <Button
              onClick={() => setEditing({ id: null, context: "pessoal", definition: BLANK })}
            >
              Nova automação
            </Button>
          </Section>
          <Section
            title="Modelos"
            note="Escolher um modelo abre o editor já preenchido. Nada é criado antes de você salvar."
          >
            <ul className="divide-y divide-line border-y border-line">
              {data.options.templates.map((template) => (
                <Template
                  key={template.key}
                  template={template}
                  onUse={(definition) =>
                    setEditing({ id: null, context: template.context, definition })
                  }
                />
              ))}
            </ul>
          </Section>
          {data.runs.length > 0 && (
            <Section title="Histórico" note="Guardado por 90 dias.">
              <ul className="divide-y divide-line border-y border-line">
                {data.runs.map((run) => (
                  <RunRow key={run.id} run={run} act={act} />
                ))}
              </ul>
            </Section>
          )}
        </div>
      )}
    </>
  );
}

function Row({
  automation,
  act,
  onEdit,
}: {
  automation: Automation;
  act: Act;
  onEdit: () => void;
}) {
  const path = `/api/v1/automations/${automation.id}`;
  const [asking, setAsking] = useState(false);
  const { last_run: last, next } = automation;
  return (
    <li className="flex flex-wrap items-start gap-x-4 gap-y-3 py-4">
      <div className="min-w-0 flex-1 basis-72 break-words">
        <p className="font-medium">{automation.name}</p>
        <p className="text-sm text-muted">
          {automation.context_name}. {automation.trigger_text}.
        </p>
        {next.length > 0 && (
          <p className="text-sm text-muted">Próximas: {next.map(formatDate).join("; ")}</p>
        )}
        {last && (
          <p className="text-sm text-muted">
            Última: {last.status_label.toLowerCase()}, {formatDate(last.finished_at)}
          </p>
        )}
      </div>
      <label className="flex min-h-10 cursor-pointer items-center gap-2 text-sm">
        <input
          type="checkbox"
          aria-label={`Ligar ${automation.name}`}
          checked={automation.enabled}
          onChange={(event) =>
            act(() => api(`${path}/switch`, "POST", { enabled: event.target.checked }))
          }
          className="size-5 shrink-0 accent-(--accent)"
        />
        {automation.enabled ? "Ligada" : "Desligada"}
      </label>
      <div className="flex gap-2">
        <Button variant="outline" onClick={onEdit}>
          Editar
        </Button>
        <Button
          variant="danger"
          aria-label={asking ? "Confirmar exclusão" : `Excluir ${automation.name}`}
          onClick={() => (asking ? act(() => api(path, "DELETE")) : setAsking(true))}
          onBlur={() => setAsking(false)}
        >
          {asking ? "Confirmar" : <Trash2 className="size-4" aria-hidden />}
        </Button>
      </div>
    </li>
  );
}

function Template({
  template,
  onUse,
}: {
  template: AutomationTemplate;
  onUse: (definition: AutomationDefinition) => void;
}) {
  const { definition } = template;
  return (
    <li className="flex flex-wrap items-center gap-x-4 gap-y-3 py-4">
      <div className="min-w-0 flex-1 basis-72">
        <p className={cn("font-medium", template.blocked && "text-muted")}>{template.label}</p>
        <p className="text-sm text-muted">
          {template.description} {template.blocked}
        </p>
      </div>
      {definition && (
        <Button
          variant="outline"
          aria-label={`Usar o modelo ${template.label}`}
          onClick={() => onUse(definition)}
        >
          Usar modelo
        </Button>
      )}
      {template.link && (
        <Link href={template.link} className="text-sm underline">
          Configurar no Monitoramento
        </Link>
      )}
    </li>
  );
}

function RunRow({ run, act }: { run: AutomationRun; act: Act }) {
  return (
    <li className="space-y-2 py-4">
      <div>
        <p className="break-words">
          <span className="font-medium">{run.automation_name}</span>: {run.status_label.toLowerCase()}
        </p>
        <p className="text-sm break-words text-muted">
          {run.context_name}, {formatDate(run.finished_at)}. {run.cause}
        </p>
      </div>
      <ul className="list-disc pl-5 text-sm break-words">
        {run.lines.map((line) => (
          <li key={line}>{line}</li>
        ))}
      </ul>
      {run.next_try_at && (
        <div className="flex flex-wrap items-center gap-3 text-sm">
          Nova tentativa em {formatDate(run.next_try_at)}
          <Button
            variant="outline"
            onClick={() => act(() => api(`/api/v1/automations/runs/${run.id}`, "DELETE"))}
          >
            Desistir
          </Button>
        </div>
      )}
      {run.report.length > 0 && (
        <details className="text-sm">
          <summary className="cursor-pointer py-1">Ver o relatório</summary>
          <Report sections={run.report} />
        </details>
      )}
    </li>
  );
}

function SingleRun({ id }: { id: string }) {
  const { data, error } = useLoad<AutomationRun>(`/api/v1/automations/runs/${id}`);
  if (error) return <Notice>Esta execução não existe mais no histórico.</Notice>;
  if (!data) return <Loading />;
  return (
    <Section title={data.automation_name} note={`${data.context_name}, ${formatDate(data.finished_at)}`}>
      {data.cause && <p className="mb-3 text-sm break-words">{data.cause}</p>}
      {data.report.length > 0 ? (
        <Report sections={data.report} />
      ) : (
        <p className="text-sm break-words">{data.lines.join(" ")}</p>
      )}
    </Section>
  );
}
