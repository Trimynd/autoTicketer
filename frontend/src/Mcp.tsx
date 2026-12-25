import { useEffect, useRef, useState } from "react";
import { Bot, Check, Copy, Plug, X } from "lucide-react";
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

type Setup = { id: string; label: string; steps: string; code: string };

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
      steps: "Run this once in a terminal. Then Claude Code has the tools in every folder.",
      code: `claude mcp add ${flags.join(" ")} --scope user autoticketer -- "${python}" "${server}"`,
    },
    {
      id: "claude-desktop",
      label: "Claude Desktop",
      steps: "Settings → Developer → Edit Config. Add this to claude_desktop_config.json, then restart Claude.",
      code: shared,
    },
    {
      id: "antigravity",
      label: "Antigravity",
      steps: "Agent panel → ⋯ → MCP Servers → Manage MCP Servers → View raw config. Add this to mcp_config.json.",
      code: shared,
    },
    {
      id: "cursor",
      label: "Cursor",
      steps: "Settings → MCP → Add new global MCP server. Add this to mcp.json.",
      code: shared,
    },
    {
      id: "vscode",
      label: "VS Code",
      steps: "Command Palette → MCP: Open User Configuration. Add this to mcp.json.",
      code: config("servers", { type: "stdio" }),
    },
  ];
}

function CodeBlock({ code }: { code: string }) {
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    if (!copied) return;
    const timer = setTimeout(() => setCopied(false), 2000);
    return () => clearTimeout(timer);
  }, [copied]);

  return (
    <div className="code">
      <pre>
        <code>{code}</code>
      </pre>
      <button
        type="button"
        className="copy"
        onClick={() => navigator.clipboard.writeText(code).then(() => setCopied(true))}
      >
        {copied ? <Check size={14} aria-hidden="true" /> : <Copy size={14} aria-hidden="true" />}
        {copied ? "Copied" : "Copy"}
      </button>
    </div>
  );
}

function McpPanel({ status, onClose }: { status: McpStatus; onClose: () => void }) {
  const all = setups(status.setup);
  const [pick, setPick] = useState(all[0].id);
  const current = all.find((s) => s.id === pick) ?? all[0];
  const n = status.clients.length;

  return (
    <div className="mcp-panel">
      <header className="mcp-head">
        <span className="mcp-icon">
          <Plug size={20} aria-hidden="true" />
        </span>
        <div>
          <h2 id="mcp-title">Connect to MCP</h2>
          <p className="help">
            Let Claude or another AI app turn messages into tickets for you. It drafts on its own and asks you before
            approving anything.
          </p>
        </div>
        <button type="button" className="icon-btn" aria-label="Close" onClick={onClose}>
          <X size={18} aria-hidden="true" />
        </button>
      </header>

      <section className="mcp-section" aria-labelledby="mcp-live">
        <h3 id="mcp-live" className="section-title">
          Connected now <span className="count">{n}</span>
        </h3>
        {n ? (
          <ul className="mcp-clients">
            {status.clients.map((c, i) => (
              <li key={i}>
                <span className="app-icon">
                  <Bot size={18} aria-hidden="true" />
                </span>
                <div className="app-text">
                  <strong>{appName(c.name)}</strong>
                  <span className="muted small">
                    {c.name}
                    {c.version && ` ${c.version}`} · connected {ago(c.connected_at)}
                  </span>
                </div>
                <span className="badge s-created">
                  <i aria-hidden="true" />
                  Live
                </span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="mcp-empty">No app is connected yet. Set one up below; it shows here as soon as the app starts.</p>
        )}
      </section>

      <section className="mcp-section" aria-labelledby="mcp-setup">
        <h3 id="mcp-setup" className="section-title">
          Set up an app
        </h3>
        <div className="segmented" role="group" aria-label="App">
          {all.map((s) => (
            <button key={s.id} type="button" aria-pressed={s.id === pick} onClick={() => setPick(s.id)}>
              {s.label}
            </button>
          ))}
        </div>
        <p className="steps">{current.steps}</p>
        <CodeBlock key={current.id} code={current.code} />
        <p className="muted small">
          If the file already has other servers, add <code>autoticketer</code> next to them. Tickets go to your login (
          <strong>{status.setup.env.AUTOTICKETER_USER}</strong>). It can draft, approve and track tickets, push them to Codebase, and read Codebase
          tickets, notes and working hours. Anything that changes Codebase asks you first.
        </p>
      </section>
    </div>
  );
}

export default function McpButton({ status }: { status: McpStatus | null }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const n = status?.clients.length ?? 0;
  const label = n ? `Connected to MCP (${n})` : "Connect to MCP";

  return (
    <>
      <button
        type="button"
        className={`mcp-btn${n ? " on" : ""}`}
        aria-haspopup="dialog"
        aria-label={label}
        title={label}
        disabled={!status}
        onClick={() => dialog.current?.showModal()}
      >
        {n ? <span className="live-dot" aria-hidden="true" /> : <Plug size={16} aria-hidden="true" />}
        <span className="mcp-label">{n ? "Connected to MCP" : "Connect to MCP"}</span>
        {n > 0 && <span className="mcp-count">({n})</span>}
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
