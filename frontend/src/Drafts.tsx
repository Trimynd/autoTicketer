import { useEffect, useRef, useState } from "react";
import {
  AlertCircle,
  Bot,
  Check,
  ChevronDown,
  ChevronRight,
  Copy,
  History,
  Loader2,
  Plug,
  RotateCcw,
  SlidersHorizontal,
  Terminal,
  Trash2,
  WandSparkles,
  X,
} from "lucide-react";
import type { Draft } from "./App";
import type { CodebaseMeta, McpClient, McpDraftRequest, Options } from "./api";
import { ago, labelOf, PRIORITIES, TYPES } from "./labels";
import Pagination, { paginate } from "./Pagination";
import Select, { type SelectOption } from "./Select";

export type Assignee = CodebaseMeta["assignees"][number];
export type Category = NonNullable<CodebaseMeta["categories"]>[number];

export function assigneeLabel(u: Assignee): string {
  const full = `${u.first_name ?? ""} ${u.last_name ?? ""}`.trim();
  return full || u.username;
}

export function resolveAssignee(raw: string, assignees: Assignee[]): string {
  const q = raw.trim().toLowerCase();
  if (!q || !assignees.length) return raw.trim();
  const exact = assignees.find((u) => {
    const full = `${u.first_name ?? ""} ${u.last_name ?? ""}`.trim().toLowerCase();
    return (
      u.username.toLowerCase() === q ||
      (u.first_name ?? "").toLowerCase() === q ||
      (u.last_name ?? "").toLowerCase() === q ||
      full === q
    );
  });
  if (exact) return exact.username;
  const partial = assignees.find((u) => {
    const full = `${u.first_name ?? ""} ${u.last_name ?? ""}`.trim().toLowerCase();
    return u.username.toLowerCase().includes(q) || full.includes(q);
  });
  return partial ? partial.username : raw.trim();
}

const isSubmit = (e: React.KeyboardEvent) => e.key === "Enter" && (e.ctrlKey || e.metaKey);

const KNOWN_MCPS = ["Antigravity", "Claude Code", "Claude Desktop", "Cursor", "VS Code"];

const CLIENT_LABELS: [RegExp, string][] = [
  [/claude-code/i, "Claude Code"],
  [/claude/i, "Claude Desktop"],
  [/antigravity/i, "Antigravity"],
  [/cursor/i, "Cursor"],
  [/windsurf/i, "Windsurf"],
  [/visual studio code|vscode/i, "VS Code"],
];

export const normalizeMcpName = (raw: string) => CLIENT_LABELS.find(([re]) => re.test(raw))?.[1] ?? raw;

export function mcpCommandFor(req: McpDraftRequest): { target: string; command: string } {
  const prompt = `Use autoticketer MCP: inspect request #${req.id} with pending_draft_requests, refine it with submit_drafts or approve it directly with approve_draft_request(request_id=${req.id}).`;
  if (/claude code/i.test(req.target_client)) {
    return {
      target: "Terminal (Claude Code)",
      command: `claude "${prompt}"`,
    };
  }
  return {
    target: `${req.target_client} chat`,
    command: prompt,
  };
}

type ComposerProps = {
  value: string;
  onChange: (v: string) => void;
  onSubmit: () => void;
  busy: boolean;
  error: string | null;
  aiConfigured: boolean;
  draftTarget: string;
  onDraftTargetChange: (target: string) => void;
  connectedClients: McpClient[];
};

