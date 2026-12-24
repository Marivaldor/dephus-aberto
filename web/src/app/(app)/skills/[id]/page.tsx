"use client";

import { Trash2 } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { useSensitiveAction } from "@/components/confirm-code";
import { Button, Loading, Notice, PageHeader } from "@/components/ui";
import { Section } from "@/components/ui/section";
import { api, type Skill, type SkillVersion } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { useLoad } from "@/lib/use-load";

import { Editor } from "../editor";

type Detail = Skill & { versions: SkillVersion[] };

export default function SkillPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const { data, error, act, reload } = useLoad<Detail>(`/api/v1/skills/${id}`);
  const { run, dialog } = useSensitiveAction();
  const [editing, setEditing] = useState(false);
  const [asking, setAsking] = useState(false);
  const testing = data?.versions.some((version) => version.status === "testando");

  useEffect(() => {
    if (!testing) return;
    const timer = setInterval(() => !document.hidden && void reload(), 2000);
    return () => clearInterval(timer);
  }, [testing, reload]);

  if (!data) return error ? <Notice>{error}</Notice> : <Loading />;
  if (editing) {
    return (
      <Editor
        title={`Nova versão de ${data.slug}`}
        path={`/api/v1/contexts/${data.context}/skills`}
        content={data.versions[0]}
        onSaved={(saved) => {
          setEditing(false);
          // Trocar o nome no cabeçalho cria outra Skill.
          if (saved === id) void reload();
          else router.push(`/skills/${saved}`);
        }}
        onClose={() => setEditing(false)}
      />
    );
  }
  const current = data.versions.find((version) => version.number === data.active);
  const list = `/skills?contexto=${data.context}`;

  async function remove() {
    let removed = false;
    await act(() =>
      run(async () => {
        await api(`/api/v1/skills/${id}`, "DELETE");
        removed = true;
        router.push(list);
      }),
    );
    if (!removed) setAsking(false);
  }

  return (
    <>
      <PageHeader title={data.slug}>{data.description}</PageHeader>
      {error && <Notice>{error}</Notice>}
      <div className="space-y-9">
        <div className="flex flex-wrap items-center gap-2">
          <p className="mr-2 text-sm">
            {data.enabled ? `Ligada, versão ${data.active}` : "Desligada"}
          </p>
          {data.enabled && (
            <Button
              variant="outline"
              onClick={() => act(() => api(`/api/v1/skills/${id}/disable`, "POST"))}
            >
              Desligar
            </Button>
          )}
          <Button variant="outline" onClick={() => setEditing(true)}>
            Editar em nova versão
          </Button>
          <Button
            variant="danger"
            onClick={() => (asking ? remove() : setAsking(true))}
            onBlur={() => setAsking(false)}
          >
            <Trash2 className="size-4" aria-hidden />
            {asking ? "Confirmar exclusão" : "Excluir"}
          </Button>
        </div>
        <Section
          title="Versões"
          note="Uma versão nunca muda. Para voltar atrás, ative uma anterior."
        >
          <ul className="divide-y divide-line border-y border-line">
            {data.versions.map((version) => (
              <Version
                key={version.id}
                version={version}
                current={current}
                active={data.enabled && version.number === data.active}
                onActivate={() =>
                  act(() =>
                    run(() => api(`/api/v1/skills/versions/${version.id}/activate`, "POST")),
                  )
                }
                onTest={() => act(() => api(`/api/v1/skills/versions/${version.id}/test`, "POST"))}
              />
            ))}
          </ul>
        </Section>
        <Link href={list} className="inline-block text-sm underline">
          Voltar às Skills
        </Link>
      </div>
      {dialog}
    </>
  );
}

function Version({
  version,
  current,
  active,
  onActivate,
  onTest,
}: {
  version: SkillVersion;
  current?: SkillVersion;
  active: boolean;
  onActivate: () => void;
  onTest: () => void;
}) {
  const before = current?.permissions.map((p) => p.key) ?? [];
  const failed = version.report.filter((line) => !line.ok);
  return (
    <li aria-label={`Versão ${version.number}`} className="space-y-3 py-5">
      <div className="flex flex-wrap items-start gap-x-4 gap-y-3">
        <div className="min-w-0 flex-1 basis-64">
          <p className="font-medium">
            Versão {version.number}
            {active && ", em uso"}
          </p>
          <p className="text-sm text-muted">
            {version.script ? version.status_label : "Só instruções, sem script"}
            {version.status === "testando" ? "… " : ". "}
            Criada em {formatDate(version.created_at)}.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          {!active && version.status === "aprovada" && (
            <Button aria-label={`Ativar versão ${version.number}`} onClick={onActivate}>
              Ativar
            </Button>
          )}
          {version.status === "reprovada" && (
            <Button variant="outline" onClick={onTest}>
              Testar de novo
            </Button>
          )}
          <a
            href={`/api/v1/skills/versions/${version.id}/package`}
            aria-label={`Exportar versão ${version.number}`}
            className="inline-flex min-h-10 items-center rounded-lg border border-line bg-panel px-4 text-sm font-medium hover:bg-accent-soft"
          >
            Exportar
          </a>
        </div>
      </div>
      <div className="text-sm">
        {version.permissions.length === 0 ? (
          <p>Não recebe nenhum dado seu, só o que o chat informar na entrada.</p>
        ) : (
          <>
            <p>O script pode:</p>
            <ul className="list-disc pl-5">
              {version.permissions.map((permission) => (
                <li key={permission.key}>
                  {permission.label}
                  {current && !before.includes(permission.key) && (
                    <strong> (permissão nova em relação à versão {current.number})</strong>
                  )}
                </li>
              ))}
            </ul>
          </>
        )}
      </div>
      {failed.length > 0 && (
        <ul className="space-y-1 text-sm break-words">
          {failed.map((line, index) => (
            <li key={index}>
              <span className="font-medium text-danger">Falhou: {line.name}.</span> {line.detail}
            </li>
          ))}
        </ul>
      )}
      <details className="text-sm">
        <summary className="cursor-pointer py-1">Ver o conteúdo</summary>
        <div className="mt-2 space-y-3">
          {[
            ["SKILL.md", version.document],
            ["scripts/main.py", version.script],
            ["tests/cases.json", version.tests.length ? JSON.stringify(version.tests, null, 2) : ""],
          ].map(
            ([name, text]) =>
              text && (
                <figure key={name}>
                  <figcaption className="text-muted">{name}</figcaption>
                  <pre className="mt-1 max-h-96 overflow-auto rounded-lg border border-line p-3 text-xs break-words whitespace-pre-wrap">
                    {text}
                  </pre>
                </figure>
              ),
          )}
        </div>
      </details>
    </li>
  );
}
