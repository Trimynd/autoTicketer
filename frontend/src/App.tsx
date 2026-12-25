import { useCallback, useEffect, useRef, useState } from "react";
import { CheckCircle2, CircleAlert, ListTodo, LogOut, PenLine, RefreshCw, WifiOff } from "lucide-react";
import {
  api,
  LOGGED_OUT,
  type McpStatus,
  type Options,
  type SavedTicket,
  type SyncState,
  type TicketFields,
  type User,
} from "./api";
import { joinPoints, parsePoints } from "./template";
import { Composer, DraftCard, DraftSkeleton } from "./Drafts";
import Queue from "./Queue";
import Login from "./Login";
import McpButton from "./Mcp";
import { ago } from "./labels";

export type Draft = {
  key: number;
  source: string;
  summary: string;
  message: string; // "- point" lines, saved as the ticket description
  type: string;
  priority: string;
  assignee: string;
  saving: boolean;
  leaving: boolean;
  error: string | null;
};

type View = "new" | "queue";
type Toast = { id: number; text: string; tone: "ok" | "error"; link?: boolean };

const POLL_MS = 4000;
const LEAVE_MS = 200;
const TOAST_MS = 5000;

const signature = (t: SavedTicket) => `${t.status}|${t.codebase_ticket_id}|${t.error}`;
const errorText = (e: unknown) => (e instanceof Error ? e.message : String(e));
const viewFromHash = (): View => (location.hash === "#queue" ? "queue" : "new");

function toFields(d: Draft): TicketFields {
  return {
    summary: d.summary.trim(),
    description: d.message.trim(),
    type: d.type,
    priority: d.priority,
    assignee: d.assignee.trim(),
  };
}

export default function App() {
  const [user, setUser] = useState<User | null | undefined>(undefined); // undefined while checking

  useEffect(() => {
    api.me().then((r) => setUser(r.user), () => setUser(null));
    const out = () => setUser(null);
    window.addEventListener(LOGGED_OUT, out);
    return () => window.removeEventListener(LOGGED_OUT, out);
  }, []);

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
  const [saved, setSaved] = useState<SavedTicket[]>([]);
  const [lit, setLit] = useState<Set<number>>(new Set());
  const [refreshing, setRefreshing] = useState(false);
  const [toast, setToast] = useState<Toast | null>(null);
  const [mcp, setMcp] = useState<McpStatus | null>(null);
  const [sync, setSync] = useState<SyncState | null>(null);
  const nextKey = useRef(0);
  const known = useRef<Map<number, string> | null>(null);

  const refresh = useCallback(async () => {
    setRefreshing(true);
    try {
      const [{ tickets, sync: syncState }, mcpStatus] = await Promise.all([api.saved(), api.mcp()]);
      setMcp(mcpStatus);
      setSync(syncState);
      const before = known.current;
      if (before) {
        const changed = tickets.filter((t) => before.get(t.id) !== signature(t)).map((t) => t.id);
        if (changed.length) setLit((s) => new Set([...s, ...changed]));
      }
      known.current = new Map(tickets.map((t) => [t.id, signature(t)]));
      setSaved(tickets);
      setOnline(true);
    } catch {
      setOnline(false);
    } finally {
      setRefreshing(false);
    }
  }, []);

  useEffect(() => {
    api.options().then(setOptions, () => setOnline(false));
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
    try {
      const { tickets } = await api.draft(text);
      setOnline(true);
      setNothingFound(tickets.length === 0);
      const fresh = tickets.map(
        (t): Draft => ({
          key: ++nextKey.current,
          source: text,
          summary: t.summary,
          message: joinPoints(parsePoints(t.description)),
          type: t.type,
          priority: t.priority,
          assignee: t.assignee,
          saving: false,
          leaving: false,
          error: null,
        }),
      );
      setDrafts((d) => [...fresh, ...d]);
    } catch (e) {
      setDraftError(errorText(e));
    } finally {
      setDrafting(false);
    }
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
      const { tickets } = await api.approve([toFields(d)], d.source);
      setSaved((s) => [...tickets, ...s]);
      setLit((s) => new Set([...s, ...tickets.map((t) => t.id)]));
      remove(d.key);
      notify(`Saved #${tickets.map((t) => t.id).join(", #")} to the queue`, "ok", true);
    } catch (e) {
      update(d.key, { saving: false, error: errorText(e) });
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
                <Composer value={message} onChange={setMessage} onSubmit={draft} busy={drafting} error={draftError} />
              </div>

              <section className="drafts" aria-label="Drafts">
                {drafting && <DraftSkeleton />}

                {nothingFound && !drafting && (
                  <p className="notice">
                    <CircleAlert size={16} aria-hidden="true" />
                    Nothing to file in that message: no bug, request or piece of work.
                  </p>
                )}

                {ready.length === 0 && !drafting && !nothingFound && (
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

                {drafts.map((d) => (
                  <DraftCard
                    key={d.key}
                    draft={d}
                    options={options}
                    onChange={(patch) => update(d.key, patch)}
                    onApprove={() => approve(d)}
                    onDiscard={() => remove(d.key)}
                  />
                ))}
              </section>
            </div>
          </>
        ) : (
          <>
            <header className="page-head">
              <div>
                <h1>Queue</h1>
                <SyncLine sync={sync} />
              </div>
              <button type="button" className="btn secondary" onClick={refresh}>
                <RefreshCw size={16} aria-hidden="true" className={refreshing ? "spin" : undefined} />
                Refresh
              </button>
            </header>
            <Queue tickets={saved} lit={lit} onSeen={seen} onRetry={retry} />
          </>
        )}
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
