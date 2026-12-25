export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
    public body: unknown,
  ) {
    super(message);
  }
}

function csrfToken() {
  return document.cookie.match(/(?:^|; )csrftoken=([^;]+)/)?.[1] ?? "";
}

type ErrorBody = {
  detail?: string;
  code?: string;
  errors?: { message: string; code: string }[];
} & Record<string, unknown>;

function describe(body: ErrorBody | null): string {
  if (body?.detail) return body.detail;
  if (body?.errors?.length) return body.errors[0].message;
  const first = body && Object.values(body).find((value) => Array.isArray(value));
  if (first && typeof first[0] === "string") return first[0];
  return "Não foi possível concluir. Tente novamente.";
}

export async function api<T = unknown>(path: string, method = "GET", data?: object): Promise<T> {
  let response: Response;
  const form = data instanceof FormData;
  try {
    response = await fetch(path, {
      method,
      credentials: "same-origin",
      headers: {
        Accept: "application/json",
        ...(data && !form ? { "Content-Type": "application/json" } : {}),
        ...(method === "GET" ? {} : { "X-CSRFToken": csrfToken() }),
      },
      body: form ? data : data && JSON.stringify(data),
    });
  } catch {
    throw new ApiError(0, "network", "Sem conexão com o servidor. Verifique a rede.", null);
  }
  const body = await response.json().catch(() => null);
  if (!response.ok) {
    if (response.status === 429) {
      throw new ApiError(429, "rate_limited", "Muitas tentativas. Aguarde alguns minutos.", body);
    }
    throw new ApiError(
      response.status,
      body?.code ?? body?.errors?.[0]?.code ?? "",
      describe(body),
      body,
    );
  }
  return body as T;
}

const AUTH = "/_allauth/browser/v1";

type Flow = { id: string; is_pending?: boolean };

/** Situação da sessão: decide qual tela o usuário deve ver. */
export async function sessionState(): Promise<"anonymous" | "code" | "enroll" | "ready"> {
  try {
    await api(`${AUTH}/auth/session`);
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) {
      const flows = (error.body as { data?: { flows?: Flow[] } })?.data?.flows ?? [];
      return flows.some((f) => f.id === "mfa_authenticate" && f.is_pending) ? "code" : "anonymous";
    }
    throw error;
  }
  try {
    await api("/api/v1/me");
    return "ready";
  } catch (error) {
    if (!(error instanceof ApiError) || error.code !== "second_factor_required") throw error;
  }
  return "enroll";
}

export const auth = {
  /** Devolve true quando ainda falta o código do segundo fator. */
  async login(email: string, password: string): Promise<boolean> {
    try {
      await api(`${AUTH}/auth/login`, "POST", { email, password });
      return false;
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) return true;
      throw error;
    }
  },
  submitCode: (code: string) => api(`${AUTH}/auth/2fa/authenticate`, "POST", { code }),
  confirmPassword: (password: string) => api(`${AUTH}/auth/reauthenticate`, "POST", { password }),
  confirmCode: (code: string) => api(`${AUTH}/auth/2fa/reauthenticate`, "POST", { code }),
  async newTotp(): Promise<{ secret: string; totp_url: string } | null> {
    try {
      await api(`${AUTH}/account/authenticators/totp`);
      return null;
    } catch (error) {
      if (error instanceof ApiError && error.status === 404) {
        return (error.body as { meta: { secret: string; totp_url: string } }).meta;
      }
      throw error;
    }
  },
  activateTotp: (code: string) => api(`${AUTH}/account/authenticators/totp`, "POST", { code }),
  recoveryCodes: () =>
    api<{ data: { unused_codes: string[] } }>(`${AUTH}/account/authenticators/recovery-codes`),
  async logout() {
    try {
      await api(`${AUTH}/auth/session`, "DELETE");
    } catch (error) {
      if (!(error instanceof ApiError) || error.status !== 401) throw error;
    }
  },
  sessions: () => api<{ data: Session[] }>(`${AUTH}/auth/sessions`),
  endSessions: (ids: number[]) => api(`${AUTH}/auth/sessions`, "DELETE", { sessions: ids }),
};

export type Session = {
  id: number;
  ip: string;
  user_agent: string;
  created_at: number;
  last_seen_at: number;
  is_current: boolean;
};

