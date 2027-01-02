import { API_PREFIX, apiBase } from "./config";

export type HealthResponse = {
  status: "ok" | "degraded";
  service: string;
  version: string;
  environment: string;
  database: { status: "ok" | "unavailable"; error: string | null };
  time: string;
};

export type SystemOverview = {
  schema_revision: string | null;
  schema_head: string | null;
  schema_up_to_date: boolean;
  counts: Record<string, number>;
};

export type Me = {
  id: string;
  email: string;
  full_name: string;
  preferred_language: "ar" | "en";
  roles: string[];
  permissions: string[];
  session_expires_at: string;
  last_login_at: string | null;
  email_categories: EmailCategory[]; // Phase 11.2: notifications also emailed
  notification_email: string | null; // empty = the sign-in email
  push_categories: EmailCategory[]; // Phase 11b: notifications also pushed to your devices
};
export const EMAIL_CATEGORIES = ["approvals", "tasks", "leads", "workflows", "system"] as const;
export type EmailCategory = (typeof EMAIL_CATEGORIES)[number];

export type DashboardSummary = {
  generated_at: string;
  unread_notifications: number;
  brief?: {
    agent_key: string;
    agent_name: string;
    agent_name_ar: string | null;
    status: AgentStatus;
    latest: {
      id: string;
      code: string;
      kind: AgentTaskKind;
      finished_at: string;
      summary: string;
      priorities: ReportPriority[];
      escalations: number;
      unknown_refs: number;
    } | null;
  } | null;
  departments: { key: string; name_en: string; name_ar: string; is_active: boolean; agent_count: number }[] | null;
  agents: {
    total: number;
    by_status: Record<string, number>;
    items: {
      key: string;
      name: string;
      name_ar: string | null;
      job_title: string;
      job_title_ar: string | null;
      department_key: string;
      avatar_initials: string;
      status: string;
      model_configured: boolean;
    }[];
  } | null;
  clients: { total: number; by_status: Record<string, number>; new_last_30_days: number } | null;
  leads: {
    open: number;
    open_value: Record<string, string>;
    follow_ups_overdue: number;
    follow_ups_today: number;
    due: { id: string; name: string; stage: LeadStage; next_follow_up_at: string; next_follow_up_note: string | null }[];
  } | null;
  projects: {
    active: number;
    by_status: Record<string, number>;
    overdue: number;
    due_this_week: number;
    due_soon: ProjectItem[];
  } | null;
  my_tasks: { open: number; overdue: number; due_today: number; next: TaskItem[] } | null;
  approvals: { pending: number; high_risk: number; expiring_24h: number; next: ApprovalItem[] } | null;
  users: { total: number; active: number } | null;
  security: {
    period_days: number;
    sign_ins: number;
    failed_sign_ins: number;
    access_denied: number;
    locked_accounts_now: number;
    active_sessions: number;
  } | null;
  recent_activity: { id: string; occurred_at: string; actor_label: string | null; actor_type: string; action: string; details: Record<string, unknown> }[] | null;
};

export type AuditEntry = {
  id: string;
  occurred_at: string;
  actor_type: "user" | "agent" | "system";
  actor_label: string | null;
  action: string;
  entity_type: string | null;
  details: Record<string, unknown>;
  ip_address: string | null;
  request_id: string | null;
};

export type AuditPage = { items: AuditEntry[]; next_cursor: string | null };

export type AgentRef = {
  id: string;
  key: string;
  name: string;
  name_ar: string | null;
  job_title: string;
  job_title_ar: string | null;
  avatar_initials: string;
  status: string;
};

export type Department = {
  id: string;
  key: string;
  name_en: string;
  name_ar: string;
  description: string | null;
  sort_order: number;
  is_active: boolean;
  manager: { id: string; full_name: string; email: string } | null;
  head_agent: AgentRef | null;
  agent_count: number;
  created_at: string;
  updated_at: string;
};

export type DepartmentDetail = Department & { agents: AgentRef[] };

export type DepartmentInput = {
  key?: string;
  name_en?: string;
  name_ar?: string;
  description?: string | null;
  sort_order?: number;
  is_active?: boolean;
  manager_user_id?: string | null;
  head_agent_id?: string | null;
};

export type UserItem = { id: string; full_name: string; email: string; is_active: boolean; roles: string[] };

export class ApiError extends Error {
  constructor(
    message: string,
    public readonly status?: number,
    public readonly code?: string,
    public readonly detail?: Record<string, unknown>,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

/** Sent on window when the API answers 401 (session expired, revoked or missing) to any call but sign-in. */
export const SESSION_ENDED_EVENT = "pbw:session-ended";

/** Call the PrimeBitWeb API. Sends the session cookie; times out; turns error bodies into ApiError. */
export async function apiFetch<T>(path: string, init: RequestInit = {}, timeoutMs = 8000): Promise<T> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const res = await fetch(`${apiBase()}${API_PREFIX}${path}`, {
      ...init,
      signal: controller.signal,
      credentials: "include",
      cache: "no-store",
      headers: { Accept: "application/json", ...(init.body ? { "Content-Type": "application/json" } : {}), ...init.headers },
    });
    if (!res.ok) {
      const body = await res.json().catch(() => null);
      const detail = body?.detail;
      const code = typeof detail?.code === "string" ? detail.code : undefined;
      const message =
        typeof detail?.message === "string"
          ? detail.message
          : code === "database_unavailable"
            ? "Database unavailable"
            : `API responded with ${res.status}`;
      if (res.status === 401 && path !== "/auth/login" && typeof window !== "undefined") {
        window.dispatchEvent(new CustomEvent(SESSION_ENDED_EVENT, { detail: code ?? "not_authenticated" }));
      }
      throw new ApiError(message, res.status, code, typeof detail === "object" && detail ? detail : undefined);
    }
    return res.status === 204 ? (undefined as T) : ((await res.json()) as T);
  } catch (err) {
    if (err instanceof ApiError) throw err;
    if (err instanceof DOMException && err.name === "AbortError") {
      throw new ApiError(`No response from the API within ${timeoutMs / 1000}s`);
    }
    throw new ApiError(`Cannot reach the API at ${apiBase() || "/api"}. Is the backend running?`);
  } finally {
    clearTimeout(timer);
  }
}

export const apiGet = <T>(path: string) => apiFetch<T>(path);
export const apiPost = <T>(path: string, body?: unknown) =>
  apiFetch<T>(path, { method: "POST", body: body === undefined ? undefined : JSON.stringify(body) });

export const getHealth = () => apiGet<HealthResponse>("/health");
export const getSystemOverview = () => apiGet<SystemOverview>("/system/overview");
export const getMe = () => apiGet<Me>("/auth/me");
export const login = (email: string, password: string) => apiPost<Me>("/auth/login", { email, password });
export const logout = () => apiPost<void>("/auth/logout");
export const getAuditPage = (cursor?: string | null, action?: string, entity?: { type: string; id: string }) => {
  const q = new URLSearchParams({ limit: "25" });
  if (cursor) q.set("cursor", cursor);
  if (action) q.set("action", action);
  if (entity) {
    q.set("entity_type", entity.type);
    q.set("entity_id", entity.id);
  }
  return apiGet<AuditPage>(`/audit-logs?${q}`);
};
export const getDashboard = () => apiGet<DashboardSummary>("/dashboard/summary");
export const updateMe = (body: { full_name?: string; preferred_language?: "ar" | "en"; email_categories?: EmailCategory[]; notification_email?: string; push_categories?: EmailCategory[] }) =>
  apiFetch<Me>("/auth/me", { method: "PATCH", body: JSON.stringify(body) });
export const changePassword = (current_password: string, new_password: string) =>
  apiPost<void>("/auth/change-password", { current_password, new_password });

export const isUnauthenticated = (err: unknown) => err instanceof ApiError && err.status === 401;

export const listDepartments = () => apiGet<Department[]>("/departments");
export const getDepartment = (key: string) => apiGet<DepartmentDetail>(`/departments/${encodeURIComponent(key)}`);
export const createDepartment = (body: DepartmentInput) => apiPost<DepartmentDetail>("/departments", body);
export const updateDepartment = (key: string, body: DepartmentInput) =>
  apiFetch<DepartmentDetail>(`/departments/${encodeURIComponent(key)}`, { method: "PATCH", body: JSON.stringify(body) });
export const deleteDepartment = (key: string) => apiFetch<void>(`/departments/${encodeURIComponent(key)}`, { method: "DELETE" });
export const listUsers = () => apiGet<UserItem[]>("/users?active_only=true");

// ---------- AI employees (Phase 5.2) ----------

export type AgentItem = AgentRef & {
  department: { key: string; name_en: string; name_ar: string; is_active: boolean };
  is_department_head: boolean;
  model_configured: boolean;
  updated_at: string;
};

export type AgentDetail = AgentItem & {
  description: string | null;
  responsibilities: string[];
  role_instructions: string;
  shared_rules: string;
  tools: string[];
  permissions: string[];
  memory_config: Record<string, unknown>;
  model_provider: string | null;
  model_name: string | null;
  created_at: string;
};

export type AgentStatus = "draft" | "active" | "paused" | "disabled";

export type AgentInput = {
  key?: string;
  name?: string;
  name_ar?: string | null;
  job_title?: string;
  job_title_ar?: string | null;
  department_key?: string;
  avatar_initials?: string | null;
  description?: string | null;
  responsibilities?: string[];
  role_instructions?: string;
  permissions?: string[];
  status?: AgentStatus;
  tools?: string[];
  model_name?: string | null;
  memory_enabled?: boolean;
  memory_recent_reports?: number;
};

export type AgentCatalog = {
  permissions: { key: string; group: "read" | "prepare" | "external"; requires_approval: boolean }[];
  tools: { key: string; permission: string; group: "read" }[];
  statuses: AgentStatus[];
  activation_requires_model: boolean;
};

const agentPath = (key: string) => `/agents/${encodeURIComponent(key)}`;
export const listAgents = () => apiGet<AgentItem[]>("/agents");
export const getAgent = (key: string) => apiGet<AgentDetail>(agentPath(key));
export const getAgentCatalog = () => apiGet<AgentCatalog>("/agents/catalog");
export const createAgent = (body: AgentInput) => apiPost<AgentDetail>("/agents", body);
export const updateAgent = (key: string, body: AgentInput) =>
  apiFetch<AgentDetail>(agentPath(key), { method: "PATCH", body: JSON.stringify(body) });
