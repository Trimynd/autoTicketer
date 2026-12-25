export type TicketFields = {
  summary: string;
  description: string;
  type: string;
  priority: string;
  assignee: string;
};

export type SavedTicket = TicketFields & {
  id: number;
  status: "pending" | "approved" | "created" | "failed";
  codebase_ticket_id: number | null;
  error: string | null;
  created_at: string;
};

export type Options = { types: string[]; priorities: string[]; statuses: string[]; model: string };
export type User = { username: string; is_admin?: boolean };
export type SyncState = { every: number; missing: string[]; last_run: string | null; error: string | null };
export type McpClient = { name: string; version: string | null; connected_at: string };
export type McpStatus = { clients: McpClient[]; setup: { python: string; server: string; env: Record<string, string> } };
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
export type AdminUser = { id: number; username: string; is_admin: number; created_at: string };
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
  assignees: { id: string; username: string; first_name: string; last_name: string }[];
};
export type WorkingHours = {
  project: string;
  period: string;
  total_minutes: number;
  total_hours: number;
  session_count: number;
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
  adminUsers: () => call<{ users: AdminUser[] }>("/api/admin/users"),
  adminAddUser: (body: { username: string; password: string; is_admin: boolean }) =>
    call<AdminUser>("/api/admin/users", body),
  codebaseMeta: (project?: string) =>
    call<CodebaseMeta>(`/api/codebase/meta${project ? `?project=${encodeURIComponent(project)}` : ""}`),
  codebaseTickets: (project: string, scope: string, status: string) =>
    call<{ project: string; codebase_username: string; tickets: CodebaseTicket[] }>(
      `/api/codebase/tickets?project=${encodeURIComponent(project)}&scope=${encodeURIComponent(scope)}&status=${encodeURIComponent(status)}`,
    ),
  codebaseUpdateTicket: (body: {
    project: string;
    ticket_id: number | string;
    status_id?: string;
    assignee_id?: string;
    content?: string;
    minutes?: number;
  }) => call<{ note_id: string; ticket_id: number | string }>("/api/codebase/tickets/update", body),
  codebaseHours: (project: string, period: string) =>
    call<WorkingHours>(`/api/codebase/hours?project=${encodeURIComponent(project)}&period=${encodeURIComponent(period)}`),
  draft: (message: string) => call<{ tickets: TicketFields[] }>("/api/drafts", { message }),
  approve: (tickets: TicketFields[], message: string) =>
    call<{ tickets: SavedTicket[] }>("/api/tickets", { tickets, message }),
  saved: () => call<{ tickets: SavedTicket[]; sync: SyncState }>("/api/tickets"),
  mcp: () => call<McpStatus>("/api/mcp"),
  retry: (ids: number[]) => call<{ approved: number }>("/api/tickets/retry", { ids }),
};
