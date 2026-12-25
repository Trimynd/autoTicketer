import { useEffect, useRef, useState } from "react";
import { Check, ChevronDown, Search } from "lucide-react";

export type SelectOption = {
  value: string;
  label: string;
  hint?: string;
};

type Props = {
  id?: string;
  value: string;
  options: SelectOption[];
  placeholder?: string;
  searchable?: boolean;
  disabled?: boolean;
  onChange: (value: string) => void;
};

export default function Select({
  id,
  value,
  options,
  placeholder = "Select…",
  searchable,
  disabled,
  onChange,
}: Props) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const rootRef = useRef<HTMLDivElement>(null);
  const searchRef = useRef<HTMLInputElement>(null);

  const showSearch = searchable ?? options.length >= 6;
  const selected = options.find((o) => o.value === value);

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      if (rootRef.current && !rootRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    document.addEventListener("mousedown", onDown);
    window.addEventListener("keydown", onKey);
    if (showSearch) {
      requestAnimationFrame(() => searchRef.current?.focus());
    }
    return () => {
      document.removeEventListener("mousedown", onDown);
      window.removeEventListener("keydown", onKey);
    };
  }, [open, showSearch]);

  const q = query.trim().toLowerCase();
  const filtered = q
    ? options.filter(
        (o) =>
          o.label.toLowerCase().includes(q) ||
          o.value.toLowerCase().includes(q) ||
          (o.hint && o.hint.toLowerCase().includes(q)),
      )
    : options;

  return (
    <div className={`cselect${open ? " is-open" : ""}`} ref={rootRef}>
      <button
        id={id}
        type="button"
        disabled={disabled}
        className="cselect-trigger"
        aria-haspopup="listbox"
        aria-expanded={open}
        onClick={() => {
          setOpen((o) => !o);
          setQuery("");
        }}
      >
        <span className="cselect-val">{selected ? selected.label : placeholder}</span>
        <ChevronDown size={15} className="cselect-chev" aria-hidden="true" />
      </button>

      {open && (
        <div className="cselect-menu" role="listbox">
          {showSearch && (
            <div className="cselect-search">
              <Search size={14} aria-hidden="true" />
              <input
                ref={searchRef}
                type="search"
                placeholder="Search…"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
              />
            </div>
          )}
          <div className="cselect-list">
            {filtered.length === 0 ? (
              <div className="cselect-empty">No matches</div>
            ) : (
              filtered.map((o) => {
                const active = o.value === value;
                return (
                  <button
                    key={o.value}
                    type="button"
                    role="option"
                    aria-selected={active}
                    className={`cselect-opt${active ? " active" : ""}`}
                    onClick={() => {
                      onChange(o.value);
                      setOpen(false);
                      setQuery("");
                    }}
                  >
                    <span className="cselect-opt-text">
                      <span>{o.label}</span>
                      {o.hint && <span className="cselect-opt-hint">{o.hint}</span>}
                    </span>
                    {active && <Check size={14} className="cselect-check" aria-hidden="true" />}
                  </button>
                );
              })
            )}
          </div>
        </div>
      )}
    </div>
  );
}
