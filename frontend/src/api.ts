export type TicketFields = {
  summary: string;
  description: string;
  type: string;
  priority: string;
  assignee: string;
  category?: string;
  tags?: string;
};

export type SavedTicket = TicketFields & {
  id: number;
  status: "pending" | "approved" | "created" | "failed";
  codebase_ticket_id: number | null;
  error: string | null;
  created_at: string;
};

export type Options = {
  types: string[];
  priorities: string[];
  statuses: string[];
  model: string;
  ai_configured?: boolean;
};
export type McpDraftRequest = {
  id: number;
  target_client: string;
  message: string;
  status: "pending" | "completed" | "cancelled";
  handled_by: string | null;
  tickets: TicketFields[];
  approved_ids?: number[];
  created_at: string;
  completed_at: string | null;
};
export type User = { username: string; is_admin?: boolean };
export type SyncState = { every: number; missing: string[]; last_run: string | null; error: string | null };
export type McpClient = { name: string; version: string | null; supports_sampling?: number | boolean; connected_at: string };
export type McpConfiguredApp = { name: string; config_path: string; user: string };
export type McpStatus = {
  clients: McpClient[];
  configured?: McpConfiguredApp[];
  setup: { python: string; server: string; env: Record<string, string> };
};
export type IntegrationStatus = { connected: boolean; detail: string };
export type Integrations = {
  codebase: IntegrationStatus;
  gitlab: IntegrationStatus;
  ai: IntegrationStatus;
  mcp: IntegrationStatus;
};
export type CodebaseSettings = {
  configured: boolean;
  account: string;
  username: string;
  project: string;
  has_api_key?: boolean;
  projects?: { name: string; permalink: string; status: string }[];
};
export type TrackerConnection = {
  id: number;
  name: string;
  provider: "codebase" | "gitlab" | "github";
  account: string;
  username: string;
  project: string;
  is_default: number;
  has_api_key: number;
  updated_at: string;
};
export type AdminUserRecord = {
  id: number;
  username: string;
  created_at: string;
  connections: {
    id: number;
    name: string;
    provider: string;
    account: string;
    username?: string;
    project: string;
    is_default: number;
  }[];
};
export type CodebaseTicket = {
  id: number | string;
  summary: string;
  ticket_type: string;
  status: string;
  priority: string;
  category: string;
  assignee: string;
  reporter: string;
  updated_at: string;
};
export type CodebaseMeta = {
  project: string;
  codebase_username: string;
  projects: { name: string; permalink: string; status: string }[];
  statuses: { id: string; name: string; treat_as_closed: boolean }[];
  priorities: { id: string; name: string }[];
  categories?: { id: string; name: string }[];
  assignees: { id: string; username: string; first_name: string; last_name: string }[];
};
export type WorkingHours = {
  project: string;
  period: string;
  scope?: string;
  total_minutes: number;
  total_hours: number;
  session_count: number;
  sessions?: { id: string; summary: string; minutes: number; session_date: string; user_id: string }[];
  by_user: { user_id: string; name: string; minutes: number; hours: number; sessions: number }[];
};

// Fired when the session is gone (expired, logged out elsewhere); App shows the login page.
export const LOGGED_OUT = "autoticketer:logged-out";

const OFFLINE = "Can't reach the API. Start it with: cd backend && python -m api";

