"use client";

import { type ComponentProps, type FormEvent, useEffect, useId, useState } from "react";

import { Button, Notice, PageHeader } from "@/components/ui";
import { api, type SkillContent } from "@/lib/api";

const SAMPLE = JSON.stringify(
  [{ name: "Exemplo", input: {}, data: {}, expect: {} }],
  null,
  2,
);

export function Editor({
  title,
  path,
  content,
  onSaved,
  onClose,
}: {
  title: string;
  path: string;
  content: SkillContent;
  onSaved: (id: string) => void;
  onClose: () => void;
}) {
  const [document, setDocument] = useState(content.document);
  const [script, setScript] = useState(content.script);
  const [tests, setTests] = useState(
    content.tests.length ? JSON.stringify(content.tests, null, 2) : "",
  );
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  // O editor troca a tela no lugar: sem isto, abriria na altura do botão clicado.
  useEffect(() => {
    window.scrollTo(0, 0);
  }, []);

  async function save(event: FormEvent) {
    event.preventDefault();
    setError("");
    let cases: unknown;
    try {
      cases = JSON.parse(tests.trim() || "[]");
    } catch {
      setError("Os testes não estão em JSON válido.");
      return;
    }
    setBusy(true);
    try {
      const body = { document, script, tests: cases };
      onSaved((await api<{ id: string }>(path, "POST", body)).id);
    } catch (cause) {
      setError((cause as Error).message);
      setBusy(false);
    }
  }

  return (
    <>
      <PageHeader title={title}>
        Salvar cria uma versão e roda os testes. A versão em uso só muda quando você ativar outra.
      </PageHeader>
      <form onSubmit={save} aria-label="Skill" className="max-w-3xl space-y-6">
        <Code
          label="SKILL.md"
          hint="No cabeçalho: name, description, inputs, outputs e permissions (tarefas, agenda). Depois dele, as instruções. Se o nome já existir neste contexto, vira uma versão nova dele."
          rows={16}
          required
          maxLength={40_000}
          value={document}
          onChange={(event) => setDocument(event.target.value)}
        />
        <Code
          label="Script em Python (opcional)"
          hint="Uma função run(entrada, dados) que devolve um dicionário com as saídas declaradas. Só a biblioteca padrão do Python 3.12, até cerca de 5 segundos e 128 MB."
          rows={script ? 16 : 5}
          maxLength={60_000}
          value={script}
          onChange={(event) => setScript(event.target.value)}
        />
        {script.trim() && (
          <Code
            label="Testes"
            hint="Em JSON, com pelo menos um caso. Use só dados fictícios: os testes nunca leem os seus."
            rows={12}
            required
            placeholder={SAMPLE}
            value={tests}
            onChange={(event) => setTests(event.target.value)}
          />
        )}
        {error && <Notice>{error}</Notice>}
        <div className="flex gap-2">
          <Button disabled={busy}>Salvar e testar</Button>
          <Button type="button" variant="outline" onClick={onClose}>
            Cancelar
          </Button>
        </div>
      </form>
    </>
  );
}

function Code({ label, hint, ...props }: ComponentProps<"textarea"> & { label: string; hint: string }) {
  const id = useId();
  return (
    <div className="space-y-1.5">
      <label htmlFor={id} className="block text-sm font-medium">
        {label}
      </label>
      <textarea
        id={id}
        spellCheck={false}
        aria-describedby={`${id}-note`}
        className="w-full resize-y rounded-lg border border-line bg-panel p-3 font-mono text-sm leading-relaxed"
        {...props}
      />
      <p id={`${id}-note`} className="text-sm text-muted">
        {hint}
      </p>
    </div>
  );
}
