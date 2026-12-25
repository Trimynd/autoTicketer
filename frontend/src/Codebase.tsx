import { useCallback, useEffect, useState } from "react";
import { Clock, RefreshCw, Send, UserCheck, X } from "lucide-react";
import { api, type CodebaseMeta, type CodebaseTicket, type WorkingHours } from "./api";

type Scope = "assigned_to_me" | "reported_by_me" | "all";
type StatusFilter = "open" | "closed" | "all";

export default function Codebase({ onOpenSettings }: { onOpenSettings: () => void }) {
  const [meta, setMeta] = useState<CodebaseMeta | null>(null);
  const [project, setProject] = useState("");
  const [scope, setScope] = useState<Scope>("assigned_to_me");
  const [status, setStatus] = useState<StatusFilter>("open");
  const [period, setPeriod] = useState("month");
  const [tickets, setTickets] = useState<CodebaseTicket[]>([]);
  const [hours, setHours] = useState<WorkingHours | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [selected, setSelected] = useState<CodebaseTicket | null>(null);
  const [noteText, setNoteText] = useState("");
  const [nextStatusId, setNextStatusId] = useState("");
  const [nextAssigneeId, setNextAssigneeId] = useState("");
  const [minutes, setMinutes] = useState("");
  const [saving, setSaving] = useState(false);
  const [actionMsg, setActionMsg] = useState<string | null>(null);

  const loadAll = useCallback(async (projOverride?: string) => {
    setLoading(true);
    setError(null);
    try {
      const m = await api.codebaseMeta(projOverride || project || undefined);
      setMeta(m);
      const activeProj = projOverride || project || m.project;
      if (!project) setProject(activeProj);
      const [tRes, hRes] = await Promise.all([
        api.codebaseTickets(activeProj, scope, status),
        api.codebaseHours(activeProj, period),
      ]);
      setTickets(tRes.tickets);
      setHours(hRes);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  }, [project, scope, status, period]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  async function handleUpdate(e: React.FormEvent) {
    e.preventDefault();
    if (!selected || !meta) return;
    setSaving(true);
    setActionMsg(null);
    try {
      await api.codebaseUpdateTicket({
        project: meta.project,
        ticket_id: selected.id,
        content: noteText.trim(),
        status_id: nextStatusId || undefined,
        assignee_id: nextAssigneeId || undefined,
        minutes: minutes ? parseInt(minutes, 10) : undefined,
      });
      setActionMsg(`Updated #${selected.id}`);
      setNoteText("");
      setMinutes("");
      await loadAll(meta.project);
    } catch (err) {
      setActionMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setSaving(false);
    }
  }

  if (error && !meta) {
    return (
      <div className="card" style={{ padding: "24px" }}>
        <h2 style={{ marginTop: 0 }}>Connect CodebaseHQ</h2>
        <p className="help">{error}</p>
        <button type="button" className="btn primary" onClick={onOpenSettings}>
          Open Settings &amp; Connect CodebaseHQ
        </button>
      </div>
    );
  }

  return (
    <div style={{ display: "grid", gap: "16px" }}>
      <div className="card" style={{ padding: "14px 18px", display: "flex", flexWrap: "wrap", gap: "10px", alignItems: "center", justifyContent: "space-between" }}>
        <div style={{ display: "flex", flexWrap: "wrap", gap: "8px", alignItems: "center" }}>
          <select
            value={project}
            onChange={(e) => {
              setProject(e.target.value);
              loadAll(e.target.value);
            }}
          >
            {(meta?.projects || []).map((p) => (
              <option key={p.permalink} value={p.permalink}>
                {p.name} ({p.permalink})
              </option>
            ))}
          </select>
          <select value={scope} onChange={(e) => setScope(e.target.value as Scope)}>
            <option value="assigned_to_me">Assigned to Me ({meta?.codebase_username || "me"})</option>
            <option value="reported_by_me">Reported / Created by Me</option>
            <option value="all">All Project Tickets</option>
          </select>
          <select value={status} onChange={(e) => setStatus(e.target.value as StatusFilter)}>
            <option value="open">Open</option>
            <option value="closed">Closed</option>
            <option value="all">All Statuses</option>
          </select>
        </div>

        <div style={{ display: "flex", gap: "10px", alignItems: "center" }}>
          {hours && (
            <span className="pill" title={`${hours.session_count} sessions`}>
              <Clock size={14} style={{ marginRight: 4, verticalAlign: "middle" }} />
              {hours.total_hours}h ({hours.period})
            </span>
          )}
          <select value={period} onChange={(e) => setPeriod(e.target.value)}>
            <option value="month">This Month</option>
            <option value="week">This Week</option>
            <option value="day">Today</option>
            <option value="all">All Time</option>
          </select>
          <button type="button" className="btn secondary" onClick={() => loadAll()}>
            <RefreshCw size={15} className={loading ? "spin" : undefined} />
            Refresh
          </button>
        </div>
      </div>

      {hours && hours.by_user.length > 0 && (
        <div className="card" style={{ padding: "14px 18px" }}>
          <div style={{ display: "flex", flexWrap: "wrap", gap: "12px", alignItems: "center" }}>
            <strong>Working Hours:</strong>
            {hours.by_user.map((u) => (
              <span key={u.user_id} className="pill">
                {u.name}: <strong>{u.hours}h</strong> ({u.sessions})
              </span>
            ))}
          </div>
        </div>
      )}

      <div className={`queue${selected ? " with-detail" : ""}`}>
        <div className="queue-main">
          <div className="card table-card">
            {tickets.length ? (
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
                  {tickets.map((t) => (
                    <tr
                      key={t.id}
                      className={selected?.id === t.id ? "open" : undefined}
                      onClick={() => {
                        setSelected(t);
                        setActionMsg(null);
                      }}
                    >
                      <td className="c-id mono">#{t.id}</td>
                      <td>
                        <button type="button" className="row-link">
                          {t.summary}
                        </button>
                      </td>
                      <td className="c-pri">{t.priority}</td>
                      <td className="c-who">{t.assignee || "—"}</td>
                      <td>{t.status}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            ) : (
              <div style={{ padding: "24px", textAlign: "center" }}>
                <p className="help">{loading ? "Loading CodebaseHQ tickets…" : "No matching tickets found."}</p>
              </div>
            )}
          </div>
        </div>

        {selected && (
          <aside className="card detail">
            <div className="detail-head">
              <div>
                <span className="mono">#{selected.id}</span> · {selected.status}
                <h3 style={{ margin: "4px 0 0" }}>{selected.summary}</h3>
              </div>
              <button type="button" className="icon-btn" onClick={() => setSelected(null)} aria-label="Close">
                <X size={16} />
              </button>
            </div>
            <form onSubmit={handleUpdate} style={{ display: "grid", gap: "10px", marginTop: "12px" }}>
              <label className="label">
                Assign / Reassign User
                <select value={nextAssigneeId} onChange={(e) => setNextAssigneeId(e.target.value)}>
                  <option value="">(Keep current: {selected.assignee || "unassigned"})</option>
                  {(meta?.assignees || []).map((u) => (
                    <option key={u.id} value={u.id}>
                      {`${u.first_name} ${u.last_name}`.trim() || u.username} ({u.username})
                    </option>
                  ))}
                </select>
              </label>

              <label className="label">
                Change Status
                <select value={nextStatusId} onChange={(e) => setNextStatusId(e.target.value)}>
                  <option value="">(Keep current: {selected.status})</option>
                  {(meta?.statuses || []).map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.name} {s.treat_as_closed ? "(Closes)" : ""}
                    </option>
                  ))}
                </select>
              </label>

              <label className="label">
                Log Working Minutes (optional)
                <input
                  type="number"
                  min={0}
                  placeholder="e.g. 60"
                  value={minutes}
                  onChange={(e) => setMinutes(e.target.value)}
                />
              </label>

              <label className="label">
                Comment / Work Note
                <textarea
                  rows={3}
                  placeholder="What did you work on or fix?"
                  value={noteText}
                  onChange={(e) => setNoteText(e.target.value)}
                />
              </label>

              {actionMsg && <p className="help">{actionMsg}</p>}

              <button type="submit" className="btn primary" disabled={saving}>
                <UserCheck size={15} />
                <Send size={15} />
                {saving ? "Updating…" : "Update Ticket"}
              </button>
            </form>
          </aside>
        )}
      </div>
    </div>
  );
}
