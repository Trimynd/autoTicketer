import { useRef, useState } from "react";
import {
  AlertCircle,
  ArrowLeft,
  CheckCircle2,
  Eye,
  EyeOff,
  FolderGit2,
  KeyRound,
  Loader2,
  Lock,
  Plus,
  Shield,
  Star,
  Trash2,
  UserPlus,
  Users,
} from "lucide-react";
import { api, type AdminUserRecord } from "./api";
import Pagination, { paginate } from "./Pagination";
import Select from "./Select";
import Warp, { corePoint } from "./Warp";

type Tab = "users" | "create";

const FLY_MS = 1400;
const DEPTH = 5;

export default function Admin() {
  const [adminKey, setAdminKey] = useState("");
  const [showAdminKey, setShowAdminKey] = useState(false);
  const [unlocked, setUnlocked] = useState(false);
  const [flying, setFlying] = useState(false);
  const [authError, setAuthError] = useState<string | null>(null);
  const [authBusy, setAuthBusy] = useState(false);
  const card = useRef<HTMLFormElement>(null);

  const [tab, setTab] = useState<Tab>("users");
  const [users, setUsers] = useState<AdminUserRecord[]>([]);
  const [userPage, setUserPage] = useState(1);
  const [userPageSize, setUserPageSize] = useState(5);

  // Create user state
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [showConfirmPassword, setShowConfirmPassword] = useState(false);
  const [includeConn, setIncludeConn] = useState(true);
  const [copyConnId, setCopyConnId] = useState("");
  const [connName, setConnName] = useState("");
  const [provider, setProvider] = useState<"codebase" | "gitlab" | "github">("codebase");
  const [account, setAccount] = useState("");
  const [cbUser, setCbUser] = useState("");
  const [apiKey, setApiKey] = useState("");
  const [showApiKey, setShowApiKey] = useState(false);
  const [project, setProject] = useState("");

  // Add connection to existing user state
  const [addingFor, setAddingFor] = useState<AdminUserRecord | null>(null);
  const [addCopyConnId, setAddCopyConnId] = useState("");
  const [addName, setAddName] = useState("");
  const [addProvider, setAddProvider] = useState<"codebase" | "gitlab" | "github">("codebase");
  const [addAccount, setAddAccount] = useState("");
  const [addUser, setAddUser] = useState("");
  const [addKey, setAddKey] = useState("");
  const [showAddKey, setShowAddKey] = useState(false);
  const [addProject, setAddProject] = useState("");
  const [addDefault, setAddDefault] = useState(true);

  const reusableConnections = users.flatMap((u) =>
    u.connections.map((c) => ({
      ...c,
      owner: u.username,
    })),
  );
  const reuseOptions = [
    { value: "", label: "Enter new connection manually" },
    ...reusableConnections.map((c) => ({
      value: String(c.id),
      label: `${c.name} (${c.provider === "codebase" ? "CodebaseHQ" : "GitLab"})`,
      hint: `from ${c.owner}${c.project ? ` · ${c.project}` : ""}`,
    })),
  ];

  const pwChecks = [
    { label: "8+ chars", ok: password.length >= 8 },
    { label: "Uppercase", ok: /[A-Z]/.test(password) },
    { label: "Lowercase", ok: /[a-z]/.test(password) },
    { label: "Number", ok: /\d/.test(password) },
    { label: "Symbol", ok: /[^A-Za-z0-9]/.test(password) },
  ];
  const pwScore = pwChecks.filter((c) => c.ok).length;
  const pwValid = pwScore === pwChecks.length;
  const pwStrength =
    pwScore <= 2 ? { label: "Weak", cls: "weak" } : pwScore === 3 ? { label: "Fair", cls: "fair" } : pwScore === 4 ? { label: "Good", cls: "good" } : { label: "Strong", cls: "strong" };
  const pwMismatch = confirmPassword.length > 0 && password !== confirmPassword;
  const pwMatched = confirmPassword.length > 0 && password === confirmPassword;

  const [busy, setBusy] = useState(false);
  const [confirmDeleteUserId, setConfirmDeleteUserId] = useState<number | null>(null);
  const [msg, setMsg] = useState<{ text: string; ok: boolean } | null>(null);

  async function reloadUsers(key = adminKey) {
    const list = await api.adminUsersList(key);
    setUsers(list.users);
  }

  function launchUnlock() {
    const core = corePoint();
    const el = card.current;
    if (!core || !el || matchMedia("(prefers-reduced-motion: reduce)").matches) {
      setUnlocked(true);
      return;
    }
    const r = el.getBoundingClientRect();
    el.style.setProperty("--dx", `${(core.x - r.left - r.width / 2) * DEPTH}px`);
    el.style.setProperty("--dy", `${(core.y - r.top - r.height / 2) * DEPTH}px`);
    setFlying(true);
    setTimeout(() => {
      setFlying(false);
      setUnlocked(true);
    }, FLY_MS);
  }

  async function verifyKey(e: React.FormEvent) {
    e.preventDefault();
    if (authBusy || flying) return;
    setAuthBusy(true);
    setAuthError(null);
    try {
      await api.adminVerify(adminKey);
      await reloadUsers(adminKey);
      launchUnlock();
    } catch (err) {
      setAuthError(err instanceof Error ? err.message : String(err));
    } finally {
      setAuthBusy(false);
    }
  }

  async function createUser(e: React.FormEvent) {
    e.preventDefault();
    if (!pwValid) {
      setMsg({
        text: "Password must be 8+ characters and include uppercase, lowercase, a number, and a symbol.",
        ok: false,
      });
      return;
    }
    if (password !== confirmPassword) {
      setMsg({ text: "Passwords do not match.", ok: false });
      return;
    }
    setBusy(true);
    setMsg(null);
    try {
      const res = await api.adminCreateUser(adminKey, {
        username: username.trim(),
        password,
        connection: includeConn
          ? {
              copy_from_connection_id: copyConnId ? Number(copyConnId) : undefined,
              name: connName.trim(),
              provider,
              account: account.trim(),
              username: cbUser.trim(),
              api_key: apiKey.trim(),
              project: project.trim(),
            }
          : undefined,
      });
      setMsg({
        text: `User '${res.username}' created${res.connection_saved ? " with connection saved" : ""}. They can now log in at /`,
        ok: true,
      });
      setUsername("");
      setPassword("");
      setConfirmPassword("");
      setCopyConnId("");
      setConnName("");
      setCbUser("");
      setApiKey("");
      setProject("");
      await reloadUsers();
      setTab("users");
    } catch (err) {
      setMsg({ text: err instanceof Error ? err.message : String(err), ok: false });
    } finally {
      setBusy(false);
    }
  }

  async function saveExtraConnection(e: React.FormEvent) {
    e.preventDefault();
    if (!addingFor) return;
    setBusy(true);
    setMsg(null);
    try {
      await api.adminSaveConnection(adminKey, {
        user_id: addingFor.id,
        copy_from_connection_id: addCopyConnId ? Number(addCopyConnId) : undefined,
        name: addName.trim(),
        provider: addProvider,
        account: addAccount.trim(),
        username: addUser.trim(),
        api_key: addKey.trim(),
        project: addProject.trim(),
        is_default: addDefault,
      });
      setMsg({
        text: `Added ${addProvider === "codebase" ? "CodebaseHQ" : "GitLab"} connection for '${addingFor.username}'.`,
        ok: true,
      });
      setAddingFor(null);
      setAddCopyConnId("");
      setAddName("");
      setAddUser("");
      setAddKey("");
      setAddProject("");
      await reloadUsers();
    } catch (err) {
      setMsg({ text: err instanceof Error ? err.message : String(err), ok: false });
    } finally {
      setBusy(false);
    }
  }

  async function setDefault(userId: number, connId: number) {
    setMsg(null);
    const snapshot = users;
    setUsers((prev) =>
      prev.map((u) => {
        if (u.id !== userId) return u;
        const target = u.connections.find((c) => c.id === connId);
        if (!target) return u;
        return {
          ...u,
          connections: u.connections.map((c) =>
            c.provider === target.provider ? { ...c, is_default: c.id === connId ? 1 : 0 } : c,
          ),
        };
      }),
    );
    try {
      await api.adminDefaultConnection(adminKey, userId, connId);
      setMsg({ text: "Default connection updated.", ok: true });
    } catch (err) {
      setUsers(snapshot);
      setMsg({ text: err instanceof Error ? err.message : String(err), ok: false });
    }
  }

  async function deleteConn(userId: number, connId: number) {
    setMsg(null);
    const snapshot = users;
    setUsers((prev) =>
      prev.map((u) => (u.id === userId ? { ...u, connections: u.connections.filter((c) => c.id !== connId) } : u)),
    );
    try {
      await api.adminDeleteConnection(adminKey, userId, connId);
      setMsg({ text: "Connection removed.", ok: true });
    } catch (err) {
      setUsers(snapshot);
      setMsg({ text: err instanceof Error ? err.message : String(err), ok: false });
    }
  }

  async function deleteUser(u: AdminUserRecord) {
    setMsg(null);
    setConfirmDeleteUserId(null);
    const snapshot = users;
    setUsers((prev) => prev.filter((item) => item.id !== u.id));
    if (addingFor?.id === u.id) setAddingFor(null);
    try {
      await api.adminDeleteUser(adminKey, u.id);
      setMsg({ text: `User '${u.username}' deleted.`, ok: true });
    } catch (err) {
      setUsers(snapshot);
      setMsg({ text: err instanceof Error ? err.message : String(err), ok: false });
    }
  }

  if (!unlocked) {
    return (
      <main className="login">
        <Warp go={flying} />
        <form ref={card} className={`card login-card${flying ? " fly" : ""}`} onSubmit={verifyKey}>
          <div className="brand dark">
            <svg viewBox="0 0 32 32" aria-hidden="true">
              <path d="M4 7a3 3 0 0 1 3-3h18a3 3 0 0 1 3 3v5a4 4 0 0 0 0 8v5a3 3 0 0 1-3 3H7a3 3 0 0 1-3-3v-5a4 4 0 0 0 0-8z" />
              <path className="perf" d="M21 7v18" />
            </svg>
            autoTicketer
            <span className="admin-tag">Admin</span>
          </div>
          <div>
            <h1>Admin Access</h1>
            <p className="help">
              Enter your <code>ADMIN_KEY</code> from <code>backend/.env</code> to manage users and tracker connections.
            </p>
          </div>
          <div className="field">
            <label htmlFor="admin-key" className="label">
              Admin Key
            </label>
            <div className="pw-wrap">
              <input
                id="admin-key"
                type={showAdminKey ? "text" : "password"}
                required
                autoFocus
                placeholder="Enter ADMIN_KEY"
                value={adminKey}
                onChange={(e) => setAdminKey(e.target.value)}
              />
              <button
                type="button"
                className="pw-toggle"
                aria-label={showAdminKey ? "Hide key" : "Show key"}
                onClick={() => setShowAdminKey((s) => !s)}
              >
                {showAdminKey ? <EyeOff size={16} aria-hidden="true" /> : <Eye size={16} aria-hidden="true" />}
              </button>
            </div>
          </div>
          {authError && (
            <p className="alert" role="alert">
              <AlertCircle size={16} aria-hidden="true" /> {authError}
            </p>
          )}
          <button type="submit" className="btn primary" disabled={authBusy || flying}>
            {authBusy ? <Loader2 className="spin" size={16} aria-hidden="true" /> : <KeyRound size={16} aria-hidden="true" />}
            {authBusy ? "Verifying…" : "Unlock Admin"}
          </button>
          <a href="/" className="help small admin-back-link">
            <ArrowLeft size={14} aria-hidden="true" /> Back to normal login
          </a>
        </form>
      </main>
    );
  }

  const totalCb = users.reduce((n, u) => n + u.connections.filter((c) => c.provider === "codebase").length, 0);
  const totalGl = users.reduce((n, u) => n + u.connections.filter((c) => c.provider === "gitlab").length, 0);
  const pagedUsers = paginate(users, userPage, userPageSize);

  return (
    <div className="shell">
      <aside className="sidebar">
        <a className="brand" href="/admin">
          <svg viewBox="0 0 32 32" aria-hidden="true">
            <path d="M4 7a3 3 0 0 1 3-3h18a3 3 0 0 1 3 3v5a4 4 0 0 0 0 8v5a3 3 0 0 1-3 3H7a3 3 0 0 1-3-3v-5a4 4 0 0 0 0-8z" />
            <path className="perf" d="M21 7v18" />
          </svg>
          autoTicketer
          <span className="admin-tag light">Admin</span>
        </a>

        <nav aria-label="Admin">
          <a
            href="#users"
            aria-current={tab === "users" ? "page" : undefined}
            onClick={(e) => {
              e.preventDefault();
              setTab("users");
            }}
          >
            <Users size={18} aria-hidden="true" />
            Users
            <span className="pill">{users.length}</span>
          </a>
          <a
            href="#create"
            aria-current={tab === "create" ? "page" : undefined}
            onClick={(e) => {
              e.preventDefault();
              setTab("create");
              setAddingFor(null);
            }}
          >
            <UserPlus size={18} aria-hidden="true" />
            Create user
          </a>
          <a href="/#settings">
            <ArrowLeft size={18} aria-hidden="true" />
            Back to App
          </a>
        </nav>

        <div className="side-foot">
          <span className="conn up">
            <i aria-hidden="true" />
            Admin unlocked
          </span>
          <div className="who">
            <span className="avatar" aria-hidden="true">
              <Shield size={14} />
            </span>
            <span className="who-name">Administrator</span>
            <button
              type="button"
              className="icon-btn"
              onClick={() => {
                setUnlocked(false);
                setAdminKey("");
              }}
              aria-label="Lock Admin"
              title="Lock Admin"
            >
              <Lock size={16} aria-hidden="true" />
            </button>
          </div>
        </div>
      </aside>

      <main className="main">
        <header className="page-head">
          <div>
            <h1>{tab === "users" ? "Users & Connections" : "Create New User"}</h1>
            <p>
              {tab === "users"
                ? "Manage workspace logins and attach CodebaseHQ or GitLab connections."
                : "Add a team member login and optionally connect their CodebaseHQ or GitLab account."}
            </p>
          </div>
          {tab === "users" ? (
            <button
              type="button"
              className="btn accent"
              onClick={() => {
                setTab("create");
                setAddingFor(null);
              }}
            >
              <UserPlus size={16} aria-hidden="true" />
              Create user
            </button>
          ) : (
            <button type="button" className="btn secondary" onClick={() => setTab("users")}>
              <ArrowLeft size={16} aria-hidden="true" />
              All users
            </button>
          )}
        </header>

        <div className="admin-content">
          {/* KPI Stats */}
          <div className="stats">
            <div className="stat">
              <span className="stat-label">
                <Users size={12} aria-hidden="true" /> Total Users
              </span>
              <span className="stat-num">{users.length}</span>
            </div>
            <div className="stat">
              <span className="stat-label">
                <FolderGit2 size={12} aria-hidden="true" /> CodebaseHQ
              </span>
              <span className="stat-num">{totalCb}</span>
            </div>
            <div className="stat">
              <span className="stat-label">
                <FolderGit2 size={12} aria-hidden="true" /> GitLab
              </span>
              <span className="stat-num">{totalGl}</span>
            </div>
          </div>

          {msg && (
            <p className={msg.ok ? "notice" : "alert"} role={msg.ok ? "status" : "alert"}>
              {msg.ok ? <CheckCircle2 size={16} aria-hidden="true" /> : <AlertCircle size={16} aria-hidden="true" />}
              {msg.text}
            </p>
          )}

          {/* Tab 1: Users & Multi-Connections */}
          {tab === "users" && (
            <div className="admin-list">
              {pagedUsers.slice.map((u) => (
                <section key={u.id} className="card admin-user-card">
                  <div className="admin-user-head">
                    <div className="admin-user-id">
                      <span className="avatar">{u.username.slice(0, 1).toUpperCase()}</span>
                      <div>
                        <strong>{u.username}</strong>
                        <p className="muted small">
                          User #{u.id} · joined {u.created_at}
                        </p>
                      </div>
                    </div>
                    <div className="admin-conn-actions">
                      <button
                        type="button"
                        className="btn secondary"
                        onClick={() => {
                          setAddingFor(u);
                          setAddCopyConnId("");
                          setAddProvider("codebase");
                          setAddAccount("");
                          setAddName("");
                          setAddUser("");
                          setAddKey("");
                          setAddProject("");
                          setAddDefault(true);
                          setMsg(null);
                        }}
                      >
                        <Plus size={15} aria-hidden="true" /> Add Codebase / GitLab
                      </button>
                      {confirmDeleteUserId === u.id ? (
                        <>
                          <button
                            type="button"
                            className="btn primary"
                            style={{ background: "var(--danger)" }}
                            onClick={() => deleteUser(u)}
                          >
                            Confirm delete
                          </button>
                          <button
                            type="button"
                            className="btn ghost"
                            onClick={() => setConfirmDeleteUserId(null)}
                          >
                            Cancel
                          </button>
                        </>
                      ) : (
                        <button
                          type="button"
                          className="icon-btn mcp-del-btn"
                          title={`Delete user ${u.username}`}
                          aria-label={`Delete user ${u.username}`}
                          onClick={() => setConfirmDeleteUserId(u.id)}
                        >
                          <Trash2 size={15} aria-hidden="true" />
                        </button>
                      )}
                    </div>
                  </div>

                  {u.connections.length === 0 ? (
                    <p className="muted small">No tracker connections attached yet.</p>
                  ) : (
                    <div className="admin-conns">
                      {u.connections.map((c) => (
                        <div key={c.id} className="admin-conn-row">
                          <div className="admin-conn-info">
                            <div className="admin-conn-title">
                              <strong>{c.name}</strong>
                              <span className="admin-badge">
                                {c.provider === "codebase" ? "CodebaseHQ" : "GitLab"}
                              </span>
                              {Boolean(c.is_default) && <span className="admin-badge default">★ Default</span>}
                            </div>
                            <span className="muted small">
                              {c.account} · project: <code>{c.project || "auto"}</code>
                            </span>
                          </div>
                          <div className="admin-conn-actions">
                            {!c.is_default && (
                              <button type="button" className="btn secondary" onClick={() => setDefault(u.id, c.id)}>
                                <Star size={14} aria-hidden="true" /> Set Default
                              </button>
                            )}
                            <button
                              type="button"
                              className="icon-btn mcp-del-btn"
                              onClick={() => deleteConn(u.id, c.id)}
                              aria-label="Delete connection"
                              title="Delete connection"
                            >
                              <Trash2 size={15} aria-hidden="true" />
                            </button>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}

                  {addingFor?.id === u.id && (
                    <form className="admin-subform" onSubmit={saveExtraConnection}>
                      <div className="admin-subform-head">
                        <strong>Add Connection for {u.username}</strong>
                        <button type="button" className="btn ghost" onClick={() => setAddingFor(null)}>
                          Cancel
                        </button>
                      </div>
                      {reusableConnections.length > 0 && (
                        <div className="field">
                          <span className="label">Reuse existing connection (optional)</span>
                          <Select
                            value={addCopyConnId}
                            options={reuseOptions}
                            searchable={reuseOptions.length >= 6}
                            onChange={(val) => {
                              setAddCopyConnId(val);
                              const picked = reusableConnections.find((c) => String(c.id) === val);
                              if (picked) {
                                setAddName(picked.name);
                                setAddProvider(picked.provider === "gitlab" ? "gitlab" : "codebase");
                                setAddAccount(picked.account);
                                setAddUser(picked.username ?? "");
                                setAddProject(picked.project);
                                setAddKey("");
                              }
                            }}
                          />
                        </div>
                      )}
                      <div className="admin-grid-2">
                        <label className="field">
                          <span className="label">Connection Name</span>
                          <input
                            required
                            placeholder="e.g. Main CodebaseHQ or Team GitLab"
                            value={addName}
                            onChange={(e) => setAddName(e.target.value)}
                          />
                        </label>
                        <div className="field">
                          <span className="label">Provider</span>
                          <Select
                            value={addProvider}
                            options={[
                              { value: "codebase", label: "CodebaseHQ" },
                              { value: "gitlab", label: "GitLab" },
                              { value: "github", label: "GitHub" },
                            ]}
                            onChange={(v) => {
                              const p = v as "codebase" | "gitlab" | "github";
                              setAddProvider(p);
                              setAddAccount(
                                p === "codebase" ? "" : p === "github" ? "https://github.com" : "https://gitlab.com",
                              );
                            }}
                          />
                        </div>
                      </div>
                      <div className="admin-grid-2">
                        <label className="field">
                          <span className="label">
                            {addProvider === "codebase" ? "CodebaseHQ URL *" : "GitLab URL *"}
                          </span>
                          <input
                            required
                            placeholder={addProvider === "codebase" ? "https://yourcompany.codebasehq.com" : "https://gitlab.com"}
                            value={addAccount}
                            onChange={(e) => setAddAccount(e.target.value)}
                          />
                        </label>
                        <label className="field">
                          <span className="label">
                            {addProvider === "codebase" ? "Codebase Username *" : "GitLab Username"}
                          </span>
                          <input
                            required={addProvider === "codebase"}
                            placeholder="e.g. jane-doe"
                            value={addUser}
                            onChange={(e) => setAddUser(e.target.value)}
                          />
                        </label>
                      </div>
                      <div className="admin-grid-2">
                        <label className="field">
                          <span className="label">
                            {addProvider === "codebase"
                              ? addCopyConnId
                                ? "API Key (reusing saved key)"
                                : "API Key *"
                              : addCopyConnId
                                ? "Personal Access Token (reusing saved token)"
                                : "Personal Access Token *"}
                          </span>
                          <div className="pw-wrap">
                            <input
                              type={showAddKey ? "text" : "password"}
                              required={!addCopyConnId}
                              placeholder={
                                addCopyConnId
                                  ? "Leave blank to reuse saved key"
                                  : addProvider === "codebase"
                                    ? "40-character API key"
                                    : "glpat-..."
                              }
                              value={addKey}
                              onChange={(e) => setAddKey(e.target.value)}
                            />
                            <button
                              type="button"
                              className="pw-toggle"
                              aria-label={showAddKey ? "Hide API key" : "Show API key"}
                              onClick={() => setShowAddKey((s) => !s)}
                            >
                              {showAddKey ? <EyeOff size={16} aria-hidden="true" /> : <Eye size={16} aria-hidden="true" />}
                            </button>
                          </div>
                        </label>
                        <label className="field">
                          <span className="label">
                            {addProvider === "codebase" ? "Project (optional)" : "Project ID or group/repo"}
                          </span>
                          <input
                            placeholder={addProvider === "codebase" ? "e.g. my-project" : "e.g. group/repo"}
                            value={addProject}
                            onChange={(e) => setAddProject(e.target.value)}
                          />
                        </label>
                      </div>
                      <label className="admin-check">
                        <input
                          type="checkbox"
                          checked={addDefault}
                          onChange={(e) => setAddDefault(e.target.checked)}
                        />
                        Set as default {addProvider === "codebase" ? "CodebaseHQ" : "GitLab"} connection
                      </label>
                      <div>
                        <button type="submit" className="btn primary" disabled={busy}>
                          {busy ? "Testing & Saving…" : "Test & Add Connection"}
                        </button>
                      </div>
                    </form>
                  )}
                </section>
              ))}
              {users.length > userPageSize && (
                <div className="card pager-card">
                  <Pagination
                    total={users.length}
                    page={pagedUsers.safePage}
                    pageSize={userPageSize}
                    pageSizes={[5, 10, 20]}
                    onPageChange={setUserPage}
                    onPageSizeChange={setUserPageSize}
                  />
                </div>
              )}
            </div>
          )}

          {/* Tab 2: Create New User */}
          {tab === "create" && (
            <form className="card admin-user-card" onSubmit={createUser}>
              <label className="field">
                <span className="label">Login Username *</span>
                <input
                  required
                  placeholder="e.g. alex"
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                />
              </label>

              <div className="admin-grid-2">
                <label className="field">
                  <span className="label">Login Password *</span>
                  <div className="pw-wrap">
                    <input
                      type={showPassword ? "text" : "password"}
                      required
                      minLength={8}
                      placeholder="Min 8 chars, A-z, 0-9, symbol"
                      value={password}
                      onChange={(e) => setPassword(e.target.value)}
                    />
                    <button
                      type="button"
                      className="pw-toggle"
                      aria-label={showPassword ? "Hide password" : "Show password"}
                      onClick={() => setShowPassword((s) => !s)}
                    >
                      {showPassword ? <EyeOff size={16} aria-hidden="true" /> : <Eye size={16} aria-hidden="true" />}
                    </button>
                  </div>
                </label>

                <label className="field">
                  <span className="label">Confirm Password *</span>
                  <div className="pw-wrap">
                    <input
                      type={showConfirmPassword ? "text" : "password"}
                      required
                      aria-invalid={pwMismatch || undefined}
                      placeholder="Re-enter password"
                      value={confirmPassword}
                      onChange={(e) => setConfirmPassword(e.target.value)}
                    />
                    <button
                      type="button"
                      className="pw-toggle"
                      aria-label={showConfirmPassword ? "Hide confirm password" : "Show confirm password"}
                      onClick={() => setShowConfirmPassword((s) => !s)}
                    >
                      {showConfirmPassword ? (
                        <EyeOff size={16} aria-hidden="true" />
                      ) : (
                        <Eye size={16} aria-hidden="true" />
                      )}
                    </button>
                  </div>
                  {pwMismatch && <span className="field-error">Passwords do not match.</span>}
                  {pwMatched && <span className="pw-match-ok">Passwords match</span>}
                </label>
              </div>

              {password.length > 0 && (
                <div className="pw-meter" aria-live="polite">
                  <div className="pw-meter-head">
                    <span className="muted small">Password strength</span>
                    <span className={`pw-strength-label ${pwStrength.cls}`}>{pwStrength.label}</span>
                  </div>
                  <div className="pw-bar-track">
                    <div
                      className={`pw-bar-fill ${pwStrength.cls}`}
                      style={{ width: `${(pwScore / pwChecks.length) * 100}%` }}
                    />
                  </div>
                  <div className="pw-checks">
                    {pwChecks.map((c) => (
                      <span key={c.label} className={`pw-check${c.ok ? " ok" : ""}`}>
                        {c.ok ? "✓" : "·"} {c.label}
                      </span>
                    ))}
                  </div>
                </div>
              )}

              <label className="admin-check">
                <input
                  type="checkbox"
                  checked={includeConn}
                  onChange={(e) => setIncludeConn(e.target.checked)}
                />
                Attach initial CodebaseHQ or GitLab connection
              </label>

              {includeConn && (
                <div className="admin-subform">
                  {reusableConnections.length > 0 && (
                    <div className="field">
                      <span className="label">Reuse existing connection (optional)</span>
                      <Select
                        value={copyConnId}
                        options={reuseOptions}
                        searchable={reuseOptions.length >= 6}
                        onChange={(val) => {
                          setCopyConnId(val);
                          const picked = reusableConnections.find((c) => String(c.id) === val);
                          if (picked) {
                            setConnName(picked.name);
                            setProvider(picked.provider === "gitlab" ? "gitlab" : "codebase");
                            setAccount(picked.account);
                            setCbUser(picked.username ?? "");
                            setProject(picked.project);
                            setApiKey("");
                          }
                        }}
                      />
                    </div>
                  )}
                  <div className="admin-grid-2">
                    <label className="field">
                      <span className="label">Connection Name</span>
                      <input
                        placeholder="e.g. Main CodebaseHQ"
                        value={connName}
                        onChange={(e) => setConnName(e.target.value)}
                      />
                    </label>
                    <div className="field">
                      <span className="label">Provider</span>
                      <Select
                        value={provider}
                        options={[
                          { value: "codebase", label: "CodebaseHQ" },
                          { value: "gitlab", label: "GitLab" },
                          { value: "github", label: "GitHub" },
                        ]}
                        onChange={(v) => {
                          const p = v as "codebase" | "gitlab" | "github";
                          setProvider(p);
                          setAccount(
                            p === "codebase" ? "" : p === "github" ? "https://github.com" : "https://gitlab.com",
                          );
                        }}
                      />
                    </div>
                  </div>
                  <div className="admin-grid-2">
                    <label className="field">
                      <span className="label">
                        {provider === "codebase" ? "CodebaseHQ URL *" : "GitLab URL *"}
                      </span>
                      <input
                        required={includeConn}
                        placeholder={provider === "codebase" ? "https://yourcompany.codebasehq.com" : "https://gitlab.com"}
                        value={account}
                        onChange={(e) => setAccount(e.target.value)}
                      />
                    </label>
                    <label className="field">
                      <span className="label">
                        {provider === "codebase" ? "Codebase Username *" : "GitLab Username"}
                      </span>
                      <input
                        required={includeConn && provider === "codebase"}
                        placeholder="e.g. jane-doe"
                        value={cbUser}
                        onChange={(e) => setCbUser(e.target.value)}
                      />
                    </label>
                  </div>
                  <div className="admin-grid-2">
                    <label className="field">
                      <span className="label">
                        {provider === "codebase"
                          ? copyConnId
                            ? "API Key (reusing saved key)"
                            : "API Key *"
                          : copyConnId
                            ? "Personal Access Token (reusing saved token)"
                            : "Personal Access Token *"}
                      </span>
                      <div className="pw-wrap">
                        <input
                          type={showApiKey ? "text" : "password"}
                          required={includeConn && !copyConnId}
                          placeholder={
                            copyConnId
                              ? "Leave blank to reuse saved key"
                              : provider === "codebase"
                                ? "40-character API key"
                                : "glpat-..."
                          }
                          value={apiKey}
                          onChange={(e) => setApiKey(e.target.value)}
                        />
                        <button
                          type="button"
                          className="pw-toggle"
                          aria-label={showApiKey ? "Hide API key" : "Show API key"}
                          onClick={() => setShowApiKey((s) => !s)}
                        >
                          {showApiKey ? <EyeOff size={16} aria-hidden="true" /> : <Eye size={16} aria-hidden="true" />}
                        </button>
                      </div>
                    </label>
                    <label className="field">
                      <span className="label">Project (optional)</span>
                      <input
                        placeholder="e.g. my-project"
                        value={project}
                        onChange={(e) => setProject(e.target.value)}
                      />
                    </label>
                  </div>
                </div>
              )}

              <div>
                <button
                  type="submit"
                  className="btn accent"
                  disabled={busy || (password.length > 0 && (!pwValid || password !== confirmPassword))}
                >
                  {busy ? <Loader2 className="spin" size={16} aria-hidden="true" /> : <UserPlus size={16} aria-hidden="true" />}
                  {busy ? "Creating & Verifying…" : "Create User"}
                </button>
              </div>
            </form>
          )}
        </div>
      </main>
    </div>
  );
}
