import { useRef, useState } from "react";
import { AlertCircle, Check, Loader2, SlidersHorizontal, Trash2, WandSparkles } from "lucide-react";
import type { Draft } from "./App";
import type { Options } from "./api";
import { labelOf, PRIORITIES, TYPES } from "./labels";

const isSubmit = (e: React.KeyboardEvent) => e.key === "Enter" && (e.ctrlKey || e.metaKey);

type ComposerProps = {
  value: string;
  onChange: (v: string) => void;
  onSubmit: () => void;
  busy: boolean;
  error: string | null;
};

export function Composer({ value, onChange, onSubmit, busy, error }: ComposerProps) {
  const box = useRef<HTMLTextAreaElement>(null);
  const [nudge, setNudge] = useState(false);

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
          {busy ? <Loader2 className="spin" size={16} aria-hidden="true" /> : <WandSparkles size={16} aria-hidden="true" />}
          {busy ? "Drafting…" : "Draft tickets"}
        </button>
      </div>
    </form>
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
  onChange: (patch: Partial<Draft>) => void;
  onApprove: () => void;
  onDiscard: () => void;
};

export function DraftCard({ draft: d, options, onChange, onApprove, onDiscard }: CardProps) {
  const id = `d${d.key}`;
  const noSubject = !d.summary.trim();

  return (
    <article
      className={`card draft${d.leaving ? " leaving" : ""}`}
      aria-label={d.summary || "Untitled draft"}
      onKeyDown={(e) => {
        if (isSubmit(e)) {
          e.preventDefault();
          onApprove();
        }
      }}
    >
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
          <select id={`${id}-priority`} value={d.priority} onChange={(e) => onChange({ priority: e.target.value })}>
            {(options?.priorities ?? Object.keys(PRIORITIES)).map((p) => (
              <option key={p} value={p}>
                {labelOf(PRIORITIES, p)}
              </option>
            ))}
          </select>
        </div>
        <div className="field">
          <label htmlFor={`${id}-type`} className="label">
            Ticket Type
          </label>
          <select id={`${id}-type`} value={d.type} onChange={(e) => onChange({ type: e.target.value })}>
            {(options?.types ?? Object.keys(TYPES)).map((t) => (
              <option key={t} value={t}>
                {labelOf(TYPES, t)}
              </option>
            ))}
          </select>
        </div>
        <div className="field">
          <label htmlFor={`${id}-assignee`} className="label">
            Assigned User
          </label>
          <input
            id={`${id}-assignee`}
            value={d.assignee}
            placeholder="Unassigned"
            autoComplete="off"
            onChange={(e) => onChange({ assignee: e.target.value })}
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
