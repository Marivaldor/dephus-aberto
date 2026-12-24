"use client";

import { Trash2 } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { type FormEvent, useState } from "react";

import { Button, Field, Loading, Notice, PageHeader } from "@/components/ui";
import { Section } from "@/components/ui/section";
import { Select } from "@/components/ui/select";
import { api, type Context, type Task } from "@/lib/api";
import { cn } from "@/lib/cn";
import { formatDate, formatDay } from "@/lib/format";
import { useLoad } from "@/lib/use-load";

type Act = (action: () => Promise<unknown>) => Promise<boolean>;

const today = () => new Date().toLocaleDateString("sv-SE", { timeZone: "America/Sao_Paulo" });

export function Tasks() {
  const router = useRouter();
  const slug = useSearchParams().get("contexto") ?? "pessoal";
  const contexts = useLoad<Context[]>("/api/v1/contexts");
  const { data, error, act } = useLoad<Task[]>(`/api/v1/contexts/${slug}/tasks`);
  const open = data?.filter((task) => !task.done_at) ?? [];
  const done = data?.filter((task) => task.done_at) ?? [];

  return (
    <>
      <PageHeader title="Tarefas">
        O Dephus acompanha prazos e tarefas paradas, e avisa quando for preciso.
      </PageHeader>
      <div className="mb-8 max-w-xs">
        <Select
          label="Contexto"
          value={slug}
          onChange={(event) => router.push(`/tarefas?contexto=${event.target.value}`)}
        >
          {contexts.data?.map((c) => (
            <option key={c.slug} value={c.slug}>
              {c.name}
            </option>
          ))}
        </Select>
      </div>
      <NewTask key={slug} slug={slug} act={act} />
      {error && <Notice>{error}</Notice>}
      {!data && !error && <Loading />}
      {data && (
        <div className="mt-8 space-y-9">
          <Section title="Em aberto">
            <ul className="divide-y divide-line border-y border-line">
              {open.length === 0 && (
                <li className="py-4 text-muted">Nenhuma tarefa em aberto neste contexto.</li>
              )}
              {open.map((task) => (
                <Row key={task.id} task={task} act={act} />
              ))}
            </ul>
          </Section>
          {done.length > 0 && (
            <Section title="Concluídas há pouco">
              <ul className="divide-y divide-line border-y border-line">
                {done.map((task) => (
                  <Row key={task.id} task={task} act={act} />
                ))}
              </ul>
            </Section>
          )}
        </div>
      )}
    </>
  );
}

function NewTask({ slug, act }: { slug: string; act: Act }) {
  const [title, setTitle] = useState("");
  const [due, setDue] = useState("");
  const [responsible, setResponsible] = useState("");

  async function submit(event: FormEvent) {
    event.preventDefault();
    const body = { title, responsible, due_date: due || null };
    if (await act(() => api(`/api/v1/contexts/${slug}/tasks`, "POST", body))) {
      setTitle("");
      setDue("");
      setResponsible("");
    }
  }

  return (
    <form onSubmit={submit} className="grid items-end gap-3 sm:grid-cols-[1fr_12rem_11rem_auto]">
      <Field
        label="Nova tarefa"
        required
        maxLength={200}
        value={title}
        onChange={(event) => setTitle(event.target.value)}
      />
      <Field
        label="Responsável (opcional)"
        maxLength={120}
        value={responsible}
        onChange={(event) => setResponsible(event.target.value)}
      />
      <Field
        label="Prazo (opcional)"
        type="date"
        value={due}
        onChange={(event) => setDue(event.target.value)}
      />
      <Button className="min-h-11">Adicionar</Button>
    </form>
  );
}

const fields = (task: Task) => ({
  title: task.title,
  responsible: task.responsible,
  due_date: task.due_date ?? "",
});

function Row({ task, act }: { task: Task; act: Act }) {
  const path = `/api/v1/tasks/${task.id}`;
  const [editing, setEditing] = useState(false);
  const [form, setForm] = useState(fields(task));
  const [asking, setAsking] = useState(false);
  const late = !task.done_at && !!task.due_date && task.due_date < today();

  if (editing) {
    return (
      <li className="py-4">
        <form
          aria-label="Editar tarefa"
          onSubmit={async (event) => {
            event.preventDefault();
            const body = { ...form, due_date: form.due_date || null };
            if (await act(() => api(path, "PATCH", body))) setEditing(false);
          }}
          className="grid items-end gap-3 sm:grid-cols-[1fr_12rem_11rem_auto_auto]"
        >
          <Field
            label="Tarefa"
            required
            maxLength={200}
            value={form.title}
            onChange={(event) => setForm({ ...form, title: event.target.value })}
          />
          <Field
            label="Responsável"
            maxLength={120}
            value={form.responsible}
            onChange={(event) => setForm({ ...form, responsible: event.target.value })}
          />
          <Field
            label="Prazo"
            type="date"
            value={form.due_date}
            onChange={(event) => setForm({ ...form, due_date: event.target.value })}
          />
          <Button className="min-h-11">Salvar</Button>
          <Button
            type="button"
            variant="outline"
            className="min-h-11"
            onClick={() => setEditing(false)}
          >
            Cancelar
          </Button>
        </form>
      </li>
    );
  }
  return (
    <li className="flex flex-wrap items-center gap-x-4 gap-y-2 py-3">
      <label className="flex min-w-0 flex-1 basis-60 cursor-pointer items-start gap-3">
        <input
          type="checkbox"
          checked={!!task.done_at}
          onChange={(event) => act(() => api(path, "PATCH", { done: event.target.checked }))}
          className="mt-0.5 size-5 shrink-0 accent-(--accent)"
        />
        <span className="min-w-0 break-words">
          <span className={cn(task.done_at && "text-muted line-through")}>{task.title}</span>
          {task.responsible && (
            <span className="block text-sm text-muted">Responsável: {task.responsible}</span>
          )}
          {(task.due_date || task.done_at) && (
            <span className={cn("block text-sm", late ? "text-danger" : "text-muted")}>
              {task.done_at
                ? `Concluída em ${formatDate(task.done_at)}`
                : `${late ? "Atrasada, prazo era" : "Prazo"} ${formatDay(task.due_date!)}`}
            </span>
          )}
        </span>
      </label>
      <div className="flex gap-2">
        {!task.done_at && (
          <Button
            variant="outline"
            onClick={() => {
              setForm(fields(task));
              setEditing(true);
            }}
          >
            Editar
          </Button>
        )}
        <Button
          variant="danger"
          aria-label={asking ? "Confirmar exclusão" : `Excluir ${task.title}`}
          onClick={() => (asking ? act(() => api(path, "DELETE")) : setAsking(true))}
          onBlur={() => setAsking(false)}
        >
          {asking ? "Confirmar" : <Trash2 className="size-4" aria-hidden />}
        </Button>
      </div>
    </li>
  );
}