export const deleteAgent = (key: string) => apiFetch<void>(agentPath(key), { method: "DELETE" });

// ---------- Clients (Phase 5.3) ----------

export type ClientStatus = "active" | "on_hold" | "former";
export type ClientSource = "referral" | "website" | "social_media" | "freelance_platform" | "outreach" | "event" | "public_data" | "other";
export const CLIENT_STATUSES: ClientStatus[] = ["active", "on_hold", "former"];
export const CLIENT_SOURCES: ClientSource[] = ["referral", "website", "social_media", "freelance_platform", "outreach", "event", "public_data", "other"];

type UserRef = { id: string; full_name: string; email: string };

export type ClientItem = {
  id: string;
  name: string;
  contact_name: string | null;
  email: string | null;
  phone: string | null;
  country: string | null;
  city: string | null;
  source: ClientSource;
  status: ClientStatus;
  owner: UserRef | null;
  created_at: string;
  updated_at: string;
};

export type ClientDetail = ClientItem & {
  website: string | null;
  industry: string | null;
  preferred_language: "ar" | "en";
  notes: string | null;
  created_by: UserRef | null;
};

export type ClientPage = { items: ClientItem[]; total: number; limit: number; offset: number };

export type ClientInput = Partial<{
  name: string;
  contact_name: string | null;
  email: string | null;
  phone: string | null;
  phone_country: string;
  website: string | null;
  country: string | null;
  city: string | null;
  industry: string | null;
  source: ClientSource;
  status: ClientStatus;
  preferred_language: "ar" | "en";
  notes: string | null;
  owner_user_id: string | null;
}>;

export type ClientQuery = { q?: string; status?: string; source?: string; owner?: string; sort?: "name" | "recent"; limit?: number; offset?: number };

const clientPath = (id: string) => `/clients/${encodeURIComponent(id)}`;
export function listClients(query: ClientQuery = {}) {
  const params = new URLSearchParams();
  for (const [k, v] of Object.entries(query)) if (v !== undefined && v !== "") params.set(k, String(v));
  const qs = params.toString();
  return apiGet<ClientPage>(`/clients${qs ? `?${qs}` : ""}`);
}
export const getClient = (id: string) => apiGet<ClientDetail>(clientPath(id));
export const createClient = (body: ClientInput) => apiPost<ClientDetail>("/clients", body);
export const updateClient = (id: string, body: ClientInput) =>
  apiFetch<ClientDetail>(clientPath(id), { method: "PATCH", body: JSON.stringify(body) });
export const deleteClient = (id: string) => apiFetch<void>(clientPath(id), { method: "DELETE" });

// ---------- Leads (Phase 5.4) ----------

export type LeadStage =
  | "new" | "researching" | "qualified" | "contact_prepared" | "contacted" | "responded" | "proposal" | "negotiation"
  | "won" | "lost" | "not_relevant";
export const OPEN_STAGES: LeadStage[] = ["new", "researching", "qualified", "contact_prepared", "contacted", "responded", "proposal", "negotiation"];
export const CLOSED_STAGES: LeadStage[] = ["won", "lost", "not_relevant"];
export const LEAD_STAGES: LeadStage[] = [...OPEN_STAGES, ...CLOSED_STAGES];
export type LeadPriority = "low" | "normal" | "high";
export const LEAD_PRIORITIES: LeadPriority[] = ["high", "normal", "low"];
export type FindingBasis = "verified" | "ai_assessment" | "estimate" | "missing";
export const FINDING_BASES: FindingBasis[] = ["verified", "ai_assessment", "estimate", "missing"];
export type FindingArea = "design" | "wordpress" | "speed" | "mobile" | "technical" | "ecommerce" | "conversion" | "maintenance" | "business" | "contact" | "other";
export const FINDING_AREAS: FindingArea[] = ["design", "wordpress", "speed", "mobile", "technical", "ecommerce", "conversion", "maintenance", "business", "contact", "other"];
export const CURRENCIES = ["EGP", "USD", "EUR", "SAR", "AED", "KWD", "QAR", "GBP"] as const;
export type Currency = (typeof CURRENCIES)[number];
export type ActivityKind = "note" | "call" | "whatsapp" | "email" | "meeting";
export const ACTIVITY_KINDS: ActivityKind[] = ["call", "whatsapp", "email", "meeting", "note"];

export type LeadItem = {
  id: string;
  name: string;
  contact_name: string | null;
  email: string | null;
  phone: string | null;
  service: string | null;
  source: ClientSource;
  stage: LeadStage;
  estimated_value: string | null;
  currency: Currency;
  next_follow_up_at: string | null;
  next_follow_up_note: string | null;
  owner: UserRef | null;
  converted_client: { id: string; name: string } | null;
  created_at: string;
  updated_at: string;
  industry: string | null;
  priority: LeadPriority;
  score: number | null;
  next_action: string | null;
};

export type LeadDetail = LeadItem & {
  website: string | null;
  country: string | null;
  city: string | null;
  lost_reason: string | null;
  notes: string | null;
  converted_at: string | null;
  created_by: UserRef | null;
  activities_count: number;
  domain: string | null;
  score_reasons: ScoreReason[];
  scored_at: string | null;
  scored_by: string | null;
  found_url: string | null;
  found_at: string | null;
  assigned_agent: { id: string; name: string; name_ar: string | null } | null;
  findings_count: number;
  do_not_contact: { id: string; kind: DncKind; value: string; reason: string | null }[];
  duplicates: DuplicateLead[];
  analysis: LeadAnalysis | null;
  analyzed_at: string | null;
};
export type LeadAnalysis = {
  summary: {
    reachable: boolean;
    analyzed_at: string;
    errors?: { url: string; error: string }[];
    final_url?: string;
    pages_read?: string[];
    https?: boolean;
    http_redirects_to_https?: boolean | null;
    wordpress?: boolean;
    wordpress_version?: string | null;
    woocommerce?: boolean;
    platforms?: string[];
    home_ms?: number | null;
    home_kb?: number;
    viewport?: boolean;
    seo_missing?: string[];
    copyright_year?: number | null;
    contact?: string[];
    analytics?: string[];
    blocked_by_robots?: string[];
  };
  suggested: { reasons: ScoreReason[]; score: number | null };
};
export type DuplicateLead = { id: string; name: string; stage: LeadStage; matched: ("email" | "phone" | "domain")[] };
export type ScoreReason = { factor: string; points: number; basis: FindingBasis; note: string | null };
export type LeadFinding = {
  id: string;
  area: FindingArea;
  basis: FindingBasis;
  statement: string;
  source_url: string | null;
  collected_at: string;
  created_at: string;
  created_by: UserRef | null;
  agent: { id: string; name: string; name_ar: string | null } | null;
  check_key: string | null;
};
export type DncKind = "email" | "phone" | "domain";
export type DncEntry = { id: string; kind: DncKind; value: string; reason: string | null; created_at: string; created_by: UserRef | null };

export type LeadPage = { items: LeadItem[]; total: number; limit: number; offset: number };
export type LeadSummary = {
  stages: Record<LeadStage, { count: number; value: Record<string, string> }>;
  open: number;
  open_value: Record<string, string>;
  follow_ups_overdue: number;
  follow_ups_today: number;
  timezone: string;
};
export type LeadActivity = { id: string; kind: ActivityKind; body: string; occurred_at: string; created_by: UserRef | null; created_at: string };

export type LeadInput = Partial<{
  name: string;
  contact_name: string | null;
  email: string | null;
  phone: string | null;
  phone_country: string;
  website: string | null;
  country: string | null;
  city: string | null;
  service: string | null;
  source: ClientSource;
  stage: LeadStage;
  estimated_value: string | null;
  currency: Currency;
  lost_reason: string | null;
  notes: string | null;
  next_follow_up_at: string | null;
  next_follow_up_note: string | null;
  owner_user_id: string | null;
  industry: string | null;
  priority: LeadPriority;
  next_action: string | null;
  found_url: string | null;
}>;

export type LeadQuery = {
  q?: string; stage?: string; source?: string; owner?: string; follow_up?: string; priority?: string; industry?: string; min_score?: number;
  sort?: "recent" | "follow_up" | "value" | "name" | "score"; limit?: number; offset?: number;
};

const leadPath = (id: string) => `/leads/${encodeURIComponent(id)}`;
export function listLeads(query: LeadQuery = {}) {
  const params = new URLSearchParams();
  for (const [k, v] of Object.entries(query)) if (v !== undefined && v !== "") params.set(k, String(v));
  const qs = params.toString();
  return apiGet<LeadPage>(`/leads${qs ? `?${qs}` : ""}`);
}
export const getLeadSummary = () => apiGet<LeadSummary>("/leads/summary");
export const getLead = (id: string) => apiGet<LeadDetail>(leadPath(id));
export const createLead = (body: LeadInput) => apiPost<LeadDetail>("/leads", body);
export const updateLead = (id: string, body: LeadInput) => apiFetch<LeadDetail>(leadPath(id), { method: "PATCH", body: JSON.stringify(body) });
export const deleteLead = (id: string, doNotContact?: { reason: string }) =>
  apiFetch<void>(doNotContact ? `${leadPath(id)}?do_not_contact=true&reason=${encodeURIComponent(doNotContact.reason)}` : leadPath(id), { method: "DELETE" });
export const listLeadFindings = (id: string) => apiGet<LeadFinding[]>(`${leadPath(id)}/findings`);
export const addLeadFinding = (id: string, body: { area: FindingArea; basis: FindingBasis; statement: string; source_url?: string | null }) =>
  apiPost<LeadFinding>(`${leadPath(id)}/findings`, body);
export const deleteLeadFinding = (id: string, findingId: string) => apiFetch<void>(`${leadPath(id)}/findings/${encodeURIComponent(findingId)}`, { method: "DELETE" });
export const setLeadScore = (id: string, body: { reasons: ScoreReason[]; priority?: LeadPriority }) =>
  apiFetch<{ score: number | null; priority: LeadPriority; score_reasons: ScoreReason[]; scored_at: string | null; scored_by: string | null }>(
    `${leadPath(id)}/score`, { method: "PUT", body: JSON.stringify(body) });
