"use client";

import {
  Activity,
  Brain,
  CalendarDays,
  ChartGantt,
  CircleCheck,
  FileText,
  FolderGit2,
  NotebookText,
  Plug,
  Gauge,
  House,
  Layers,
  ListTodo,
  LogOut,
  type LucideIcon,
  MessageSquare,
  Mic,
  CodeXml,
  MonitorSmartphone,
  Puzzle,
  Radar,
  ScrollText,
  Send,
  Smartphone,
  Store,
  Telescope,
  Users,
  Workflow,
} from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { type ReactNode, useEffect, useState } from "react";

import { StopButton, StoppedBanner } from "@/components/general-stop";
import { Logo } from "@/components/logo";
import { Button, Loading, Notice } from "@/components/ui";
import { auth, sessionState } from "@/lib/api";
import { cn } from "@/lib/cn";
import { useStatus } from "@/lib/status";

type Item = {
  href: string;
  label: string;
  icon: LucideIcon;
  count?: "unread" | "pending";
};

const MENU: Item[] = [
  { href: "/inicio", label: "Início", icon: House, count: "unread" },
  { href: "/chat", label: "Chat", icon: MessageSquare },
  { href: "/tarefas", label: "Tarefas", icon: ListTodo },
  { href: "/agenda", label: "Agenda", icon: CalendarDays },
  { href: "/reunioes", label: "Reuniões", icon: Users },
  { href: "/planejamento", label: "Planejamento", icon: ChartGantt },
  { href: "/pesquisas", label: "Pesquisas", icon: Telescope },
  { href: "/aprovacoes", label: "Aprovações", icon: CircleCheck, count: "pending" },
  { href: "/codigo", label: "Código", icon: CodeXml },
  { href: "/automacoes", label: "Automações", icon: Workflow },
  { href: "/skills", label: "Skills", icon: Puzzle },
  { href: "/arquivos", label: "Arquivos", icon: FileText },
  { href: "/memorias", label: "Memórias", icon: Brain },
  { href: "/operacao", label: "Operação", icon: Radar },
  { href: "/monitoramento", label: "Monitoramento", icon: Activity },
  { href: "/github", label: "GitHub", icon: FolderGit2 },
  { href: "/notion", label: "Notion", icon: NotebookText },
  { href: "/mcp", label: "Servidores MCP", icon: Plug },
  { href: "/telegram", label: "Telegram", icon: Send },
  { href: "/celular", label: "Celular", icon: Smartphone },
  { href: "/voz", label: "Voz", icon: Mic },
  { href: "/ia", label: "IA e custos", icon: Gauge },
  { href: "/empresa", label: "Empresa", icon: Store },
  { href: "/contextos", label: "Contextos", icon: Layers },
  { href: "/sessoes", label: "Sessões", icon: MonitorSmartphone },
  { href: "/auditoria", label: "Auditoria", icon: ScrollText },
];

export default function AppLayout({ children }: { children: ReactNode }) {
  const router = useRouter();
  const path = usePathname();
  const [ready, setReady] = useState(false);
  const [error, setError] = useState("");

  const status = useStatus(ready);

  useEffect(() => {
    sessionState().then(
      (state) => (state === "ready" ? setReady(true) : router.replace("/entrar")),
      (cause: Error) => setError(cause.message),
    );
  }, [router]);

  async function logout() {
    try {
      await auth.logout();
      router.replace("/entrar");
    } catch (cause) {
      setError((cause as Error).message);
    }
  }

  if (!ready) {
    return (
      <main className="mx-auto max-w-sm px-5 py-20">
        {error ? <Notice>{error}</Notice> : <Loading />}
      </main>
    );
  }

  return (
    <div className="mx-auto max-w-6xl md:grid md:grid-cols-[13rem_1fr] print:block">
      <aside className="print:hidden flex flex-wrap items-center justify-between gap-x-4 gap-y-3 border-b border-line px-5 py-4 md:sticky md:top-0 md:h-dvh md:flex-col md:flex-nowrap md:items-stretch md:justify-start md:border-r md:border-b-0 md:py-7">
        <Logo />
        <nav
          aria-label="Principal"
          className="relative order-last flex w-full gap-1 overflow-x-auto md:order-none md:mt-5 md:flex-col"
        >
          {MENU.map(({ href, label, icon: Icon, count }) => (
            <Link
              key={href}
              href={href}
              aria-current={(path === href || path.startsWith(`${href}/`)) ? "page" : undefined}
              className={cn(
                "flex min-h-10 flex-1 items-center justify-center gap-2.5 rounded-lg px-3 text-sm whitespace-nowrap text-muted hover:text-ink md:min-h-9 md:flex-none md:justify-start",
                (path === href || path.startsWith(`${href}/`)) && "bg-accent-soft font-medium text-ink",
              )}
            >
              <Icon className="size-4 max-sm:hidden" aria-hidden />
              {label}
              {!!count && !!status?.[count] && (
                <span className="rounded-full bg-accent px-1.5 text-xs leading-5 font-medium text-on-accent tabular-nums md:ml-auto">
                  <span className="sr-only">Novos: </span>
                  {status[count]}
                </span>
              )}
            </Link>
          ))}
        </nav>
        <div className="flex gap-2 md:mt-auto md:flex-col">
          {status && !status.stopped_at && <StopButton />}
          <Button variant="outline" onClick={logout}>
            <LogOut className="size-4" aria-hidden />
            Sair
          </Button>
        </div>
      </aside>
      <main className="min-w-0 px-5 py-7 md:px-10">
        {error && <Notice>{error}</Notice>}
        {status?.stopped_at && <StoppedBanner since={status.stopped_at} />}
        {children}
      </main>
    </div>
  );
}
