import { useState } from "react";
import { AlertCircle, Loader2, LogIn } from "lucide-react";
import { api, type User } from "./api";
import Warp from "./Warp";

export default function Login({ onLogin }: { onLogin: (user: User) => void }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      onLogin((await api.login(username, password)).user);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      setPassword("");
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="login">
      <Warp />
      <form className="card login-card" onSubmit={submit}>
        <div className="brand dark">
          <svg viewBox="0 0 32 32" aria-hidden="true">
            <path d="M4 7a3 3 0 0 1 3-3h18a3 3 0 0 1 3 3v5a4 4 0 0 0 0 8v5a3 3 0 0 1-3 3H7a3 3 0 0 1-3-3v-5a4 4 0 0 0 0-8z" />
            <path className="perf" d="M21 7v18" />
          </svg>
          autoTicketer
        </div>
        <div>
          <h1>Log in</h1>
          <p className="help">You see and file only your own tickets.</p>
        </div>

        <div className="field">
          <label htmlFor="username" className="label">
            Username
          </label>
          <input
            id="username"
            autoComplete="username"
            autoFocus
            required
            value={username}
            onChange={(e) => setUsername(e.target.value)}
          />
        </div>
        <div className="field">
          <label htmlFor="password" className="label">
            Password
          </label>
          <input
            id="password"
            type="password"
            autoComplete="current-password"
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </div>

        {error && (
          <p className="alert" role="alert">
            <AlertCircle size={16} aria-hidden="true" />
            {error}
          </p>
        )}

        <button type="submit" className="btn primary" disabled={busy}>
          {busy ? <Loader2 className="spin" size={16} aria-hidden="true" /> : <LogIn size={16} aria-hidden="true" />}
          {busy ? "Logging in…" : "Log in"}
        </button>
        <p className="help small">
          No account? Ask whoever runs the server to add you with <code>python -m db adduser NAME</code>
        </p>
      </form>
    </main>
  );
}