export function Composer({
  value,
  onChange,
  onSubmit,
  busy,
  error,
  aiConfigured,
  draftTarget,
  onDraftTargetChange,
  connectedClients,
}: ComposerProps) {
  const box = useRef<HTMLTextAreaElement>(null);
  const [nudge, setNudge] = useState(false);

  const liveNames = Array.from(new Set(connectedClients.map((c) => normalizeMcpName(c.name))));
  const mcpChoices = Array.from(new Set([...liveNames, ...KNOWN_MCPS]));
  const isLocal = draftTarget === "local";
  const isMcp = draftTarget !== "gemini" && !isLocal;

  function submit() {
    if (!value.trim()) {
      setNudge(true);
      box.current?.focus();
      return;
    }
    onSubmit();
  }

  return (
    <form
      className="card composer"
      onSubmit={(e) => {
        e.preventDefault();
        submit();
      }}
    >
      <label htmlFor="message" className="label">
        Team message
      </label>
      <p id="message-help" className="help">
        Paste a chat thread, standup note or bug report. You get one draft per problem.
      </p>
      <textarea
        id="message"
        ref={box}
        rows={8}
        value={value}
        aria-describedby={nudge ? "message-help message-error" : "message-help"}
        aria-invalid={nudge || undefined}
        placeholder={"Login crashes on Safari when you press enter twice.\nAlso, can reports get a CSV export?"}
        onChange={(e) => {
          setNudge(false);
          onChange(e.target.value);
        }}
        onKeyDown={(e) => {
          if (isSubmit(e)) {
            e.preventDefault();
            submit();
          }
        }}
      />

      <div className="mcp-route-box">
        <div className="mcp-route-head">
          <span className="label">
            <Plug size={14} aria-hidden="true" />
            Draft with
          </span>
          {!aiConfigured && <span className="mcp-fallback-tag">No Gemini API key — instant local or MCP</span>}
        </div>
        <div className="mcp-target-pills" role="group" aria-label="Choose drafter">
          {aiConfigured && (
            <button
              type="button"
              className={`mcp-target-pill${draftTarget === "gemini" ? " active" : ""}`}
              onClick={() => onDraftTargetChange("gemini")}
            >
              <WandSparkles size={13} aria-hidden="true" />
              Gemini API
            </button>
          )}
          <button
            type="button"
            className={`mcp-target-pill${isLocal ? " active" : ""}`}
            onClick={() => onDraftTargetChange("local")}
          >
            <WandSparkles size={13} aria-hidden="true" />
            Instant (no key)
          </button>
          {mcpChoices.map((name) => {
            const live = liveNames.includes(name);
            const active = draftTarget === name;
            return (
              <button
                key={name}
                type="button"
                className={`mcp-target-pill${active ? " active" : ""}`}
                onClick={() => onDraftTargetChange(name)}
              >
                {live ? <i className="live-mini" aria-hidden="true" /> : <Bot size={13} aria-hidden="true" />}
                {name}
              </button>
            );
          })}
        </div>
      </div>

      {nudge && (
        <p id="message-error" className="field-error">
          Paste a message first.
        </p>
      )}
      {error && (
        <p className="alert" role="alert">
          <AlertCircle size={16} aria-hidden="true" />
          {error}
        </p>
      )}
      <div className="composer-foot">
        <span className="hint">
          <kbd>Ctrl</kbd> <kbd>Enter</kbd>
        </span>
        {value && (
          <button type="button" className="btn ghost" onClick={() => onChange("")}>
            Clear
          </button>
        )}
        <button type="submit" className="btn primary" disabled={busy}>
          {busy ? (
            <Loader2 className="spin" size={16} aria-hidden="true" />
          ) : isMcp ? (
            <Plug size={16} aria-hidden="true" />
          ) : (
            <WandSparkles size={16} aria-hidden="true" />
          )}
          {busy ? (isMcp ? "Sending…" : "Drafting…") : isMcp ? `Send to ${draftTarget}` : "Draft tickets"}
        </button>
      </div>
    </form>
  );
}

export function McpRequestCard({
  request,
  autoDrafting,
  onCancel,
}: {
  request: McpDraftRequest;
  autoDrafting?: boolean;
  onCancel: (id: number) => void;
}) {
  const [copied, setCopied] = useState(false);
  const { target, command } = mcpCommandFor(request);

  useEffect(() => {
    if (!copied) return;
    const timer = setTimeout(() => setCopied(false), 2000);
    return () => clearTimeout(timer);
  }, [copied]);

  return (
    <article className="card mcp-req-card" aria-label={`MCP draft request #${request.id}`}>
      <header className="mcp-req-head">
        <span className="mcp-req-icon" aria-hidden="true">
          <Bot size={17} />
        </span>
        <div className="mcp-req-title">
          <strong>
            {autoDrafting ? `Auto-drafting via ${request.target_client}` : `Waiting for ${request.target_client}`}{" "}
            <span className="muted">#{request.id}</span>
          </strong>
          <span className="muted small">
            Sent {ago(request.created_at)} ·{" "}
            {autoDrafting ? "sent directly via MCP Sampling…" : "listening for drafts…"}
          </span>
        </div>
        <button
          type="button"
          className="icon-btn"
          title="Cancel request"
          aria-label="Cancel request"
          onClick={() => onCancel(request.id)}
        >
          <X size={16} aria-hidden="true" />
        </button>
      </header>

      <blockquote className="mcp-req-msg">{request.message}</blockquote>

      {!autoDrafting && (
        <div className="mcp-code-card">
          <div className="mcp-code-bar">
            <span className="mcp-code-target">
              <Terminal size={13} aria-hidden="true" />
              {target}
            </span>
            <button
              type="button"
              className={`mcp-copy-btn${copied ? " copied" : ""}`}
              onClick={() => navigator.clipboard.writeText(command).then(() => setCopied(true))}
            >
              {copied ? <Check size={13} aria-hidden="true" /> : <Copy size={13} aria-hidden="true" />}
              {copied ? "Copied" : "Copy command"}
            </button>
          </div>
          <pre>
            <code>{command}</code>
          </pre>
        </div>
      )}

      <p className="mcp-req-hint">
        <Loader2 className="spin" size={13} aria-hidden="true" />
        {autoDrafting ? (
          <span>
            Sent directly to <strong>{request.target_client}</strong> over bidirectional MCP Sampling. Editable tickets
            will update here automatically in a moment.
          </span>
        ) : (
          <span>
            Ready to approve right below in the web UI — or paste this into <strong>{request.target_client}</strong> to
            refine or approve directly from chat.
          </span>
        )}
      </p>
    </article>
  );
}

