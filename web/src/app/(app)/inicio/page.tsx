"use client";

import { ThumbsDown, ThumbsUp } from "lucide-react";
import Link from "next/link";
import { useEffect } from "react";

import { DailyBriefing } from "@/components/briefing";
import { Button, Loading, Notice, PageHeader } from "@/components/ui";
import { Section } from "@/components/ui/section";
import { type ActionRequest, type AIOverview, api, type Notification } from "@/lib/api";
import { cn } from "@/lib/cn";
import { formatDate, formatUsd } from "@/lib/format";
import { refreshStatus } from "@/lib/status";
import { useLoad } from "@/lib/use-load";

type Inbox = { items: Notification[]; unread: number; held: number };

const HOLDS = {
  resumo: "Aguardou o resumo",
  silencio: "Retido pelo horário de silêncio",
  limite: "Retido pelo limite diário",
};

export default function HomePage() {
  const inbox = useLoad<Inbox>("/api/v1/notifications");
  const actions = useLoad<{ pending: ActionRequest[] }>("/api/v1/actions");
  const ai = useLoad<AIOverview>("/api/v1/ai");
  const { reload } = inbox;

  useEffect(() => {
    const timer = setInterval(() => !document.hidden && void reload(), 15_000);
    return () => clearInterval(timer);
  }, [reload]);

  const pending = actions.data?.pending ?? [];
  return (
    <>
      <PageHeader title="Início">
        O resumo de hoje, o que depende de você e os avisos do Dephus.
      </PageHeader>
      {(inbox.error || actions.error) && <Notice>{inbox.error || actions.error}</Notice>}
      {!inbox.data && !inbox.error && <Loading />}
      {inbox.data && (
        <div className="space-y-9">
          {pending.length > 0 && (
            <Section title="Aguardando sua aprovação">
              <ul className="divide-y divide-line border-y border-line">
                {pending.map((action) => (
                  <li key={action.id} className="flex flex-wrap items-center gap-x-4 gap-y-1 py-3">
                    <span className="min-w-0 flex-1">{action.summary}</span>
                    <Link href="/aprovacoes" className="text-sm text-accent underline">
                      Revisar
                    </Link>
                  </li>
                ))}
              </ul>
            </Section>
          )}
          <DailyBriefing />
          <Section title="Avisos">
            {inbox.data.unread > 0 && (
              <Button
                variant="outline"
                className="mb-3"
                onClick={async () => {
                  await inbox.act(() => api("/api/v1/notifications/read", "POST"));
                  refreshStatus();
                }}
              >
                Marcar todos como lidos
              </Button>
            )}
            <NoticeList inbox={inbox.data} act={inbox.act} />
            {inbox.data.held > 0 && (
              <p className="mt-3 text-sm text-muted">
                {inbox.data.held === 1 ? "1 aviso aguarda" : `${inbox.data.held} avisos aguardam`} o
                próximo resumo. O horário fica em{" "}
                <Link href="/monitoramento" className="underline">
                  Monitoramento
                </Link>
                .
              </p>
            )}
          </Section>
          {ai.data && (
            <p className="text-sm text-muted">
              IA neste mês: {formatUsd(ai.data.spent_usd)} de{" "}
              {formatUsd(ai.data.settings.monthly_limit_usd)}.{" "}
              <Link href="/ia" className="underline">
                Ver custos
              </Link>
            </p>
          )}
        </div>
      )}
    </>
  );
}

function NoticeList({
  inbox,
  act,
}: {
  inbox: Inbox;
  act: (action: () => Promise<unknown>) => Promise<boolean>;
}) {
  if (inbox.items.length === 0) {
    return <p className="border-y border-line py-4 text-muted">Nenhum aviso até agora.</p>;
  }
  const sizes = Map.groupBy(inbox.items, (item) => item.batch ?? item.id);
  return (
    <ul className="divide-y divide-line border-y border-line">
      {[...sizes.values()].map((group) =>
        group.length === 1 ? (
          <Item key={group[0].id} item={group[0]} act={act} />
        ) : (
          <li key={group[0].batch} className="py-4">
            <h3 className="text-sm font-medium">
              Resumo de {formatDate(group[0].delivered_at)}: {group.length} avisos
            </h3>
            <ul className="mt-1 divide-y divide-line border-l border-line pl-4">
              {group.map((item) => (
                <Item key={item.id} item={item} act={act} />
              ))}
            </ul>
          </li>
        ),
      )}
    </ul>
  );
}

function Item({
  item,
  act,
}: {
  item: Notification;
  act: (action: () => Promise<unknown>) => Promise<boolean>;
}) {
  async function vote(value: 1 | -1) {
    await act(() =>
      api(`/api/v1/notifications/${item.id}`, "PATCH", {
        feedback: item.feedback === value ? null : value,
      }),
    );
    refreshStatus();
  }
  const votes = [
    { value: 1 as const, label: "Útil", icon: ThumbsUp },
    { value: -1 as const, label: "Menos disso", icon: ThumbsDown },
  ];
  return (
    <li className="flex flex-wrap items-start gap-x-4 gap-y-2 py-4">
      <div className="min-w-0 flex-1 basis-72">
        <p className={cn("break-words", !item.read_at && "font-semibold")}>
          {item.critical && <span className="text-danger">Crítico: </span>}
          {item.link ? (
            <Link href={item.link} className="hover:underline">
              {item.title}
            </Link>
          ) : (
            item.title
          )}
        </p>
        {item.body && <p className="mt-0.5 break-words text-muted">{item.body}</p>}
        <p className="mt-1 text-sm text-muted">
          {item.context}, {formatDate(item.delivered_at)}
          {item.hold && `. ${HOLDS[item.hold]}`}
        </p>
      </div>
      <div className="flex gap-1">
        {votes.map(({ value, label, icon: Icon }) => (
          <button
            key={value}
            type="button"
            aria-label={label}
            title={label}
            aria-pressed={item.feedback === value}
            onClick={() => vote(value)}
            className="grid size-10 cursor-pointer place-items-center rounded-lg text-muted hover:bg-accent-soft hover:text-ink aria-pressed:bg-accent-soft aria-pressed:text-accent"
          >
            <Icon className="size-4" aria-hidden />
          </button>
        ))}
      </div>
    </li>
  );
}
