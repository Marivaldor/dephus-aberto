"use client";

import { RefreshCw } from "lucide-react";
import { type FormEvent, useEffect, useState } from "react";

import { BriefingSchedule } from "@/components/briefing";
import { Button, Field, Loading, Notice, PageHeader } from "@/components/ui";
import { Section } from "@/components/ui/section";
import { api, type Collector, type Heartbeat, type NoticeSettings, type Signal } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { refreshStatus } from "@/lib/status";
import { useLoad } from "@/lib/use-load";

type Act = (action: () => Promise<unknown>) => Promise<boolean>;

export default function MonitoringPage() {
  const { data, error, act, reload } = useLoad<Heartbeat>("/api/v1/heartbeat");
  const settings = useLoad<NoticeSettings>("/api/v1/notifications/settings");
  const [now, setNow] = useState(0);

  useEffect(() => {
    const update = () => {
      setNow(Date.now());
      void reload();
    };
    const first = setTimeout(update, 0);
    const timer = setInterval(() => !document.hidden && update(), 15_000);
    return () => {
      clearTimeout(first);
      clearInterval(timer);
    };
  }, [reload]);

  const last = data?.last_run;
  const late = !!last && now - new Date(last.created_at).getTime() > 20 * 60_000;
  const labels = Object.fromEntries(data?.collectors.map((c) => [c.key, c.label]) ?? []);

  async function verify() {
    if (await act(() => api("/api/v1/heartbeat", "POST"))) {
      setTimeout(() => {
        void reload();
        refreshStatus();
      }, 2500);
    }
  }

  return (
    <>
      <PageHeader title="Monitoramento">
        O que o Dephus verifica sozinho. As decisões seguem regras fixas, sem IA e sem custo.
      </PageHeader>
      {(error || settings.error) && <Notice>{error || settings.error}</Notice>}
      {!data && !error && <Loading />}
      {data && (
        <div className="space-y-9">
          <div className="flex flex-wrap items-center gap-4">
            <Button variant="outline" onClick={verify}>
              <RefreshCw className="size-4" aria-hidden />
              Verificar agora
            </Button>
            <p className="text-sm text-muted">
              {last ? `Última verificação em ${formatDate(last.created_at)}` : "Ainda não verificou"}
            </p>
          </div>
          {late && (
            <Notice tone="warn">
              O monitoramento está sem rodar há mais de 20 minutos. Confira a parada geral e o
              serviço worker.
            </Notice>
          )}
          {!!last?.failures.length && (
            <Notice>Falhou na última rodada: {last.failures.map((k) => labels[k]).join(", ")}.</Notice>
          )}
          <Section title="Situações em aberto">
            <Signals items={data.open} empty="Nenhuma situação em aberto." />
          </Section>
          <Section title="Verificações">
            <ul className="divide-y divide-line border-y border-line">
              {data.collectors.map((collector) => (
                <Rule key={collector.key} collector={collector} act={act} />
              ))}
            </ul>
          </Section>
          <BriefingSchedule />
          {settings.data && (
            <Section
              title="Silêncio e limite"
              note="Avisos comuns retidos chegam juntos no fim do silêncio. Avisos críticos chegam sempre."
            >
              <Quiet
                key={JSON.stringify(settings.data)}
                settings={settings.data}
                act={settings.act}
              />
            </Section>
          )}
          {data.resolved.length > 0 && (
            <Section title="Resolvidas há pouco">
              <Signals items={data.resolved} />
            </Section>
          )}
        </div>
      )}
    </>
  );
}

function Signals({ items, empty }: { items: Signal[]; empty?: string }) {
  return (
    <ul className="divide-y divide-line border-y border-line">
      {items.length === 0 && <li className="py-4 text-muted">{empty}</li>}
      {items.map((signal) => (
        <li key={signal.id} className="py-4">
          <p className="font-medium">{signal.title}</p>
          <p className="break-words text-muted">{signal.detail}</p>
          <p className="mt-1 text-sm text-muted">
            {signal.context}. Desde {formatDate(signal.first_seen)}
            {signal.resolved_at && `, resolvida em ${formatDate(signal.resolved_at)}`}
          </p>
          <p className="text-sm text-muted">
            Decisão: {signal.outcome_label.toLowerCase()} ({signal.score} pontos). {signal.reason}
          </p>
        </li>
      ))}
    </ul>
  );
}

function Rule({ collector, act }: { collector: Collector; act: Act }) {
  const [threshold, setThreshold] = useState(String(collector.threshold ?? ""));
  const path = `/api/v1/heartbeat/collectors/${collector.key}`;
  const changed = threshold !== String(collector.threshold ?? "");

  return (
    <li className="flex flex-wrap items-start justify-between gap-4 py-4">
      <label className="flex min-w-0 flex-1 basis-72 cursor-pointer items-start gap-3">
        <input
          type="checkbox"
          checked={collector.enabled}
          onChange={(event) => act(() => api(path, "PATCH", { enabled: event.target.checked }))}
          className="mt-0.5 size-5 shrink-0 accent-(--accent)"
        />
        <span>
          <span className="block font-medium">{collector.label}</span>
          <span className="text-sm text-muted">{collector.description}</span>
        </span>
      </label>
      {collector.threshold !== null && (
        <form
          onSubmit={(event) => {
            event.preventDefault();
            void act(() => api(path, "PATCH", { threshold: Number(threshold) }));
          }}
          className="flex items-center gap-2 text-sm"
        >
          <input
            type="number"
            aria-label={`Limite de ${collector.label}`}
            min={1}
            max={collector.maximum}
            required
            value={threshold}
            onChange={(event) => setThreshold(event.target.value)}
            className="h-10 w-20 rounded-lg border border-line bg-panel px-2 text-base tabular-nums"
          />
          <span className="text-muted">{collector.unit}</span>
          {changed && <Button>Salvar</Button>}
        </form>
      )}
    </li>
  );
}

function Quiet({ settings, act }: { settings: NoticeSettings; act: Act }) {
  const [form, setForm] = useState({
    quiet_start: settings.quiet_start.slice(0, 5),
    quiet_end: settings.quiet_end.slice(0, 5),
    daily_limit: String(settings.daily_limit),
  });
  const set = (changes: Partial<typeof form>) => setForm((now) => ({ ...now, ...changes }));

  function submit(event: FormEvent) {
    event.preventDefault();
    void act(() =>
      api("/api/v1/notifications/settings", "PATCH", {
        ...form,
        daily_limit: Number(form.daily_limit),
      }),
    );
  }

  return (
    <form onSubmit={submit} className="grid max-w-2xl gap-4 sm:grid-cols-3">
      <Field
        label="Silêncio começa"
        type="time"
        required
        value={form.quiet_start}
        onChange={(event) => set({ quiet_start: event.target.value })}
      />
      <Field
        label="Silêncio termina"
        type="time"
        required
        value={form.quiet_end}
        onChange={(event) => set({ quiet_end: event.target.value })}
      />
      <Field
        label="Avisos comuns por dia"
        type="number"
        min={0}
        max={100}
        required
        value={form.daily_limit}
        onChange={(event) => set({ daily_limit: event.target.value })}
      />
      <Button className="w-fit">Salvar silêncio e limite</Button>
    </form>
  );
}
