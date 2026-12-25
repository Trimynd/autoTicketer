import { useEffect, useState } from "react";
import { CheckCircle2, KeyRound, Shield, UserPlus } from "lucide-react";
import { api, type AdminUser, type User } from "./api";

export default function Settings({ user, onSaved }: { user: User; onSaved: () => void }) {
  const [account, setAccount] = useState("");
  const [username, setUsername] = useState("");
  const [apiKey, setApiKey] = useState("");
  const [project, setProject] = useState("");
  const [projects, setProjects] = useState<{ name: string; permalink: string }[]>([]);
  const [hasKey, setHasKey] = useState(false);
  const [cbMsg, setCbMsg] = useState<string | null>(null);
  const [cbBusy, setCbBusy] = useState(false);

  const [users, setUsers] = useState<AdminUser[]>([]);
  const [newUser, setNewUser] = useState("");
  const [newPass, setNewPass] = useState("");
  const [newAdmin, setNewAdmin] = useState(false);
  const [adminMsg, setAdminMsg] = useState<string | null>(null);

  useEffect(() => {
    api.codebaseSettings().then((s) => {
      setAccount(s.account);
      setUsername(s.username);
      setProject(s.project);
      setHasKey(Boolean(s.has_api_key));
      if (s.configured) {
        api.codebaseMeta(s.project || undefined).then((m) => setProjects(m.projects || [])).catch(() => {});
      }
    }).catch(() => {});

    if (user.is_admin) {
      api.adminUsers().then((r) => setUsers(r.users)).catch(() => {});
    }
  }, [user.is_admin]);

  async function saveCodebase(e: React.FormEvent) {
    e.preventDefault();
    setCbBusy(true);
    setCbMsg(null);
    try {
      const res = await api.saveCodebaseSettings({ account, username, api_key: apiKey, project });
      setAccount(res.account);
      setProject(res.project);
      setProjects(res.projects || []);
      setHasKey(true);
      setApiKey("");
      setCbMsg(`Connected to CodebaseHQ (${res.account} / ${res.project})!`);
      onSaved();
    } catch (err) {
      setCbMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setCbBusy(false);
    }
  }

  async function addUser(e: React.FormEvent) {
    e.preventDefault();
    setAdminMsg(null);
    try {
      await api.adminAddUser({ username: newUser, password: newPass, is_admin: newAdmin });
      setAdminMsg(`Created user '${newUser}'.`);
      setNewUser("");
      setNewPass("");
      setNewAdmin(false);
      const r = await api.adminUsers();
      setUsers(r.users);
    } catch (err) {
      setAdminMsg(err instanceof Error ? err.message : String(err));
    }
  }

  return (
    <div style={{ display: "grid", gap: "16px", maxWidth: "780px" }}>
      <div className="card" style={{ padding: "14px 20px", display: "flex", flexWrap: "wrap", gap: "10px", alignItems: "center", justifyContent: "space-between" }}>
        <strong>Connections</strong>
        <div style={{ display: "flex", flexWrap: "wrap", gap: "8px" }}>
          <span className="pill">
            CodebaseHQ: <strong>{hasKey ? `Connected (${project || account})` : "Not connected"}</strong>
          </span>
          <span className="pill">
            GitLab: <strong>Not connected (Phase 2)</strong>
          </span>
        </div>
      </div>

      <form className="card" style={{ padding: "20px", display: "grid", gap: "12px" }} onSubmit={saveCodebase}>
        <div style={{ display: "flex", alignItems: "center", gap: "8px" }}>
          <KeyRound size={18} />
          <h2 style={{ margin: 0 }}>My CodebaseHQ Connection</h2>
        </div>
        <p className="help" style={{ margin: 0 }}>
          Enter your CodebaseHQ / GICL URL and your 40-character API key (from CodebaseHQ → Settings → My Profile).
        </p>

        <label className="label">
          CodebaseHQ Account / GICL URL
          <input
            required
            placeholder="e.g. https://gicl.codebasehq.com or gicl"
            value={account}
            onChange={(e) => setAccount(e.target.value)}
          />
        </label>

        <label className="label">
          CodebaseHQ Username
          <input
            required
            placeholder="e.g. atri-rathore (or gicl/atri-rathore)"
            value={username}
            onChange={(e) => setUsername(e.target.value)}
          />
        </label>

        <label className="label">
          API Key {hasKey && <span className="pill">Saved (leave blank to keep)</span>}
          <input
            type="password"
            required={!hasKey}
            placeholder={hasKey ? "••••••••••••••••" : "40-character API key"}
            value={apiKey}
            onChange={(e) => setApiKey(e.target.value)}
          />
        </label>

        <label className="label">
          Project Permalink or Repo URL (optional — auto-detects first project if blank)
          {projects.length > 0 ? (
            <select value={project} onChange={(e) => setProject(e.target.value)}>
              {projects.map((p) => (
                <option key={p.permalink} value={p.permalink}>
                  {p.name} ({p.permalink})
                </option>
              ))}
            </select>
          ) : (
            <input
              placeholder="e.g. unifieddt or https://gicl.codebasehq.com/unifieddt/server-usage.git"
              value={project}
              onChange={(e) => setProject(e.target.value)}
            />
          )}
        </label>

        {cbMsg && (
          <p className="help" style={{ display: "flex", alignItems: "center", gap: "6px" }}>
            <CheckCircle2 size={15} />
            {cbMsg}
          </p>
        )}

        <div>
          <button type="submit" className="btn primary" disabled={cbBusy}>
            {cbBusy ? "Testing & Saving…" : "Test & Save Connection"}
          </button>
        </div>
      </form>

      {user.is_admin && (
        <div className="card" style={{ padding: "20px", display: "grid", gap: "14px" }}>
          <div style={{ display: "flex", alignItems: "center", gap: "8px" }}>
            <Shield size={18} />
            <h2 style={{ margin: 0 }}>Admin: User Management</h2>
          </div>

          <form onSubmit={addUser} style={{ display: "flex", flexWrap: "wrap", gap: "8px", alignItems: "center" }}>
            <input
              required
              placeholder="New username"
              value={newUser}
              onChange={(e) => setNewUser(e.target.value)}
            />
            <input
              type="password"
              required
              minLength={8}
              placeholder="Password (8+ chars)"
              value={newPass}
              onChange={(e) => setNewPass(e.target.value)}
            />
            <label style={{ display: "flex", alignItems: "center", gap: "6px", fontSize: "13px" }}>
              <input type="checkbox" checked={newAdmin} onChange={(e) => setNewAdmin(e.target.checked)} />
              Admin
            </label>
            <button type="submit" className="btn primary">
              <UserPlus size={15} />
              Add User
            </button>
          </form>
          {adminMsg && <p className="help" style={{ margin: 0 }}>{adminMsg}</p>}

          <table className="tickets">
            <thead>
              <tr>
                <th>ID</th>
                <th>Username</th>
                <th>Role</th>
                <th>Created</th>
              </tr>
            </thead>
            <tbody>
              {users.map((u) => (
                <tr key={u.id}>
                  <td className="mono">{u.id}</td>
                  <td>{u.username}</td>
                  <td>{u.is_admin ? "Admin" : "Member"}</td>
                  <td>{u.created_at}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
