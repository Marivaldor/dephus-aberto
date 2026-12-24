"use client";

import { Trash2, Upload } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { type ChangeEvent, type FormEvent, useEffect, useRef, useState } from "react";

import { Button, Field, Loading, Notice, PageHeader } from "@/components/ui";
import { Section } from "@/components/ui/section";
import { Select } from "@/components/ui/select";
import { api, type Context, type FileList, type FileSearch, type StoredFile } from "@/lib/api";
import { formatDate, formatSize } from "@/lib/format";
import { useLoad } from "@/lib/use-load";

type Act = (action: () => Promise<unknown>) => Promise<boolean>;

const LIMIT = 10 * 1024 * 1024;

export function Files() {
  const router = useRouter();
  const slug = useSearchParams().get("contexto") ?? "pessoal";
  const path = `/api/v1/contexts/${slug}/documents`;
  const contexts = useLoad<Context[]>("/api/v1/contexts");
  const { data, error, act, reload } = useLoad<FileList>(path);
  const reading = data?.items.some((file) => file.status === "na_fila" || file.status === "lendo");
  const preparing = data?.items.some((file) => file.waiting > 0);
  const interval = reading ? 3000 : preparing ? 15_000 : 0;

  useEffect(() => {
    if (!interval) return;
    const timer = setInterval(() => !document.hidden && void reload(), interval);
    return () => clearInterval(timer);
  }, [interval, reload]);

  return (
    <>
      <PageHeader title="Arquivos">
        O Dephus lê os arquivos aqui mesmo, encontra trechos por palavras ou pelo significado e
        mostra de onde veio cada resposta.
      </PageHeader>
      <div className="mb-8 max-w-xs">
        <Select
          label="Contexto"
          value={slug}
          onChange={(event) => router.push(`/arquivos?contexto=${event.target.value}`)}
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
      {data && !data.allowed && (
        <Notice tone="warn">
          Este contexto exige autorização formal antes de guardar arquivos. O registro fica em{" "}
          <Link href="/contextos" className="underline">
            Contextos
          </Link>
          .
        </Notice>
      )}
      {data && (
        <div key={slug} className="mt-8 space-y-9">
          {data.allowed && <Sender path={path} reload={reload} used={data.used} limit={data.limit} />}
          {data.allowed && data.items.length + data.copies > 0 && <Search path={path} />}
          <Section
            title="Guardados"
            note="Com “Usar no chat” marcado, os trechos ligados à pergunta vão para o modelo de IA que estiver escolhido."
          >
            {data.copies > 0 && (
              <p className="mb-3 text-sm text-muted">
                A busca também cobre{" "}
                {data.copies === 1 ? "1 texto guardado" : `${data.copies} textos guardados`} por{" "}
                <Link href="/reunioes" className="underline">
                  Reuniões
                </Link>{" "}
                ou{" "}
                <Link href="/notion" className="underline">
                  Notion
                </Link>
                .
              </p>
            )}
            <ul className="divide-y divide-line border-y border-line">
              {data.items.length === 0 && (
                <li className="py-4 text-muted">Nenhum arquivo neste contexto.</li>
              )}
              {data.items.map((file) => (
                <Row key={file.id} file={file} act={act} />
              ))}
            </ul>
          </Section>
        </div>
      )}
    </>
  );
}

function Sender({
  path,
  reload,
  used,
  limit,
}: {
  path: string;
  reload: () => Promise<void>;
  used: number;
  limit: number;
}) {
  const input = useRef<HTMLInputElement>(null);
  const [sending, setSending] = useState("");
  const [problems, setProblems] = useState<string[]>([]);

  async function send(event: ChangeEvent<HTMLInputElement>) {
    const chosen = [...(event.target.files ?? [])];
    event.target.value = "";
    const failed: string[] = [];
    for (const file of chosen) {
      setSending(file.name);
      const form = new FormData();
      form.append("file", file);
      try {
        if (file.size > LIMIT) throw new Error("O arquivo passa de 10 MB.");
        await api(path, "POST", form);
      } catch (cause) {
        failed.push(`${file.name}: ${(cause as Error).message}`);
      }
      await reload();
    }
    setSending("");
    setProblems(failed);
  }

  return (
    <Section title="Enviar arquivos">
      <input
        ref={input}
        type="file"
        multiple
        accept=".pdf,.docx,.md,.txt,.csv"
        aria-label="Escolher arquivos"
        className="sr-only"
        tabIndex={-1}
        onChange={send}
      />
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <Button disabled={!!sending} onClick={() => input.current?.click()}>
          <Upload className="size-4" aria-hidden />
          {sending ? "Enviando…" : "Escolher arquivos"}
        </Button>
        <p className="min-w-0 break-words text-sm text-muted">
          {sending ||
            `PDF, Word (.docx), Markdown, texto ou CSV, até 10 MB cada. Em uso: ${formatSize(used)} de ${formatSize(limit)}.`}
        </p>
      </div>
      <div className="mt-3 space-y-2">
        {problems.map((problem) => (
          <Notice key={problem}>{problem}</Notice>
        ))}
      </div>
    </Section>
  );
}

