"use client";

import { useRouter } from "next/navigation";
import { QRCodeSVG } from "qrcode.react";
import { type FormEvent, type ReactNode, useEffect, useState } from "react";

import { Avatar } from "@/components/avatar";
import { Button, CodeField, Field, Loading, Notice } from "@/components/ui";
import { ApiError, auth, sessionState } from "@/lib/api";

type Step = "loading" | "password" | "code" | "confirm" | "enroll" | "recovery";

const WRONG_CODE = "Código incorreto ou já utilizado. Aguarde o próximo código no aplicativo.";

export function SignIn() {
  const router = useRouter();
  const [step, setStep] = useState<Step>("loading");
  const [totp, setTotp] = useState<{ secret: string; totp_url: string } | null>(null);
  const [codes, setCodes] = useState<string[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function advance() {
    const state = await sessionState();
    if (state === "ready") router.replace("/");
    else setStep(state === "anonymous" ? "password" : state === "code" ? "code" : "confirm");
  }

  useEffect(() => {
    let active = true;
    sessionState().then(
      (state) => {
        if (!active) return;
        if (state === "ready") router.replace("/");
        else setStep(state === "anonymous" ? "password" : state === "code" ? "code" : "confirm");
      },
      (cause: Error) => {
        if (!active) return;
        setError(cause.message);
        setStep("password");
      },
    );
    return () => {
      active = false;
    };
  }, [router]);

  async function attempt(action: () => Promise<void>, wrong: string) {
    setBusy(true);
    setError("");
    try {
      await action();
    } catch (cause) {
      const rejected = cause instanceof ApiError && cause.status === 400;
      setError(rejected ? wrong : (cause as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const onSubmit =
    (action: (data: FormData) => Promise<void>, wrong: string) =>
    (event: FormEvent<HTMLFormElement>) => {
      event.preventDefault();
      const data = new FormData(event.currentTarget);
      return attempt(() => action(data), wrong);
    };
  const text = (data: FormData, name: string) => String(data.get(name) ?? "").trim();

  if (step === "loading") {
    return (
      <Shell>
        <Loading />
      </Shell>
    );
  }

  if (step === "password") {
    return (
      <Shell title="Entrar" subtitle="Acesse com seu e-mail e senha.">
        <form
          key="password"
          className="space-y-4"
          onSubmit={onSubmit(async (data) => {
            const needsCode = await auth.login(text(data, "email"), String(data.get("password")));
            if (needsCode) setStep("code");
            else await advance();
          }, "E-mail ou senha incorretos.")}
        >
          {error && <Notice>{error}</Notice>}
          <Field label="E-mail" name="email" type="email" autoComplete="username" required autoFocus />
          <Field
            label="Senha"
            name="password"
            type="password"
            autoComplete="current-password"
            required
          />
          <Button className="w-full" disabled={busy}>
            Entrar
          </Button>
        </form>
      </Shell>
    );
  }

  if (step === "code") {
    return (
      <Shell title="Segundo fator" subtitle="Digite o código do aplicativo ou um código de recuperação.">
        <form
          key="code"
          className="space-y-4"
          onSubmit={onSubmit(async (data) => {
            await auth.submitCode(text(data, "code"));
            await advance();
          }, WRONG_CODE)}
        >
          <CodeField name="code" label="Código" inputMode="text" autoFocus error={error} />
          <Button className="w-full" disabled={busy}>
            Continuar
          </Button>
        </form>
      </Shell>
    );
  }

  if (step === "confirm") {
    return (
      <Shell
        title="Ative o segundo fator"
        subtitle="Ele é obrigatório para usar o Dephus. Confirme sua senha para começar."
      >
        <form
          key="confirm"
          className="space-y-4"
          onSubmit={onSubmit(async (data) => {
            await auth.confirmPassword(String(data.get("password")));
            const created = await auth.newTotp();
            if (!created) return advance();
            setTotp(created);
            setStep("enroll");
          }, "Senha incorreta.")}
        >
          <Field
            label="Senha"
            name="password"
            type="password"
            autoComplete="current-password"
            required
            autoFocus
            error={error}
          />
          <Button className="w-full" disabled={busy}>
            Continuar
          </Button>
        </form>
      </Shell>
    );
  }

  if (step === "enroll" && totp) {
    return (
      <Shell
        title="Cadastre o aplicativo"
        subtitle="Leia o QR code com Google Authenticator, Microsoft Authenticator ou similar."
      >
        <form
          key="enroll"
          className="space-y-4"
          onSubmit={onSubmit(async (data) => {
            await auth.activateTotp(text(data, "code"));
            setCodes((await auth.recoveryCodes()).data.unused_codes);
            setStep("recovery");
          }, WRONG_CODE)}
        >
          <div className="mx-auto w-fit rounded-lg bg-white p-3">
            <QRCodeSVG value={totp.totp_url} size={176} title="QR code do segundo fator" />
          </div>
          <details className="text-sm text-muted">
            <summary className="cursor-pointer">Não consigo ler o QR code</summary>
            <p className="mt-2">Digite esta chave no aplicativo:</p>
            <code data-testid="secret" className="mt-1 block font-mono break-all text-ink">
              {totp.secret}
            </code>
          </details>
          <CodeField name="code" autoFocus error={error} />
          <Button className="w-full" disabled={busy}>
            Ativar segundo fator
          </Button>
        </form>
      </Shell>
    );
  }

  return (
    <Shell
      title="Guarde os códigos de recuperação"
      subtitle="Cada código funciona uma vez, caso você perca o celular. Salve em um gerenciador de senhas."
    >
      <ul className="grid grid-cols-2 gap-2 rounded-lg border border-line p-4 text-center font-mono text-sm">
        {codes.map((code) => (
          <li key={code}>{code}</li>
        ))}
      </ul>
      <Button className="mt-4 w-full" onClick={() => router.replace("/")}>
        Já guardei os códigos
      </Button>
    </Shell>
  );
}

function Shell({
  title,
  subtitle,
  children,
}: {
  title?: string;
  subtitle?: string;
  children: ReactNode;
}) {
  return (
    <main className="grid min-h-dvh grid-rows-[auto_1fr] md:grid-cols-2 md:grid-rows-1">
      <div className="flex items-end justify-center bg-stage pt-12 max-md:rounded-b-[1.75rem] md:items-center md:rounded-r-[1.75rem] md:pt-0">
        {/* No computador ele se senta sobre o próprio nome. */}
        <div className="text-center">
          <Avatar className="mx-auto w-40 md:w-64" />
          <p className="font-display text-7xl leading-none font-semibold tracking-tight max-md:hidden">
            Dephus
          </p>
        </div>
      </div>
      <div className="mx-auto flex w-full max-w-sm flex-col px-5 py-10 md:justify-center">
        {title && (
          <h1 className="font-display text-3xl font-semibold tracking-tight">{title}</h1>
        )}
        {subtitle && <p className="mt-1.5 mb-6 text-muted">{subtitle}</p>}
        {children}
      </div>
    </main>
  );
}
