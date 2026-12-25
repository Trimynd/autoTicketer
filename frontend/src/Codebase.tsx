import { useEffect, useState } from "react";
import { CheckCircle2, Clock, FolderGit2, Plus, RefreshCw, Search, Send, Timer, X } from "lucide-react";
import { api, type CodebaseMeta, type CodebaseTicket, type TrackerConnection, type WorkingHours } from "./api";
import Pagination, { paginate } from "./Pagination";
import Select from "./Select";

type Status = "open" | "closed" | "all";
type Member = CodebaseMeta["assignees"][number];

const PROVIDER_LABELS: Record<string, string> = {
  codebase: "CodebaseHQ",
  gitlab: "GitLab",
  github: "GitHub",
};

const errorText = (e: unknown) => (e instanceof Error ? e.message : String(e));
const fullName = (u: Member) => `${u.first_name} ${u.last_name}`.trim() || u.username;

export default function Codebase({ onOpenSettings }: { onOpenSettings: () => void }) {
  const [connections, setConnections] = useState<TrackerConnection[]>([]);
  const [activeConnId, setActiveConnId] = useState<number | null>(null);
  const [switchingConn, setSwitchingConn] = useState(false);
  const [project, setProject] = useState("");
  const [scope, setScope] = useState("mine");
  const [status, setStatus] = useState<Status>("all");
  const [period, setPeriod] = useState("month");
  const [query, setQuery] = useState("");
  const [ticketPage, setTicketPage] = useState(1);
  const [ticketPageSize, setTicketPageSize] = useState(8);
  const [sessionPage, setSessionPage] = useState(1);
  const [reload, setReload] = useState(0);

  const [meta, setMeta] = useState<CodebaseMeta | null>(null);
  const [tickets, setTickets] = useState<CodebaseTicket[]>([]);
  const [more, setMore] = useState(false);
  const [hours, setHours] = useState<WorkingHours | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selected, setSelected] = useState<CodebaseTicket | null>(null);

  const [showCreate, setShowCreate] = useState(false);
  const [showLogTime, setShowLogTime] = useState(false);

  // Create Ticket state
  const [newSummary, setNewSummary] = useState("");
  const [newType, setNewType] = useState("task");
  const [newPriorityId, setNewPriorityId] = useState("");
  const [newStatusId, setNewStatusId] = useState("");
  const [newCategoryId, setNewCategoryId] = useState("");
  const [newAssigneeId, setNewAssigneeId] = useState("");
  const [newTags, setNewTags] = useState("");
  const [newDesc, setNewDesc] = useState("");
  const [createBusy, setCreateBusy] = useState(false);
  const [actionBanner, setActionBanner] = useState<string | null>(null);

  // Log Project Time state
  const [timeSummary, setTimeSummary] = useState("");
  const [timeMins, setTimeMins] = useState("60");
  const [timeDate, setTimeDate] = useState("");
  const [timeBusy, setTimeBusy] = useState(false);

  useEffect(() => {
    let live = true;
    api.connections().then((r) => {
      if (!live) return;
      setConnections(r.connections);
      const def = r.connections.find((c) => c.provider === "codebase" && c.is_default) ?? r.connections[0];
      if (def) setActiveConnId(def.id);
    }, () => {});
    return () => void (live = false);
  }, []);

  async function switchConnection(c: TrackerConnection) {
    setActiveConnId(c.id);
    if (c.provider !== "codebase") return;
    setSwitchingConn(true);
    try {
      const res = await api.setDefaultConnection(c.id);
      setConnections(res.connections);
      setProject("");
      setMeta(null);
      setReload((n) => n + 1);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setSwitchingConn(false);
    }
  }

  useEffect(() => {
    let live = true;
    api.codebaseMeta(project || undefined, reload > 0).then(
      (m) => {
        if (!live) return;
        setMeta(m);
        const me = m.codebase_username.toLowerCase();
        const myUser = m.assignees.find((u) => u.username.toLowerCase() === me);
        if (myUser && !newAssigneeId) setNewAssigneeId(myUser.id);
      },
      (e) => live && (setError(errorText(e)), setLoading(false)),
    );
    return () => void (live = false);
  }, [project, reload]);

  const active = meta?.project;

  useEffect(() => {
    if (!active) return;
    let live = true;
    setLoading(true);
    setError(null);
    api.codebaseTickets(active, scope, status, reload > 0).then(
      (r) => live && (setTickets(r.tickets), setMore(r.more), setLoading(false)),
      (e) => live && (setTickets([]), setError(errorText(e)), setLoading(false)),
    );
    return () => void (live = false);
  }, [active, scope, status, reload]);

  useEffect(() => {
    if (!active) return;
    let live = true;
    const hoursScope = scope === "all" ? "all" : scope.startsWith("assignee:") ? scope : "mine";
    api.codebaseHours(active, period, hoursScope, reload > 0).then((h) => live && setHours(h), () => {});
    return () => void (live = false);
  }, [active, period, scope, reload]);

  async function handleCreateTicket(e: React.FormEvent) {
    e.preventDefault();
    if (!meta || !newSummary.trim()) return;
    setCreateBusy(true);
    setActionBanner(null);
    try {
      const created = await api.codebaseCreateTicket({
        project: meta.project,
        summary: newSummary.trim(),
        ticket_type: newType,
        priority_id: newPriorityId || undefined,
        status_id: newStatusId || undefined,
        category_id: newCategoryId || undefined,
        assignee_id: newAssigneeId || undefined,
        description: newDesc.trim(),
        tags: newTags.trim() || undefined,
      });
      setActionBanner(`Created ticket #${created.id}: ${created.summary}`);
      setNewSummary("");
      setNewTags("");
      setNewDesc("");
      setShowCreate(false);
      setReload((n) => n + 1);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setCreateBusy(false);
    }
  }

  async function handleLogTime(e: React.FormEvent) {
    e.preventDefault();
    if (!meta || !timeSummary.trim()) return;
    setTimeBusy(true);
    setActionBanner(null);
    try {
      const res = await api.codebaseLogTime({
        project: meta.project,
        summary: timeSummary.trim(),
        minutes: parseInt(timeMins, 10),
        session_date: timeDate || undefined,
      });
      setActionBanner(`Logged ${res.minutes}m on ${meta.project}: ${res.summary}`);
      setTimeSummary("");
      setShowLogTime(false);
      setReload((n) => n + 1);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setTimeBusy(false);
    }
  }

  if (!meta) {
    return (
      <div className="stack">
        {error ? (
          <div className="card panel">
            <h2>Connect CodebaseHQ</h2>
            <p className="help">{error}</p>
            <div>
              <button type="button" className="btn primary" onClick={onOpenSettings}>
                Open Settings
              </button>
            </div>
          </div>
        ) : (
          <div className="card">
            <div className="cb-loading-head">
              <span className="cb-dots" aria-hidden="true">
                <span />
                <span />
                <span />
              </span>
              <span>Syncing your CodebaseHQ workspace…</span>
            </div>
            <div className="cb-skel-list">
              {[0, 1, 2, 3, 4].map((i) => (
                <div key={i} className="cb-skel-row">
                  <div className="cb-skel-bar" />
                  <div className="cb-skel-bar" />
                  <div className="cb-skel-bar" />
                  <div className="cb-skel-bar" />
                  <div className="cb-skel-bar" />
                </div>
              ))}
            </div>
          </div>
        )}
      </div>
    );
  }

  const me = meta.codebase_username.toLowerCase();
  const team = meta.assignees
    .filter((u) => u.username.toLowerCase() !== me)
    .sort((a, b) => fullName(a).localeCompare(fullName(b)));

  const nameOf = (username: string) => {
    const u = meta.assignees.find((a) => a.username === username);
    return u ? fullName(u) : username;
  };

  const q = query.trim().toLowerCase().replace(/^#/, "");
  const visibleTickets = q
    ? tickets.filter((t) => `${t.id} ${t.summary} ${t.assignee} ${t.status}`.toLowerCase().includes(q))
    : tickets;
  const pagedTickets = paginate(visibleTickets, ticketPage, ticketPageSize);
  const pagedSessions = paginate(hours?.sessions ?? [], sessionPage, 5);

  const personScope = scope.startsWith("assignee:") ? scope : "";

  const activeConn = connections.find((c) => c.id === activeConnId) ?? null;

  return (
    <div className="stack">
      {/* Tracker Switcher: CodebaseHQ / GitLab / GitHub */}
      <div className="tracker-bar card">
        <div className="tracker-bar-left">
          <span className="label">
            <FolderGit2 size={14} aria-hidden="true" />
            Active tracker
          </span>
          <div className="mcp-target-pills" role="group" aria-label="Switch tracker">
            {connections.map((c) => (
              <button
                key={c.id}
                type="button"
                disabled={switchingConn}
                className={`mcp-target-pill${c.id === activeConnId ? " active" : ""}`}
                onClick={() => switchConnection(c)}
              >
                {Boolean(c.is_default) && <i className="live-mini" aria-hidden="true" />}
                {c.name}
                <span className="tracker-prov">{PROVIDER_LABELS[c.provider] ?? c.provider}</span>
              </button>
            ))}
          </div>
        </div>
        <button type="button" className="btn ghost drafts-tool-btn" onClick={onOpenSettings}>
          + Codebase / GitLab / GitHub
        </button>
      </div>

      {activeConn && activeConn.provider !== "codebase" && (
        <div className="card panel">
          <h2>
            {activeConn.name} ({PROVIDER_LABELS[activeConn.provider]})
          </h2>
          <p className="help">
            Connected to <code>{activeConn.account}</code>
            {activeConn.project ? (
              <>
                {" "}
                · repo <code>{activeConn.project}</code>
              </>
            ) : null}
            . Full {PROVIDER_LABELS[activeConn.provider]} issue browsing is ready to wire; switch back to any
            CodebaseHQ tracker above to browse live tickets and time logs.
          </p>
        </div>
      )}

      {/* Personal / Team Stats Bar */}
      <div className="stats">
        <div className="stat">
          <span className="stat-label">{scope === "all" ? "Team Tickets" : "My Tickets"}</span>
          <span className="stat-num">{loading ? "…" : visibleTickets.length}</span>
        </div>
        <div className="stat">
          <span className="stat-label">
            <Clock size={12} aria-hidden="true" /> {scope === "all" ? `Team Hours (${period})` : `My Hours (${period})`}
          </span>
          <span className="stat-num">{hours ? `${hours.total_hours}h` : "…"}</span>
        </div>
        <div className="stat">
          <span className="stat-label">{scope === "all" ? "Team Sessions" : "My Sessions"}</span>
          <span className="stat-num">{hours ? hours.session_count : "…"}</span>
        </div>
      </div>

      {/* Action & Filter Bar */}
      <div className="card panel" style={{ display: "grid", gap: "12px" }}>
        <div className="toolbar" style={{ flexWrap: "wrap", gap: "10px" }}>
          <div className="field grow" style={{ minWidth: "160px" }}>
            <span className="label">Project ({meta.projects.length})</span>
            <Select
              value={meta.project}
              options={meta.projects.map((p) => ({ value: p.permalink, label: p.name, hint: p.permalink }))}
              onChange={(val) => {
                setSelected(null);
                setScope("mine");
                setProject(val);
              }}
            />
          </div>

          <div className="field" style={{ minWidth: "120px" }}>
            <span className="label">Status</span>
            <Select
              value={status}
              options={[
                { value: "all", label: "All" },
                { value: "open", label: "Open" },
                { value: "closed", label: "Closed" },
              ]}
              onChange={(v) => setStatus(v as Status)}
            />
          </div>

          <div className="field" style={{ minWidth: "130px" }}>
            <span className="label">My Hours</span>
            <Select
              value={period}
              options={[
                { value: "day", label: "Today" },
                { value: "week", label: "This week" },
                { value: "month", label: "This month" },
                { value: "all", label: "All time" },
              ]}
              onChange={setPeriod}
            />
          </div>

          <div style={{ display: "flex", gap: "8px", alignSelf: "flex-end" }}>
            <button
              type="button"
              className="btn primary"
              onClick={() => {
                setShowCreate((s) => !s);
                setShowLogTime(false);
              }}
            >
              <Plus size={15} /> New Ticket
            </button>
            <button
              type="button"
              className="btn secondary"
              onClick={() => {
                setShowLogTime((s) => !s);
                setShowCreate(false);
              }}
            >
              <Timer size={15} /> Log Time
            </button>
            <button type="button" className="btn secondary" onClick={() => setReload((n) => n + 1)}>
              <RefreshCw size={15} aria-hidden="true" className={loading ? "spin" : undefined} />
            </button>
          </div>
        </div>

        <div className="toolbar" style={{ flexWrap: "wrap", gap: "10px", justifyContent: "space-between" }}>
          <div style={{ display: "flex", flexWrap: "wrap", gap: "8px", alignItems: "center" }}>
            <div className="segmented" role="group" aria-label="Whose tickets">
              <button type="button" aria-pressed={scope === "mine"} onClick={() => setScope("mine")}>
                My tickets
              </button>
              <button type="button" aria-pressed={scope === "assigned_to_me"} onClick={() => setScope("assigned_to_me")}>
                Assigned to me
              </button>
              <button type="button" aria-pressed={scope === "reported_by_me"} onClick={() => setScope("reported_by_me")}>
                Reported by me
              </button>
              <button type="button" aria-pressed={scope === "all"} onClick={() => setScope("all")}>
                Everyone
              </button>
            </div>
            <div style={{ width: "190px" }}>
              <Select
                value={personScope}
                placeholder="Filter teammate…"
                searchable
                options={[
                  { value: "", label: "All (use tab)" },
                  ...team.map((u) => ({ value: `assignee:${u.username}`, label: fullName(u), hint: u.username })),
                ]}
                onChange={(v) => setScope(v || "mine")}
              />
            </div>
          </div>

          <div className="search" style={{ flex: "1 1 200px", maxWidth: "280px", margin: 0 }}>
            <Search size={15} aria-hidden="true" />
            <input
              type="search"
              aria-label="Filter tickets"
              placeholder="Filter #id or summary…"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
          </div>
        </div>
      </div>

      {actionBanner && (
        <p className="notice" style={{ margin: 0 }}>
          <CheckCircle2 size={16} /> {actionBanner}
        </p>
      )}

      {/* Create Ticket Form (All CodebaseHQ Options, Defaults to Me) */}
      {showCreate && (
        <form className="card panel" style={{ display: "grid", gap: "12px" }} onSubmit={handleCreateTicket}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <h3 style={{ margin: 0 }}>Create Ticket in {meta.project}</h3>
            <button type="button" className="icon-btn" onClick={() => setShowCreate(false)}>
              <X size={16} />
            </button>
          </div>
          <label className="field">
            <span className="label">Summary *</span>
            <input required placeholder="e.g. [server-usage] Fix start.bat script" value={newSummary} onChange={(e) => setNewSummary(e.target.value)} />
          </label>
          <div className="toolbar" style={{ gap: "10px", flexWrap: "wrap" }}>
            <div className="field grow" style={{ minWidth: "140px" }}>
              <span className="label">Ticket Type</span>
              <Select
                value={newType}
                options={[
                  { value: "bug", label: "Bug" },
                  { value: "enhancement", label: "Enhancement" },
                  { value: "feature", label: "Feature" },
                  { value: "task", label: "Task" },
                  { value: "change_request", label: "Change Request" },
                ]}
                onChange={setNewType}
              />
            </div>
            <div className="field grow" style={{ minWidth: "140px" }}>
              <span className="label">Priority</span>
              <Select
                value={newPriorityId}
                options={[
                  { value: "", label: "Normal (default)" },
                  ...meta.priorities.map((p) => ({ value: p.id, label: p.name })),
                ]}
                onChange={setNewPriorityId}
              />
            </div>
            <div className="field grow" style={{ minWidth: "140px" }}>
              <span className="label">Status</span>
              <Select
                value={newStatusId}
                searchable
                options={[
                  { value: "", label: "New (default)" },
                  ...meta.statuses.map((s) => ({ value: s.id, label: s.name })),
                ]}
                onChange={setNewStatusId}
              />
            </div>
            <div className="field grow" style={{ minWidth: "160px" }}>
              <span className="label">Category</span>
              <Select
                value={newCategoryId}
                searchable
                options={[
                  { value: "", label: "Default" },
                  ...(meta.categories || []).map((c) => ({ value: c.id, label: c.name })),
                ]}
                onChange={setNewCategoryId}
              />
            </div>
            <div className="field grow" style={{ minWidth: "180px" }}>
              <span className="label">Assignee (defaults to you)</span>
              <Select
                value={newAssigneeId}
                searchable
                options={meta.assignees.map((u) => ({
                  value: u.id,
                  label: `${fullName(u)}${u.username.toLowerCase() === me ? " (Me)" : ""}`,
                  hint: u.username,
                }))}
                onChange={setNewAssigneeId}
              />
            </div>
          </div>
          <label className="field">
            <span className="label">Tags (optional)</span>
            <input placeholder="e.g. server-usage, security" value={newTags} onChange={(e) => setNewTags(e.target.value)} />
          </label>
          <label className="field">
            <span className="label">Description</span>
            <textarea rows={2} placeholder="Details…" value={newDesc} onChange={(e) => setNewDesc(e.target.value)} />
          </label>
          <div>
            <button type="submit" className="btn primary" disabled={createBusy}>
              <Plus size={15} /> {createBusy ? "Creating…" : "Create Ticket"}
            </button>
          </div>
        </form>
      )}

      {/* Log Project Time Form */}
      {showLogTime && (
        <form className="card panel" style={{ display: "grid", gap: "12px" }} onSubmit={handleLogTime}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <h3 style={{ margin: 0 }}>Log Working Time on {meta.project}</h3>
            <button type="button" className="icon-btn" onClick={() => setShowLogTime(false)}>
              <X size={16} />
            </button>
          </div>
          <div className="toolbar" style={{ gap: "10px", flexWrap: "wrap" }}>
            <label className="field grow" style={{ minWidth: "240px" }}>
              <span className="label">Work Summary *</span>
              <input required placeholder="e.g. Fixed server-usage bug" value={timeSummary} onChange={(e) => setTimeSummary(e.target.value)} />
            </label>
            <label className="field" style={{ width: "120px" }}>
              <span className="label">Minutes *</span>
              <input type="number" min={1} required value={timeMins} onChange={(e) => setTimeMins(e.target.value)} />
            </label>
            <label className="field" style={{ width: "160px" }}>
              <span className="label">Date (optional)</span>
              <input type="date" value={timeDate} onChange={(e) => setTimeDate(e.target.value)} />
            </label>
          </div>
          <div>
            <button type="submit" className="btn primary" disabled={timeBusy}>
              <Clock size={15} /> {timeBusy ? "Logging…" : "Log Time"}
            </button>
          </div>
        </form>
      )}

      {error && (
        <p className="alert" role="alert">
          {error}
        </p>
      )}

      {/* Ticket Table + Detail Drawer */}
      <div className={`queue${selected ? " with-detail" : ""}`}>
        <div className="queue-main">
          <div className="card table-card">
            {visibleTickets.length && !loading ? (
              <table className="tickets">
                <thead>
                  <tr>
                    <th className="c-id">ID</th>
                    <th>Summary</th>
                    <th className="c-pri">Priority</th>
                    <th className="c-who">Assignee</th>
                    <th>Status</th>
                  </tr>
                </thead>
                <tbody>
                  {pagedTickets.slice.map((t) => (
                    <tr
                      key={t.id}
                      className={selected?.id === t.id ? "open" : undefined}
                      onClick={() => setSelected(t)}
                    >
                      <td className="c-id mono">#{t.id}</td>
                      <td>
                        <button type="button" className="row-link">
                          {t.summary}
                        </button>
                      </td>
                      <td className="c-pri">{t.priority}</td>
                      <td className="c-who">{t.assignee ? nameOf(t.assignee) : "Unassigned"}</td>
                      <td>{t.status}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            ) : loading ? (
              <div>
                <div className="cb-loading-head">
                  <span className="cb-dots" aria-hidden="true">
                    <span />
                    <span />
                    <span />
                  </span>
                  <span>Fetching tickets…</span>
                </div>
                <div className="cb-skel-list">
                  {[0, 1, 2, 3, 4].map((i) => (
                    <div key={i} className="cb-skel-row">
                      <div className="cb-skel-bar" />
                      <div className="cb-skel-bar" />
                      <div className="cb-skel-bar" />
                      <div className="cb-skel-bar" />
                      <div className="cb-skel-bar" />
                    </div>
                  ))}
                </div>
              </div>
            ) : (
              <p className="help panel">No matching tickets.</p>
            )}
            {!loading && visibleTickets.length > 0 && (
              <Pagination
                total={visibleTickets.length}
                page={pagedTickets.safePage}
                pageSize={ticketPageSize}
                pageSizes={[5, 8, 15, 25]}
                onPageChange={setTicketPage}
                onPageSizeChange={setTicketPageSize}
              />
            )}
          </div>
          {more && !loading && <p className="help">Showing first 40 matches. Narrow the filters to see more.</p>}
        </div>

        {selected && (
          <Detail
            key={selected.id}
            ticket={selected}
            meta={meta}
            assignee={selected.assignee ? nameOf(selected.assignee) : "unassigned"}
            onClose={() => setSelected(null)}
            onSaved={() => setReload((n) => n + 1)}
          />
        )}
      </div>

      {/* My Recent Time Entries */}
      {hours && hours.sessions && hours.sessions.length > 0 && (
        <div className="card panel" style={{ display: "grid", gap: "10px" }}>
          <h3 style={{ margin: 0 }}>My Recent Time Logs ({period})</h3>
          <table className="tickets">
            <thead>
              <tr>
                <th>Date</th>
                <th>Summary</th>
                <th>Duration</th>
              </tr>
            </thead>
            <tbody>
              {pagedSessions.slice.map((s) => (
                <tr key={s.id}>
                  <td className="mono">{s.session_date}</td>
                  <td>{s.summary}</td>
                  <td><strong>{s.minutes}m</strong> ({(s.minutes / 60).toFixed(1)}h)</td>
                </tr>
              ))}
            </tbody>
          </table>
          <Pagination
            total={hours.sessions.length}
            page={pagedSessions.safePage}
            pageSize={5}
            pageSizes={[5, 10]}
            onPageChange={setSessionPage}
          />
        </div>
      )}
    </div>
  );
}

function Detail({
  ticket,
  meta,
  assignee,
  onClose,
  onSaved,
}: {
  ticket: CodebaseTicket;
  meta: CodebaseMeta;
  assignee: string;
  onClose: () => void;
  onSaved: () => void;
}) {
  const [note, setNote] = useState("");
  const [statusId, setStatusId] = useState("");
  const [priorityId, setPriorityId] = useState("");
  const [categoryId, setCategoryId] = useState("");
  const [ticketType, setTicketType] = useState("");
  const [assigneeId, setAssigneeId] = useState("");
  const [subject, setSubject] = useState(ticket.summary);
  const [tags, setTags] = useState("");
  const [minutes, setMinutes] = useState("");
  const [isPrivate, setIsPrivate] = useState(false);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const subjectChanged = subject.trim() && subject.trim() !== ticket.summary;
  const changed = Boolean(
    note.trim() || statusId || priorityId || categoryId || ticketType || assigneeId || subjectChanged || tags.trim() || Number(minutes) > 0,
  );

  const closedStatus =
    meta.statuses.find((s) => s.name.toLowerCase() === "completed") ||
    meta.statuses.find((s) => s.name.toLowerCase() === "resolved") ||
    meta.statuses.find((s) => s.treat_as_closed);

  async function doUpdate(overrideStatusId?: string) {
    setSaving(true);
    setMessage(null);
    try {
      await api.codebaseUpdateTicket({
        project: meta.project,
        ticket_id: ticket.id,
        content: note.trim() || (overrideStatusId ? "Closed via autoTicketer" : ""),
        status_id: overrideStatusId || statusId || undefined,
        priority_id: priorityId || undefined,
        category_id: categoryId || undefined,
        ticket_type: ticketType || undefined,
        assignee_id: assigneeId || undefined,
        summary: subjectChanged ? subject.trim() : undefined,
        tags: tags.trim() || undefined,
        minutes: Number(minutes) > 0 ? Number(minutes) : undefined,
        private: isPrivate,
      });
      setNote("");
      setMinutes("");
      setStatusId("");
      setPriorityId("");
      setCategoryId("");
      setTicketType("");
      setAssigneeId("");
      setTags("");
      setIsPrivate(false);
      setMessage(overrideStatusId ? `Closed #${ticket.id}` : `Updated #${ticket.id}`);
      onSaved();
    } catch (err) {
      setMessage(errorText(err));
    } finally {
      setSaving(false);
    }
  }

  return (
    <aside className="card detail">
      <div className="detail-head">
        <span className="mono">#{ticket.id}</span>
        <span>{ticket.status}</span>
        <button type="button" className="icon-btn" onClick={onClose} aria-label="Close">
          <X size={16} aria-hidden="true" />
        </button>
      </div>
      <h2>{ticket.summary}</h2>
      <form
        className="stack"
        onSubmit={(e) => {
          e.preventDefault();
          doUpdate();
        }}
      >
        <label className="field">
          <span className="label">Subject</span>
          <input value={subject} onChange={(e) => setSubject(e.target.value)} />
        </label>
        <div className="toolbar" style={{ gap: "8px", flexWrap: "wrap" }}>
          <div className="field grow">
            <span className="label">Status</span>
            <Select
              value={statusId}
              searchable
              options={[
                { value: "", label: `Keep: ${ticket.status}` },
                ...meta.statuses.map((s) => ({
                  value: s.id,
                  label: `${s.name}${s.treat_as_closed ? " (closes)" : ""}`,
                })),
              ]}
              onChange={setStatusId}
            />
          </div>
          <div className="field grow">
            <span className="label">Priority</span>
            <Select
              value={priorityId}
              options={[
                { value: "", label: `Keep: ${ticket.priority}` },
                ...meta.priorities.map((p) => ({ value: p.id, label: p.name })),
              ]}
              onChange={setPriorityId}
            />
          </div>
        </div>
        <div className="toolbar" style={{ gap: "8px", flexWrap: "wrap" }}>
          <div className="field grow">
            <span className="label">Category</span>
            <Select
              value={categoryId}
              searchable
              options={[
                { value: "", label: `Keep: ${ticket.category || "current"}` },
                ...(meta.categories || []).map((c) => ({ value: c.id, label: c.name })),
              ]}
              onChange={setCategoryId}
            />
          </div>
          <div className="field grow">
            <span className="label">Ticket Type</span>
            <Select
              value={ticketType}
              options={[
                { value: "", label: `Keep: ${ticket.ticket_type || "current"}` },
                { value: "bug", label: "Bug" },
                { value: "enhancement", label: "Enhancement" },
                { value: "feature", label: "Feature" },
                { value: "task", label: "Task" },
                { value: "change_request", label: "Change Request" },
              ]}
              onChange={setTicketType}
            />
          </div>
        </div>
        <div className="field">
          <span className="label">Assigned User</span>
          <Select
            value={assigneeId}
            searchable
            options={[
              { value: "", label: `Keep: ${assignee}` },
              ...meta.assignees.map((u) => ({
                value: u.id,
                label: fullName(u),
                hint: u.username,
              })),
            ]}
            onChange={setAssigneeId}
          />
        </div>
        <div className="toolbar" style={{ gap: "8px", flexWrap: "wrap" }}>
          <label className="field grow">
            <span className="label">Tags</span>
            <input placeholder="Add tags…" value={tags} onChange={(e) => setTags(e.target.value)} />
          </label>
          <label className="field" style={{ width: "110px" }}>
            <span className="label">Time (min)</span>
            <input type="number" min={0} step={1} placeholder="60" value={minutes} onChange={(e) => setMinutes(e.target.value)} />
          </label>
        </div>
        <label className="field">
          <span className="label">Comment</span>
          <textarea rows={3} placeholder="Work done / resolution…" value={note} onChange={(e) => setNote(e.target.value)} />
        </label>
        <label style={{ display: "inline-flex", alignItems: "center", gap: "8px", fontSize: "13px", cursor: "pointer" }}>
          <input type="checkbox" checked={isPrivate} onChange={(e) => setIsPrivate(e.target.checked)} />
          Private update
        </label>
        {message && <p className="help">{message}</p>}
        <div style={{ display: "flex", gap: "8px", flexWrap: "wrap" }}>
          <button type="submit" className="btn primary" disabled={saving || !changed}>
            <Send size={15} aria-hidden="true" />
            {saving ? "Updating…" : "Update"}
          </button>
          {closedStatus && (
            <button
              type="button"
              className="btn secondary"
              disabled={saving}
              onClick={() => doUpdate(closedStatus.id)}
            >
              <CheckCircle2 size={15} aria-hidden="true" />
              Close ({closedStatus.name})
            </button>
          )}
        </div>
      </form>
    </aside>
  );
}