export type Context = {
  slug: string;
  name: string;
  autonomy_level: number;
  autonomy_label: string;
  external_ai_allowed: boolean;
  requires_authorization: boolean;
  authorization_reference: string;
  suggest_memories: boolean;
  chat_tools: boolean;
  retention_days: number | null;
  updated_at: string;
};

export type AuditEvent = {
  id: string;
  created_at: string;
  action: string;
  target: string;
  ip: string | null;
  details: Record<string, unknown>;
};

export type Conversation = { id: string; title: string; context: string; updated_at: string };

export type Message = {
  id: string;
  role: "user" | "assistant";
  status: "queued" | "running" | "done" | "stopped" | "failed";
  content: string;
  model: string;
  error: string;
  created_at: string;
  attachments: { document: string; name: string }[];
  memories: Pick<Memory, "id" | "kind" | "text" | "origin" | "origin_conversation" | "created_at">[];
  files: { number: number; document: string; name: string; position: number; page: number | null }[];
  tools: ToolCall[];
};

export type ToolCall = {
  id: string;
  tool: string;
  label: string;
  arguments: string;
  ok: boolean;
  result: string;
  duration_ms: number;
  action: ActionRequest | null;
  options: string[][];
};

export type AvatarLook = {
  color: "buriti" | "ipe" | "guara" | "arara" | "quaresmeira" | "jabuticaba";
  eyes: "redondos" | "pontinhos" | "risonhos";
  accessory: "nenhum" | "broto" | "oculos" | "fones" | "chapeu";
};

export type Voice = {
  enabled: boolean;
  read_aloud: boolean;
  online_voices: boolean;
  keep_days: number;
  keep_options: { value: number; label: string }[];
};

export type Recording = {
  id: string;
  context: string;
  seconds: number;
  text: string;
  created_at: string;
};

export type SkillContent = {
  document: string;
  script: string;
  tests: { name: string; input: object; data?: object; expect: object }[];
};

type SkillHeader = { description: string; permissions: { key: string; label: string }[] };

export type SkillStatus = "testando" | "aprovada" | "reprovada";

export type SkillVersion = SkillHeader &
  SkillContent & {
    id: string;
    number: number;
    status: SkillStatus;
    status_label: string;
    report: { name: string; ok: boolean; detail: string }[];
    created_at: string;
  };

export type Skill = SkillHeader & {
  id: string;
  context: string;
  slug: string;
  enabled: boolean;
  active: number | null;
  latest: { number: number; status: SkillStatus };
};

export type SkillList = {
  chat_tools: boolean;
  items: Skill[];
  templates: (SkillContent & { name: string; about: string })[];
};

export type StoredFile = {
  id: string;
  context: string;
  name: string;
  kind: string;
  size: number;
  status: "na_fila" | "lendo" | "pronto" | "falhou";
  status_label: string;
  error: string;
  pages: number | null;
  empty_pages: number;
  chunks: number;
  waiting: number;
  use_in_chat: boolean;
  origin: "" | "notion" | "reuniao";
  url: string;
  created_at: string;
};

export type FileList = {
  allowed: boolean;
  used: number;
  limit: number;
  copies: number;
  items: StoredFile[];
};

export type FileText = StoredFile & {
  text: { position: number; page: number | null; heading: string; text: string }[];
};

export type FileSearch = {
  meaning: boolean;
  items: {
    document: string;
    name: string;
    position: number;
    page: number | null;
    text: string;
    by_words: boolean;
    by_meaning: boolean;
  }[];
};

export type MemoryKind =
  | "preferencia"
  | "fato"
  | "decisao"
  | "objetivo"
  | "pessoa"
  | "procedimento";

export type Memory = {
  id: string;
  kind: MemoryKind;
  text: string;
  status: "sugerida" | "ativa" | "substituida";
  inferred: boolean;
  confidence: number;
  importance: number;
  valid_until: string | null;
  origin: "manual" | "chat" | "importacao" | "reuniao";
  origin_conversation: string | null;
  conflicts_with: string | null;
  replaced_by: string | null;
  replaced_at: string | null;
  created_at: string;
};

export type Budget = { agent: string; task: string; monthly_limit_usd: string };

type Spending = { cost_usd: string; calls: number };