export const mergeLead = (id: string, otherId: string) => apiPost<LeadDetail>(`${leadPath(id)}/merge`, { other_id: otherId });
// Reading a website takes up to about a minute (a few pages, 10 s each at most).
export const analyzeLead = (id: string) => apiFetch<LeadDetail>(`${leadPath(id)}/analyze`, { method: "POST" }, 120_000);
export const findingsFromResearch = (id: string) => apiPost<{ task: string; added: number; already: number }>(`${leadPath(id)}/findings/from-research`);
// ---------- lead generation report (Phase 13.3) ----------
export type FunnelRow = { found: number; contacted: number; replied: number; won: number };
export type BreakdownRow = FunnelRow & { name: string; reply_rate: number | null; ranked: boolean };
export type LeadReport = {
  period: { from: string; to: string };
  totals: FunnelRow & { lost: number; contact_rate: number | null; reply_rate: number | null; win_rate: number | null };
  by_source: Record<string, number>;
  by_industry: BreakdownRow[];
  by_city: BreakdownRow[];
  messages: {
    sent: number; automatic: number; by_kind: Record<string, number>; by_employee: { key: string; name: string; name_ar: string | null; sent: number }[];
    not_sent: Record<string, number>; waiting_approval: number; by_channel: { email: number; whatsapp: number }; whatsapp_to_send: number; leads_written: number; leads_replied: number; reply_rate: number | null;
  };
  campaigns: (FunnelRow & { id: string; code: string; name: string; goal: CampaignGoal; city: string; active: boolean; reply_rate: number | null })[];
  by_goal: Record<string, FunnelRow>;
  now: { pipeline: Record<string, number>; follow_ups_overdue: number; follow_ups_today: number; high_priority_new: number; not_contacted: number; not_contacted_with_email: number };
};
export const getLeadReport = (range: { from?: string; to?: string }) => {
  const p = new URLSearchParams(Object.entries(range).filter(([, v]) => v) as [string, string][]);
  return apiGet<LeadReport>(`/reports/leads${p.size ? `?${p}` : ""}`);
};

// ---------- messages by AI employees (Phase 13.2) ----------
export type MessageKind = "outreach" | "follow_up" | "support_reply" | "payment_reminder" | "delivery";
export type MessageStatus = "queued" | "drafting" | "draft_failed" | "pending_approval" | "ready" | "sent" | "send_failed" | "rejected" | "cancelled" | "expired";
export type MessageChannel = "email" | "whatsapp";
export type OutMessage = {
  id: string; code: string; kind: MessageKind; status: MessageStatus; auto: boolean; scheduled: boolean;
  agent: { key: string; name: string; name_ar: string | null } | null;
  target: { type: "lead" | "client" | "invoice" | "project"; id: string; name: string; link: string } | null;
  channel: MessageChannel; to_email: string | null; to_phone: string | null; whatsapp_url: string | null; whatsapp_footer: string | null;
  to_name: string | null; language: "ar" | "en"; instructions: string | null; subject: string | null; body: string | null;
  notes: { assumptions: string[]; questions: string[] } | null; error_code: string | null; error_message: string | null;
  approval: { id: string; code: string; status: string; expires_at: string; note: string | null } | null;
  decided_by: UserRef | null; created_at: string; drafted_at: string | null; sent_at: string | null;
  replies: { id: string; kind: InboundKind; from_email: string; subject: string | null; text: string; received_at: string }[];
};
// ---------- the inbox (Phase 15.2) ----------
export type InboundKind = "reply" | "unsubscribe" | "auto_reply" | "bounce";
export type InboundEmail = {
  id: string; kind: InboundKind; from_email: string; from_name: string | null; subject: string | null; text: string | null; received_at: string;
  target: { type: "lead" | "client"; id: string; name: string; link: string } | null; message: { id: string; code: string; subject: string | null } | null;
};
export type InboxStatus = {
  enabled: boolean; configured: boolean; server: string | null; user: string | null; folder: string; poll_minutes: number;
  checked_at: string | null; error: string | null; last_7_days: Record<InboundKind, number>;
};
export const listInbox = (kind?: InboundKind) => apiGet<InboundEmail[]>(`/inbox${kind ? `?kind=${kind}` : ""}`);
export const getInboxStatus = () => apiGet<InboxStatus>("/inbox/status");
export const checkInbox = () => apiFetch<InboxStatus & { result: { looked_at: number; kept: number } }>("/inbox/check", { method: "POST" }, 90000);
export type MessageTarget = { lead_id?: string; client_id?: string; invoice_id?: string; project_id?: string };
export type MessagingMode = "off" | "approval" | "auto";
export type AgentMessaging = {
  mode: MessagingMode; daily_limit: number; auto_by: UserRef | null; auto_at: string | null; kinds: MessageKind[]; sent_auto_today: number; email_configured: boolean;
  follow_ups: { on: boolean; after_days: number; max: number; by: UserRef | null; available: boolean; due_now: number };
};
export const setAgentFollowUps = (key: string, body: { on: boolean; after_days: number; max: number }) =>
  apiFetch<AgentMessaging>(`/agents/${encodeURIComponent(key)}/follow-ups`, { method: "PUT", body: JSON.stringify(body) });
export const listMessages = (q: MessageTarget & { status?: string; channel?: MessageChannel } = {}) => {
  const p = new URLSearchParams(Object.entries(q).filter(([, v]) => v) as [string, string][]);
  return apiGet<OutMessage[]>(`/messages${p.size ? `?${p}` : ""}`);
};
export const getMessage = (id: string) => apiGet<OutMessage>(`/messages/${encodeURIComponent(id)}`);
export const writeMessage = (body: MessageTarget & { kind: MessageKind; instructions?: string | null; channel?: MessageChannel }) => apiPost<OutMessage>("/messages", body);
export const writeMessages = (lead_ids: string[], kind: "outreach" | "follow_up" = "outreach", channel: MessageChannel = "email") =>
  apiPost<{ queued: number; codes: string[]; skipped: { lead_id: string; name: string | null; reason: string }[] }>("/messages/bulk", { lead_ids, kind, channel });
export const markWhatsappSent = (id: string, body?: string) =>
  apiPost<OutMessage>(`/messages/${encodeURIComponent(id)}/whatsapp-sent`, body ? { body } : {});
/** WhatsApp on this number with the text typed in (the app on a phone, WhatsApp Web on a computer). */
export const whatsappUrl = (phone: string, text: string) => `https://wa.me/${phone.replace(/^\+/, "")}?text=${encodeURIComponent(text)}`;
export const sendMessage = (id: string, body: { subject?: string; body?: string }) => apiFetch<OutMessage>(`/messages/${encodeURIComponent(id)}/send`, { method: "POST", body: JSON.stringify(body) }, 30000);
export const rejectMessage = (id: string, note: string) => apiPost<OutMessage>(`/messages/${encodeURIComponent(id)}/reject`, { note });
export const getAgentMessaging = (key: string) => apiGet<AgentMessaging>(`/agents/${encodeURIComponent(key)}/messaging`);
export const setAgentMessaging = (key: string, body: { mode: MessagingMode; daily_limit: number; confirm_auto?: boolean }) =>
  apiFetch<AgentMessaging>(`/agents/${encodeURIComponent(key)}/messaging`, { method: "PUT", body: JSON.stringify(body) });

// ---------- lead campaigns (Phase 13.1) ----------
export type CampaignGoal = "no_website" | "improve_website" | "partners";
export type CampaignJob = "idle" | "scanning" | "previewing" | "importing" | "failed";
export type CampaignGroup = { key: string; name: string; name_ar: string };
export type CampaignOptions = {
  cities: { key: string; country: "EG" | "SA"; name: string; name_ar: string; area: number[] }[];
  goals: CampaignGoal[];
  industries: CampaignGroup[];
  partners: CampaignGroup[];
  daily_limit: number;
  imported_today: number;
  source: { name: string; release: string | null; local: boolean };
};
export type ScanCounts = { total: number; without_website: number; with_website: number; reachable: number };
export type CampaignPlace = {
  ref: string; name: string; industry: string; category: string | null; website: string | null; social: string | null; phone: string | null;
  email: string | null; address: string | null; confidence: number; score: number; priority: "low" | "normal" | "high";
};
export type LeadCampaign = {
  id: string; code: string; name: string; goal: CampaignGoal; country: "EG" | "SA"; city: string; city_name: string; city_name_ar: string;
  area: number[]; industries: string[]; require_contact: boolean; analyze_websites: boolean; min_confidence: number; per_run_limit: number;
  total_limit: number; is_active: boolean; imported_count: number; job: CampaignJob; job_error: string | null; release: string | null;
  scanned_at: string | null; previewed_at: string | null; last_import_at: string | null; created_at: string; updated_at: string;
};
export type LeadCampaignDetail = LeadCampaign & {
  scan: { places: number; industries: Record<string, ScanCounts>; partners: Record<string, ScanCounts>; other_categories: { category: string; count: number }[]; release: string } | null;
  preview: { eligible: number; places: CampaignPlace[]; skipped: { known: number; duplicate: number; do_not_contact: number }; limits: { run: number; campaign_left: number; today_left: number } } | null;
  last_import: { added: number; eligible: number; analyzed: number; skipped: { known: number; duplicate: number; do_not_contact: number } } | null;
  room: { run: number; campaign_left: number; today_left: number };
  created_by: UserRef | null;
  leads: { id: string; name: string; score: number | null; priority: string; stage: string; website: string | null; phone: string | null; email: string | null; industry: string | null; analyzed: boolean }[];
};
export type CampaignInput = {
  name: string; goal: CampaignGoal; city: string; industries: string[]; require_contact?: boolean; analyze_websites?: boolean;
  min_confidence?: number; per_run_limit?: number; total_limit?: number;
};
export const getCampaignOptions = () => apiGet<CampaignOptions>("/lead-campaigns/options");
export const listCampaigns = () => apiGet<LeadCampaign[]>("/lead-campaigns");
export const getCampaign = (id: string) => apiGet<LeadCampaignDetail>(`/lead-campaigns/${encodeURIComponent(id)}`);
export const createCampaign = (body: CampaignInput) => apiPost<LeadCampaignDetail>("/lead-campaigns", body);
export const updateCampaign = (id: string, body: Partial<CampaignInput> & { is_active?: boolean }) =>
  apiFetch<LeadCampaignDetail>(`/lead-campaigns/${encodeURIComponent(id)}`, { method: "PATCH", body: JSON.stringify(body) });
