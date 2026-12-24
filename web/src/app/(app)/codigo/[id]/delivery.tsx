import Link from "next/link";
import { useState } from "react";

import { Button, Field } from "@/components/ui";
import { Section } from "@/components/ui/section";
import type { FixDetail } from "@/lib/api";

import type { Send } from "./plan";

export function Delivery({ data, send }: { data: FixDetail; send: Send }) {
  if (!data.can.push && !data.can.pull && !data.submissions.length) return null;
  return (
    <Section
      title="Enviar ao GitHub"
      note="São dois pedidos, cada um com a sua aprovação: o ramo e o pull request. O Dephus não faz merge nem publica."
    >
      <div className="max-w-2xl space-y-4">
        {data.submissions.length > 0 && (
          <ul className="divide-y divide-line border-y border-line">
            {data.submissions.map((row) => (
              <li key={row.id} className="py-2.5 break-words">
                {row.purpose}:{" "}
                {row.url ? (
                  <a href={row.url} target="_blank" rel="noreferrer" className="underline">
                    {row.title}
                  </a>
                ) : (
                  row.title
                )}
                <span className="block text-sm text-muted">
                  {row.status_label}
                  {row.error && `. ${row.error}`}
                </span>
              </li>
            ))}
          </ul>
        )}
        {!data.push_allowed && (data.can.push || data.can.pull) && (
          <p>
            O envio de código está desligado para este projeto. Ligue em{" "}
            <Link href="/github" className="underline">
              GitHub
            </Link>
            . O contexto também precisa da autonomia Copiloto ou superior.
          </p>
        )}
        {data.push_allowed && data.can.push && (
          <Ask
            key="branch"
            label="Mensagem do commit"
            button="Preparar envio do ramo"
            initial={data.title}
            send={(message) => send("/branch", { version: data.version, message })}
          />
        )}
        {data.push_allowed && data.can.pull && (
          <Ask
            key="pull"
            label="Título do pull request"
            button="Preparar pull request"
            initial={data.title}
            send={(title) => send("/pull", { version: data.version, title })}
          />
        )}
      </div>
    </Section>
  );
}

function Ask({
  label,
  button,
  initial,
  send,
}: {
  label: string;
  button: string;
  initial: string;
  send: (text: string) => Promise<boolean>;
}) {
  const [text, setText] = useState(initial);
  const [asked, setAsked] = useState(false);
  return (
    <form
      aria-label={button}
      className="space-y-3"
      onSubmit={async (event) => {
        event.preventDefault();
        setAsked(await send(text));
      }}
    >
      <Field
        label={label}
        required
        maxLength={200}
        value={text}
        onChange={(event) => setText(event.target.value)}
      />
      <Button variant="outline">{button}</Button>
      {asked && (
        <p role="status" className="text-sm">
          O envio espera a sua decisão em{" "}
          <Link href="/aprovacoes" className="underline">
            Aprovações
          </Link>
          .
        </p>
      )}
    </form>
  );
}