async function call<T>(path: string, body?: unknown): Promise<T> {
  let res: Response;
  try {
    res = await fetch(path, body === undefined ? undefined : {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
  } catch {
    throw new Error(OFFLINE);
  }
  const data = await res.json().catch(() => null);
  if (res.status === 401 && path !== "/api/login") window.dispatchEvent(new Event(LOGGED_OUT));
  if (!res.ok) throw new Error(data?.error ?? (res.status >= 500 ? OFFLINE : `Request failed (${res.status})`));
  return data as T;
}

export const api = {
  me: () => call<{ user: User | null }>("/api/me"),
  login: (username: string, password: string) => call<{ user: User }>("/api/login", { username, password }),
  logout: () => call<object>("/api/logout", {}),
  options: () => call<Options>("/api/options"),
  integrations: () => call<Integrations>("/api/integrations"),
  codebaseSettings: () => call<CodebaseSettings>("/api/settings/codebase"),
  saveCodebaseSettings: (body: { account: string; username: string; api_key: string; project: string }) =>
    call<CodebaseSettings>("/api/settings/codebase", body),
  connections: () => call<{ connections: TrackerConnection[] }>("/api/connections"),
  saveConnection: (body: {
    id?: number;
    name: string;
    provider: "codebase" | "gitlab" | "github";
    account: string;
    username: string;
    api_key: string;
    project: string;
    is_default: boolean;
  }) => call<{ saved_id: number; connections: TrackerConnection[]; projects?: { name: string; permalink: string }[] }>("/api/connections", body),
  setDefaultConnection: (id: number) => call<{ connections: TrackerConnection[] }>("/api/connections/default", { id }),
  deleteConnection: (id: number) => call<{ connections: TrackerConnection[] }>("/api/connections/delete", { id }),
  adminVerify: (admin_key: string) => call<{ ok: boolean }>("/api/admin/verify", { admin_key }),
  adminUsersList: async (admin_key: string) => {
    const res = await fetch("/api/admin/users", { headers: { "X-Admin-Key": admin_key } });
    const data = await res.json().catch(() => null);
    if (!res.ok) throw new Error(data?.error ?? `Request failed (${res.status})`);
    return data as { users: AdminUserRecord[] };
  },
  adminCreateUser: (
    admin_key: string,
    body: {
      username: string;
      password: string;
      connection?: {
        copy_from_connection_id?: number;
        name: string;
        provider: "codebase" | "gitlab" | "github";
        account: string;
        username: string;
        api_key: string;
        project: string;
      };
    },
  ) => call<{ id: number; username: string; connection_saved: boolean }>("/api/admin/users/create", { admin_key, ...body }),
  adminSaveConnection: (
    admin_key: string,
    body: {
      user_id: number;
      id?: number;
      copy_from_connection_id?: number;
      name: string;
      provider: "codebase" | "gitlab" | "github";
      account: string;
      username: string;
      api_key: string;
      project: string;
      is_default: boolean;
    },
  ) => call<{ saved_id: number }>("/api/admin/connections/save", { admin_key, ...body }),
  adminDefaultConnection: (admin_key: string, user_id: number, id: number) =>
    call<{ ok: boolean }>("/api/admin/connections/default", { admin_key, user_id, id }),
  adminDeleteConnection: (admin_key: string, user_id: number, id: number) =>
    call<{ ok: boolean }>("/api/admin/connections/delete", { admin_key, user_id, id }),
  adminDeleteUser: (admin_key: string, user_id: number) =>
    call<{ ok: boolean }>("/api/admin/users/delete", { admin_key, user_id }),
  codebaseMeta: (project?: string, refresh = false) => {
    const qs = new URLSearchParams();
    if (project) qs.set("project", project);
    if (refresh) qs.set("refresh", "1");
    const q = qs.toString();
    return call<CodebaseMeta>(`/api/codebase/meta${q ? `?${q}` : ""}`);
  },
  codebaseTickets: (project: string, scope: string, status: string, refresh = false) =>
    call<{ project: string; codebase_username: string; tickets: CodebaseTicket[]; more: boolean }>(
      `/api/codebase/tickets?project=${encodeURIComponent(project)}&scope=${encodeURIComponent(scope)}&status=${encodeURIComponent(status)}${refresh ? "&refresh=1" : ""}`,
    ),
  codebaseCreateTicket: (body: {
    project: string;
    summary: string;
    ticket_type: string;
    priority_id?: string;
    status_id?: string;
    category_id?: string;
    assignee_id?: string;
    description?: string;
    tags?: string;
  }) => call<CodebaseTicket>("/api/codebase/tickets/create", body),
  codebaseUpdateTicket: (body: {
    project: string;
    ticket_id: number | string;
    status_id?: string;
    priority_id?: string;
    category_id?: string;
    ticket_type?: string;
    assignee_id?: string;
    summary?: string;
    tags?: string;
    content?: string;
    minutes?: number;
    private?: boolean;
  }) => call<{ note_id: string; ticket_id: number | string }>("/api/codebase/tickets/update", body),
  codebaseHours: (project: string, period: string, scope = "mine", refresh = false) =>
    call<WorkingHours>(
      `/api/codebase/hours?project=${encodeURIComponent(project)}&period=${encodeURIComponent(period)}&scope=${encodeURIComponent(scope)}${refresh ? "&refresh=1" : ""}`,
    ),
  codebaseLogTime: (body: { project: string; summary: string; minutes: number; session_date?: string }) =>
    call<{ id: string; summary: string; minutes: number; session_date: string }>("/api/codebase/time/log", body),
  draft: (message: string, mode?: "local") =>
    call<{ tickets: TicketFields[]; mode?: string }>("/api/drafts", mode ? { message, mode } : { message }),
  approve: (tickets: TicketFields[], message: string, mcp_request_id?: number) =>
    call<{ tickets: SavedTicket[] }>(
      "/api/tickets",
      mcp_request_id ? { tickets, message, mcp_request_id } : { tickets, message },
    ),
  saved: () => call<{ tickets: SavedTicket[]; sync: SyncState }>("/api/tickets"),
  mcp: () => call<McpStatus>("/api/mcp"),
  mcpDraftRequests: () => call<{ requests: McpDraftRequest[] }>("/api/mcp/draft-requests"),
  createMcpDraftRequest: (message: string, target_client: string) =>
    call<{ request: McpDraftRequest; dispatch?: "direct" | "manual" }>("/api/mcp/draft-requests", {
      message,
      target_client,
    }),
  cancelMcpDraftRequest: (id: number) => call<{ ok: boolean }>("/api/mcp/draft-requests/cancel", { id }),
  deleteMcpDraftRequest: (id: number) => call<{ deleted: number }>("/api/mcp/draft-requests/delete", { id }),
  clearMcpDraftHistory: (include_pending = false) =>
    call<{ deleted: number }>("/api/mcp/draft-requests/delete", { clear_history: true, include_pending }),
  retry: (ids: number[]) => call<{ approved: number }>("/api/tickets/retry", { ids }),
  syncTickets: () => call<{ results: { queue_id: number; status: string; codebase_ticket_id?: number; error?: string }[] }>("/api/tickets/sync", {}),
};