function Search({ path }: { path: string }) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState<FileSearch | null>(null);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      setResult(await api<FileSearch>(`${path}/search?q=${encodeURIComponent(text)}`));
    } catch (cause) {
      setError((cause as Error).message);
    }
    setBusy(false);
  }

  return (
    <Section title="Buscar nos arquivos">
      <form onSubmit={submit} className="grid max-w-2xl grid-cols-[1fr_auto] items-end gap-3">
        <Field
          label="O que você procura"
          required
          maxLength={1000}
          value={text}
          onChange={(event) => setText(event.target.value)}
        />
        <Button className="min-h-11" disabled={busy}>
          Buscar
        </Button>
      </form>
      <div className="mt-4 space-y-3" aria-live="polite">
        {error && <Notice>{error}</Notice>}
        {result && !result.meaning && (
          <Notice tone="warn">
            A busca por significado está indisponível agora. O resultado usa só as palavras.
          </Notice>
        )}
        {result?.items.length === 0 && <p className="text-muted">Nada encontrado.</p>}
        {!!result?.items.length && (
          <ul aria-label="Resultados" className="divide-y divide-line border-y border-line">
            {result.items.map((item) => (
              <li key={`${item.document}-${item.position}`} className="py-4">
                <Link
                  href={`/arquivos/${item.document}#trecho-${item.position}`}
                  className="break-words font-medium hover:underline"
                >
                  {item.name}
                  {item.page ? `, página ${item.page}` : `, trecho ${item.position}`}
                </Link>
                <p className="mt-1 line-clamp-4 break-words whitespace-pre-line">{item.text}</p>
                <p className="mt-1 text-sm text-muted">
                  Encontrado{" "}
                  {[item.by_words && "pelas palavras", item.by_meaning && "pelo significado"]
                    .filter(Boolean)
                    .join(" e ")}
                </p>
              </li>
            ))}
          </ul>
        )}
      </div>
    </Section>
  );
}

function describe(file: StoredFile) {
  if (file.status === "falhou") return file.error;
  if (file.status !== "pronto") return `${file.status_label}…`;
  const parts = [];
  if (file.pages) parts.push(file.pages === 1 ? "1 página" : `${file.pages} páginas`);
  if (file.empty_pages) {
    parts.push(
      file.empty_pages === 1
        ? "1 página sem texto, talvez digitalizada"
        : `${file.empty_pages} páginas sem texto, talvez digitalizadas`,
    );
  }
  if (file.waiting) parts.push("busca por significado em preparo");
  const text = parts.join(", ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}

function Row({ file, act }: { file: StoredFile; act: Act }) {
  const path = `/api/v1/documents/${file.id}`;
  const [asking, setAsking] = useState(false);
  return (
    <li className="flex flex-wrap items-center gap-x-4 gap-y-2 py-3">
      <div className="min-w-0 flex-1 basis-60">
        {file.status === "pronto" ? (
          <Link href={`/arquivos/${file.id}`} className="break-words hover:underline">
            {file.name}
          </Link>
        ) : (
          <span className="break-words">{file.name}</span>
        )}
        <p className={`text-sm ${file.status === "falhou" ? "text-danger" : "text-muted"}`}>
          {describe(file)}
        </p>
        <p className="text-sm text-muted">
          {formatSize(file.size)}, enviado em {formatDate(file.created_at)}
        </p>
      </div>
      <label className="flex min-h-10 cursor-pointer items-center gap-2 text-sm">
        <input
          type="checkbox"
          aria-label={`Usar ${file.name} no chat`}
          checked={file.use_in_chat}
          onChange={(event) => act(() => api(path, "PATCH", { use_in_chat: event.target.checked }))}
          className="size-5 shrink-0 accent-(--accent)"
        />
        Usar no chat
      </label>
      <div className="flex gap-2">
        {file.status === "falhou" && (
          <Button variant="outline" onClick={() => act(() => api(path, "POST"))}>
            Tentar de novo
          </Button>
        )}
        <Button
          variant="danger"
          aria-label={asking ? "Confirmar exclusão" : `Excluir ${file.name}`}
          onClick={() => (asking ? act(() => api(path, "DELETE")) : setAsking(true))}
          onBlur={() => setAsking(false)}
        >
          {asking ? "Confirmar" : <Trash2 className="size-4" aria-hidden />}
        </Button>
      </div>
    </li>
  );
}