export type AIOverview = {
  settings: { primary_model: string; fallback_model: string; monthly_limit_usd: string };
  providers: {
    slug: string;
    name: string;
    key_url: string;
    note: string;
    external: boolean;
    configured: boolean;
  }[];
  models: {
    key: string;
    label: string;
    provider: string;
    input_price: string;
    output_price: string;
  }[];
  budgets: Budget[];
  spent_usd: string;
  by_task: (Spending & { agent: string; task: string })[];
  by_model: (Spending & { model: string })[];
  by_context: (Spending & { context: string })[];
};

export type ChatGPTPlan = {
  connected: boolean;
  email: string;
  host_id: string;
  client_id: string;
  model: string;
  models: { slug: string; label: string }[];
  notice?: string;
  revoked?: boolean;
};

export type Task = {
  id: string;
  title: string;
  notes: string;
  responsible: string;
  due_date: string | null;
  done_at: string | null;
};

export type GoogleCalendar = {
  id: string;
  name: string;
  external_id: string;
  context_name: string;
  blocked: boolean;
  can_write: boolean;
  writable: boolean;
  synced_at: string | null;
  stale: boolean;
  error: string;
  gaps: string[];
  events: number;
};

export type GoogleAgenda = {
  state: "" | "conferindo" | "conectado" | "suspenso" | "revogado";
  state_label: string;
  degraded: boolean;
  simulated: boolean;
  error: string;
  email: string;
  connected_at: string | null;
  contexts: { slug: string; name: string; blocked: boolean }[];
  calendars: GoogleCalendar[];
  submissions: {
    id: string;
    context: string;
    calendar_name: string;
    title: string;
    starts_at: string;
    status: string;
    status_label: string;
    error: string;
    url: string;
    created_at: string;
  }[];
};

export type CalendarEvent = {
  id: string;
  context: string;
  calendar: string;
  all_day: boolean;
  busy: boolean;
  url: string;
  title: string;
  starts_at: string;
  ends_at: string;
  location: string;
  confirmed: boolean;
};

export type BriefingItem = {
  id: string;
  context: string;
  nature: "confirmado" | "inferencia" | "sugestao";
  title: string;
  detail: string;
  link: string;
  related: { text: string; link: string }[];
};

export type BriefingSettings = {
  enabled: boolean;
  time: string;
  work_start: string;
  work_end: string;
};

export type Briefing = {
  settings: BriefingSettings;
  today: {
    date: string;
    generated_at: string;
    scheduled: boolean;
    free: [string, string][];
    sources: {
      key: string;
      label: string;
      state: "ok" | "vazia" | "indisponivel" | "desatualizada";
      detail: string;
      read_at: string;
    }[];
    sections: { key: string; label: string; items: BriefingItem[] }[];
  } | null;
};

export type Notification = {
  id: string;
  context: string;
  kind: "alerta" | "sugestao" | "aprovacao" | "informe";
  title: string;
  body: string;
  link: string;
  critical: boolean;
  hold: "" | "resumo" | "silencio" | "limite";
  batch: string | null;
  delivered_at: string;
  read_at: string | null;
  feedback: 1 | -1 | null;
};

export type NoticeSettings = { quiet_start: string; quiet_end: string; daily_limit: number };

export type ActionRequest = {
  id: string;
  context: string;
  tool: string;
  tool_label: string;
  destructive: boolean;
  external: boolean;
  summary: string;
  preview: string[];
  fingerprint: string;
  status: string;
  status_label: string;
  automatic: boolean;
  expires_at: string;
  finished_at: string | null;
  result: string;
  created_at: string;
};

export type Signal = {
  id: string;
  context: string;
  title: string;
  detail: string;
  score: number;
  outcome_label: string;
  reason: string;
  first_seen: string;
  resolved_at: string | null;
};

export type Collector = {
  key: string;
  label: string;
  description: string;
  unit: string;
  maximum: number;
  enabled: boolean;
  threshold: number | null;
};

export type Heartbeat = {
  last_run: { created_at: string; failures: string[] } | null;
  open: Signal[];
  resolved: Signal[];
  collectors: Collector[];
};

export type AutomationTrigger =
  | { type: "horario"; time: string; weekdays: number[]; month_day: number | null }
  | { type: "situacao"; collector: string }
  | { type: "compromisso"; minutes: number };

export type AutomationAction =
  | { type: "relatorio"; report: string }
  | { type: "aviso"; title: string; body: string }
  | { type: "tarefa"; title: string; notes: string; due_in_days: number | null };

