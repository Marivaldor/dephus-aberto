"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";

import { RemoveButton } from "@/components/remove-button";
import { Button, Loading, Notice, PageHeader } from "@/components/ui";
import { Section } from "@/components/ui/section";
import { api, type Plan, type PlanDocument, type PlanStatus } from "@/lib/api";
import { formatDate, formatDay } from "@/lib/format";
import { useLoad } from "@/lib/use-load";

import { Editor } from "../editor";
import { Blocks, Delay, TaskPicker } from "./proposals";
import { Views } from "./views";

type Panel = "adiar" | "tarefas" | "horarios" | null;

export default function PlanPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const path = `/api/v1/plans/${id}`;
  const { data, error, act, reload } = useLoad<Plan>(path);
  const [editing, setEditing] = useState(false);
  const [panel, setPanel] = useState<Panel>(null);
  const [notice, setNotice] = useState("");

  if (!data) return error ? <Notice>{error}</Notice> : <Loading />;
  const plan = data;
  const list = `/planejamento?contexto=${plan.context}`;

  const save = (title: string, document: PlanDocument, reason: string) =>
    api(path, "PUT", { title, document, version: plan.version, reason });

  if (editing) {
    return (
      <Editor
        heading={`Editar ${plan.title}`}
        title={plan.title}
        document={plan.document}
        onSave={async (title, document) => {
          await save(title, document, "Edição");
          await reload();
          setEditing(false);
        }}
        onClose={() => setEditing(false)}
      />
    );
  }

  const open = (next: Panel) => {
    setNotice("");
    setPanel(panel === next ? null : next);
  };
  async function finish(message: string) {
    await reload();
    setPanel(null);
    setNotice(message);
  }

  return (
    <>
      <PageHeader title={plan.title}>{plan.document.goal || "Sem objetivo escrito."}</PageHeader>
      <div className="space-y-9">
        <div className="space-y-3">
          <p className="text-sm text-muted">
            {plan.done} de {plan.items} atividades feitas.{" "}
            {plan.due ? `Último prazo em ${formatDay(plan.due)}.` : "Sem prazo definido."} Versão{" "}
            {plan.version}.
          </p>
          <div className="flex flex-wrap gap-2">
            <Button onClick={() => setEditing(true)}>Editar</Button>
            <Button
              variant="outline"
              aria-expanded={panel === "adiar"}
              onClick={() => open("adiar")}
            >
              Adiar
            </Button>
            <Button
              variant="outline"
              aria-expanded={panel === "tarefas"}
              onClick={() => open("tarefas")}
            >
              Criar tarefas
            </Button>
            <Button
              variant="outline"
              aria-expanded={panel === "horarios"}
              onClick={() => open("horarios")}
            >
              Reservar horários
            </Button>
            <RemoveButton
              label="Excluir plano"
              path={path}
              onRemoved={() => router.push(list)}
            />
          </div>
          {error && <Notice>{error}</Notice>}
          {notice && (
            <p role="status" className="rounded-lg bg-accent-soft px-3 py-2 text-sm">
              {notice}
            </p>
          )}
        </div>
        {panel === "adiar" && <Delay plan={plan} onDone={finish} />}
        {panel === "tarefas" && <TaskPicker plan={plan} onDone={finish} />}
        {panel === "horarios" && <Blocks plan={plan} onDone={finish} />}
        {plan.problems.length > 0 && (
          <Section title="Atenção">
            <ul className="space-y-1 rounded-lg bg-warn-soft px-4 py-3 text-sm break-words text-warn">
              {plan.problems.map((problem) => (
                <li key={problem}>{problem}</li>
              ))}
            </ul>
          </Section>
        )}
        <Views
          plan={plan}
          onStatus={(item: string, status: PlanStatus) =>
            act(() => api(`${path}/progress`, "POST", { item, status }))
          }
        />
        {plan.document.criteria.length > 0 && (
          <Section title="Como saber que terminou">
            <ul className="list-disc space-y-1 pl-5 break-words">
              {plan.document.criteria.map((text) => (
                <li key={text}>{text}</li>
              ))}
            </ul>
          </Section>
        )}
        {plan.document.risks.length > 0 && (
          <Section title="Riscos">
            <ul className="divide-y divide-line border-y border-line">
              {plan.document.risks.map((risk, position) => (
                <li key={position} className="py-3 break-words">
                  {risk.title}
                  {risk.response && <p className="text-sm text-muted">{risk.response}</p>}
                </li>
              ))}
            </ul>
          </Section>
        )}
        <Section
          title="Versões"
          note="Toda mudança guarda a versão anterior. Voltar a uma delas cria uma nova."
        >
          <ul className="divide-y divide-line border-y border-line">
            {plan.versions
              .toSorted((a, b) => b.number - a.number)
              .map((version) => (
                <li
                  key={version.number}
                  className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 py-3"
                >
                  <div className="min-w-0 break-words">
                    Versão {version.number}
                    <p className="text-sm text-muted">
                      {version.reason}. {formatDate(version.created_at)}.
                    </p>
                  </div>
                  {version.number !== plan.version && (
                    <Button
                      variant="outline"
                      aria-label={`Voltar à versão ${version.number}`}
                      onClick={() =>
                        act(async () => {
                          const old = await api<{ document: PlanDocument }>(
                            `${path}/versions/${version.number}`,
                          );
                          const reason = `Volta à versão ${version.number}`;
                          await save(plan.title, old.document, reason);
                        })
                      }
                    >
                      Voltar a esta
                    </Button>
                  )}
                </li>
              ))}
          </ul>
        </Section>
        <Link href={list} className="inline-block text-sm underline">
          Voltar aos planos
        </Link>
      </div>
    </>
  );
}