export const deleteCampaign = (id: string) => apiFetch<void>(`/lead-campaigns/${encodeURIComponent(id)}`, { method: "DELETE" });
export const runCampaign = (id: string, kind: "scan" | "preview" | "import") => apiPost<LeadCampaignDetail>(`/lead-campaigns/${encodeURIComponent(id)}/${kind}`, {});

export const listDoNotContact = (q?: string) => apiGet<DncEntry[]>(`/do-not-contact${q ? `?q=${encodeURIComponent(q)}` : ""}`);
export const addDoNotContact = (body: { kind: DncKind; value: string; reason?: string | null }) => apiPost<DncEntry>("/do-not-contact", body);
export const removeDoNotContact = (id: string) => apiFetch<void>(`/do-not-contact/${encodeURIComponent(id)}`, { method: "DELETE" });
export const listLeadActivities = (id: string) => apiGet<LeadActivity[]>(`${leadPath(id)}/activities`);
export const addLeadActivity = (id: string, body: { kind: ActivityKind; body: string; occurred_at?: string }) =>
  apiPost<LeadActivity>(`${leadPath(id)}/activities`, body);
export const deleteLeadActivity = (id: string, activityId: string) =>
  apiFetch<void>(`${leadPath(id)}/activities/${encodeURIComponent(activityId)}`, { method: "DELETE" });
export const convertLead = (id: string, clientId?: string) => apiPost<LeadDetail>(`${leadPath(id)}/convert`, clientId ? { client_id: clientId } : {});

// ---------- Projects (Phase 5.5) ----------

export type ProjectStatus = "planning" | "in_progress" | "on_hold" | "review" | "completed" | "cancelled";
export const PROJECT_STATUSES: ProjectStatus[] = ["planning", "in_progress", "on_hold", "review", "completed", "cancelled"];
export type ProjectType = "website" | "online_store" | "redesign" | "landing_page" | "maintenance" | "custom_development" | "seo" | "other";
export const PROJECT_TYPES: ProjectType[] = ["website", "online_store", "redesign", "landing_page", "maintenance", "custom_development", "seo", "other"];
export type ProjectPriority = "low" | "normal" | "high" | "urgent";
export const PROJECT_PRIORITIES: ProjectPriority[] = ["urgent", "high", "normal", "low"];

export type Milestone = {
  id: string; title: string; due_date: string | null; done: boolean; done_at: string | null; position: number; overdue: boolean;
  tasks_total: number; tasks_done: number; follows_tasks: boolean; // Phase 12.2: done by its tasks
};

export type ProjectItem = {
  id: string;
  code: string;
  name: string;
  client: { id: string; name: string } | null;
  type: ProjectType;
  status: ProjectStatus;
  priority: ProjectPriority;
  start_date: string | null;
  due_date: string | null;
  overdue: boolean;
  budget: string | null;
  currency: Currency;
  manager: UserRef | null;
  milestones_total: number;
  milestones_done: number;
  progress: number | null;
  progress_basis: "tasks" | "milestones" | null;
  tasks_total: number;
  tasks_done: number;
  updated_at: string;
};

export type ProjectDetail = ProjectItem & {
  description: string | null;
  department: { key: string; name_en: string; name_ar: string } | null;
  completed_at: string | null;
  created_by: UserRef | null;
  created_at: string;
  milestones: Milestone[];
};

export type ProjectPage = { items: ProjectItem[]; total: number; limit: number; offset: number };
export type ProjectSummary = { by_status: Record<string, number>; active: number; overdue: number; due_this_week: number; due_soon: ProjectItem[]; today: string };

export type ProjectInput = Partial<{
  name: string;
  client_id: string | null;
  type: ProjectType;
  status: ProjectStatus;
  priority: ProjectPriority;
  description: string | null;
  start_date: string | null;
  due_date: string | null;
  budget: string | null;
  currency: Currency;
  manager_user_id: string | null;
  department_key: string | null;
  milestones: string[];
}>;

export type ProjectQuery = { q?: string; status?: string; client_id?: string; manager?: string; type?: string; due?: string; sort?: "due" | "recent" | "name" | "priority"; limit?: number; offset?: number };

const projectPath = (id: string) => `/projects/${encodeURIComponent(id)}`;
export function listProjects(query: ProjectQuery = {}) {
  const params = new URLSearchParams();
  for (const [k, v] of Object.entries(query)) if (v !== undefined && v !== "") params.set(k, String(v));
  const qs = params.toString();
  return apiGet<ProjectPage>(`/projects${qs ? `?${qs}` : ""}`);
}
export const getProjectSummary = () => apiGet<ProjectSummary>("/projects/summary");
export const getProject = (id: string) => apiGet<ProjectDetail>(projectPath(id));
export const createProject = (body: ProjectInput) => apiPost<ProjectDetail>("/projects", body);
export const updateProject = (id: string, body: ProjectInput) => apiFetch<ProjectDetail>(projectPath(id), { method: "PATCH", body: JSON.stringify(body) });
export const deleteProject = (id: string) => apiFetch<void>(projectPath(id), { method: "DELETE" });
export const addMilestone = (id: string, body: { title: string; due_date?: string | null }) => apiPost<ProjectDetail>(`${projectPath(id)}/milestones`, body);
export const updateMilestone = (id: string, mid: string, body: { title?: string; due_date?: string | null; done?: boolean; move?: "up" | "down" }) =>
  apiFetch<ProjectDetail>(`${projectPath(id)}/milestones/${encodeURIComponent(mid)}`, { method: "PATCH", body: JSON.stringify(body) });
export const deleteMilestone = (id: string, mid: string) => apiFetch<ProjectDetail>(`${projectPath(id)}/milestones/${encodeURIComponent(mid)}`, { method: "DELETE" });

// ---------- Tasks (Phase 5.6) ----------

export type TaskStatus = "todo" | "in_progress" | "review" | "done";
export const TASK_STATUSES: TaskStatus[] = ["todo", "in_progress", "review", "done"];

export type TaskItem = {
  id: string;
  code: string;
  title: string;
  project: { id: string; name: string } | null;
  parent: { id: string; code: string; title: string } | null;
  assignee: UserRef | null;
  status: TaskStatus;
  priority: ProjectPriority;
  due_date: string | null;
  overdue: boolean;
  subtasks_total: number;
  subtasks_done: number;
  updated_at: string;
  ai_agent: { id: string; name: string; name_ar: string | null } | null;
  ai_output: OutputStatus | null;
  milestone: { id: string; name: string } | null;
  stage: TaskStageBrief | null;
};

// ---------- handoffs between departments (Phase 12.4) ----------
export type DeptRef = { key: string; name: string; name_ar: string | null };
export type TaskStageBrief = { number: number | null; of: number; title: string | null; title_ar: string | null; department: DeptRef | null };
export type StageStatus = "waiting" | "active" | "done" | "skipped";
export type TaskStageRow = {
  id: string;
  key: string;
  position: number;
  title: string;
  title_ar: string | null;
  deliver: string | null;
  status: StageStatus;
  department: DeptRef | null;
  agent: AgentBrief | null;
  started_at: string | null;
  finished_at: string | null;
};
export type TaskStagesView = { template: { key: string; name: string; name_ar: string | null }; current: number | null; finished: boolean; stages: TaskStageRow[] };
export type StageTemplate = {
  key: string;
  name: string;
  name_ar: string | null;
  description: string;
  description_ar: string | null;
  ready: boolean;
  stages: { key: string; title: string; title_ar: string | null; department: DeptRef | null; ready: boolean }[];
};
export const getStageTemplates = () => apiGet<StageTemplate[]>("/task-stage-templates");
export const setTaskStages = (id: string, template: string, start: boolean) =>
  apiFetch<TaskOutputsView>(`/tasks/${encodeURIComponent(id)}/stages`, { method: "PUT", body: JSON.stringify({ template, start }) });
export const skipTaskStage = (id: string, start: boolean) => apiPost<TaskOutputsView>(`/tasks/${encodeURIComponent(id)}/stages/skip`, { start });
export const removeTaskStages = (id: string) => apiFetch<TaskOutputsView>(`/tasks/${encodeURIComponent(id)}/stages`, { method: "DELETE" });

// ---------- AI employees on tasks (Phase 12.1) ----------
export type OutputStatus = "queued" | "running" | "ready" | "failed" | "approved" | "changes_requested" | "rejected";
export type AgentBrief = { id: string; key: string; name: string; name_ar: string | null };
export type WorkReport = {
  summary: string;
  deliverable_type: "plan" | "code" | "content" | "message_draft" | "checklist" | "test_plan" | "report" | "other";
  deliverable: string;
  code_drafts: { title: string; language: string; where: string | null; code: string; how_to_test: string | null }[];
  assumptions: string[];
  questions: string[];
  next_steps: string[];
  risks: string[];
  missing_data: string[];
};
export type TaskOutputVersion = {
  id: string;
  version: number;
  status: OutputStatus;
  agent: AgentBrief | null;
  stage: { id: string; position: number; title: string; title_ar: string | null } | null;
  instructions: string | null;
  review_note: string | null;
  reviewed_by: UserRef | null;
  reviewed_at: string | null;
  requested_by: UserRef | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  error_code: string | null;
  error_message: string | null;
  report: WorkReport | null;
  checks: { unknown_refs: string[]; risky_code: { draft: number; title: string; patterns: string[] }[]; tools_unavailable: unknown[] } | null;
  run: { code: string; model: string | null; tokens: number | null; seconds: number | null } | null;
};
export type TaskOutputsView = {
  agent: AgentBrief | null;
  suggestion: { agent: AgentBrief; because: string | null } | null;
  available: AgentBrief[];
  outputs: TaskOutputVersion[];
  stages: TaskStagesView | null;
};
export type TeamPerson = { id?: string; key: string; name: string; name_ar: string | null };
export type TeamTaskRow = { id: string; code: string; title: string; due_date: string | null; agent: TeamPerson | null; days_overdue?: number };
export type TeamFollowup = {
  department: { key: string; name: string; name_ar: string };
  lead: TeamPerson | null;
  members: TeamPerson[];
  auto_assign: boolean;
  auto_start: boolean;
  attention: boolean;
  assigned: TeamTaskRow[];
  started: TeamTaskRow[];
  overdue: TeamTaskRow[];
  waiting_review: TeamTaskRow[];
  failed: TeamTaskRow[];
  working: TeamTaskRow[];
  unassigned: TeamTaskRow[];
  overdue_count: number;
  waiting_review_count: number;
  failed_count: number;
  working_count: number;
  unassigned_count: number;
};
export const getTeam = (key: string) => apiGet<TeamFollowup>(`/departments/${encodeURIComponent(key)}/team`);
export const setTeam = (key: string, body: { lead_agent_id?: string | null; auto_assign?: boolean; auto_start?: boolean }) =>
  apiFetch<TeamFollowup>(`/departments/${encodeURIComponent(key)}/team`, { method: "PUT", body: JSON.stringify(body) });
