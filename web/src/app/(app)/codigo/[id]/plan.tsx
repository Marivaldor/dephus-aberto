import Link from "next/link";
import { type ReactNode, useState } from "react";

import { Button, Field, Notice } from "@/components/ui";
import { Area } from "@/components/ui/area";
import { Section } from "@/components/ui/section";
import type { FixDetail } from "@/lib/api";

export type Send = (place: string, body?: object) => Promise<boolean>;

export function Plan({ data }: { data: FixDetail }) {
  const plan = data.plan;
  if (!plan) return null;
  return (
    <Section title="Plano" note="Escrito pela IA a partir da cópia. Confira antes de autorizar.">
      <div className="max-w-2xl space-y-5 break-words">
        <Part title="Como o projeto funciona">
          <p>{plan.understanding}</p>
        </Part>
        {plan.impact && (
          <Part title="Impacto">
            <p>{plan.impact}</p>
          </Part>
        )}
        <Part title="Passos">
          <ol className="list-decimal space-y-1 pl-5">
            {plan.steps.map((step, position) => (
              <li key={position}>{step}</li>
            ))}
          </ol>
        </Part>
        <Risks risks={plan.risks} />
        {plan.files.length > 0 && (
          <Part title="Arquivos envolvidos">
            <ul className="space-y-1 text-sm">
              {plan.files.map((name) => (
                <li key={name}>
                  <code>{name}</code>
                  {plan.new.includes(name) && <span className="text-muted"> (novo)</span>}
                </li>
              ))}
            </ul>
          </Part>
        )}
      </div>
    </Section>
  );
}

export function Part({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div>
      <h3 className="mb-1 text-sm font-medium text-muted">{title}</h3>
      {children}
    </div>
  );
}

export function Risks({ risks }: { risks: string[] }) {
  if (!risks.length) return null;
  return (
    <Part title="Riscos">
      <ul className="list-disc space-y-1 pl-5">
        {risks.map((risk, position) => (
          <li key={position}>{risk}</li>
        ))}
      </ul>
    </Part>
  );
}

/** A primeira autorização e, depois da revisão, um novo pedido sobre as mesmas alterações. */
export function Authorize({ data, send }: { data: FixDetail; send: Send }) {
  const [guidance, setGuidance] = useState("");
  const [budget, setBudget] = useState(data.budget_usd);
  const [busy, setBusy] = useState(false);
  const again = data.changed.length > 0;
  const title = again ? "Pedir um ajuste" : "Autorizar a correção";

  if (!data.ai.allowed) {
    return (
      <Notice tone="warn">
        A IA não pode trabalhar nesta cópia agora. Confira{" "}
        <Link href="/contextos" className="underline">
          Contextos
        </Link>{" "}
        e{" "}
        <Link href="/ia" className="underline">
          IA e custos
        </Link>
        .
      </Notice>
    );
  }
  return (
    <Section
      title={title}
      note="A autorização vale só para a cópia dentro do Dephus. Enviar ao GitHub é outro pedido."
    >
      <form
        aria-label={title}
        className="max-w-2xl space-y-4"
        onSubmit={async (event) => {
          event.preventDefault();
          setBusy(true);
          await send("/authorize", { guidance, budget_usd: budget });
          setBusy(false);
        }}
      >
        <Area
          label={again ? "O que mudar" : "Orientação para a correção (opcional)"}
          required={again}
          maxLength={2000}
          value={guidance}
          onChange={(event) => setGuidance(event.target.value)}
        />
        <div className="grid grid-cols-[minmax(0,12rem)_auto] items-end justify-start gap-3">
          <Field
            label="Limite de gasto (US$)"
            type="number"
            required
            min={0.05}
            max={20}
            step={0.05}
            value={budget}
            onChange={(event) => setBudget(event.target.value)}
          />
          <Button className="min-h-11" disabled={busy}>
            {again ? "Pedir ajuste" : "Autorizar"}
          </Button>
        </div>
        <p className="text-sm text-muted">
          O código vai para {data.ai.name}. O limite soma tudo o que esta correção já gastou.
        </p>
      </form>
    </Section>
  );
}
