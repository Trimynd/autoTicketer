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
export type User = { username: string };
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
  draft: (message: string) => call<{ tickets: TicketFields[] }>("/api/drafts", { message }),
  approve: (tickets: TicketFields[], message: string) =>
    call<{ tickets: SavedTicket[] }>("/api/tickets", { tickets, message }),
  saved: () => call<{ tickets: SavedTicket[]; sync: SyncState }>("/api/tickets"),
  mcp: () => call<McpStatus>("/api/mcp"),
  retry: (ids: number[]) => call<{ approved: number }>("/api/tickets/retry", { ids }),
};