export const runFollowup = (key: string) => apiPost<TeamFollowup>(`/departments/${encodeURIComponent(key)}/followup`, {});
export type HandoutRow = { task: { id: string; code: string; title: string; due_date: string | null }; agent: AgentBrief | null; because: string | null; assigned: boolean; started: boolean };
export const getTaskOutputs = (id: string) => apiGet<TaskOutputsView>(`/tasks/${encodeURIComponent(id)}/outputs`);
export const setTaskAgent = (id: string, agentId: string | null) =>
  apiFetch<TaskDetail>(`/tasks/${encodeURIComponent(id)}/agent`, { method: "PUT", body: JSON.stringify({ agent_id: agentId }) });
export const requestTaskOutput = (id: string, instructions?: string) => apiPost<TaskOutputsView>(`/tasks/${encodeURIComponent(id)}/outputs`, { instructions: instructions || null });
export const reviewTaskOutput = (id: string, outputId: string, body: { decision: "approve" | "changes" | "reject"; note?: string | null; close_task?: boolean; start_next?: boolean }) =>
  apiPost<TaskOutputsView>(`/tasks/${encodeURIComponent(id)}/outputs/${encodeURIComponent(outputId)}/review`, body);
export const handoutOverdue = (body: { apply?: boolean; run?: boolean; task_ids?: string[]; project_id?: string }) => apiPost<{ tasks: HandoutRow[] }>("/tasks/handout-overdue", body);

export type Subtask = { id: string; code: string; title: string; status: TaskStatus; assignee: UserRef | null; due_date: string | null; overdue: boolean };

export type TaskDetail = TaskItem & {
  description: string | null;
  completed_at: string | null;
  created_by: UserRef | null;
  created_at: string;
  subtasks: Subtask[];
};

export type TaskPage = { items: TaskItem[]; total: number; limit: number; offset: number };
export type TaskSummary = { by_status: Record<string, number>; open: number; overdue: number; due_today: number; next: TaskItem[] };

export type TaskInput = Partial<{
  title: string;
  description: string | null;
  project_id: string | null;
  parent_task_id: string;
  assignee_user_id: string | null;
  status: TaskStatus;
  priority: ProjectPriority;
  due_date: string | null;
  milestone_id: string | null;
}>;

export type TaskQuery = { q?: string; status?: string; project_id?: string; assignee?: string; priority?: string; due?: string; include_subtasks?: boolean; sort?: "due" | "priority" | "recent" | "title"; limit?: number; offset?: number };

const taskPath = (id: string) => `/tasks/${encodeURIComponent(id)}`;
export function listTasks(query: TaskQuery = {}) {
  const params = new URLSearchParams();
  for (const [k, v] of Object.entries(query)) if (v !== undefined && v !== "" && v !== false) params.set(k, String(v));
  const qs = params.toString();
  return apiGet<TaskPage>(`/tasks${qs ? `?${qs}` : ""}`);
}
export const getTaskSummary = (mine = false) => apiGet<TaskSummary>(`/tasks/summary${mine ? "?mine=true" : ""}`);
export const getTask = (id: string) => apiGet<TaskDetail>(taskPath(id));
export const createTask = (body: TaskInput) => apiPost<TaskDetail>("/tasks", body);
export const updateTask = (id: string, body: TaskInput) => apiFetch<TaskDetail>(taskPath(id), { method: "PATCH", body: JSON.stringify(body) });
export const deleteTask = (id: string) => apiFetch<void>(taskPath(id), { method: "DELETE" });

// ---------- Approvals + emergency stop (Phase 5.7) ----------

export type ApprovalAction = "email.send" | "client.contact" | "social.publish" | "proposal.send" | "payment.make" | "website.modify" | "data.delete" | "team.announce";
export type RiskLevel = "low" | "medium" | "high";
export type ApprovalStatus = "pending" | "approved" | "rejected" | "cancelled" | "expired" | "executed";
export const APPROVAL_STATUSES: ApprovalStatus[] = ["pending", "approved", "rejected", "cancelled", "expired", "executed"];

export type ApprovalItem = {
  id: string;
  code: string;
  action: ApprovalAction;
  risk: RiskLevel;
  title: string;
  status: ApprovalStatus;
  requested_by_user: UserRef | null;
  requested_by_agent: { id: string; key: string; name: string } | null;
  requested_by_workflow: { run_id: string; code: string; name: string } | null;
  related: { type: "lead" | "client" | "project" | "task"; id: string; name: string | null } | null;
  expires_at: string;
  created_at: string;
  decided_at: string | null;
};

export type ApprovalDetail = ApprovalItem & {
  payload: { target?: string; content?: string; amount?: string; currency?: string } & Record<string, unknown>;
  payload_hash: string;
  decided_by: UserRef | null;
  decision_note: string | null;
  executed_at: string | null;
  execution_note: string | null;
};

export type ApprovalPage = { items: ApprovalItem[]; total: number; limit: number; offset: number };
/** workflow_only: only a workflow may ask for it (team.announce); people never pick it. */
export type ApprovalCatalog = { actions: { key: ApprovalAction; risk: RiskLevel; money: boolean; workflow_only?: boolean }[]; default_expiry_hours: number; max_expiry_hours: number };
export type EmergencyState = { active: boolean; reason: string | null; changed_at: string | null };
export type ApprovalInput = {
  action: ApprovalAction;
  title: string;
  target: string;
  content: string;
  amount?: string;
  currency?: Currency;
  related_type?: "lead" | "client" | "project" | "task";
  related_id?: string;
  expires_in_hours?: number;
};
export type ApprovalQuery = { status?: string; action?: string; mine?: boolean; q?: string; sort?: "expiring" | "newest"; limit?: number; offset?: number };

const approvalPath = (id: string) => `/approvals/${encodeURIComponent(id)}`;
export function listApprovals(query: ApprovalQuery = {}) {
  const params = new URLSearchParams();
  for (const [k, v] of Object.entries(query)) if (v !== undefined && v !== "" && v !== false) params.set(k, String(v));
  const qs = params.toString();
  return apiGet<ApprovalPage>(`/approvals${qs ? `?${qs}` : ""}`);
}
export const getApprovalCatalog = () => apiGet<ApprovalCatalog>("/approvals/catalog");
export const getApproval = (id: string) => apiGet<ApprovalDetail>(approvalPath(id));
export const requestApproval = (body: ApprovalInput) => apiPost<ApprovalDetail>("/approvals", body);
export const approveRequest = (id: string, note?: string) => apiPost<ApprovalDetail>(`${approvalPath(id)}/approve`, { note: note || null });
export const rejectRequest = (id: string, note: string) => apiPost<ApprovalDetail>(`${approvalPath(id)}/reject`, { note });
export const cancelRequest = (id: string, note?: string) => apiPost<ApprovalDetail>(`${approvalPath(id)}/cancel`, { note: note || null });
export const getEmergencyStop = () => apiGet<EmergencyState>("/system/emergency-stop");
export const setEmergencyStop = (active: boolean, reason?: string) => apiPost<EmergencyState>("/system/emergency-stop", { active, reason: reason || null });

// ---------- notifications (5.8) ----------

export const NOTIFICATION_CATEGORIES = ["approvals", "tasks", "leads", "workflows", "system"] as const;
export type NotificationCategory = (typeof NOTIFICATION_CATEGORIES)[number];
export type NotificationType =
  | "approval.requested"
  | "approval.approved"
  | "approval.rejected"
  | "approval.cancelled"
  | "approval.expiring"
  | "approval.expired"
  | "task.assigned"
  | "task.completed"
  | "task.due_today"
  | "task.overdue"
  | "lead.follow_up_due"
  | "lead.received"
  | "system.emergency_stop_on"
  | "system.emergency_stop_off"
  | "workflow.notice"
  | "workflow.failed"
  | "team.announcement";

export type NotificationItem = {
  id: string;
  type: NotificationType | string;
  category: NotificationCategory;
  severity: "info" | "success" | "warning" | "error";
  title: string;
  body: string | null;
  params: Record<string, string | number | boolean | null>;
  link: string | null;
  entity_type: string | null;
  entity_id: string | null;
  read_at: string | null;
  created_at: string;
};
export type NotificationPage = {
  items: NotificationItem[];
  total: number;
  unread: number;
  unread_by_category: Record<NotificationCategory, number>;
  limit: number;
  offset: number;
};
export type NotificationQuery = { status?: "all" | "unread"; category?: NotificationCategory | ""; limit?: number; offset?: number };
export type UnreadNotifications = { unread: number; latest: NotificationItem[] };

/** Sent on window after notifications change in this tab, so the bell and the page stay in step. */
export const NOTIFICATIONS_CHANGED_EVENT = "pbw:notifications-changed";
export const notificationsChanged = () => {
  if (typeof window !== "undefined") window.dispatchEvent(new Event(NOTIFICATIONS_CHANGED_EVENT));
};

/** Sent by the bell when its periodic check finds a different unread count (something new arrived). */
export const NOTIFICATIONS_ARRIVED_EVENT = "pbw:notifications-arrived";

export const listNotifications = (q: NotificationQuery = {}) => {
  const p = new URLSearchParams();
  if (q.status && q.status !== "all") p.set("status", q.status);
  if (q.category) p.set("category", q.category);
  p.set("limit", String(q.limit ?? 20));
  if (q.offset) p.set("offset", String(q.offset));
  return apiGet<NotificationPage>(`/notifications?${p}`);
};
export const getUnreadNotifications = (latest = 8) => apiGet<UnreadNotifications>(`/notifications/unread?latest=${latest}`);
export const markNotificationRead = (id: string) => apiPost<NotificationItem>(`/notifications/${encodeURIComponent(id)}/read`);
export const markNotificationUnread = (id: string) => apiPost<NotificationItem>(`/notifications/${encodeURIComponent(id)}/unread`);
export const markAllNotificationsRead = (category?: NotificationCategory | "") =>
  apiPost<void>(`/notifications/read-all${category ? `?category=${category}` : ""}`);

