import { useRef, useState } from "react";
import { AlertCircle, Eye, EyeOff, Loader2, LogIn } from "lucide-react";
import { api, type User } from "./api";
import Warp, { corePoint } from "./Warp";

const FLY_MS = 1400; // the launch in warp.css: the card dives into the core, then the scene fades into the app
const DEPTH = 5; // the card ends 4000px deep under perspective(1000px): screen offset × (1000 + 4000) / 1000

export default function Login({ onLogin }: { onLogin: (user: User) => void }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [flying, setFlying] = useState(false);
  const card = useRef<HTMLFormElement>(null);

  // Fly the card into the core, then log in. Straight in when motion is reduced.
  function launch(user: User) {
    const core = corePoint();
    const el = card.current;
    if (!core || !el || matchMedia("(prefers-reduced-motion: reduce)").matches) return onLogin(user);
    const r = el.getBoundingClientRect();
    el.style.setProperty("--dx", `${(core.x - r.left - r.width / 2) * DEPTH}px`);
    el.style.setProperty("--dy", `${(core.y - r.top - r.height / 2) * DEPTH}px`);
    setFlying(true);
    setTimeout(() => onLogin(user), FLY_MS);
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (busy || flying) return;
    setBusy(true);
    setError(null);
    try {
      launch((await api.login(username, password)).user);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      setPassword("");
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="login">
      <Warp go={flying} />
      <form ref={card} className={`card login-card${flying ? " fly" : ""}`} onSubmit={submit}>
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
          <div style={{ position: "relative", display: "flex", alignItems: "center" }}>
            <input
              id="password"
              type={showPassword ? "text" : "password"}
              autoComplete="current-password"
              required
              style={{ width: "100%", paddingRight: "38px" }}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
            <button
              type="button"
              aria-label={showPassword ? "Hide password" : "Show password"}
              onClick={() => setShowPassword((s) => !s)}
              style={{
                position: "absolute",
                right: "8px",
                background: "transparent",
                border: "none",
                padding: "4px",
                cursor: "pointer",
                color: "inherit",
                display: "flex",
                alignItems: "center",
              }}
            >
              {showPassword ? <EyeOff size={16} aria-hidden="true" /> : <Eye size={16} aria-hidden="true" />}
            </button>
          </div>
        </div>

        {error && (
          <p className="alert" role="alert">
            <AlertCircle size={16} aria-hidden="true" />
            {error}
          </p>
        )}

        <button type="submit" className="btn primary" disabled={busy || flying}>
          {busy || flying ? (
            <Loader2 className="spin" size={16} aria-hidden="true" />
          ) : (
            <LogIn size={16} aria-hidden="true" />
          )}
          {busy || flying ? "Logging in…" : "Log in"}
        </button>
        <p className="help small">
          No account? Ask whoever runs the server to add you with <code>python -m db adduser NAME</code>
        </p>
      </form>
    </main>
  );
}