export function McpHistory({
  requests,
  onLoad,
  onDelete,
  onClear,
}: {
  requests: McpDraftRequest[];
  onLoad: (req: McpDraftRequest) => void;
  onDelete: (id: number) => void;
  onClear: () => void;
}) {
  const [page, setPage] = useState(1);
  if (!requests.length) return null;
  const paged = paginate(requests, page, 5);

  return (
    <details className="card mcp-history" open>
      <summary className="mcp-history-head">
        <span className="mcp-history-title">
          <History size={15} aria-hidden="true" />
          Past MCP requests <span className="count">{requests.length}</span>
        </span>
        <button
          type="button"
          className="btn ghost mcp-clear-btn"
          onClick={(e) => {
            e.preventDefault();
            onClear();
          }}
        >
          <Trash2 size={14} aria-hidden="true" />
          Clear history
        </button>
      </summary>
      <ul className="mcp-history-list">
        {paged.slice.map((r) => (
          <li key={r.id}>
            <div className="mcp-history-main">
              <div className="mcp-history-meta">
                <strong>#{r.id}</strong>
                <span className={`mcp-hist-badge ${r.status}`}>
                  {r.approved_ids && r.approved_ids.length > 0
                    ? `Approved (#${r.approved_ids.join(", #")})`
                    : r.status === "completed"
                      ? `Drafted (${r.tickets.length})`
                      : "Cancelled"}
                </span>
                <span className="muted small">
                  {r.handled_by || r.target_client || "MCP"} · {ago(r.completed_at || r.created_at)}
                </span>
              </div>
              <p className="mcp-history-msg">{r.message}</p>
            </div>
            <div className="mcp-history-actions">
              {r.status === "completed" && r.tickets.length > 0 && (
                <button
                  type="button"
                  className="btn secondary mcp-load-btn"
                  title="Load drafts into editor"
                  onClick={() => onLoad(r)}
                >
                  <RotateCcw size={13} aria-hidden="true" />
                  Load
                </button>
              )}
              <button
                type="button"
                className="icon-btn mcp-del-btn"
                title={`Delete request #${r.id}`}
                aria-label={`Delete request #${r.id}`}
                onClick={() => onDelete(r.id)}
              >
                <Trash2 size={15} aria-hidden="true" />
              </button>
            </div>
          </li>
        ))}
      </ul>
      {requests.length > 5 && (
        <Pagination total={requests.length} page={paged.safePage} pageSize={5} onPageChange={setPage} />
      )}
    </details>
  );
}

// Enter on a "- " line starts the next bullet; Enter on an empty bullet ends the list.
function continueBullet(e: React.KeyboardEvent<HTMLTextAreaElement>, set: (v: string) => void) {
  if (e.key !== "Enter" || e.ctrlKey || e.metaKey || e.shiftKey) return;
  const el = e.currentTarget;
  const { value, selectionStart: at } = el;
  const lineStart = value.lastIndexOf("\n", at - 1) + 1;
  const line = value.slice(lineStart, at);
  if (!line.startsWith("- ")) return;
  e.preventDefault();
  const empty = line.trim() === "-";
  const caret = empty ? lineStart : at + 3;
  set(empty ? value.slice(0, lineStart) + value.slice(at) : value.slice(0, at) + "\n- " + value.slice(at));
  requestAnimationFrame(() => el.setSelectionRange(caret, caret));
}