// ---------- AI infrastructure (6) ----------

export const AI_RUN_STATUSES = ["running", "success", "error", "blocked"] as const;
export type AIRunStatus = (typeof AI_RUN_STATUSES)[number];
export type AIStatus = {
  configured: boolean;
  provider: "none" | "freellmapi" | "openai_compatible";
  base_url: string | null;
  model: string | null;
  key_configured: boolean;
  key_kind: "none" | "unified" | "licence" | "spaces" | "short" | "other" | "custom";
  timeout_seconds: number;
  max_output_tokens: number;
  paused: { active: boolean; reason: string | null; changed_at: string | null; changed_by: UserRef | null };
  emergency_stop: boolean;
  usage_today: { requests: number; tokens: number; request_limit: number; token_limit: number };
  verified: boolean;
  last_success: { at: string; model_used: string | null; latency_ms: number | null } | null;
  last_failure: { at: string; error_code: string | null; error_message: string | null } | null;
};
export type AITestResult = {
  ok: boolean;
  run_id: string;
  reply: string;
  model_used: string | null;
  latency_ms: number;
  attempts: number;
  prompt_tokens: number | null;
  completion_tokens: number | null;
  total_tokens: number | null;
};
export type AIRunItem = {
  id: string;
  purpose: string;
  provider: string;
  model: string | null;
  model_used: string | null;
  status: AIRunStatus;
  error_code: string | null;
  error_message: string | null;
  http_status: number | null;
  latency_ms: number | null;
  prompt_tokens: number | null;
  completion_tokens: number | null;
  total_tokens: number | null;
  usage_reported: boolean;
  structured: boolean;
  attempts: number;
  requested_by: UserRef | null;
  agent: { id: string; key: string; name: string } | null;
  started_at: string;
  finished_at: string | null;
};
export type AIRunDetail = AIRunItem & { input_preview: string | null; output_preview: string | null };
export type AIRunPage = { items: AIRunItem[]; total: number; limit: number; offset: number };
export type AIModelList = { models: { id: string; owned_by: string | null }[]; current: string | null };

export const getAIStatus = () => apiGet<AIStatus>("/ai/status");
// The provider may take up to AI_TIMEOUT_SECONDS (default 60) and one correction: wait long enough.
export const testAI = (model?: string) => apiFetch<AITestResult>("/ai/test", { method: "POST", body: JSON.stringify({ model: model || null }) }, 190_000);
export const listAIModels = () => apiFetch<AIModelList>("/ai/models", {}, 30_000);
export const listAIRuns = (q: { status?: string; limit?: number; offset?: number } = {}) => {
  const p = new URLSearchParams({ limit: String(q.limit ?? 25) });
  if (q.status) p.set("status", q.status);
  if (q.offset) p.set("offset", String(q.offset));
  return apiGet<AIRunPage>(`/ai/runs?${p}`);
};
export const getAIRun = (id: string) => apiGet<AIRunDetail>(`/ai/runs/${encodeURIComponent(id)}`);
export const setAIPause = (active: boolean, reason?: string) => apiPost<AIStatus>("/ai/pause", { active, reason: reason || null });

// ---------- AI employee tasks and memory (7) ----------

export type AgentTaskKind = "daily_brief" | "weekly_report" | "question" | "project_review" | "project_plan" | "pipeline_review" | "lead_strategy" | "lead_research" | "site_audit" | "implementation_plan";
export type AgentRuntime = {
  available: boolean;
  provider_configured: boolean;
  model: string | null;
  model_source: "agent" | "company" | "none";
  kinds: AgentTaskKind[];
  project_kinds: AgentTaskKind[]; // can be about one project
  needs_project: AgentTaskKind[]; // must be
  lead_kinds: AgentTaskKind[]; // can be about one lead
  needs_lead: AgentTaskKind[];
  needs_text: AgentTaskKind[]; // besides "question", kinds that need written input (an implementation plan's requirement)
  tools: { key: string; permission: string; assigned: boolean; permitted: boolean }[];
  memory_enabled: boolean;
  metrics: { tasks_30d: number; succeeded_30d: number; failed_30d: number; avg_latency_ms: number | null; tokens_30d: number; last_task_at: string | null };
};
export type ReportPriority = { title: string; why: string | null; owner: string | null; ref: string | null };
export type DevFinding = { area: string; severity: "high" | "medium" | "low"; title: string; evidence: string | null; source: string | null; fix: string | null; hours: number | null };
/** A WordPress Developer's plan step (a Project Manager's plan holds milestones instead: see PlanMilestone). */
export type DevStep = { step: string; details: string | null; hours: number | null };
/** What site.audit returns (Phase 9.4): the client's public site as a visitor's browser receives it. */
export type SiteAudit = {
  site: string | null;
  note?: string;
  final_url?: string;
  wordpress?: { detected: boolean; version: string | null; themes: string[]; child_theme: boolean; plugins: { name: string; version: string | null }[]; woocommerce: boolean; woocommerce_version: string | null };
  security?: { https: boolean; http_redirects_to_https: boolean | null; headers: Record<string, boolean>; server: string | null; x_powered_by: string | null };
  pages?: { url: string; status: number | null; ms: number | null; size_kb: number; scripts: number; render_blocking_scripts: number; styles: number; images: number; images_without_alt: number; images_not_lazy: number; mixed_content: number; h1_count: number; description: boolean; canonical: boolean; open_graph: boolean }[];
  blocked_by_robots?: string[];
  errors?: { url: string; error: string }[];
};
export const QUAL_CRITERIA = ["fit", "need", "budget", "decision_maker", "timing"] as const;
export type QualCriterion = (typeof QUAL_CRITERIA)[number];
/** What website.check returns (Phase 9.3): the pages of a lead's public website that were read. */
export type WebsiteCheck = {
  site: string | null;
  final_url?: string;
  note?: string;
  https?: boolean;
  mobile_viewport?: boolean;
  platform?: string[];
  has_whatsapp_link?: boolean;
  analytics?: string[];
  social?: string[];
  pages?: { url: string; status: number | null; ms: number | null; title: string }[];
  blocked_by_robots?: string[];
  errors?: { url: string; error: string }[];
};
export type LeadStep = { name: string; stage: string | null; next_step: string; when: string | null; risk: "low" | "medium" | "high"; why: string | null };
export type PlanTask = { title: string; priority: "low" | "normal" | "high" | "urgent"; due: string | null; owner: string | null; acceptance: string | null };
export type PlanMilestone = { title: string; due: string | null; tasks: PlanTask[] };
/** One report shape for every employee: each fills the parts that belong to its work (Executive Assistant:
 * priorities and escalations; Project Manager: projects, blockers, assignments and plan). */
export type ExecutiveReport = {
  summary: string;
  answer: string | null;
  priorities?: ReportPriority[];
  deadlines?: { title: string; ref: string | null; due: string | null; state: "overdue" | "today" | "soon"; owner: string | null }[];
  escalations?: { decision: string; options: string[]; recommendation: string | null; urgency: "low" | "medium" | "high" }[];
  projects?: { ref: string | null; name: string; health: "on_track" | "at_risk" | "off_track"; why: string | null; next_steps: string[] }[];
  blockers?: { title: string; ref: string | null; owner: string | null; suggestion: string | null }[];
  assignments?: { ref: string | null; title: string; owner: string; why: string | null }[];
  plan?: PlanMilestone[];
  leads?: LeadStep[];
  follow_ups?: LeadStep[];
  insights?: string[];
  strategy?: string[];
  drafts?: { type: "follow_up" | "proposal" | "quotation"; title: string; content: string }[];
  facts?: { fact: string; source: string | null }[];
  qualification?: Partial<Record<QualCriterion, { level: "strong" | "some" | "none" | "unknown"; evidence: string | null; source: string | null }>>;
  opportunities?: { service: string; why: string | null; source: string | null }[];
  questions?: string[];
  findings?: DevFinding[];
  strengths?: string[];
  code?: { title: string; language: string; where: string | null; code: string; how_to_test: string | null }[];
  tests?: string[];
  risks: string[];
  missing_data: string[];
  proposed_actions: { action: string; title: string; target: string; content: string; reason: string | null }[];
};
export type AgentTaskItem = {
  id: string;
  code: string;
  kind: AgentTaskKind;
  input_text: string | null;
  status: "running" | "succeeded" | "failed";
  error_code: string | null;
  error_message: string | null;
  requested_by: UserRef | null;
  started_at: string;
  finished_at: string | null;
  model_used: string | null;
  total_tokens: number | null;
  latency_ms: number | null;
  summary: string | null;
  approvals: number;
  unknown_refs: number;
  project: { id: string; code: string; name: string } | null;
  lead: { id: string; name: string } | null;
};
export type AgentToolResult = { key: string; permission: string; ok: boolean; permitted: boolean; error?: string; data?: Record<string, unknown> };
export type AgentTaskDetail = AgentTaskItem & {
  report: ExecutiveReport | null;
  checks: {
    refs_checked?: string[];
    unknown_refs?: string[];
    tools_unavailable?: { tool: string; reason: string }[];
    approvals?: string[];
    dropped_actions?: { action: string; title: string; reason: string }[];
    unknown_people?: string[];
    unknown_leads?: string[];
    unverified_amounts?: number[];
    score?: number;
    unknown_sources?: string[];
    unsourced?: number;
    pages_read?: number;
    estimate_hours?: number;
    risky_code?: { draft: number; title: string | null; patterns: string[] }[];
    applied?: { at: string; by: string; milestones: string[]; tasks: string[] };
  };
  tools: AgentToolResult[];
  approval_requests: { id: string; code: string; title: string; action: string; status: string }[];
  ai_run_id: string | null;
  attempts: number | null;
};
export type AgentTaskPage = { items: AgentTaskItem[]; total: number; limit: number; offset: number };
export type AgentMemoryItem = { id: string; kind: "note" | "report"; content: string; task_id: string | null; created_by: UserRef | null; created_at: string; expires_at: string | null };
export type AgentMemoryView = { enabled: boolean; recent_reports: number; notes: AgentMemoryItem[]; reports: AgentMemoryItem[] };

