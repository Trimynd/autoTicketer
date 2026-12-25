import { useEffect, useState } from "react";
import { ArrowUpRight, CheckCircle2, FolderGit2, Shield, Star } from "lucide-react";
import { api, type TrackerConnection, type User } from "./api";

export default function Settings({ onSaved }: { user?: User; onSaved: () => void }) {
  const [conns, setConns] = useState<TrackerConnection[]>([]);
  const [msg, setMsg] = useState<string | null>(null);

  useEffect(() => {
    api.connections().then((r) => setConns(r.connections)).catch(() => {});
  }, []);

  async function makeDefault(id: number) {
    setMsg(null);
    try {
      const res = await api.setDefaultConnection(id);
      setConns(res.connections);
      setMsg("Default connection updated — pushes & MCP will now target this connection.");
      onSaved();
    } catch (err) {
      setMsg(err instanceof Error ? err.message : String(err));
    }
  }

  return (
    <div className="stack" style={{ maxWidth: "820px" }}>
      <div className="card panel" style={{ display: "grid", gap: "14px" }}>
        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", flexWrap: "wrap", gap: "10px" }}>
          <div>
            <h2 style={{ margin: 0, display: "flex", alignItems: "center", gap: "8px" }}>
              <FolderGit2 size={18} /> My Connections ({conns.length})
            </h2>
            <p className="help" style={{ margin: "4px 0 0" }}>
              Pick your default CodebaseHQ or GitLab connection. Ticket pushes and MCP tools use your active default.
            </p>
          </div>
          <a href="/admin" className="btn primary">
            <Shield size={15} /> Add / Manage in Admin Portal <ArrowUpRight size={15} />
          </a>
        </div>

        {msg && (
          <p className="notice" style={{ margin: 0 }}>
            <CheckCircle2 size={16} /> {msg}
          </p>
        )}

        {conns.length === 0 ? (
          <div style={{ padding: "16px", borderRadius: "10px", background: "var(--muted-bg, rgba(0,0,0,0.03))" }}>
            <p className="help" style={{ margin: 0 }}>
              No CodebaseHQ or GitLab connections are linked to your account yet. Open the{" "}
              <a href="/admin">Admin Portal</a> to attach one.
            </p>
          </div>
        ) : (
          <div style={{ display: "grid", gap: "10px" }}>
            {conns.map((c) => (
              <div
                key={c.id}
                style={{
                  display: "flex",
                  flexWrap: "wrap",
                  alignItems: "center",
                  justifyContent: "space-between",
                  gap: "12px",
                  padding: "14px 16px",
                  borderRadius: "10px",
                  border: c.is_default
                    ? "1.5px solid var(--ink, #111827)"
                    : "1px solid var(--input-border, rgba(0,0,0,0.12))",
                  background: c.is_default ? "var(--muted-bg, rgba(0,0,0,0.02))" : "var(--card)",
                }}
              >
                <div style={{ display: "grid", gap: "4px" }}>
                  <div style={{ display: "flex", alignItems: "center", gap: "8px" }}>
                    <strong>{c.name}</strong>
                    <span className="pill">{c.provider === "codebase" ? "CodebaseHQ" : "GitLab"}</span>
                    {Boolean(c.is_default) && <span className="pill">★ Active Default</span>}
                  </div>
                  <span className="help" style={{ margin: 0 }}>
                    {c.account} · {c.username || "token"} · project: <code>{c.project || "auto"}</code>
                  </span>
                </div>

                {!c.is_default && (
                  <button type="button" className="btn secondary" onClick={() => makeDefault(c.id)}>
                    <Star size={14} /> Set as Default
                  </button>
                )}
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
