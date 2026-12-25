import { useCallback, useEffect, useRef, useState } from "react";
import {
  CheckCircle2,
  ChevronsDownUp,
  ChevronsUpDown,
  CircleAlert,
  FolderKanban,
  ListTodo,
  LogOut,
  PenLine,
  RefreshCw,
  Search,
  Settings2,
  Trash2,
  WifiOff,
} from "lucide-react";
import {
  api,
  LOGGED_OUT,
  type CodebaseMeta,
  type McpDraftRequest,
  type McpStatus,
  type Options,
  type SavedTicket,
  type SyncState,
  type TicketFields,
  type User,
} from "./api";
import { joinPoints, parsePoints } from "./template";
import {
  Composer,
  DraftCard,
  DraftSkeleton,
  McpHistory,
  McpRequestCard,
  normalizeMcpName,
  resolveAssignee,
} from "./Drafts";
import Pagination, { paginate } from "./Pagination";
import Queue from "./Queue";
import Codebase from "./Codebase";
import Settings from "./Settings";
import Admin from "./Admin";
import Login from "./Login";
import McpButton from "./Mcp";
import { ago } from "./labels";

export type Draft = {
  key: number;
  source: string;
  mcpRequestId?: number;
  summary: string;
  message: string; // "- point" lines, saved as the ticket description
  type: string;
  priority: string;
  assignee: string;
  category: string;
  tags: string;
  saving: boolean;
  leaving: boolean;
  error: string | null;
};

type View = "new" | "queue" | "codebase" | "settings";
type Toast = { id: number; text: string; tone: "ok" | "error"; link?: boolean };

const POLL_MS = 4000;
const LEAVE_MS = 200;
const TOAST_MS = 5000;

const signature = (t: SavedTicket) => `${t.status}|${t.codebase_ticket_id}|${t.error}`;
const errorText = (e: unknown) => (e instanceof Error ? e.message : String(e));
const viewFromHash = (): View =>
  (["queue", "codebase", "settings"] as const).find((v) => location.hash === `#${v}`) ?? "new";

function toFields(d: Draft): TicketFields {
  return {
    summary: d.summary.trim(),
    description: d.message.trim(),
    type: d.type,
    priority: d.priority,
    assignee: d.assignee.trim(),
    category: d.category.trim(),
    tags: d.tags.trim(),
  };
}

export default function App() {
  const isAdminRoute = window.location.pathname.replace(/\/+$/, "") === "/admin";
  const [user, setUser] = useState<User | null | undefined>(undefined); // undefined while checking

  useEffect(() => {
    if (isAdminRoute) return;
    api.me().then((r) => setUser(r.user), () => setUser(null));
    const out = () => setUser(null);
    window.addEventListener(LOGGED_OUT, out);
    return () => window.removeEventListener(LOGGED_OUT, out);
  }, [isAdminRoute]);

  if (isAdminRoute) return <Admin />;
  if (user === undefined) return null;
  if (!user) return <Login onLogin={setUser} />;
  // key: a different person starts with empty drafts and their own queue
  return (
    <Workspace
      key={user.username}
      user={user}
      onLogout={() => api.logout().finally(() => setUser(null))}
    />
  );
}

function SyncLine({ sync }: { sync: SyncState | null }) {
  if (!sync) return <p>Approved tickets wait here until they are sent to Codebase.</p>;
  if (!sync.every) {
    return (
      <p className="sync off">
        <i aria-hidden="true" />
        <span>
          Automatic Codebase sync is off.{" "}
          {sync.missing.length ? (
            <>
              Add <code>{sync.missing.join(", ")}</code> to <code>backend/.env</code> and restart the API.
            </>
          ) : (
            <>
              It is turned off with <code>CODEBASE_SYNC_SECONDS=0</code>.
            </>
          )}
        </span>
      </p>
    );
  }
  const when = sync.last_run ? ago(sync.last_run) : "starting";
  if (sync.error) {
    return (
      <p className="sync failing" title={sync.error}>
        <i aria-hidden="true" />
        <span>
          Codebase sync failed ({when}): {sync.error}
        </span>
      </p>
    );
  }
  const every = sync.every === 60 ? "every minute" : `every ${sync.every} s`;
  return (
    <p className="sync on">
      <i aria-hidden="true" />
      <span>
        Approved tickets go to Codebase automatically {every}. Last check: {when}.
      </span>
    </p>
  );
}

