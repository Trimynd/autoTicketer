import { ArrowDown, ArrowUp, Bug, ChevronsUp, ListChecks, Minus, Sparkles, type LucideIcon } from "lucide-react";
import type { SavedTicket } from "./api";

type Label = { label: string; icon: LucideIcon };

export const TYPES: Record<string, Label> = {
  bug: { label: "Bug", icon: Bug },
  enhancement: { label: "Enhancement", icon: Sparkles },
  task: { label: "Task", icon: ListChecks },
};

export const PRIORITIES: Record<string, Label> = {
  critical: { label: "Critical", icon: ChevronsUp },
  high: { label: "High", icon: ArrowUp },
  normal: { label: "Normal", icon: Minus },
  low: { label: "Low", icon: ArrowDown },
};

export const STATUSES: Record<SavedTicket["status"], string> = {
  pending: "Pending",
  approved: "Queued",
  created: "In Codebase",
  failed: "Failed",
};

export const labelOf = (map: Record<string, Label>, key: string) => map[key]?.label ?? key;

export function TypeIcon({ type }: { type: string }) {
  const Icon = (TYPES[type] ?? TYPES.task).icon;
  return <Icon className={`type-icon t-${type}`} size={16} aria-hidden="true" />;
}

export function Priority({ value }: { value: string }) {
  const Icon = (PRIORITIES[value] ?? PRIORITIES.normal).icon;
  return (
    <span className={`priority p-${value}`}>
      <Icon size={14} aria-hidden="true" />
      {labelOf(PRIORITIES, value)}
    </span>
  );
}

export function StatusBadge({ status }: { status: SavedTicket["status"] }) {
  return (
    <span className={`badge s-${status}`}>
      <i aria-hidden="true" />
      {STATUSES[status] ?? status}
    </span>
  );
}

// SQLite CURRENT_TIMESTAMP is UTC without a zone: "2026-12-25 09:14:03".
export const parseTime = (s: string) => new Date(/[zZ+]/.test(s.slice(10)) ? s : s.replace(" ", "T") + "Z");

export function ago(s: string) {
  const d = parseTime(s);
  const mins = Math.round((Date.now() - d.getTime()) / 60000);
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins}m ago`;
  if (mins < 24 * 60) return `${Math.round(mins / 60)}h ago`;
  return d.toLocaleDateString(undefined, { month: "short", day: "numeric" });
}
