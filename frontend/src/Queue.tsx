import { useEffect, useRef, useState } from "react";
import { AlertCircle, Inbox, RotateCcw, Search, X } from "lucide-react";
import type { SavedTicket } from "./api";
import Pagination, { paginate } from "./Pagination";
import { parsePoints, parseSections } from "./template";
import { ago, labelOf, parseTime, Priority, StatusBadge, TYPES, TypeIcon } from "./labels";

const FILTERS = [
  ["all", "All"],
  ["pending", "Pending"],
  ["approved", "Queued"],
  ["created", "In Codebase"],
  ["failed", "Failed"],
] as const;

type Props = {
  tickets: SavedTicket[];
  loading?: boolean;
  lit: Set<number>;
  onSeen: (id: number) => void;
  onRetry: (id: number) => Promise<void>;
};

export default function Queue({ tickets, loading = false, lit, onSeen, onRetry }: Props) {
  const [filter, setFilter] = useState<string>("all");
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(8);
  const [openId, setOpenId] = useState<number | null>(null);

  const count = (key: string) => (key === "all" ? tickets.length : tickets.filter((t) => t.status === key).length);
  const q = query.trim().toLowerCase().replace(/^#/, "");
  const rows = tickets.filter(
    (t) =>
      (filter === "all" || t.status === filter) &&
      (!q || `${t.id} ${t.summary} ${t.assignee}`.toLowerCase().includes(q)),
  );
  const paged = paginate(rows, page, pageSize);
  const open = tickets.find((t) => t.id === openId) ?? null;

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpenId(null);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  return (
    <div className={`queue${open ? " with-detail" : ""}`}>
      <div className="queue-main">
        <div className="stats" role="group" aria-label="Filter by status">
          {FILTERS.map(([key, label]) => (
            <button
              key={key}
              type="button"
              className={`stat s-${key}`}
              aria-pressed={filter === key}
              onClick={() => setFilter(key)}
            >
              <span className="stat-label">
                <i aria-hidden="true" />
                {label}
              </span>
              <span className="stat-num">{count(key)}</span>
            </button>
          ))}
        </div>

        <div className="search">
          <Search size={16} aria-hidden="true" />
          <input
            type="search"
            aria-label="Search tickets"
            placeholder="Search summary, assignee or #id"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
        </div>

        <div className="card table-card">
          {loading && tickets.length === 0 ? (
            <>
              <div className="cb-loading-head">
                <span className="cb-dots" aria-hidden="true">
                  <span />
                  <span />
                  <span />
                </span>
                <span>Loading your ticket queue…</span>
              </div>
              <div className="cb-skel-list">
                {[0, 1, 2, 3].map((i) => (
                  <div key={i} className="cb-skel-row">
                    <div className="cb-skel-bar" />
                    <div className="cb-skel-bar" />
                    <div className="cb-skel-bar" />
                    <div className="cb-skel-bar" />
                    <div className="cb-skel-bar" />
                  </div>
                ))}
              </div>
            </>
          ) : rows.length ? (
            <table className="tickets">
              <thead>
                <tr>
                  <th scope="col" className="c-id">ID</th>
                  <th scope="col">Summary</th>
                  <th scope="col" className="c-pri">Priority</th>
                  <th scope="col" className="c-who">Assignee</th>
                  <th scope="col">Status</th>
                  <th scope="col" className="c-time">Created</th>
                </tr>
              </thead>
              <tbody>
                {paged.slice.map((t) => (
                  <tr
                    key={t.id}
                    className={[lit.has(t.id) && "lit", t.id === openId && "open"].filter(Boolean).join(" ")}
                    onMouseEnter={() => onSeen(t.id)}
                    onClick={() => setOpenId(t.id)}
                  >
                    <td className="c-id mono">#{t.id}</td>
                    <td>
                      <button
                        type="button"
                        className="row-link"
                        aria-expanded={t.id === openId}
                        onFocus={() => onSeen(t.id)}
                      >
                        <TypeIcon type={t.type} />
                        <span className="clamp">{t.summary}</span>
                        {lit.has(t.id) && <span className="new-dot" aria-label="Updated" />}
                      </button>
                    </td>
                    <td className="c-pri">
                      <Priority value={t.priority} />
                    </td>
                    <td className="c-who">{t.assignee || <span className="muted">Unassigned</span>}</td>
                    <td>
                      <StatusBadge status={t.status} />
                    </td>
                    <td className="c-time">
                      <time dateTime={parseTime(t.created_at).toISOString()}>{ago(t.created_at)}</time>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : (
            <div className="empty">
              <span className="empty-icon">
                <Inbox size={22} aria-hidden="true" />
              </span>
              <p className="empty-title">{tickets.length ? "No tickets match" : "The queue is empty"}</p>
              <p>
                {tickets.length
                  ? "Try another status or clear the search."
                  : "Approved drafts land here and go to Codebase on the next sync."}
              </p>
            </div>
          )}
          {rows.length > 0 && (
            <Pagination
              total={rows.length}
              page={paged.safePage}
              pageSize={pageSize}
              pageSizes={[5, 8, 15, 25]}
              onPageChange={setPage}
              onPageSizeChange={setPageSize}
            />
          )}
        </div>
      </div>

      {open && (
        <>
          <div className="scrim" aria-hidden="true" onClick={() => setOpenId(null)} />
          <Detail key={open.id} ticket={open} onClose={() => setOpenId(null)} onRetry={onRetry} />
        </>
      )}
    </div>
  );
}

function Detail({
  ticket: t,
  onClose,
  onRetry,
}: {
  ticket: SavedTicket;
  onClose: () => void;
  onRetry: (id: number) => Promise<void>;
}) {
  const title = useRef<HTMLHeadingElement>(null);
  const [retrying, setRetrying] = useState(false);
  const sections = parseSections(t.description);
  const points = sections ? [] : parsePoints(t.description);

  useEffect(() => title.current?.focus(), []);

  return (
    <aside className="card detail" aria-labelledby="detail-title">
      <header className="detail-head">
        <span className="mono">#{t.id}</span>
        <StatusBadge status={t.status} />
        <button type="button" className="icon-btn" aria-label="Close details" onClick={onClose}>
          <X size={18} aria-hidden="true" />
        </button>
      </header>

      <h2 id="detail-title" ref={title} tabIndex={-1}>
        {t.summary}
      </h2>

      <dl className="facts">
        <div>
          <dt>Type</dt>
          <dd>
            <TypeIcon type={t.type} />
            {labelOf(TYPES, t.type)}
          </dd>
        </div>
        <div>
          <dt>Priority</dt>
          <dd>
            <Priority value={t.priority} />
          </dd>
        </div>
        <div>
          <dt>Assignee</dt>
          <dd>{t.assignee || <span className="muted">Unassigned</span>}</dd>
        </div>
        <div>
          <dt>Created</dt>
          <dd>{parseTime(t.created_at).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })}</dd>
        </div>
        {t.codebase_ticket_id != null && (
          <div>
            <dt>Codebase</dt>
            <dd className="mono">#{t.codebase_ticket_id}</dd>
          </div>
        )}
      </dl>

      {t.status === "failed" && (
        <div className="alert stack" role="alert">
          <p>
            <AlertCircle size={16} aria-hidden="true" />
            {t.error || "The sync could not create this ticket."}
          </p>
          <button
            type="button"
            className="btn secondary"
            disabled={retrying}
            onClick={async () => {
              setRetrying(true);
              await onRetry(t.id).finally(() => setRetrying(false));
            }}
          >
            <RotateCcw size={16} aria-hidden="true" className={retrying ? "spin" : undefined} />
            Retry sync
          </button>
        </div>
      )}

      <div className="desc">
        {sections ? (
          sections.map((s) => (
            <section key={s.heading}>
              <h3>{s.heading}</h3>
              <p className={s.body ? undefined : "muted"}>{s.body || "Not given"}</p>
            </section>
          ))
        ) : points.length ? (
          <ul className="point-list">
            {points.map((p, i) => (
              <li key={i}>{p}</li>
            ))}
          </ul>
        ) : (
          <p className="muted">No description.</p>
        )}
      </div>
    </aside>
  );
}