function Workspace({ user, onLogout }: { user: User; onLogout: () => void }) {
  const [view, setView] = useState<View>(viewFromHash);
  const [options, setOptions] = useState<Options | null>(null);
  const [online, setOnline] = useState<boolean | null>(null);
  const [message, setMessage] = useState("");
  const [drafting, setDrafting] = useState(false);
  const [draftError, setDraftError] = useState<string | null>(null);
  const [nothingFound, setNothingFound] = useState(false);
  const [drafts, setDrafts] = useState<Draft[]>([]);
  const [draftSearch, setDraftSearch] = useState("");
  const [draftPage, setDraftPage] = useState(1);
  const [draftPageSize, setDraftPageSize] = useState(3);
  const [collapsedKeys, setCollapsedKeys] = useState<Set<number>>(new Set());
  const [confirmClearDrafts, setConfirmClearDrafts] = useState(false);
  const [saved, setSaved] = useState<SavedTicket[]>([]);
  const [lit, setLit] = useState<Set<number>>(new Set());
  const [refreshing, setRefreshing] = useState(false);
  const [syncingNow, setSyncingNow] = useState(false);
  const [initialLoaded, setInitialLoaded] = useState(false);
  const [toast, setToast] = useState<Toast | null>(null);
  const [mcp, setMcp] = useState<McpStatus | null>(null);
  const [allMcpRequests, setAllMcpRequests] = useState<McpDraftRequest[]>([]);
  const [assignees, setAssignees] = useState<CodebaseMeta["assignees"]>([]);
  const [categories, setCategories] = useState<NonNullable<CodebaseMeta["categories"]>>([]);
  const [defaultAssignee, setDefaultAssignee] = useState<string>(user.username);
  const [draftTarget, setDraftTarget] = useState<string>("gemini");
  const [sync, setSync] = useState<SyncState | null>(null);
  const nextKey = useRef(0);
  const known = useRef<Map<number, string> | null>(null);
  const seenCompletedMcp = useRef<Set<number> | null>(null);
  const assigneesRef = useRef<CodebaseMeta["assignees"]>([]);
  const defaultAssigneeRef = useRef<string>(user.username);
  assigneesRef.current = assignees;
  defaultAssigneeRef.current = defaultAssignee;

  const mcpRequests = allMcpRequests.filter((r) => r.status === "pending");
  const pastMcpRequests = allMcpRequests.filter((r) => r.status !== "pending");

  const makeDrafts = useCallback(
    (source: string, tickets: TicketFields[], mcpRequestId?: number): Draft[] =>
      tickets.map((t) => ({
        key: ++nextKey.current,
        source,
        mcpRequestId,
        summary: t.summary,
        message: joinPoints(parsePoints(t.description)),
        type: t.type,
        priority: t.priority,
        assignee: resolveAssignee(t.assignee || defaultAssigneeRef.current, assigneesRef.current),
        category: t.category ?? "",
        tags: t.tags ?? "",
        saving: false,
        leaving: false,
        error: null,
      })),
    [],
  );

  const refresh = useCallback(async () => {
    setRefreshing(true);
    try {
      const [{ tickets, sync: syncState }, mcpStatus, { requests }] = await Promise.all([
        api.saved(),
        api.mcp(),
        api.mcpDraftRequests(),
      ]);
      setMcp(mcpStatus);
      setSync(syncState);
      setAllMcpRequests(requests);

      const completed = requests.filter((r) => r.status === "completed");
      if (seenCompletedMcp.current === null) {
        seenCompletedMcp.current = new Set(completed.map((r) => r.id));
      } else {
        const freshCompleted = completed.filter((r) => !seenCompletedMcp.current!.has(r.id));
        if (freshCompleted.length) {
          freshCompleted.forEach((r) => seenCompletedMcp.current!.add(r.id));
          const approvedReqs = freshCompleted.filter((r) => (r.approved_ids?.length ?? 0) > 0);
          const draftedReqs = freshCompleted.filter((r) => !(r.approved_ids?.length ?? 0));

          if (approvedReqs.length) {
            const doneIds = new Set(approvedReqs.map((r) => r.id));
            setDrafts((ds) => ds.filter((d) => !d.mcpRequestId || !doneIds.has(d.mcpRequestId)));
            const by = approvedReqs[0].handled_by || approvedReqs[0].target_client || "MCP";
            const ids = approvedReqs.flatMap((r) => r.approved_ids ?? []);
            if (by !== "Web UI") {
              setToast({
                id: Date.now(),
                text: `Approved #${ids.join(", #")} via ${normalizeMcpName(by)}`,
                tone: "ok",
                link: true,
              });
            }
          }

          if (draftedReqs.length) {
            const replaceIds = new Set(draftedReqs.map((r) => r.id));
            const incoming: Draft[] = draftedReqs.flatMap((req) => makeDrafts(req.message, req.tickets, req.id));
            if (incoming.length) {
              setDrafts((ds) => [...incoming, ...ds.filter((d) => !d.mcpRequestId || !replaceIds.has(d.mcpRequestId))]);
              const by = draftedReqs[0].handled_by || draftedReqs[0].target_client || "MCP";
              setToast({
                id: Date.now(),
                text: `${normalizeMcpName(by)} updated ${incoming.length} draft${incoming.length === 1 ? "" : "s"}`,
                tone: "ok",
              });
            }
          }
        }
      }

      const before = known.current;
      if (before) {
        const changed = tickets.filter((t) => before.get(t.id) !== signature(t)).map((t) => t.id);
        if (changed.length) setLit((s) => new Set([...s, ...changed]));
      }
      known.current = new Map(tickets.map((t) => [t.id, signature(t)]));
      setSaved(tickets);
      setOnline(true);
      setInitialLoaded(true);
    } catch {
      setOnline(false);
      setInitialLoaded(true);
    } finally {
      setRefreshing(false);
    }
  }, []);

  useEffect(() => {
    api.options().then((opts) => {
      setOptions(opts);
      if (opts.ai_configured === false) {
        setDraftTarget((cur) => (cur === "gemini" ? "local" : cur));
      }
    }, () => setOnline(false));
    api.codebaseMeta().then(
      (meta) => {
        setAssignees(meta.assignees ?? []);
        setCategories(meta.categories ?? []);
        if (meta.codebase_username) {
          setDefaultAssignee(meta.codebase_username.split("/").pop() || user.username);
        }
      },
      () => {},
    );
    refresh();
    const timer = setInterval(() => !document.hidden && refresh(), POLL_MS);
    const onHash = () => setView(viewFromHash());
    window.addEventListener("hashchange", onHash);
    return () => {
      clearInterval(timer);
      window.removeEventListener("hashchange", onHash);
    };
  }, [refresh]);

  useEffect(() => {
    if (options?.ai_configured === false && draftTarget === "gemini") {
      const samplingClient = mcp?.clients.find((c) => Boolean(c.supports_sampling));
      setDraftTarget(samplingClient ? normalizeMcpName(samplingClient.name) : "local");
    }
  }, [options?.ai_configured, mcp?.clients, draftTarget]);

  useEffect(() => {
    if (!toast) return;
    const timer = setTimeout(() => setToast(null), TOAST_MS);
    return () => clearTimeout(timer);
  }, [toast]);

  const notify = (text: string, tone: Toast["tone"] = "ok", link = false) =>
    setToast({ id: Date.now(), text, tone, link });

  async function draft() {
    const text = message.trim();
    if (!text || drafting) return;
    setDrafting(true);
    setDraftError(null);
    setNothingFound(false);
    const useLocal = draftTarget === "local" || (draftTarget === "gemini" && options?.ai_configured === false);
    const useMcp = !useLocal && draftTarget !== "gemini";
    try {
      if (useLocal) {
        const { tickets } = await api.draft(text, "local");
        setOnline(true);
        setNothingFound(tickets.length === 0);
        setDrafts((d) => [...makeDrafts(text, tickets), ...d]);
        return;
      }
      if (useMcp) {
        const target = draftTarget === "gemini" ? "Antigravity" : draftTarget;
        const { request, dispatch } = await api.createMcpDraftRequest(text, target);
        setOnline(true);
        setAllMcpRequests((prev) => [request, ...prev]);
        const fresh = makeDrafts(text, request.tickets, request.id);
        if (fresh.length) {
          setDrafts((d) => [...fresh, ...d]);
        }
        if (dispatch === "direct" && request.status === "completed") {
          seenCompletedMcp.current?.add(request.id);
          setNothingFound(request.tickets.length === 0);
          if (fresh.length) {
            notify(`${target} drafted ${fresh.length} ticket${fresh.length === 1 ? "" : "s"}`);
          }
          return;
        }
        notify(`Draft #${request.id} ready — approve here or from ${target} chat`);
        return;
      }
      const { tickets } = await api.draft(text);
      setOnline(true);
      setNothingFound(tickets.length === 0);
      setDrafts((d) => [...makeDrafts(text, tickets), ...d]);
    } catch (e) {
      const msg = errorText(e);
      if (/GEMINI_API_KEY/i.test(msg)) {
        const fallback = mcp?.clients[0]?.name ? normalizeMcpName(mcp.clients[0].name) : "Antigravity";
        setDraftTarget(fallback);
        setOptions((o) => (o ? { ...o, ai_configured: false } : o));
        try {
          const { request } = await api.createMcpDraftRequest(text, fallback);
          setAllMcpRequests((prev) => [request, ...prev]);
          notify(`No Gemini API key — handed off #${request.id} to ${fallback}`);
          return;
        } catch (err) {
          setDraftError(errorText(err));
          return;
        }
      }
      setDraftError(msg);
    } finally {
      setDrafting(false);
    }
  }

  async function cancelMcpRequest(id: number) {
    try {
      await api.deleteMcpDraftRequest(id);
      setAllMcpRequests((prev) => prev.filter((r) => r.id !== id));
    } catch (e) {
      notify(errorText(e), "error");
    }
  }

  async function deleteMcpRequest(id: number) {
    try {
      await api.deleteMcpDraftRequest(id);
      setAllMcpRequests((prev) => prev.filter((r) => r.id !== id));
    } catch (e) {
      notify(errorText(e), "error");
    }
  }

  async function clearMcpHistory() {
    try {
      await api.clearMcpDraftHistory(false);
      setAllMcpRequests((prev) => prev.filter((r) => r.status === "pending"));
      notify("Cleared past MCP requests");
    } catch (e) {
      notify(errorText(e), "error");
    }
  }

  function loadMcpRequestDrafts(req: McpDraftRequest) {
    if (!req.tickets.length) return;
    setDrafts((d) => [...makeDrafts(req.message, req.tickets), ...d]);
    notify(`Loaded ${req.tickets.length} draft${req.tickets.length === 1 ? "" : "s"} from #${req.id}`);
  }

  const update = (key: number, patch: Partial<Draft>) =>
    setDrafts((ds) => ds.map((d) => (d.key === key ? { ...d, ...patch } : d)));

  const remove = (key: number) => {
    update(key, { leaving: true });
    setTimeout(() => setDrafts((ds) => ds.filter((d) => d.key !== key)), LEAVE_MS);
  };

  async function approve(d: Draft) {
    if (!d.summary.trim() || d.saving) return;
    update(d.key, { saving: true, error: null });
    try {
      const { tickets } = await api.approve([toFields(d)], d.source, d.mcpRequestId);
      setSaved((s) => [...tickets, ...s]);
      setLit((s) => new Set([...s, ...tickets.map((t) => t.id)]));
      if (d.mcpRequestId) {
        seenCompletedMcp.current?.add(d.mcpRequestId);
        setAllMcpRequests((prev) =>
          prev.map((r) =>
            r.id === d.mcpRequestId
              ? { ...r, status: "completed", approved_ids: tickets.map((t) => t.id), handled_by: "Web UI" }
              : r,
          ),
        );
      }
      remove(d.key);
      notify(`Saved #${tickets.map((t) => t.id).join(", #")} to the queue`, "ok", true);
    } catch (e) {
      update(d.key, { saving: false, error: errorText(e) });
    }
  }

  async function syncNow() {
    if (syncingNow) return;
    setSyncingNow(true);
    try {
      const { results } = await api.syncTickets();
      const created = results.filter((r) => r.status === "created").length;
      const failedCount = results.filter((r) => r.status === "failed").length;
      if (created) notify(`Synced ${created} ticket${created === 1 ? "" : "s"} to CodebaseHQ`);
      else if (failedCount) notify(`${failedCount} ticket${failedCount === 1 ? "" : "s"} failed to sync`, "error");
      else notify("Nothing queued to sync");
    } catch (e) {
      notify(errorText(e), "error");
    } finally {
      setSyncingNow(false);
      await refresh();
    }
  }

  async function retry(id: number) {
    try {
      await api.retry([id]);
      notify(`#${id} is queued for the next sync`);
    } catch (e) {
      notify(errorText(e), "error");
    }
    await refresh();
  }

  const seen = (id: number) =>
    setLit((s) => {
      if (!s.has(id)) return s;
      const next = new Set(s);
      next.delete(id);
      return next;
    });

  const ready = drafts.filter((d) => !d.leaving);
  const approvable = ready.filter((d) => d.summary.trim() && !d.saving);
  const failed = saved.filter((t) => t.status === "failed").length;

  const q = draftSearch.trim().toLowerCase();
  const visibleDrafts = q
    ? drafts.filter((d) =>
        [d.summary, d.message, d.type, d.priority, d.assignee, d.category, d.tags, d.source]
          .join(" ")
          .toLowerCase()
          .includes(q),
      )
    : drafts;
  const pagedDrafts = paginate(visibleDrafts, draftPage, draftPageSize);

  const allCollapsed = ready.length > 0 && ready.every((d) => collapsedKeys.has(d.key));

  function toggleCollapse(key: number) {
    setCollapsedKeys((prev) => {
      const next = new Set(prev);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });
  }

  function toggleCollapseAll() {
    if (allCollapsed) {
      setCollapsedKeys(new Set());
    } else {
      setCollapsedKeys(new Set(ready.map((d) => d.key)));
    }
  }

  function clearAllDrafts() {
    setDrafts([]);
    setCollapsedKeys(new Set());
    setDraftSearch("");
    setConfirmClearDrafts(false);
    notify("Cleared all drafts");
  }

  return (
    <div className="shell">
      <aside className="sidebar">
        <a className="brand" href="#new">
          <svg viewBox="0 0 32 32" aria-hidden="true">
            <path d="M4 7a3 3 0 0 1 3-3h18a3 3 0 0 1 3 3v5a4 4 0 0 0 0 8v5a3 3 0 0 1-3 3H7a3 3 0 0 1-3-3v-5a4 4 0 0 0 0-8z" />
            <path className="perf" d="M21 7v18" />
          </svg>
          autoTicketer
        </a>
        <nav aria-label="Main">
          <a href="#new" aria-current={view === "new" ? "page" : undefined}>
            <PenLine size={18} aria-hidden="true" />
            New tickets
            {ready.length > 0 && <span className="pill">{ready.length}</span>}
          </a>
          <a href="#queue" aria-current={view === "queue" ? "page" : undefined}>
            <ListTodo size={18} aria-hidden="true" />
            Queue
            {failed > 0 ? (
              <span className="pill danger" title={`${failed} failed`}>
                {failed}
              </span>
            ) : (
              saved.length > 0 && <span className="pill">{saved.length}</span>
            )}
          </a>
          <a href="#codebase" aria-current={view === "codebase" ? "page" : undefined}>
            <FolderKanban size={18} aria-hidden="true" />
            Codebase
          </a>
          <a href="#settings" aria-current={view === "settings" ? "page" : undefined}>
            <Settings2 size={18} aria-hidden="true" />
            Settings
          </a>
        </nav>
        <div className="side-foot">
          <McpButton status={mcp} />
          <span className={`conn ${online === false ? "down" : online ? "up" : ""}`}>
            <i aria-hidden="true" />
            {online === false ? "API offline" : online ? "API connected" : "Connecting…"}
          </span>
          {options && (
            <span className="model mono" title="AI model">
              {options.model}
            </span>
          )}
          <div className="who">
            <span className="avatar" aria-hidden="true">
              {user.username.slice(0, 1).toUpperCase()}
            </span>
            <span className="who-name">{user.username}</span>
            <button type="button" className="icon-btn" onClick={onLogout} aria-label="Log out" title="Log out">
              <LogOut size={16} aria-hidden="true" />
            </button>
          </div>
        </div>
      </aside>

      <main className="main">
        {online === false && (
          <div className="banner" role="alert">
            <WifiOff size={18} aria-hidden="true" />
            <span>
              Can't reach the API. Start it with <code>cd backend && python -m api</code>
            </span>
          </div>
        )}

        <div key={view} className="tab-view">
        {view === "new" ? (
          <>
            <header className="page-head">
              <div>
                <h1>New tickets</h1>
                <p>Paste a message, fix what the AI got wrong, approve. Nothing is saved until you approve.</p>
              </div>
              {approvable.length > 1 && (
                <button type="button" className="btn accent" onClick={() => approvable.forEach(approve)}>
                  <CheckCircle2 size={16} aria-hidden="true" />
                  Approve all {approvable.length}
                </button>
              )}
            </header>

            <div className="workspace">
              <div className="compose-col">
                <Composer
                  value={message}
                  onChange={setMessage}
                  onSubmit={draft}
                  busy={drafting}
                  error={draftError}
                  aiConfigured={options?.ai_configured !== false}
                  draftTarget={draftTarget}
                  onDraftTargetChange={setDraftTarget}
                  connectedClients={mcp?.clients ?? []}
                />
              </div>

              <section className="drafts" aria-label="Drafts">
                {drafting && draftTarget === "gemini" && options?.ai_configured !== false && <DraftSkeleton />}

                {mcpRequests.map((req) => {
                  const autoDrafting = Boolean(
                    mcp?.clients.some(
                      (c) =>
                        Boolean(c.supports_sampling) &&
                        normalizeMcpName(c.name).toLowerCase() === req.target_client.toLowerCase(),
                    ),
                  );
                  return (
                    <McpRequestCard
                      key={req.id}
                      request={req}
                      autoDrafting={autoDrafting}
                      onCancel={cancelMcpRequest}
                    />
                  );
                })}

                {nothingFound && !drafting && (
                  <p className="notice">
                    <CircleAlert size={16} aria-hidden="true" />
                    Nothing to file in that message: no bug, request or piece of work.
                  </p>
                )}

                {ready.length === 0 &&
                  mcpRequests.length === 0 &&
                  pastMcpRequests.length === 0 &&
                  !drafting &&
                  !nothingFound && (
                  <div className="card empty">
                    <span className="empty-icon">
                      <PenLine size={22} aria-hidden="true" />
                    </span>
                    <p className="empty-title">Drafts show up here</p>
                    <p>
                      Each problem in the message becomes a draft filled from your ticket template. Edit anything,
                      then approve to add it to the queue.
                    </p>
                    <p className="muted small">
                      Template and rules live in <code>backend/ai/intent/</code>
                    </p>
                  </div>
                )}

                {ready.length > 0 && (
                  <div className="drafts-toolbar">
                    <div className="drafts-search">
                      <Search size={15} aria-hidden="true" />
                      <input
                        type="search"
                        placeholder={`Search ${ready.length} draft${ready.length === 1 ? "" : "s"}…`}
                        value={draftSearch}
                        onChange={(e) => setDraftSearch(e.target.value)}
                      />
                    </div>
                    <div className="drafts-toolbar-actions">
                      <button
                        type="button"
                        className="btn secondary drafts-tool-btn"
                        onClick={toggleCollapseAll}
                      >
                        {allCollapsed ? (
                          <ChevronsUpDown size={15} aria-hidden="true" />
                        ) : (
                          <ChevronsDownUp size={15} aria-hidden="true" />
                        )}
                        {allCollapsed ? "Expand all" : "Collapse all"}
                      </button>
                      {confirmClearDrafts ? (
                        <>
                          <button
                            type="button"
                            className="btn primary drafts-tool-btn"
                            style={{ background: "var(--danger)" }}
                            onClick={clearAllDrafts}
                          >
                            Confirm delete all
                          </button>
                          <button
                            type="button"
                            className="btn ghost drafts-tool-btn"
                            onClick={() => setConfirmClearDrafts(false)}
                          >
                            Cancel
                          </button>
                        </>
                      ) : (
                        <button
                          type="button"
                          className="btn ghost drafts-tool-btn danger-ghost"
                          onClick={() => setConfirmClearDrafts(true)}
                        >
                          <Trash2 size={15} aria-hidden="true" />
                          Clear all
                        </button>
                      )}
                    </div>
                  </div>
                )}

                {q && visibleDrafts.length === 0 && ready.length > 0 && (
                  <p className="notice">
                    <Search size={15} aria-hidden="true" />
                    No drafts match &ldquo;{draftSearch}&rdquo;.
                  </p>
                )}

                {pagedDrafts.slice.map((d) => (
                  <DraftCard
                    key={d.key}
                    draft={d}
                    options={options}
                    assignees={assignees}
                    categories={categories}
                    defaultAssignee={defaultAssignee}
                    collapsed={collapsedKeys.has(d.key)}
                    onToggleCollapse={() => toggleCollapse(d.key)}
                    onChange={(patch) => update(d.key, patch)}
                    onApprove={() => approve(d)}
                    onDiscard={() => remove(d.key)}
                  />
                ))}

                {visibleDrafts.length > draftPageSize && (
                  <div className="card pager-card">
                    <Pagination
                      total={visibleDrafts.length}
                      page={pagedDrafts.safePage}
                      pageSize={draftPageSize}
                      pageSizes={[2, 3, 5, 10]}
                      onPageChange={setDraftPage}
                      onPageSizeChange={setDraftPageSize}
                    />
                  </div>
                )}

                <McpHistory
                  requests={pastMcpRequests}
                  onLoad={loadMcpRequestDrafts}
                  onDelete={deleteMcpRequest}
                  onClear={clearMcpHistory}
                />
              </section>
            </div>
          </>
        ) : view === "codebase" ? (
          <>
            <header className="page-head">
              <div>
                <h1>Codebase</h1>
                <p>Your projects, the people on them and their tickets, live from CodebaseHQ.</p>
              </div>
            </header>
            <Codebase onOpenSettings={() => (location.hash = "#settings")} />
          </>
        ) : view === "settings" ? (
          <>
            <header className="page-head">
              <div>
                <h1>Settings</h1>
                <p>Connect your own CodebaseHQ account.</p>
              </div>
            </header>
            <Settings user={user} onSaved={() => {}} />
          </>
        ) : (
          <>
            <header className="page-head">
              <div>
                <h1>Queue</h1>
                <SyncLine sync={sync} />
              </div>
              <div style={{ display: "flex", gap: "8px", flexWrap: "wrap" }}>
                {saved.some((t) => t.status === "approved") && (
                  <button type="button" className="btn accent" disabled={syncingNow} onClick={syncNow}>
                    <RefreshCw size={16} aria-hidden="true" className={syncingNow ? "spin" : undefined} />
                    {syncingNow ? "Syncing…" : "Sync to Codebase"}
                  </button>
                )}
                <button type="button" className="btn secondary" onClick={refresh}>
                  <RefreshCw size={16} aria-hidden="true" className={refreshing ? "spin" : undefined} />
                  Refresh
                </button>
              </div>
            </header>
            <Queue tickets={saved} loading={!initialLoaded} lit={lit} onSeen={seen} onRetry={retry} />
          </>
        )}
        </div>
      </main>

      <div className="toast-region" aria-live="polite">
        {toast && (
          <div key={toast.id} className={`toast ${toast.tone}`}>
            {toast.tone === "ok" ? (
              <CheckCircle2 size={18} aria-hidden="true" />
            ) : (
              <CircleAlert size={18} aria-hidden="true" />
            )}
            <span>{toast.text}</span>
            {toast.link && view !== "queue" && <a href="#queue">View queue</a>}
          </div>
        )}
      </div>
    </div>
  );
}