export type AutomationDefinition = {
  name: string;
  trigger: AutomationTrigger;
  conditions: { measure: string; operator: "minimo" | "maximo"; value: number }[];
  actions: AutomationAction[];
};

export type ReportSection = { title: string; items: string[] };

export type AutomationRun = {
  id: string;
  automation: string;
  automation_name: string;
  context_name: string;
  cause: string;
  due_at: string;
  finished_at: string;
  status: string;
  status_label: string;
  attempts: number;
  next_try_at: string | null;
  lines: string[];
  report: ReportSection[];
};

export type Automation = AutomationDefinition & {
  id: string;
  context: string;
  context_name: string;
  enabled: boolean;
  trigger_text: string;
  next: string[];
  last_run: AutomationRun | null;
};

export type AutomationTemplate = {
  key: string;
  label: string;
  description: string;
  context: string;
  definition: AutomationDefinition | null;
  link: string;
  blocked: string;
};

export type AutomationOptions = {
  templates: AutomationTemplate[];
  situations: { key: string; label: string; system: boolean }[];
  reports: { key: string; label: string; description: string; system: boolean }[];
  measures: { key: string; label: string }[];
};

export type Automations = {
  automations: Automation[];
  runs: AutomationRun[];
  options: AutomationOptions;
};

export type Simulation = {
  trigger: string;
  next: string[];
  situations: string[];
  conditions: { text: string; ok: boolean }[];
  would_run: boolean;
  actions: { text: string; report: ReportSection[] }[];
  hold: string;
};

export type PlanItem = {
  id: string;
  stage: string;
  title: string;
  responsible: string;
  hours: number | null;
  start: string | null;
  due: string | null;
  priority: "alta" | "media" | "baixa";
  after: string[];
  criterion: string;
};

export type PlanDocument = {
  goal: string;
  criteria: string[];
  capacity: number;
  stages: { id: string; title: string; deliverable: string }[];
  items: PlanItem[];
  risks: { title: string; response: string }[];
};

export type PlanSummary = {
  id: string;
  context: string;
  title: string;
  version: number;
  updated_at: string;
  items: number;
  done: number;
  due: string | null;
};

export type PlanStatus = "a-fazer" | "fazendo" | "feita";

export type Plan = PlanSummary & {
  document: PlanDocument;
  progress: Record<string, PlanStatus>;
  tasks: string[];
  problems: string[];
  versions: { number: number; reason: string; created_at: string }[];
};

type PlanLine = { id: string; title: string; stage: string; responsible: string };
type Change = { from: string | null; to: string | null };

export type PlanDelay = {
  changes: (PlanLine & { start: Change; due: Change; cause: string })[];
  unknown: (PlanLine & { cause: string })[];
  finish: Change;
};

export type PlanBlocks = {
  blocks: (PlanLine & { starts_at: string; ends_at: string })[];
  no_estimate: string[];
  late: string[];
  unplaced: string[];
};

export type Meeting = {
  id: string;
  context: string;
  event: string | null;
  title: string;
  starts_at: string;
  participants: string[];
  agenda: string[];
  topics: string[];
  status: "preparo" | "lendo" | "cancelando" | "revisao" | "aprovada";
  status_label: string;
  reason: string;
  version: number;
  total_lines: number;
  read_lines: number;
  approved_at: string | null;
};

export type MeetingList = {
  allowed: boolean;
  items: Meeting[];
  events: { id: string; title: string; starts_at: string }[];
};

export type MeetingKind = "decisao" | "proposta" | "pendencia" | "duvida";

export type MeetingItem = {
  id: string;
  kind: MeetingKind;
  text: string;
  responsible: string;
  due_date: string | null;
  due_words: string;
  line: number | null;
  quote: string;
  edited: boolean;
  task: string | null;
  memory: string | null;
};

export type MeetingDetail = Meeting & {
  items: MeetingItem[];
  transcript: { name: string; consent_at: string } | null;
  coverage: string;
  budget_usd: string;
  spent_usd: string;
  ai: { name: string; allowed: boolean };
  document: string | null;
  destinations: { id: string; name: string }[];
  can: { read: boolean; cancel: boolean };
};

export type MeetingLine = { speaker: string; time: string; text: string };