export const getAgentRuntime = (key: string) => apiGet<AgentRuntime>(`${agentPath(key)}/runtime`);
export const listAgentTasks = (key: string, offset = 0, limit = 10) => apiGet<AgentTaskPage>(`${agentPath(key)}/tasks?limit=${limit}&offset=${offset}`);
export const getAgentTask = (key: string, id: string) => apiGet<AgentTaskDetail>(`${agentPath(key)}/tasks/${encodeURIComponent(id)}`);
// Gathering data and asking the model can take a while (provider timeout + one correction).
export const runAgentTask = (key: string, kind: AgentTaskKind, question?: string, projectId?: string, leadId?: string) =>
  apiFetch<AgentTaskDetail>(
    `${agentPath(key)}/tasks`,
    { method: "POST", body: JSON.stringify({ kind, question: question || null, project_id: projectId || null, lead_id: leadId || null }) },
    200_000,
  );
/** Add the chosen milestones of a Project Manager's plan (with their tasks) to the project — once. */
export const applyAgentPlan = (key: string, taskId: string, milestones: number[]) =>
  apiPost<AgentTaskDetail>(`${agentPath(key)}/tasks/${encodeURIComponent(taskId)}/apply-plan`, { milestones });
export const getAgentMemory = (key: string) => apiGet<AgentMemoryView>(`${agentPath(key)}/memory`);
export const addAgentNote = (key: string, content: string) => apiPost<AgentMemoryItem>(`${agentPath(key)}/memory`, { content });
export const deleteAgentMemory = (key: string, id: string) => apiFetch<void>(`${agentPath(key)}/memory/${encodeURIComponent(id)}`, { method: "DELETE" });

// ---------- workflows (8) ----------

export type WorkflowTrigger = "manual" | "daily" | "weekly" | "monthly";
export type WorkflowRunStatus = "queued" | "running" | "waiting_approval" | "waiting_retry" | "succeeded" | "failed" | "rejected" | "cancelled";
export const ACTIVE_RUN_STATUSES: WorkflowRunStatus[] = ["queued", "running", "waiting_approval", "waiting_retry"];
export type WorkflowStepStatus = "pending" | "running" | "waiting" | "succeeded" | "failed" | "skipped";
export type WorkflowRunRef = {
  id: string;
  code: string;
  status: WorkflowRunStatus;
  trigger: "manual" | "schedule";
  created_at: string;
  finished_at: string | null;
  error_code: string | null;
};
export type WorkflowItem = {
  key: string;
  name: string;
  name_ar: string | null;
  description: string | null;
  description_ar: string | null;
  trigger: WorkflowTrigger;
  trigger_time: string | null;
  trigger_weekday: number | null; // 0 = Monday … 6 = Sunday
  trigger_monthday: number | null; // 1 … 28 (Phase 11.1)
  enabled: boolean;
  built_in: boolean;
  owner: UserRef | null;
  steps_count: number;
  next_run_at: string | null;
  last_run: WorkflowRunRef | null;
  active_run: WorkflowRunRef | null;
};
export type WorkflowStepDef = { key: string; type: "agent_task" | "notify" | "approval" | "announce" | "finance_check" | "monthly_invoices" | "team_leads" | "leads_report"; title: { en: string; ar?: string | null } } & Record<string, unknown>;
export type WorkflowDetail = WorkflowItem & { steps: WorkflowStepDef[]; runs: WorkflowRunRef[] };
export type WorkflowStepView = {
  key: string;
  type: WorkflowStepDef["type"];
  position: number;
  title: { en: string; ar?: string };
  status: WorkflowStepStatus;
  attempts: number;
  retries: number;
  output: Record<string, unknown>;
  errors: { at?: string; code?: string; message?: string; attempt?: number }[];
  error_code: string | null;
  error_message: string | null;
  started_at: string | null;
  finished_at: string | null;
  agent_task: { id: string; code: string; agent_key: string; status: string } | null;
  approval: { id: string; code: string; status: ApprovalStatus } | null;
  use_tools: boolean | null;
};
export type WorkflowRunDetail = WorkflowRunRef & {
  workflow_key: string;
  workflow_name: string;
  workflow_name_ar: string | null;
  scheduled_for: string | null;
  requested_by: UserRef | null;
  current_step: string | null;
  next_attempt_at: string | null;
  error_message: string | null;
  started_at: string | null;
  steps: WorkflowStepView[];
};
export type WorkflowRunPage = { items: WorkflowRunDetail[]; total: number; limit: number; offset: number };
export type WorkflowEngine = { worker_running: boolean; last_tick_at: string | null; last_error: string | null; poll_seconds: number; emergency_stop: boolean };
export type WorkflowUpdate = { enabled?: boolean; trigger?: WorkflowTrigger; trigger_time?: string | null; trigger_weekday?: number | null; trigger_monthday?: number | null };

const workflowPath = (key: string) => `/workflows/${encodeURIComponent(key)}`;
const runPath = (id: string) => `/workflows/runs/${encodeURIComponent(id)}`;
export const listWorkflows = () => apiGet<WorkflowItem[]>("/workflows");
export const getWorkflowEngine = () => apiGet<WorkflowEngine>("/workflows/engine");
export const getWorkflow = (key: string) => apiGet<WorkflowDetail>(workflowPath(key));
export const updateWorkflow = (key: string, body: WorkflowUpdate) => apiFetch<WorkflowDetail>(workflowPath(key), { method: "PATCH", body: JSON.stringify(body) });
export const runWorkflow = (key: string) => apiPost<WorkflowRunDetail>(`${workflowPath(key)}/run`);
export const listWorkflowRuns = (q: { workflow?: string; status?: string; limit?: number; offset?: number } = {}) => {
  const p = new URLSearchParams({ limit: String(q.limit ?? 20) });
  if (q.workflow) p.set("workflow", q.workflow);
  if (q.status) p.set("status", q.status);
  if (q.offset) p.set("offset", String(q.offset));
  return apiGet<WorkflowRunPage>(`/workflows/runs?${p}`);
};
export const getWorkflowRun = (id: string) => apiGet<WorkflowRunDetail>(runPath(id));
export const cancelWorkflowRun = (id: string) => apiPost<WorkflowRunDetail>(`${runPath(id)}/cancel`);
export const retryWorkflowRun = (id: string) => apiPost<WorkflowRunDetail>(`${runPath(id)}/retry`);

// ---------- AI employee defaults ----------

/** How an AI employee's tools, permissions and memory compare with its defaults (ai/employees/employees.json). */
export type AgentDefaults =
  | { has_defaults: false }
  | {
      has_defaults: true;
      matches: boolean;
      defaults: { tools: string[]; permissions: string[]; memory_config: Record<string, unknown> };
      tools_missing: string[];
      tools_extra: string[];
      permissions_missing: string[];
      permissions_extra: string[];
      memory_differs: boolean;
    };
export const getAgentDefaults = (key: string) => apiGet<AgentDefaults>(`/agents/${encodeURIComponent(key)}/defaults`);
/** Restore the default tools, permissions and memory; status, model and instructions are kept. */
export const restoreAgentDefaults = (key: string) => apiPost<AgentDetail>(`/agents/${encodeURIComponent(key)}/restore-defaults`);

// ---------- services and packages catalog (10.1) ----------

export const SERVICE_CATEGORIES = ["website", "online_store", "landing_page", "redesign", "maintenance", "seo", "hosting", "custom_development", "other"] as const;
export type ServiceCategory = (typeof SERVICE_CATEGORIES)[number];
export const PRICING_TYPES = ["fixed", "starting_from", "hourly", "monthly", "yearly"] as const;
export type PricingType = (typeof PRICING_TYPES)[number];
export type ServicePriceRow = { currency: Currency; amount: string };
export type ServiceItem = {
  id: string;
  code: string;
  name: string;
  name_ar: string | null;
  category: ServiceCategory;
  pricing: PricingType;
  prices: ServicePriceRow[];
  delivery_days: number | null;
  active: boolean;
  sort_order: number;
  updated_at: string;
};
export type ServiceDetail = ServiceItem & { description: string | null; description_ar: string | null; includes: string[]; created_at: string };
export type ServiceInput = {
  name?: string;
  name_ar?: string | null;
  category?: ServiceCategory;
  pricing?: PricingType;
  description?: string | null;
  description_ar?: string | null;
  includes?: string[];
  delivery_days?: number | null;
  active?: boolean;
  sort_order?: number;
  prices?: ServicePriceRow[];
};
export type ServiceQuery = { q?: string; category?: ServiceCategory; active?: boolean; currency?: Currency };
const servicePath = (id: string) => `/services/${encodeURIComponent(id)}`;
export const listServices = (q: ServiceQuery = {}) => {
  const p = new URLSearchParams({ limit: "200" });
  if (q.q) p.set("q", q.q);
  if (q.category) p.set("category", q.category);
  if (q.active !== undefined) p.set("active", String(q.active));
  if (q.currency) p.set("currency", q.currency);
  return apiGet<{ items: ServiceItem[]; total: number }>(`/services?${p}`);
};
export const getService = (id: string) => apiGet<ServiceDetail>(servicePath(id));
export const createService = (body: ServiceInput) => apiPost<ServiceDetail>("/services", body);
export const updateService = (id: string, body: ServiceInput) => apiFetch<ServiceDetail>(servicePath(id), { method: "PATCH", body: JSON.stringify(body) });
export const deleteService = (id: string) => apiFetch<void>(servicePath(id), { method: "DELETE" });

