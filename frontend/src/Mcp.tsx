import { useEffect, useRef, useState } from "react";
import { Bot, Check, Copy, Plug, ShieldCheck, Terminal, UserRound, X } from "lucide-react";
import type { McpStatus } from "./api";
import { ago } from "./labels";

// clientInfo.name as each app sends it in MCP's initialize request
const APPS: [RegExp, string][] = [
  [/claude-code/i, "Claude Code"],
  [/claude/i, "Claude Desktop"],
  [/antigravity/i, "Antigravity"],
  [/cursor/i, "Cursor"],
  [/windsurf/i, "Windsurf"],
  [/visual studio code|vscode/i, "VS Code"],
];
const appName = (raw: string) => APPS.find(([re]) => re.test(raw))?.[1] ?? raw;

type Setup = { id: string; label: string; target: string; steps: string; code: string };

function setups({ python, server, env }: McpStatus["setup"]): Setup[] {
  const config = (key: string, extra: object = {}) =>
    JSON.stringify({ [key]: { autoticketer: { ...extra, command: python, args: [server], env } } }, null, 2);
  // -e first and --scope after it: PowerShell drops a bare "--", and -e would then swallow the command
  const flags = Object.entries(env).map(([name, value]) => `-e "${name}=${value}"`);
  const shared = config("mcpServers");
  return [
    {
      id: "claude-code",
      label: "Claude Code",
      target: "Terminal",
      steps: "Run this once in your terminal. Claude Code will then have the tools in every folder.",
      code: `claude mcp add ${flags.join(" ")} --scope user autoticketer -- "${python}" "${server}"`,
    },
    {
      id: "antigravity",
      label: "Antigravity",
      target: "mcp_config.json",
      steps: "Agent panel → ⋯ → MCP Servers → Manage MCP Servers → View raw config, then add this block.",
      code: shared,
    },
    {
      id: "claude-desktop",
      label: "Claude Desktop",
      target: "claude_desktop_config.json",
      steps: "Settings → Developer → Edit Config, add this block, then restart Claude Desktop.",
      code: shared,
    },
    {
      id: "cursor",
      label: "Cursor",
      target: "mcp.json",
      steps: "Settings → MCP → Add new global MCP server, then paste this configuration.",
      code: shared,
    },
    {
      id: "vscode",
      label: "VS Code",
      target: "mcp.json",
      steps: "Command Palette → MCP: Open User Configuration, then paste this configuration.",
      code: config("servers", { type: "stdio" }),
    },
  ];
}

function CodeBlock({ target, code }: { target: string; code: string }) {
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    if (!copied) return;
    const timer = setTimeout(() => setCopied(false), 2000);
    return () => clearTimeout(timer);
  }, [copied]);

  return (
    <div className="mcp-code-card">
      <div className="mcp-code-bar">
        <span className="mcp-code-target">
          <Terminal size={13} aria-hidden="true" />
          {target}
        </span>
        <button
          type="button"
          className={`mcp-copy-btn${copied ? " copied" : ""}`}
          onClick={() => navigator.clipboard.writeText(code).then(() => setCopied(true))}
        >
          {copied ? <Check size={13} aria-hidden="true" /> : <Copy size={13} aria-hidden="true" />}
          {copied ? "Copied" : "Copy"}
        </button>
      </div>
      <pre>
        <code>{code}</code>
      </pre>
    </div>
  );
}

