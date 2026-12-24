"use client";

import { Upload } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { type ChangeEvent, useRef, useState } from "react";

import { Button, Loading, Notice, PageHeader } from "@/components/ui";
import { Section } from "@/components/ui/section";
import { Select } from "@/components/ui/select";
import { api, type Context, type SkillContent, type SkillList } from "@/lib/api";
import { useLoad } from "@/lib/use-load";

import { Editor } from "./editor";

const BLANK: SkillContent = {
  document: `---
name: nome-da-skill
description: O que ela faz e quando o Dephus deve usar.
---
Escreva aqui as instruções.
`,
  script: "",
  tests: [],
};

export function Skills() {
  const router = useRouter();
  const slug = useSearchParams().get("contexto") ?? "pessoal";
  const path = `/api/v1/contexts/${slug}/skills`;
  const contexts = useLoad<Context[]>("/api/v1/contexts");
  const { data, error } = useLoad<SkillList>(path);
  const [editing, setEditing] = useState<SkillContent | null>(null);

  if (editing) {
    return (
      <Editor
        title="Nova Skill"
        path={path}
        content={editing}
        onSaved={(id) => router.push(`/skills/${id}`)}
        onClose={() => setEditing(null)}
      />
    );
  }
  return (
    <>
      <PageHeader title="Skills">
        Capacidades que o chat pode usar. Um script roda isolado, sem internet e sem acesso a
        arquivos ou senhas, e só vale depois de passar nos testes e ser ativado por você.
      </PageHeader>
      <div className="mb-8 max-w-xs">
        <Select
          label="Contexto"
          value={slug}
          onChange={(event) => router.push(`/skills?contexto=${event.target.value}`)}
        >
          {contexts.data?.map((c) => (
            <option key={c.slug} value={c.slug}>
              {c.name}
            </option>
          ))}
        </Select>
      </div>
      {error && <Notice>{error}</Notice>}
      {!data && !error && <Loading />}
      {data && (
        <div className="space-y-9">
          {!data.chat_tools && data.items.some((skill) => skill.enabled) && (
            <Notice tone="warn">
              As ferramentas do chat estão desligadas neste contexto, então estas Skills não são
              usadas. A chave fica em{" "}
              <Link href="/contextos" className="underline">
                Contextos
              </Link>
              .
            </Notice>
          )}
          <Section title="Suas Skills">
            <ul className="mb-4 divide-y divide-line border-y border-line">
              {data.items.length === 0 && (
                <li className="py-4 text-muted">
                  Nenhuma neste contexto. Comece por um modelo ou importe um pacote.
                </li>
              )}
              {data.items.map((skill) => (
                <li key={skill.id} className="py-4 break-words">
                  <Link href={`/skills/${skill.id}`} className="font-medium underline">
                    {skill.slug}
                  </Link>
                  <p className="text-sm text-muted">
                    {skill.enabled ? `Ligada, versão ${skill.active}` : "Desligada"}
                    {skill.latest.number !== skill.active &&
                      `. Última versão: ${skill.latest.number}, ${LATEST[skill.latest.status]}`}
                  </p>
                  <p className="mt-1 max-w-2xl text-sm">{skill.description}</p>
                </li>
              ))}
            </ul>
            <div className="flex flex-wrap gap-2">
              <Button onClick={() => setEditing(BLANK)}>Nova Skill</Button>
              <Import path={path} />
            </div>
          </Section>
          <Section
            title="Modelos"
            note="Escolher um modelo abre o editor já preenchido. Nada é criado antes de você salvar."
          >
            <ul className="divide-y divide-line border-y border-line">
              {data.templates.map((template) => (
                <li key={template.name} className="flex flex-wrap items-center gap-x-4 gap-y-3 py-4">
                  <div className="min-w-0 flex-1 basis-72">
                    <p className="font-medium">{template.name}</p>
                    <p className="text-sm text-muted">{template.about}</p>
                  </div>
                  <Button
                    variant="outline"
                    aria-label={`Usar o modelo ${template.name}`}
                    onClick={() => setEditing(template)}
                  >
                    Usar modelo
                  </Button>
                </li>
              ))}
            </ul>
          </Section>
        </div>
      )}
    </>
  );
}

const LATEST = { testando: "em teste", aprovada: "pronta para ativar", reprovada: "reprovada" };

function Import({ path }: { path: string }) {
  const router = useRouter();
  const input = useRef<HTMLInputElement>(null);
  const [error, setError] = useState("");

  async function send(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    setError("");
    const form = new FormData();
    form.append("file", file);
    try {
      const created = await api<{ id: string }>(`${path}/import`, "POST", form);
      router.push(`/skills/${created.id}`);
    } catch (cause) {
      setError((cause as Error).message);
    }
  }

  return (
    <>
      <input
        ref={input}
        type="file"
        accept=".zip"
        aria-label="Pacote da Skill"
        className="sr-only"
        tabIndex={-1}
        onChange={send}
      />
      <Button variant="outline" onClick={() => input.current?.click()}>
        <Upload className="size-4" aria-hidden />
        Importar pacote .zip
      </Button>
      {error && (
        <div className="basis-full">
          <Notice>{error}</Notice>
        </div>
      )}
    </>
  );
}