export type MeetingReference = {
  text: string;
  link: string;
  date?: string;
  responsible?: string;
  due_date?: string | null;
};

export type MeetingPreparation = Record<
  "previous" | "decisions" | "pending" | "questions" | "documents" | "projects",
  MeetingReference[]
> & { suggested_agenda: string[] };

export type Research = {
  id: string;
  context: string;
  question: string;
  scope: string;
  domains: string[];
  links: string[];
  plan: string | null;
  budget_usd: string;
  minutes: number;
  status: string;
  status_label: string;
  reason: string;
  created_at: string;
  started_at: string | null;
  deadline_at: string | null;
  finished_at: string | null;
  spent_usd: string;
  can: { pause: boolean; resume: boolean; cancel: boolean };
};

export type ResearchList = {
  items: Research[];
  search: "ausente" | "conectada" | "simulada";
  external_ai_allowed: boolean;
  plans: { id: string; title: string }[];
};

export type ResearchReport = {
  summary: { text: string; sources: number[] }[];
  divergences: { topic: string; positions: { text: string; source: number }[]; open: string }[];
  uncertainties: string[];
  next_steps: string[];
  gaps: string[];
};

export type ResearchDetail = Research & {
  searches: { text: string; status: string; found: number; attempts: number }[];
  findings: { claim: string; quote: string; source: number }[];
  report: ResearchReport | null;
  sources: {
    number: number;
    url: string;
    title: string;
    published: string;
    primary: boolean | null;
    read: boolean;
    retrieved_at: string;
  }[];
  events: { id: string; text: string; created_at: string }[];
};

export type Operation = {
  kind: string;
  kind_label: string;
  id: string;
  title: string;
  context: string;
  context_name: string;
  agent: string;
  project: { id: string; title: string } | null;
  state: "ativa" | "aguardando" | "parando" | "pausada" | "concluida" | "falhou" | "cancelada";
  status: string;
  step: string;
  result: string;
  started_at: string;
  finished_at: string | null;
  seconds: number | null;
  cost_usd: string;
  calls: number;
  can: ("pausar" | "retomar" | "tentar" | "cancelar")[];
  href: string;
};

export type OperationDetail = Operation & {
  steps: { text: string; status: string }[];
  events: { at: string; text: string; audit: boolean }[];
  ai_calls: {
    at: string;
    task: string;
    model: string;
    tokens: number;
    cost_usd: string;
    failure: string;
  }[];
};

export type Operations = {
  items: Operation[];
  health: { stopped: boolean; queue: number | null; worker_seen: string | null };
  kinds: { key: string; label: string }[];
  contexts: { slug: string; name: string }[];
  projects: { id: string; title: string }[];
};

export type Telegram = {
  state: "" | "conferindo" | "configurado" | "conectado" | "suspenso" | "revogado";
  state_label: string;
  degraded: boolean;
  simulated: boolean;
  running: boolean;
  error: string;
  bot: string;
  account: string;
  linked_at: string | null;
  refused_count: number;
  refused_at: string | null;
  can_approve: boolean;
  contexts: {
    slug: string;
    name: string;
    blocked: boolean;
    notices: boolean;
    content: boolean;
    chat: boolean;
  }[];
  deliveries: {
    id: string;
    context: string;
    purpose: string;
    status: string;
    status_label: string;
    error: string;
    created_at: string;
  }[];
};

export type TelegramCode = Telegram & { code: string; link: string; expires_at: string };

export type NotionSource = {
  id: string;
  name: string;
  url: string;
  context_name: string;
  blocked: boolean;
  can_write: boolean;
  writable: boolean;
  use_in_chat: boolean;
  synced_at: string | null;
  stale: boolean;
  error: string;
  gaps: string[];
  pages: number;
};

export type Notion = {
  state: "" | "conferindo" | "conectado" | "suspenso" | "revogado";
  state_label: string;
  degraded: boolean;
  simulated: boolean;
  error: string;
  workspace: string;
  connected_at: string | null;
  contexts: { slug: string; name: string; blocked: boolean }[];
  sources: NotionSource[];
  submissions: {
    id: string;
    context: string;
    source_name: string;
    title: string;
    status: string;
    status_label: string;
    error: string;
    url: string;
    created_at: string;
  }[];
};

