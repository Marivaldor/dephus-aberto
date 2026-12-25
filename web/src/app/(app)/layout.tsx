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
  Menu,
  MessageSquare,
  Mic,
  CodeXml,
  MonitorSmartphone,
  Palette,
  Puzzle,
  Radar,
  ScrollText,
  Send,
  Smartphone,
  Store,
  Telescope,
  Users,
  Workflow,
  X,
} from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { type ReactNode, useEffect, useState } from "react";

import { LookProvider } from "@/components/avatar";
import { StopButton, StoppedBanner } from "@/components/general-stop";
import { Logo } from "@/components/logo";
import { Button, Loading, Notice } from "@/components/ui";
import { auth, sessionState } from "@/lib/api";
import { cn } from "@/lib/cn";
import { StatusContext, useStatus } from "@/lib/status";

type Item = {
  href: string;
  label: string;
  icon: LucideIcon;
  count?: "unread" | "pending";
};

const MENU: { title?: string; items: Item[] }[] = [
  {
    items: [
      { href: "/inicio", label: "Início", icon: House, count: "unread" },
      { href: "/chat", label: "Chat", icon: MessageSquare },
      { href: "/tarefas", label: "Tarefas", icon: ListTodo },
      { href: "/agenda", label: "Agenda", icon: CalendarDays },
      { href: "/aprovacoes", label: "Aprovações", icon: CircleCheck, count: "pending" },
    ],
  },
  {
    title: "Trabalho",
    items: [
      { href: "/reunioes", label: "Reuniões", icon: Users },
      { href: "/planejamento", label: "Planejamento", icon: ChartGantt },
      { href: "/pesquisas", label: "Pesquisas", icon: Telescope },
      { href: "/codigo", label: "Código", icon: CodeXml },
      { href: "/automacoes", label: "Automações", icon: Workflow },
      { href: "/skills", label: "Skills", icon: Puzzle },
    ],
  },
  {
    title: "O que o Dephus sabe",
    items: [
      { href: "/memorias", label: "Memórias", icon: Brain },
      { href: "/arquivos", label: "Arquivos", icon: FileText },
      { href: "/contextos", label: "Contextos", icon: Layers },
    ],
  },
  {
    title: "Conexões",
    items: [
      { href: "/github", label: "GitHub", icon: FolderGit2 },
      { href: "/notion", label: "Notion", icon: NotebookText },
      { href: "/telegram", label: "Telegram", icon: Send },
      { href: "/mcp", label: "Servidores MCP", icon: Plug },
      { href: "/empresa", label: "Empresa", icon: Store },
      { href: "/celular", label: "Celular", icon: Smartphone },
    ],
  },
  {
    title: "Ajustes",
    items: [
      { href: "/aparencia", label: "Aparência", icon: Palette },
      { href: "/voz", label: "Voz", icon: Mic },
      { href: "/ia", label: "IA e custos", icon: Gauge },
      { href: "/monitoramento", label: "Monitoramento", icon: Activity },
      { href: "/operacao", label: "Operação", icon: Radar },
      { href: "/sessoes", label: "Sessões", icon: MonitorSmartphone },
      { href: "/auditoria", label: "Auditoria", icon: ScrollText },
    ],
  },
];

export default function AppLayout({ children }: { children: ReactNode }) {
  const router = useRouter();
  const path = usePathname();
  const [ready, setReady] = useState(false);
  const [error, setError] = useState("");
  const [open, setOpen] = useState(false); // só no celular: no computador o menu está sempre à vista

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
    <LookProvider>
      <StatusContext value={status}>
        <div className="min-h-dvh bg-frame md:grid md:grid-cols-[16rem_1fr] print:block print:bg-page">
          <aside className="flex flex-col md:sticky md:top-0 md:h-dvh print:hidden">
            <div className="flex items-end justify-between px-5 pt-4 md:pt-6">
              <Logo />
              <button
                type="button"
                aria-expanded={open}
                aria-controls="menu"
                onClick={() => setOpen(!open)}
                className="mb-1 flex min-h-10 cursor-pointer items-center gap-2 rounded-full px-3 font-display font-medium hover:bg-stage md:hidden"
              >
                {open ? <X className="size-5" aria-hidden /> : <Menu className="size-5" aria-hidden />}
                {open ? "Fechar" : "Menu"}
              </button>
            </div>
            <div
              id="menu"
              className={cn(
                "min-h-0 flex-1 flex-col border-t border-line px-3 md:flex",
                open ? "flex" : "hidden",
              )}
            >
              <nav
                aria-label="Principal"
                onClick={() => setOpen(false)}
                className="min-h-0 flex-1 space-y-5 overflow-y-auto py-4 [scrollbar-width:thin]"
              >
                {MENU.map(({ title, items }) => (
                  <div key={title ?? "principal"}>
                    {title && <p className="px-3 pb-1 text-sm text-ink/70">{title}</p>}
                    <ul className="max-md:grid max-md:grid-cols-2">
                      {items.map(({ href, label, icon: Icon, count }) => {
                        const current = path === href || path.startsWith(`${href}/`);
                        return (
                          <li key={href}>
                            <Link
                              href={href}
                              aria-current={current ? "page" : undefined}
                              className={cn(
                                "flex min-h-10 items-center gap-3 rounded-full px-3 font-display text-ink md:min-h-9",
                                current ? "bg-stage font-semibold" : "hover:bg-stage/50",
                              )}
                            >
                              <Icon className="size-4 shrink-0" aria-hidden />
                              {label}
                              {!!count && !!status?.[count] && (
                                <span className="ml-auto rounded-full bg-accent px-2 text-xs leading-5 font-semibold text-on-accent tabular-nums">
                                  <span className="sr-only">Novos: </span>
                                  {status[count]}
                                </span>
                              )}
                            </Link>
                          </li>
                        );
                      })}
                    </ul>
                  </div>
                ))}
              </nav>
              <div className="flex flex-wrap gap-2 border-t border-line py-4">
                {status && !status.stopped_at && <StopButton />}
                <Button variant="outline" onClick={logout}>
                  <LogOut className="size-4" aria-hidden />
                  Sair
                </Button>
              </div>
            </div>
          </aside>
          {/* overflow-clip corta os cantos sem virar área de rolagem, e o alto das telas pode ficar fixo. */}
          <main className="@container min-w-0 overflow-clip bg-page px-5 py-7 max-md:min-h-dvh max-md:rounded-t-[1.75rem] md:rounded-l-[1.75rem] md:px-10">
            <div className="max-w-5xl has-data-wide:max-w-none">
              {error && <Notice>{error}</Notice>}
              {status?.stopped_at && <StoppedBanner since={status.stopped_at} />}
              {children}
            </div>
          </main>
        </div>
      </StatusContext>
    </LookProvider>
  );
}