// ---------- quotations (Phase 10.2) ----------
export const QUOTATION_STATUSES = ["draft", "sent", "accepted", "rejected", "cancelled"] as const;
export type QuotationStatus = (typeof QUOTATION_STATUSES)[number];
export type DiscountType = "none" | "percent" | "amount";
export type QuotationLine = {
  id: string;
  position: number;
  service_id: string | null;
  service_code: string | null;
  name: string;
  description: string | null;
  pricing: PricingType;
  quantity: string;
  unit_price: string;
  line_total: string;
};
export type QuotationCustomer = { kind: "client" | "lead" | null; id: string | null; name: string; contact: string | null; email: string | null; phone: string | null };
export type QuotationItem = {
  id: string;
  code: string;
  title: string;
  status: QuotationStatus;
  is_expired: boolean;
  customer: QuotationCustomer;
  currency: Currency;
  language: "ar" | "en";
  issue_date: string;
  valid_until: string;
  total: string;
  recurring_monthly: string;
  recurring_yearly: string;
  updated_at: string;
};
export type QuotationDetail = QuotationItem & {
  items: QuotationLine[];
  discount_type: DiscountType;
  discount_value: string;
  tax_rate: string;
  tax_label: string | null;
  subtotal: string;
  discount_amount: string;
  tax_amount: string;
  notes: string | null;
  terms: string | null;
  sent_at: string | null;
  decided_at: string | null;
  source_task: { id: string; code: string } | null;
  company: { name: string; website: string | null; email: string | null; phone: string | null; address: string | null };
  created_at: string;
  invoiced_percent: string;
  emails: DocumentEmail[];
  warnings: string[];
};
export type QuotationLineInput = {
  service_id?: string | null;
  name?: string | null;
  description?: string | null;
  pricing?: PricingType;
  quantity?: string;
  unit_price?: string | null;
};
export type QuotationInput = {
  title?: string;
  client_id?: string | null;
  lead_id?: string | null;
  currency?: Currency;
  language?: "ar" | "en";
  issue_date?: string;
  valid_until?: string;
  discount_type?: DiscountType;
  discount_value?: string;
  tax_rate?: string;
  tax_label?: string | null;
  notes?: string | null;
  terms?: string | null;
  items?: QuotationLineInput[];
};
export type QuotationQuery = { q?: string; status?: QuotationStatus | "expired" | "open"; client_id?: string; lead_id?: string; limit?: number };
const quotationPath = (id: string) => `/quotations/${encodeURIComponent(id)}`;
export function listQuotations(query: QuotationQuery = {}) {
  const params = new URLSearchParams();
  for (const [k, v] of Object.entries(query)) if (v !== undefined && v !== "") params.set(k, String(v));
  const qs = params.toString();
  return apiGet<{ items: QuotationItem[]; total: number }>(`/quotations${qs ? `?${qs}` : ""}`);
}
export const getQuotation = (id: string) => apiGet<QuotationDetail>(quotationPath(id));
export const createQuotation = (body: QuotationInput) => apiPost<QuotationDetail>("/quotations", body);
export const updateQuotation = (id: string, body: QuotationInput) =>
  apiFetch<QuotationDetail>(quotationPath(id), { method: "PATCH", body: JSON.stringify(body) });
export const setQuotationStatus = (id: string, status: Exclude<QuotationStatus, "draft">) =>
  apiPost<QuotationDetail>(`${quotationPath(id)}/status`, { status });
export const duplicateQuotation = (id: string) => apiPost<QuotationDetail>(`${quotationPath(id)}/duplicate`, {});
export const deleteQuotation = (id: string) => apiFetch<void>(quotationPath(id), { method: "DELETE" });
export const quotationFromTask = (taskId: string, draft: number) => apiPost<QuotationDetail>("/quotations/from-task", { task_id: taskId, draft });

// ---------- invoices and payments (Phase 10.3) ----------
export const PAYMENT_METHODS = ["bank_transfer", "instapay", "vodafone_cash", "cash", "card", "paypal", "cheque", "other"] as const;
export type PaymentMethod = (typeof PAYMENT_METHODS)[number];
export type InvoiceStatus = "draft" | "issued" | "cancelled";
export type PaymentState = "unpaid" | "partial" | "paid";
export type InvoicePayment = { id: string; amount: string; paid_on: string; method: PaymentMethod; reference: string | null; note: string | null; created_at: string };
export type InvoiceItem = {
  id: string;
  code: string;
  title: string;
  status: InvoiceStatus;
  payment_state: PaymentState | null;
  is_overdue: boolean;
  customer: QuotationCustomer;
  currency: Currency;
  language: "ar" | "en";
  issue_date: string;
  due_date: string;
  total: string;
  amount_paid: string;
  balance: string;
  quotation: { id: string; code: string } | null;
  updated_at: string;
};
export type InvoiceDetail = InvoiceItem & {
  items: QuotationLine[];
  payments: InvoicePayment[];
  quotation_percent: string | null;
  discount_type: DiscountType;
  discount_value: string;
  tax_rate: string;
  tax_label: string | null;
  subtotal: string;
  discount_amount: string;
  tax_amount: string;
  notes: string | null;
  terms: string | null;
  payment_info: string | null;
  issued_at: string | null;
  cancelled_at: string | null;
  company: QuotationDetail["company"];
  created_at: string;
  emails: DocumentEmail[];
};
export type InvoiceInput = Omit<QuotationInput, "valid_until"> & { due_date?: string };
export type InvoiceFilter = InvoiceStatus | "open" | "unpaid" | "partial" | "paid" | "overdue";
export type InvoiceQuery = { q?: string; status?: InvoiceFilter; client_id?: string; lead_id?: string; quotation_id?: string; limit?: number };
export type InvoicePage = { items: InvoiceItem[]; total: number; owed: Record<string, string>; overdue: Record<string, string> };
export type PaymentInput = { amount: string; paid_on?: string; method: PaymentMethod; reference?: string | null; note?: string | null };
const invoicePath = (id: string) => `/invoices/${encodeURIComponent(id)}`;
export function listInvoices(query: InvoiceQuery = {}) {
  const params = new URLSearchParams();
  for (const [k, v] of Object.entries(query)) if (v !== undefined && v !== "") params.set(k, String(v));
  const qs = params.toString();
  return apiGet<InvoicePage>(`/invoices${qs ? `?${qs}` : ""}`);
}
export const getInvoice = (id: string) => apiGet<InvoiceDetail>(invoicePath(id));
export const createInvoice = (body: InvoiceInput) => apiPost<InvoiceDetail>("/invoices", body);
export const updateInvoice = (id: string, body: InvoiceInput) => apiFetch<InvoiceDetail>(invoicePath(id), { method: "PATCH", body: JSON.stringify(body) });
export const invoiceFromQuotation = (quotationId: string, percent: string) =>
  apiPost<InvoiceDetail>("/invoices/from-quotation", { quotation_id: quotationId, percent });
export const issueInvoice = (id: string) => apiPost<InvoiceDetail>(`${invoicePath(id)}/issue`, {});
export const cancelInvoice = (id: string) => apiPost<InvoiceDetail>(`${invoicePath(id)}/cancel`, {});
export const duplicateInvoice = (id: string) => apiPost<InvoiceDetail>(`${invoicePath(id)}/duplicate`, {});
export const deleteInvoice = (id: string) => apiFetch<void>(invoicePath(id), { method: "DELETE" });
export const addPayment = (id: string, body: PaymentInput) => apiPost<InvoiceDetail>(`${invoicePath(id)}/payments`, body);
export const deletePayment = (id: string, paymentId: string) =>
  apiFetch<InvoiceDetail>(`${invoicePath(id)}/payments/${encodeURIComponent(paymentId)}`, { method: "DELETE" });

// ---------- financial reports (Phase 10.4) ----------
export type FinanceReport = {
  period: { from: string; to: string };
  currencies: string[];
  totals: Record<string, { collected: string; invoiced: string; owed: string; overdue: string }>;
  months: string[];
  collected_by_month: Record<string, Record<string, string>>;
  invoiced_by_month: Record<string, Record<string, string>>;
  owed_by_customer: { name: string; kind: "client" | "lead" | null; id: string | null; currency: string; owed: string; overdue: string; invoices: number; oldest_due: string }[];
  quotations: { written: number; by_status: Record<QuotationStatus, number>; win_rate: number | null; accepted_value: Record<string, string> };
  top_services: { code: string | null; name: string; currency: string; amount: string; quotations: number }[];
  payment_methods: { method: PaymentMethod; currency: string; amount: string; payments: number }[];
};
export function getFinanceReport(range: { from?: string; to?: string } = {}) {
  const params = new URLSearchParams();
  if (range.from) params.set("from", range.from);
  if (range.to) params.set("to", range.to);
  const qs = params.toString();
  return apiGet<FinanceReport>(`/reports/finance${qs ? `?${qs}` : ""}`);
}

// ---------- email (Phase 11.2) ----------
export type EmailStatus = {
  configured: boolean;
  host: string | null;
  port: number;
  security: "starttls" | "ssl" | "none";
  from_email: string | null;
  from_name: string;
  username_set: boolean;
  password_set: boolean;
  app_url: string;
  counts: { queued: number; sent: number; failed: number };
  recent: { id: string; to: string; subject: string; kind: "test" | "notification"; status: "queued" | "sent" | "failed"; attempts: number; error_code: string | null; error_message: string | null; sent_at: string | null; created_at: string }[];
};
export type EmailTestResult = { ok: boolean; to: string; code: string | null; message: string | null };
export const getEmailStatus = () => apiGet<EmailStatus>("/email/status");

export type OnlineStatus = {
  app_url: string;
  https: boolean;
  reachable_outside: boolean;
  secure_cookies: boolean;
  intake_enabled: boolean;
  intake_key_too_short: boolean;
  intake_url: string | null;
  intake_origins: string[];
  intake_key: string | null;
  per_address_per_hour: number;
  per_hour: number;
  received_30_days: number;
  last_received_at: string | null;
};
export const getOnlineStatus = () => apiGet<OnlineStatus>("/online/status");
export const sendTestEmail = (to?: string) => apiPost<EmailTestResult>("/email/test", to ? { to } : {});


// ---------- documents by email (Phase 11.3) ----------
export type DocumentEmail = { to: string; cc: string | null; status: "queued" | "sent" | "failed"; error_code: string | null; sent_at: string | null; created_at: string };
export type EmailDraft = { to: string | null; subject: string; message: string; html: string; copy_to: string; reply_to: string | null; configured: boolean };
export type SendDocumentInput = { to: string; cc: string[]; copy_me: boolean; subject: string; message: string; confirm: true };
export type SentInfo = { to: string; cc: string[]; copy_to: string | null };
const docBase = (kind: "quotation" | "invoice", id: string) => `/${kind}s/${encodeURIComponent(id)}`;
export const getEmailDraft = (kind: "quotation" | "invoice", id: string) => apiGet<EmailDraft>(`${docBase(kind, id)}/email-draft`);
export const sendDocumentEmail = (kind: "quotation" | "invoice", id: string, body: SendDocumentInput) =>
  apiPost<{ sent: SentInfo }>(`${docBase(kind, id)}/email`, body);