export type McpTool = {
  id: string;
  name: string;
  title: string;
  definition: string;
  before: string;
  read_only: boolean;
  fingerprint: string;
  problem: string;
  mode: "" | "perguntar" | "livre";
  changed: boolean;
};

export type McpServer = {
  id: string;
  name: string;
  url: string;
  has_token: boolean;
  context_name: string;
  blocked: boolean;
  state: "conferindo" | "conectado" | "suspenso";
  state_label: string;
  failures: number;
  error: string;
  gap: string;
  version: string;
  checked_at: string | null;
  stale: boolean;
  tools: McpTool[];
};

export type Mcp = {
  simulated: boolean;
  contexts: { slug: string; name: string; blocked: boolean; ready: boolean }[];
  servers: McpServer[];
  calls: {
    id: string;
    context: string;
    server_name: string;
    tool: string;
    status: string;
    status_label: string;
    error: string;
    result: string;
    created_at: string;
  }[];
};

export type GithubCheck = {
  workflow: string;
  branch: string;
  result: "em_andamento" | "passou" | "falhou" | "outro";
  result_label: string;
  url: string;
  updated_at: string;
};

export type GithubItem = {
  id: string;
  kind: "issue" | "pull";
  number: number;
  title: string;
  author: string;
  labels: string[];
  mine: boolean;
  assigned: boolean;
  review: boolean;
  draft: boolean;
  url: string;
  updated_at: string;
  checks: GithubCheck[];
};

export type GithubRepository = {
  id: string;
  name: string;
  private: boolean;
  url: string;
  context: string;
  context_name: string;
  blocked: boolean;
  can_read_code: boolean;
  can_write: boolean;
  can_push: boolean;
  branch: string;
  synced_at: string | null;
  reading: boolean;
  stale: boolean;
  error: string;
  gaps: string[];
  issues: number;
  pulls: number;
  checks: GithubCheck[];
};

export type GithubSubmission = {
  id: string;
  context: string;
  repository_name: string;
  purpose: string;
  title: string;
  status: string;
  status_label: string;
  error: string;
  url: string;
  created_at: string;
};

export type Github = {
  state: "" | "conferindo" | "conectado" | "suspenso" | "revogado";
  state_label: string;
  degraded: boolean;
  simulated: boolean;
  error: string;
  login: string;
  connected_at: string | null;
  listing: boolean;
  available: { id: number; name: string; private: boolean }[];
  contexts: { slug: string; name: string; blocked: boolean }[];
  repositories: GithubRepository[];
  submissions: GithubSubmission[];
};

export type Fix = {
  id: string;
  context: string;
  title: string;
  source: string;
  issue: number | null;
  status: "analisando" | "plano" | "corrigindo" | "cancelando" | "revisao" | "parada";
  status_label: string;
  reason: string;
  version: number;
  created_at: string;
};

export type FixList = {
  allowed: boolean;
  ai: { name: string; allowed: boolean };
  items: Fix[];
  repositories: { id: string; name: string; issues: { number: number; title: string }[] }[];
};

export type TestOutcome = "passou" | "falhou" | "erro" | "pulado" | "nao_rodou";

export type TestRun = {
  note: string;
  rows: { name: string; outcome: TestOutcome; detail: string }[];
};

export type FixDetail = Fix & {
  problem: string;
  plan: {
    understanding: string;
    impact: string;
    steps: string[];
    files: string[];
    risks: string[];
    new: string[];
  } | null;
  guidance: string;
  baseline: TestRun | null;
  before: TestRun | null;
  after: TestRun | null;
  verdict: { kind: string; text: string; fixed: string[]; broken: string[] };
  explanation: string;
  risks: string[];
  warnings: string[];
  unresolved: string;
  files: number;
  skipped: { path: string; reason: string }[];
  changed: string[];
  diff: string;
  diff_cut: boolean;
  budget_usd: string;
  spent_usd: string;
  ai: { name: string; allowed: boolean };
  submissions: GithubSubmission[];
  can: { cancel: boolean; analyze: boolean; edit: boolean; push: boolean; pull: boolean };
  push_allowed: boolean;
};

export type Push = {
  state: "" | "pronto" | "suspenso";
  state_label: string;
  project: string;
  error: string;
  sent_at: string | null;
  testing: boolean;
  simulated: boolean;
  devices: { id: string; name: string; created_at: string }[];
};