type CardProps = {
  draft: Draft;
  options: Options | null;
  assignees: Assignee[];
  categories: Category[];
  defaultAssignee: string;
  collapsed?: boolean;
  onToggleCollapse?: () => void;
  onChange: (patch: Partial<Draft>) => void;
  onApprove: () => void;
  onDiscard: () => void;
};

export function DraftCard({
  draft: d,
  options,
  assignees,
  categories,
  defaultAssignee,
  collapsed = false,
  onToggleCollapse,
  onChange,
  onApprove,
  onDiscard,
}: CardProps) {
  const id = `d${d.key}`;
  const noSubject = !d.summary.trim();

  const resolvedAssignee = resolveAssignee(d.assignee || defaultAssignee, assignees);
  const assigneeOptions: SelectOption[] = [
    { value: "", label: "Unassigned" },
    ...assignees.map((u) => ({
      value: u.username,
      label: assigneeLabel(u),
      hint: `@${u.username}`,
    })),
  ];
  if (
    resolvedAssignee &&
    assignees.length > 0 &&
    !assigneeOptions.some((o) => o.value.toLowerCase() === resolvedAssignee.toLowerCase())
  ) {
    assigneeOptions.push({ value: resolvedAssignee, label: resolvedAssignee, hint: "Unmatched name" });
  }

  const categoryOptions: SelectOption[] = [
    { value: "", label: "No category" },
    ...categories.map((c) => ({ value: c.name, label: c.name })),
  ];
  if (
    d.category &&
    categories.length > 0 &&
    !categoryOptions.some((o) => o.value.toLowerCase() === d.category.toLowerCase())
  ) {
    categoryOptions.push({ value: d.category, label: d.category });
  }

  const assigneeDisplay =
    assignees.find((u) => u.username.toLowerCase() === resolvedAssignee.toLowerCase())
      ? assigneeLabel(assignees.find((u) => u.username.toLowerCase() === resolvedAssignee.toLowerCase())!)
      : resolvedAssignee || "Unassigned";

  return (
    <article
      className={`card draft${d.leaving ? " leaving" : ""}${collapsed ? " is-collapsed" : ""}`}
      aria-label={d.summary || "Untitled draft"}
      onKeyDown={(e) => {
        if (isSubmit(e)) {
          e.preventDefault();
          onApprove();
        }
      }}
    >
      <div className="draft-summary-bar">
        {onToggleCollapse && (
          <button
            type="button"
            className="draft-collapse-btn"
            aria-expanded={!collapsed}
            aria-label={collapsed ? "Expand draft" : "Collapse draft"}
            title={collapsed ? "Expand" : "Collapse"}
            onClick={onToggleCollapse}
          >
            {collapsed ? <ChevronRight size={16} aria-hidden="true" /> : <ChevronDown size={16} aria-hidden="true" />}
          </button>
        )}
        {collapsed && (
          <button type="button" className="draft-collapsed-title" onClick={onToggleCollapse}>
            {d.summary.trim() || "Untitled draft"}
          </button>
        )}
        <span className={`draft-chip type-${d.type}`}>{labelOf(TYPES, d.type)}</span>
        <span className={`draft-chip prio-${d.priority}`}>{labelOf(PRIORITIES, d.priority)}</span>
        {d.category && <span className="draft-chip">{d.category}</span>}
        <span className="draft-chip assignee">{assigneeDisplay}</span>
        {collapsed && (
          <div className="draft-mini-actions">
            <button
              type="button"
              className="icon-btn mcp-del-btn"
              title="Discard draft"
              aria-label="Discard draft"
              onClick={onDiscard}
            >
              <Trash2 size={14} aria-hidden="true" />
            </button>
            <button
              type="button"
              className="btn accent draft-mini-approve"
              disabled={d.saving || noSubject}
              onClick={onApprove}
            >
              {d.saving ? <Loader2 className="spin" size={13} aria-hidden="true" /> : <Check size={13} aria-hidden="true" />}
              Approve
            </button>
          </div>
        )}
      </div>

      {!collapsed && (
        <>
      <div className="field">
        <label htmlFor={`${id}-subject`} className="label">
          Subject
        </label>
        <input
          id={`${id}-subject`}
          className="subject"
          value={d.summary}
          placeholder="A brief description of this ticket"
          autoComplete="off"
          aria-invalid={noSubject || undefined}
          aria-describedby={noSubject ? `${id}-subject-error` : undefined}
          onChange={(e) => onChange({ summary: e.target.value })}
        />
        {noSubject && (
          <p id={`${id}-subject-error`} className="field-error">
            Add a subject to approve.
          </p>
        )}
      </div>

      <div className="field">
        <label htmlFor={`${id}-message`} className="label">
          Message
        </label>
        <textarea
          id={`${id}-message`}
          className="message"
          value={d.message}
          placeholder="- First point"
          onChange={(e) => onChange({ message: e.target.value })}
          onKeyDown={(e) => continueBullet(e, (message) => onChange({ message }))}
        />
      </div>

      <fieldset className="props">
        <legend>
          <SlidersHorizontal size={14} aria-hidden="true" />
          Properties
        </legend>
        <div className="field">
          <label htmlFor={`${id}-priority`} className="label">
            Priority
          </label>
          <Select
            id={`${id}-priority`}
            value={d.priority}
            options={(options?.priorities ?? Object.keys(PRIORITIES)).map((p) => ({
              value: p,
              label: labelOf(PRIORITIES, p),
            }))}
            onChange={(priority) => onChange({ priority })}
          />
        </div>
        <div className="field">
          <label htmlFor={`${id}-type`} className="label">
            Ticket Type
          </label>
          <Select
            id={`${id}-type`}
            value={d.type}
            options={(options?.types ?? Object.keys(TYPES)).map((t) => ({
              value: t,
              label: labelOf(TYPES, t),
            }))}
            onChange={(type) => onChange({ type })}
          />
        </div>
        <div className="field">
          <label htmlFor={`${id}-assignee`} className="label">
            Assigned User
          </label>
          {assignees.length > 0 ? (
            <Select
              id={`${id}-assignee`}
              value={resolvedAssignee}
              options={assigneeOptions}
              placeholder="Unassigned"
              searchable
              onChange={(assignee) => onChange({ assignee })}
            />
          ) : (
            <input
              id={`${id}-assignee`}
              value={d.assignee}
              placeholder="Unassigned"
              autoComplete="off"
              onChange={(e) => onChange({ assignee: e.target.value })}
            />
          )}
        </div>
        <div className="field">
          <label htmlFor={`${id}-category`} className="label">
            Category
          </label>
          {categories.length > 0 ? (
            <Select
              id={`${id}-category`}
              value={d.category}
              options={categoryOptions}
              placeholder="No category"
              searchable={categories.length >= 6}
              onChange={(category) => onChange({ category })}
            />
          ) : (
            <input
              id={`${id}-category`}
              value={d.category}
              placeholder="General"
              autoComplete="off"
              onChange={(e) => onChange({ category: e.target.value })}
            />
          )}
        </div>
        <div className="field draft-tags-field">
          <label htmlFor={`${id}-tags`} className="label">
            Tags
          </label>
          <input
            id={`${id}-tags`}
            value={d.tags}
            placeholder="e.g. vscl, security"
            autoComplete="off"
            onChange={(e) => onChange({ tags: e.target.value })}
          />
        </div>
      </fieldset>

      <details className="source">
        <summary>Original message</summary>
        <blockquote>{d.source}</blockquote>
      </details>

      {d.error && (
        <p className="alert" role="alert">
          <AlertCircle size={16} aria-hidden="true" />
          {d.error}
        </p>
      )}

      <footer className="draft-foot">
        <span className="hint">
          <kbd>Ctrl</kbd> <kbd>Enter</kbd> approves
        </span>
        <button type="button" className="btn ghost" onClick={onDiscard}>
          <Trash2 size={16} aria-hidden="true" />
          Discard
        </button>
        <button type="button" className="btn accent" onClick={onApprove} disabled={d.saving || noSubject}>
          {d.saving ? <Loader2 className="spin" size={16} aria-hidden="true" /> : <Check size={16} aria-hidden="true" />}
          {d.saving ? "Saving…" : "Approve"}
        </button>
      </footer>
        </>
      )}
    </article>
  );
}

export function DraftSkeleton() {
  return (
    <div className="card draft skeleton" aria-busy="true" aria-label="Drafting tickets">
      <i style={{ width: "55%", height: 26 }} />
      <i style={{ width: "92%" }} />
      <i style={{ width: "78%" }} />
      <i style={{ width: "85%" }} />
    </div>
  );
}