function McpPanel({ status, onClose }: { status: McpStatus; onClose: () => void }) {
  const all = setups(status.setup);
  const [pick, setPick] = useState(all[0].id);
  const current = all.find((s) => s.id === pick) ?? all[0];
  const n = status.clients.length;
  const liveNames = new Set(status.clients.map((c) => appName(c.name).toLowerCase()));
  const configuredOnly = (status.configured ?? []).filter((a) => !liveNames.has(a.name.toLowerCase()));
  const total = n + configuredOnly.length;

  return (
    <div className="mcp-panel">
      <header className="mcp-head">
        <span className={`mcp-icon${n ? " on" : total ? " ready" : ""}`}>
          <Plug size={19} aria-hidden="true" />
        </span>
        <div className="mcp-head-text">
          <div className="mcp-title-row">
            <h2 id="mcp-title">Connect to MCP</h2>
            <span className={`mcp-status-pill${n ? " on" : total ? " ready" : ""}`}>
              <i aria-hidden="true" />
              {n ? `${n} live` : total ? `${total} configured` : "Offline"}
            </span>
          </div>
          <p className="help">
            Let your AI assistant draft, approve, and sync tickets directly with your workspace.
          </p>
        </div>
        <button type="button" className="icon-btn mcp-close" aria-label="Close" onClick={onClose}>
          <X size={18} aria-hidden="true" />
        </button>
      </header>

      <div className="mcp-body">
        <section className="mcp-section" aria-labelledby="mcp-live">
          <h3 id="mcp-live" className="section-title">
            Connected apps <span className="count">{total}</span>
          </h3>
          {total ? (
            <ul className="mcp-clients">
              {status.clients.map((c, i) => (
                <li key={`live-${c.name}-${i}`}>
                  <span className="app-icon">
                    <Bot size={17} aria-hidden="true" />
                  </span>
                  <div className="app-text">
                    <strong>{appName(c.name)}</strong>
                    <span className="muted small">
                      {c.name}
                      {c.version && ` v${c.version}`} · connected {ago(c.connected_at)}
                      {c.supports_sampling ? " · Auto-draft enabled" : ""}
                    </span>
                  </div>
                  <span className="mcp-live-badge">
                    <i aria-hidden="true" />
                    {c.supports_sampling ? "Auto-draft" : "Live"}
                  </span>
                </li>
              ))}
              {configuredOnly.map((a) => (
                <li key={`cfg-${a.name}`} className="configured">
                  <span className="app-icon">
                    <Bot size={17} aria-hidden="true" />
                  </span>
                  <div className="app-text">
                    <strong>{a.name}</strong>
                    <span className="muted small">
                      Configured{a.user ? ` as ${a.user}` : ""} · refresh MCP in {a.name} to stream live status
                    </span>
                  </div>
                  <span className="mcp-ready-badge">
                    <i aria-hidden="true" />
                    Configured
                  </span>
                </li>
              ))}
            </ul>
          ) : (
            <div className="mcp-empty">
              <span className="mcp-empty-icon" aria-hidden="true">
                <Bot size={18} />
              </span>
              <div>
                <strong>No AI app connected yet</strong>
                <p>Configure one below — it will appear here automatically once the app starts or reloads MCP.</p>
              </div>
            </div>
          )}
        </section>

        <section className="mcp-section" aria-labelledby="mcp-setup">
          <h3 id="mcp-setup" className="section-title">
            Quick setup
          </h3>
          <div className="segmented" role="group" aria-label="App">
            {all.map((s) => (
              <button key={s.id} type="button" aria-pressed={s.id === pick} onClick={() => setPick(s.id)}>
                {s.label}
              </button>
            ))}
          </div>
          <p className="mcp-steps">{current.steps}</p>
          <CodeBlock key={current.id} target={current.target} code={current.code} />
        </section>
      </div>

      <footer className="mcp-foot">
        <span className="mcp-user-chip">
          <UserRound size={13} aria-hidden="true" />
          Login: <strong>{status.setup.env.AUTOTICKETER_USER}</strong>
        </span>
        <span className="mcp-foot-note">
          <ShieldCheck size={14} aria-hidden="true" />
          <span>
            If your config already has servers, add <code>autoticketer</code> alongside them. Changes to Codebase
            always ask first.
          </span>
        </span>
      </footer>
    </div>
  );
}

export default function McpButton({ status }: { status: McpStatus | null }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const n = status?.clients.length ?? 0;
  const cfg = status?.configured?.length ?? 0;
  const count = n || cfg;
  const label = n ? `Connected to MCP (${n})` : cfg ? `MCP configured (${cfg})` : "Connect to MCP";

  return (
    <>
      <button
        type="button"
        className={`mcp-btn${n ? " on" : cfg ? " ready" : ""}`}
        aria-haspopup="dialog"
        aria-label={label}
        title={label}
        disabled={!status}
        onClick={() => dialog.current?.showModal()}
      >
        {n ? (
          <span className="live-dot" aria-hidden="true" />
        ) : cfg ? (
          <span className="ready-dot" aria-hidden="true" />
        ) : (
          <Plug size={16} aria-hidden="true" />
        )}
        <span className="mcp-label">{n ? "Connected to MCP" : cfg ? "MCP configured" : "Connect to MCP"}</span>
        {count > 0 && <span className="mcp-count">({count})</span>}
      </button>
      <dialog
        ref={dialog}
        className="mcp-dialog"
        aria-labelledby="mcp-title"
        onClick={(e) => e.target === dialog.current && dialog.current.close()}
      >
        {status && <McpPanel status={status} onClose={() => dialog.current?.close()} />}
      </dialog>
    </>
  );
}
